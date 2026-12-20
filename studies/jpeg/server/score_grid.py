"""Whole-photo scores of a trained judge B or C (protocol 3.4, section 9.1, mode 1: the full grid).

For every photo of the chosen parts, the original and each listed variant's stego (status "ok" in
stego.jsonl, its changes applied to the photo's own coefficients), the judge scores every 512 x 512
window of a grid that covers the photo: starts every 64 blocks, the last row and column ending exactly
at the edge of the visible blocks, so that every block the writer may change is covered (AUD-002-FUN005);
every judge uses this grid. A window starting off the chroma grid (only the last one, on an odd block
count of a subsampled photo) takes its chroma as the exact slice of the stretched chroma plane. The input
is the one train.py builds: luminance decompressed without rounding / 64, for a colour judge the two
chroma layers stretched to that size. Per photo and variant one line: the window scores and their
pooling (max, mean, mean of the top five). The pooling is chosen later, on half A (admit.choose_pool).

The test is opened once (protocol 9.3): its photos are scored only with --open-test, the cohort's and
the reported processed and diagnostic photos beside them, whose rows decide nothing (base.scored_photos).
A rerun adds only what is missing (one line per photo and variant).

  python3 -I score_grid.py --work /workspace/real-stego --photos /workspace/photos --census census.csv \
      --run runs/B1-fam-0.05 --variants v1,v2 --parts A,B --out scores/B1-fam-0.05.jsonl [--open-test]
"""
import argparse
import json
import os
import sys
import time

import jpeglib
import numpy as np
import torch

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import chroma_qts, luma_qt, part_of, partition_settings  # noqa: E402
from common import SIDE, decompress, dct_matrix  # noqa: E402
from logs import (  # noqa: E402
    open_append, read_json, read_jsonl, read_rows, read_text, recover_appended_record, score_rows, write_sealed_text)
from workdone import tick  # noqa: E402
from seal import digest_of, result_digest, test_scopes, training_receipt  # noqa: E402
from train import make_model  # noqa: E402
from windows import chroma_steps  # noqa: E402

D_NP = dct_matrix().numpy().astype(np.float64)


def grid(n):
    """Window starts (in blocks) covering 0..n with windows of SIDE blocks, the last at the edge."""
    if n < SIDE:
        return []
    starts = list(range(0, n - SIDE + 1, SIDE))
    if starts[-1] != n - SIDE:
        starts.append(n - SIDE)
    return starts


def corners(rows, cols, steps=None):
    """The full grid of a photo of rows x cols visible blocks (`steps` is not used: the grid is the same
    for every judge and every sampling)."""
    return [(r, c) for r in grid(rows) for c in grid(cols)]


def pooled(scores):
    s = np.sort(np.asarray(scores, np.float64))[::-1]
    return dict(max=float(s[0]), mean=float(s.mean()), top5=float(s[:5].mean()))


def score_recipe(run, census, scenes):
    import hashlib

    scripts = [os.path.join(os.path.dirname(__file__), p)
               for p in ("train.py", "windows.py", "common.py", "base.py")]
    paths = [os.path.join(run, name) for name in ("best.pt", "results.json")] + [census, scenes, __file__, *scripts]
    identities = [os.environ.get("STEGO_PYTHON_LOCK_SHA256", ""), torch.__version__, partition_settings()]
    identities += [result_digest(path) if path == paths[1] else digest_of(path) for path in paths]
    return hashlib.sha256(json.dumps(identities).encode()).hexdigest()


def bind(out, run, census, scenes, confirming=False):
    """Keep scores tied to their exact checkpoint, cohort and input preparation."""
    digest = score_recipe(run, census, scenes)
    sidecar = out + ".recipe"
    try:
        known = read_text(sidecar).strip()
    except OSError:
        known = ""
    if confirming:
        if known != digest:
            raise ValueError("the development score recipe changed before confirmation")
        return
    if known != digest and os.path.exists(out) and os.path.getsize(out):
        os.replace(out, out + ".superseded")
        print(f"score_grid: {os.path.basename(out)} held another checkpoint's scores; set aside as .superseded", flush=True)
    # Both identities are development records the seal binds (AUD-022-FUN003).
    work = os.path.dirname(os.path.dirname(os.path.abspath(out)))
    write_sealed_text(work, sidecar, digest + "\n")
    write_sealed_text(work, out + ".model", digest_of(os.path.join(run, "best.pt")) + "\n")


