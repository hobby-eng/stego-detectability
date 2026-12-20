"""Training-free targeted tests on whole photos (DESIGN.md, step 7), on the CPU.

MnemoCode's JPEG module replaces the least significant bit of |q| on luminance AC coefficients with
|q| >= 2. Replacement pulls the counts of each pair (2k, 2k+1) of |q| towards each other, which a
natural, falling histogram does not do. Scores per photo (higher = more suspicious):
- chi2: Westfeld's pairs-of-values statistic on |q| >= 2 over all modes, per degree of freedom,
  negated: replacement equalizes the pairs and lowers the statistic;
- beta: an estimate of the share of changed sites from the within-pair fall of the |q| histogram
  against the fall between pairs, pooled over modes and pairs;
- rjca_*, rjca_blocks_*: an RJCA-like diagnostic after the reverse JPEG compatibility attack
  (Butora and Fridrich, TIFS 2020), not the full attack: decompressed pixels of a genuine file lie
  close to integers and an edited coefficient spreads them; the variance of the residual
  pixel - round(pixel), and the number of blocks per 10,000 whose own residual variance exceeds 0.09
  (an internal feature threshold; the decision threshold is set on clean photos). Separate measures
  per quantization stratum, each calibrated on its own clean photos: `q100` (every luminance step 1)
  and `q99` (steps 1 and 2); not applicable (None) elsewhere.
- mode_shift (protocol 8.2, new in 3.0): the shares of |q| = 0..3 at each of the 63 AC modes, against
  the mean of the clean photos of half B of the same class (quality band x size band), divided by
  their spread, as a root mean square over the 63 x 4 cells. A class with fewer than MIN_CLASS_PHOTOS
  clean B photos falls back to its quality band, then to all of B, as the screening does (screen.py).
  The B photos are the reference and are scored against it, so their thresholds are a little low.
- r12_low, r12_high, r23_low: for the planned +-1 profile, which never creates or removes a zero, the
  flow of small magnitudes over luminance AC: keep2 moves 2 to 3 (n2/n3 falls), grow1 moves 1 to 2
  (n1/n2 falls), frozen1 moves 2 to 1 (n1/n2 rises). Scores are signed so that higher means the
  expected direction of that rule.
A test that does not apply to a photo gives None: the photo is counted as unavailable for that test
and left out of it. Thresholds from the clean photos of half B, metrics and breakdowns as in
report.py (shared with evaluate.py), written to targeted/summary.json and summary.md.

Development first: the CPU stage scores half A (clean and stego) and half B (clean) and writes
targeted/summary-dev.*; the test photos are scored only with --open-test, at the confirmation (protocol
9.3: the test is opened once), into targeted/summary.*: the cohort's and, beside them, the reported
processed and diagnostic photos (base.scored_photos), which only the group breakdown shows.

  python3 -I targeted.py --work /workspace/real-stego --photos /workspace/photos --census census.csv \
      [--jobs N] [--limit N] [--open-test]
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import jpeglib
import numpy as np

# python -I leaves this folder out of the import path; the shared modules live here (no torch).
sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import luma_qt, part_of  # noqa: E402
from logs import (  # noqa: E402
    jsonl_records, open_append, read_jsonl, read_rows, read_text, recover_appended_record, write_json,
    write_sealed_text, write_text)
from workdone import tick  # noqa: E402
from report import camera, markdown, size_band, summarize, trained_models  # noqa: E402

TESTS = ("chi2", "beta", "rjca_q100", "rjca_blocks_q100", "rjca_q99", "rjca_blocks_q99", "r12_low", "r12_high",
         "r23_low", "mode_shift")
SHIFT_CLASSES = 4  # the protocol's count shifts: |q| = 0..3 (as screen.py)
MIN_CLASS_PHOTOS = 20  # clean B photos a (quality band, size band) class needs for its own reference


def dct_basis():
    d = np.zeros((8, 8))
    for k in range(8):
        for n in range(8):
            d[k, n] = (math.sqrt(1 / 8) if k == 0 else math.sqrt(2 / 8)) * math.cos(math.pi * (2 * n + 1) * k / 16)
    return d


D = dct_basis()


def histograms(y, top=40):
    """Per mode (63 AC), counts of |q| = 0..top."""
    a = np.abs(y.reshape(-1, 64)[:, 1:].astype(np.int32))
    a = np.minimum(a, top + 1)
    h = np.zeros((63, top + 2), np.int64)
    for m in range(63):
        h[m] = np.bincount(a[:, m], minlength=top + 2)
    return h


def chi2_score(h):
    """Minus the pairs-of-values chi-square per degree of freedom (pairs with enough counts)."""
    stat, dof = 0.0, 0
    for m in range(h.shape[0]):
        for k in range(1, h.shape[1] // 2 - 1):
            a, b = h[m, 2 * k], h[m, 2 * k + 1]
            if a + b >= 20:
                e = (a + b) / 2
                stat += (a - e) ** 2 / e
                dof += 1
    return float(-stat / dof) if dof else 0.0


def beta_score(h):
    """1 - (within-pair fall) / (expected fall from the neighbouring pairs), pooled."""
    within = expected = 0.0
    for m in range(h.shape[0]):
        for k in range(1, h.shape[1] // 2 - 1):
            a, b, before, after = h[m, 2 * k], h[m, 2 * k + 1], h[m, 2 * k - 1], h[m, 2 * k + 2]
            if before + after < 20:
                continue
            within += a - b
            expected += (before - after) / 3.0
    return float(1 - within / expected) if expected > 0 else 0.0


def rjca_stratum(qt):
    """`q100` when every luminance step is 1, `q99` when the steps are 1 and 2, else None."""
    if qt.max() == 1:
        return "q100"
    return "q99" if qt.max() == 2 else None


def rjca(y, qt):
    """Residual variance of the decompressed pixels and blocks above 0.09 per 10,000 blocks;
    None unless every luminance step is 1 or 2."""
    if rjca_stratum(qt) is None:
        return None, None
    blocks = y.reshape(-1, 8, 8).astype(np.float64) * qt.astype(np.float64)
    pixels = np.einsum("ky,bkl,lx->byx", D, blocks, D)
    err = pixels - np.round(pixels)
    per_block = err.reshape(err.shape[0], -1).var(axis=1)
    return float(err.var()), float((per_block > 0.09).mean() * 1e4)


def magnitude_flow(y):
    """n1/n2 and n2/n3 of |q| over luminance AC coefficients."""
    ac = np.abs(y.reshape(-1, 64)[:, 1:])
    n1, n2, n3 = (int((ac == k).sum()) for k in (1, 2, 3))
    return n1 / max(n2, 1), n2 / max(n3, 1)


def scores_of(y, qt):
    h = histograms(y)
    variance, blocks = rjca(y, qt)
    stratum = rjca_stratum(qt)
    r12, r23 = magnitude_flow(y)
    out = dict(chi2=chi2_score(h), beta=beta_score(h), r12_low=-r12, r12_high=r12, r23_low=-r23)
    # The 63 x 4 shares for mode_shift, which needs the reference of half B (add_mode_shift).
    out["shares"] = [round(float(x), 7) for x in (h[:, :SHIFT_CLASSES] / h.sum(axis=1, keepdims=True)).ravel()]
    for s in ("q100", "q99"):
        out[f"rjca_{s}"] = variance if stratum == s else None
        out[f"rjca_blocks_{s}"] = blocks if stratum == s else None
    return out


def add_mode_shift(rows):
    """mode_shift of every row (the module's notes), from its shares and the reference of the clean B
    photos; None (not applicable) for a row without shares or when half B has none. The shares are
    dropped from the rows once used."""
    groups = {}
    for r in rows:
        if r["part"] == "B" and r["variant"] == "original" and r.get("shares"):
            s = np.asarray(r["shares"], np.float64)
            for key in ((r["band"], size_band(r["megapixels"])), (r["band"], None), (None, None)):
                groups.setdefault(key, []).append(s)
    ref = {}
    for key, v in groups.items():
        if len(v) >= MIN_CLASS_PHOTOS or key == (None, None):
            stack = np.stack(v)
            ref[key] = (stack.mean(axis=0), stack.std(axis=0))
    for r in rows:
        s = r.pop("shares", None)
        r["mode_shift"] = None
        if s is None or not ref:
            continue
        mean, sd = next(ref[k] for k in ((r["band"], size_band(r["megapixels"])), (r["band"], None), (None, None)) if k in ref)
        variable = sd > 0
        if variable.any():
            z = (np.asarray(s, np.float64)[variable] - mean[variable]) / sd[variable]
            r["mode_shift"] = float(np.sqrt(np.mean(z ** 2)))
    return rows


def one_photo(task):
    """The rows of one photo for `variants` ("original" among them where it is still missing)."""
    from seal import digest_of

    a, row, variants = task
    cover, identity = variants["original"]
    if digest_of(cover) != identity:
        raise ValueError("the original differs from the frozen photo inventory")
    jpeg = jpeglib.read_dct(cover)
    vr, vc = jpeg.height // 8, jpeg.width // 8
    y0, qt = jpeg.Y[:vr, :vc], luma_qt(jpeg)
    out = []
    for v, (path, identity) in variants.items():
        y = y0
        if v != "original":
            if digest_of(path) != identity:
                raise ValueError(f"{v}: JPEG differs from the verified writer result")
            y = jpeglib.read_dct(path).Y[:vr, :vc]
        out.append(dict(path=row["path"], variant=v, input_sha256=identity, part=row["part"], band=row["band"], group=row.get("group") or "primary",
                        set=row.get("set", "?"), megapixels=row["megapixels"], device=row["device"],
                        seen_model=row["seen_model"], **scores_of(y, qt)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--photos", required=True)
    ap.add_argument("--census", required=True)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--open-test", action="store_true", help="also score the test photos (the confirmation)")
    a = ap.parse_args()
    from base import scored_photos
    from seal import digest_of, test_scopes

    if a.open_test and a.limit:
        ap.error("the sealed test cannot be limited")
    if a.open_test and os.path.realpath(a.census) != os.path.realpath(os.path.join(a.work, "census.csv")):
        ap.error("confirmation must use the sealed census")
    allowed = test_scopes(a.work, "cpu") if a.open_test else {}
    # The cohort of each part and, in the test, the reported photos beside it (base.scored_photos), which the
    # confirmation's targeted check expects; the summary shows them in its group breakdown (AUD-021-FUN011).
    chosen = scored_photos(a.census, os.path.join(a.work, "scenes.json"))
    out_dir = os.path.join(a.work, "targeted")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(a.work, "photo-digests.json")) as stream:
        corpus = json.load(stream)
    ok = {}
    for r in read_jsonl(os.path.join(a.work, "stego.jsonl")):
        if r.get("status") == "ok" and r.get("recovered") is True:
            if r["cover_sha256"] != corpus.get(r["path"]):
                raise ValueError(f"{r['path']}: verified writer result identifies a different cover")
            ok.setdefault(r["path"], {})[r["variant"]] = r["jpeg_sha256"]
    census = read_rows(a.census)
    trained = trained_models(census)
    photos = []
    for r in census:
        part = part_of(r["split"], r["device"])
        # B sets the thresholds, A is the development comparison; the test is scored once, at the end.
        if part == "test" and not any(None in bands or r["band"] in bands for bands in allowed.values()):
            continue
        if r["path"] in chosen.get(part, {}) and (part in ("A", "B") or (part == "test" and a.open_test)):
            r["part"], r["seen_model"] = part, camera(r) in trained
            photos.append(r)
    if a.limit:
        count, kept = {}, []
        for r in photos:
            count[r["part"]] = count.get(r["part"], 0) + 1
            if count[r["part"]] <= a.limit:
                kept.append(r)
        photos = kept
    path = os.path.join(out_dir, "scores.jsonl")
    recipe = hashlib.sha256(json.dumps([digest_of(__file__), digest_of(a.census),
                                       digest_of(os.path.join(a.work, "scenes.json"))]).encode()).hexdigest()
    receipt = path + ".recipe"
    known = read_text(receipt).strip() if os.path.isfile(receipt) else None
    if known != recipe:
        if a.open_test:
            raise ValueError("targeted development scores use another analysis recipe")
        if os.path.exists(path):
            if any(r["part"] == "test" for r, _ in jsonl_records(path, strict=True, allow_torn_tail=True)):
                raise ValueError("targeted scores already include confirmation")
            os.replace(path, path + ".superseded")
        write_sealed_text(a.work, receipt, recipe + "\n")  # a development record the seal binds (AUD-022-FUN003)
    planned = {}
    for row in photos:
        photo, part = row["path"], row["part"]
        options = ok.get(photo, {}) if part in ("A", "test") else {}
        inputs = {"original": (os.path.join(a.photos, photo), corpus[photo])}
        for variant, sha in options.items():
            bands = allowed.get(variant, ())
            if part != "test" or None in bands or row["band"] in bands:
                inputs[variant] = (os.path.join(a.work, "stego", variant, photo), sha)
        planned[photo] = inputs
    recover_appended_record(path)
    cached = {}
    for row, _ in jsonl_records(path, strict=True):
        if not a.open_test and row["part"] == "test":
            sys.exit("targeted/scores.jsonl already holds test scores")
        pair = row["path"], row["variant"]
        if pair in cached and cached[pair] != row:
            raise ValueError(f"conflicting targeted scores: {pair}")
        cached[pair] = row

    if a.open_test:
        from seal import recorded_plan
        recorded_plan(a.work, opening=True)
    tasks, valid = [], set()
    # A resumed run hashes every cached input before the pool starts: tick at the first photo and then
    # every ten seconds while it lasts (AUD-021-FUN001).
    ticked = None
    for count, row in enumerate(photos, 1):
        if ticked is None or time.monotonic() - ticked >= 10:
            tick(count, len(photos), "targeted tests: cached inputs checked")
            ticked = time.monotonic()
        photo = row["path"]
        inputs = planned[photo]
        for variant, (file, sha) in inputs.items():
            previous = cached.get((photo, variant), {})
            if all(previous.get(field) == row[field] for field in ("part", "band", "device")) and previous.get("input_sha256") == sha:
                if digest_of(file) != sha:
                    raise ValueError(f"{photo}/{variant}: cached targeted score has a different input")
                valid.add((photo, variant))
        missing = {variant: spec for variant, spec in inputs.items() if (photo, variant) not in valid}
        if missing and a.open_test and row["part"] != "test":
            if row["part"] == "B":
                raise ValueError("targeted calibration must be complete before confirmation")
            continue
        if missing:
            if "original" not in missing:
                missing["original"] = inputs["original"]
            tasks.append((a, row, missing))
    # Replace only obsolete rows from this scope so that existing development evidence stays intact.
    retained = {key: row for key, row in cached.items() if key in valid or key[0] not in planned}
    if retained != cached:
        if a.open_test and any(row["part"] != "test" and key not in retained for key, row in cached.items()):
            raise ValueError("development diagnostic rows differ from the frozen input inventory")
        with open(path + ".part", "wb") as stream:
            for row, raw in jsonl_records(path, strict=True):
                if (row["path"], row["variant"]) in retained:
                    stream.write(raw)
        os.replace(path + ".part", path)
    tasks.sort(key=lambda task: hashlib.sha256(task[1]["path"].encode()).hexdigest())
    failed = 0
    with ProcessPoolExecutor(a.jobs) as pool, open_append(path) as log:
        futures = {pool.submit(one_photo, t): t[1]["path"] for t in tasks}
        for i, f in enumerate(as_completed(futures), 1):
            tick(i, len(tasks), "targeted tests: photos")
            try:
                recs = f.result()
            except Exception as error:  # noqa: BLE001 - recorded; the photo is retried on a rerun
                failed += 1
                with open(os.path.join(out_dir, "errors.jsonl"), "a") as err:
                    err.write(json.dumps(dict(path=futures[f], error=repr(error)[:400])) + "\n")
                continue
            for rec in recs:
                if (rec["path"], rec["variant"]) not in valid:
                    log.write(json.dumps(rec) + "\n")
            log.flush()
            if i % 200 == 0 or i == len(tasks):
                print(f"targeted: {i}/{len(tasks)} photos", flush=True)
    rows = add_mode_shift([row for row, _ in jsonl_records(path, strict=True)
                           if row["variant"] in planned.get(row["path"], {})])
    on, name = ("test", "summary") if a.open_test else ("A", "summary-dev")
    summary = summarize(rows, TESTS, on=on)
    rendered = markdown(summary, TESTS)
    source = digest_of(os.path.join(a.work, "dev-seal.json")) if a.open_test else None
    write_json(os.path.join(out_dir, f"{name}.json"),
               dict(result=summary, source=source, markdown_sha256=hashlib.sha256(rendered.encode()).hexdigest(),
                    scores_sha256=digest_of(path)), indent=1)
    write_text(os.path.join(out_dir, f"{name}.md"), rendered)
    print(rendered)
    if failed:
        print(f"targeted: {failed} photos failed, see targeted/errors.jsonl; rerun to retry them", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