class Judge:
    """A trained run (train.py's results.json and best.pt) ready to score windows."""

    def __init__(self, run, batch, device=None):
        training_receipt(run)
        result = read_json(os.path.join(run, "results.json"))
        a = result["args"]
        if a.get("sca"):
            sys.exit("a change-map (SCA) network has no whole-photo maps to score with")
        self.color, self.batch = bool(a.get("color")), batch
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        torch.set_float32_matmul_precision("highest")
        torch.backends.cudnn.allow_tf32 = False
        self.amp = self.device.type == "cuda"
        model = make_model(a["model"], False, False, a.get("stem_stride", 1), self.color)
        model.load_state_dict(torch.load(os.path.join(run, "best.pt"), map_location="cpu"))
        model.to(self.device).eval()
        self.model = model.to(memory_format=torch.channels_last) if self.amp else model
        self.d = dct_matrix().to(self.device)

    def inputs(self, y, qt, chroma, places):
        """Prepare the exact float32 JPEG windows used by scoring and export."""
        q = torch.from_numpy(qt.astype(np.int16))
        coef = torch.from_numpy(np.stack([y[r:r + SIDE, c:c + SIDE] for r, c in places]).astype(np.int16))
        x = decompress(coef.to(self.device), q.expand(len(places), 8, 8).to(self.device), self.d) / 64.0
        if self.color:
            x = torch.cat([x, torch.from_numpy(np.stack([chroma(at) for at in places])).to(self.device)], dim=1)
        return x

    def score(self, y, qt, chroma, places):
        """Probabilities of "stego" for the windows at `places` of the luminance plane y."""
        out = []
        for i in range(0, len(places), self.batch):
            x = self.inputs(y, qt, chroma, places[i:i + self.batch])
            if self.amp:
                x = x.contiguous(memory_format=torch.channels_last)
            with torch.no_grad():
                out.append(torch.softmax(self.model(x).float(), 1)[:, 1].cpu().numpy())
        out = np.concatenate(out) if out else np.zeros(0)
        if not np.isfinite(out).all():  # never a score line a consumer could take for a result (AUD-009-FUN001)
            sys.exit("non-finite window scores: the network is broken; nothing of this photo is written")
        return out


def chroma_window(cb, cr, tables, r, c, steps):
    """The two chroma layers of the luminance window at block (r, c), pixels / 64 stretched by
    repetition: the chroma blocks covering the window, then the exact (512, 512) slice. On the chroma
    grid this equals train.chroma_pixels of the window's own chroma blocks."""
    out = np.empty((2, SIDE * 8, SIDE * 8), np.float32)
    for k, (plane, (fy, fx)) in enumerate(zip((cb, cr), steps, strict=True)):
        rs, re_ = r // fy, -(-(r + SIDE) // fy)
        cs, ce = c // fx, -(-(c + SIDE) // fx)
        oy, ox = r * 8 - rs * 8 * fy, c * 8 - cs * 8 * fx
        blocks = plane[rs:re_, cs:ce].astype(np.float64) * tables[k]
        p = np.einsum("ky,rckl,lx->rycx", D_NP, blocks, D_NP).reshape(blocks.shape[0] * 8, blocks.shape[1] * 8) / 64.0
        p = np.repeat(np.repeat(p, fy, 0), fx, 1)[oy:oy + SIDE * 8, ox:ox + SIDE * 8]
        out[k] = p
    return out


def chroma_reader(jpeg, steps):
    """at -> the window's chroma layers; zeros for a grey photo."""
    if not steps:
        return lambda at: np.zeros((2, SIDE * 8, SIDE * 8), np.float32)
    tables = chroma_qts(jpeg).astype(np.float64)
    return lambda at: chroma_window(jpeg.Cb, jpeg.Cr, tables, at[0], at[1], steps)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--photos", required=True)
    ap.add_argument("--census", required=True)
    ap.add_argument("--run", required=True, help="a train.py output folder (results.json, best.pt)")
    ap.add_argument("--variants", required=True, help="comma-separated variants whose stego is scored")
    ap.add_argument("--parts", default="A,B", help="comma-separated parts: A, B, test")
    ap.add_argument("--stego-parts", default="A,test",
                    help="the parts whose stego is scored too (half B only sets thresholds: its clean photos)")
    ap.add_argument("--open-test", action="store_true", help="allow the test part (the confirmation)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0, help="at most N photos per part (a rehearsal)")
    a = ap.parse_args()
    parts, stego_parts = set(a.parts.split(",")), set(a.stego_parts.split(","))
    if not parts <= {"A", "B", "test"} or not stego_parts <= {"A", "B", "test"}:
        ap.error("--parts and --stego-parts allow only A, B and test")
    if a.batch < 1 or a.limit < 0:
        ap.error("--batch must be positive and --limit must be non-negative")
    if "test" in parts and not a.open_test:
        sys.exit("the test is opened once: add --open-test only for the confirmation")
    variants = [v for v in a.variants.split(",") if v]
    scopes = {}
    if "test" in parts:
        if parts != {"test"} or a.limit:
            ap.error("score the sealed test separately and without a photo limit")
        run = os.path.basename(os.path.normpath(a.run))
        scopes = test_scopes(a.work, "gpu", run)
        for supplied, frozen in ((a.census, os.path.join(a.work, "census.csv")),
                                 (a.run, os.path.join(a.work, "runs", run))):
            if os.path.realpath(supplied) != os.path.realpath(frozen):
                ap.error("confirmation must use the sealed census and checkpoint paths")
        if not variants or not set(variants).issubset(scopes):
            ap.error("requested test variants are outside the sealed run plan")
    scenes = os.path.join(a.work, "scenes.json")
    # The cohort of each part and, in the test, the reported photos beside it (base.scored_photos), which the
    # confirmation's receipts expect and no decision reads (AUD-021-FUN011).
    from base import scored_photos
    chosen = scored_photos(a.census, scenes)
    receipt_path = os.path.join(a.work, "photo-digests.json")
    corpus = read_json(receipt_path) if os.path.isfile(receipt_path) or "test" in parts else None
    ok = {}
    for r in read_jsonl(os.path.join(a.work, "stego.jsonl")):
        if r.get("status") == "ok" and r["variant"] in variants:
            ok.setdefault(r["path"], {})[r["variant"]] = r
    photos, count = [], {}
    for r in read_rows(a.census):
        part = part_of(r["split"], r["device"])
        if part == "test" and not any(None in scopes.get(v, ()) or r["band"] in scopes.get(v, ()) for v in variants):
            continue
        if part in parts and r["path"] in chosen.get(part, {}):
            count[part] = count.get(part, 0) + 1
            if not a.limit or count[part] <= a.limit:
                photos.append((part, r))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    bind(a.out, a.run, a.census, scenes, confirming="test" in parts)
    recover_appended_record(a.out)
    done = {(r["path"], r["variant"]): r.get("input_sha256") for r in score_rows(a.out)}  # the keys only, read line by line
    judge = Judge(a.run, a.batch)
    started, scored = time.time(), 0
    from confirmation import append_score, score_checkpoint
    if "test" in parts:
        from seal import recorded_plan
        recorded_plan(a.work, opening=True)

    with open_append(a.out) as log, score_checkpoint(a.work, a.out, "test" in parts) as checkpoint:
        for i, (part, row) in enumerate(photos, 1):
            tick(i, len(photos), "whole-photo scores: photos")
            path = row["path"]
            cover = os.path.join(a.photos, path)
            inputs = {"original": (cover, digest_of(cover))}
            if corpus is not None and corpus.get(path) != inputs["original"][1]:
                raise ValueError(f"{path}: original differs from the frozen photo inventory")
            for v, receipt in sorted(ok.get(path, {}).items()) if part in stego_parts else ():
                if part == "test" and None not in scopes[v] and row["band"] not in scopes[v]:
                    continue
                saved = os.path.join(a.work, "stego", v, path)
                digest = digest_of(saved)
                if receipt["jpeg_sha256"] != digest or receipt["cover_sha256"] != inputs["original"][1]:
                    raise ValueError(f"{path} / {v}: input bytes differ from the verified writer result")
                inputs[v] = saved, digest
            for v, (file, digest) in inputs.items():
                key = (path, v)
                if key in done:
                    if done[key] != digest:
                        raise ValueError(f"{path} / {v}: input changed after scoring; use a new run")
                    continue
                jpeg = jpeglib.read_dct(file)
                steps = chroma_steps(jpeg) if judge.color else None
                places = corners(jpeg.height // 8, jpeg.width // 8)
                if not places:
                    continue
                s = judge.score(jpeg.Y, luma_qt(jpeg), chroma_reader(jpeg, steps), places)
                rec = dict(path=row["path"], variant=v, part=part, input_sha256=digest, device=row["device"], band=row["band"],
                           megapixels=row["megapixels"], set=row.get("set", "?"),
                           group=row.get("group") or "primary", windows=len(places),
                           plane=list(jpeg.Y.shape[:2]), grid=[list(x) for x in places],
                           scores=[round(float(x), 6) for x in s], **pooled(s))
                append_score(log, rec, checkpoint)
                scored += 1
            log.flush()
            if i % 100 == 0 or i == len(photos):
                print(f"score_grid: {i}/{len(photos)} photos, {scored} scored, {time.time() - started:.0f} s", flush=True)
    print(f"score_grid: done, {scored} new rows in {a.out}", flush=True)


if __name__ == "__main__":
    main()
