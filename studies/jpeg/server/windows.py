"""Training and test windows cut from whole photos (DESIGN.md, step 4).

For every photo with at least one valid stego result, cuts 512 x 512 windows (64 x 64 whole blocks)
of the original's luminance coefficients and, for every variant, the codes of the program's changes
inside each window. Three kinds of window:
- oracle: the windows with the most actual changes of that variant (the choice for training:
  where this method really wrote; a privileged diagnostic at evaluation);
- estimated: the windows an analyst picks from the photo alone, the highest expected number of the
  program's changes. For the current program (CLI variants) from J-UNIWARD costs on |q| >= 2 sites
  (photo_costs); for a +-1 variant from its own algorithm's cost map (the reference writer's
  per-block expected changes, `.pmap.npy`), so each algorithm gets the windows an analyst of that
  algorithm would pick. The choice never depends on where the changes actually are;
- random: uniform positions, the baseline.
Also writes, per window, the expected-change map as float32 for an optional second network channel,
and for a colour photo its chroma blocks of the same area (`.cb.npy`, `.cr.npy`, `.cqt.npy`) for the
three-channel judge B (protocol 3.3, sections 7 and 8.1); windows of a colour photo are moved onto the
chroma grid so that a chroma block covers whole luminance blocks.

  python3 -I windows.py --census census.csv --work /workspace/real-stego --photos /workspace/photos \
      --costs-tool /workspace/stego-next/target/release/examples/photo_costs [--oracle 2] \
      [--estimated 2] [--random 1] [--jobs N]
"""
import argparse
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from concurrent.futures import ProcessPoolExecutor

import jpeglib
import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import budgeted, chroma_qts, luma_qt, memory_budget, memory_of  # noqa: E402
from logs import jsonl_records, open_append, read_csv, read_rows, recover_appended_record  # noqa: E402
from make_stego import file_hash, verify_writer_files  # noqa: E402
from workdone import tick  # noqa: E402

SIDE = 64  # blocks per window side


def photo_id(path):
    return hashlib.sha256(path.encode()).hexdigest()[:16]


def window_sums(per_block, side=SIDE):
    """Sum of `per_block` over every side x side window, by its top-left block."""
    c = np.pad(per_block, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    return c[side:, side:] - c[:-side, side:] - c[side:, :-side] + c[:-side, :-side]


def best_windows(sums, count, taken=()):
    """Top `count` windows by `sums`, not overlapping each other or `taken`; none for a count of 0."""
    if count < 0:
        raise ValueError(f"a window count cannot be negative: {count}")
    chosen = []
    if count == 0:
        return chosen
    order = np.argsort(sums, axis=None)[::-1]
    for flat in order:
        r, c = divmod(int(flat), sums.shape[1])
        if all(abs(r - r2) >= SIDE or abs(c - c2) >= SIDE for r2, c2 in list(chosen) + list(taken)):
            chosen.append((r, c))
            if len(chosen) == count:
                break
    return chosen


def chroma_steps(jpeg):
    """Luminance blocks per block of each chroma component."""
    if jpeg.Cb is None or jpeg.Cr is None:
        return None
    sy, sx = (int(x) for x in jpeg.samp_factor[0])
    steps = []
    for plane, (cy, cx) in zip((jpeg.Cb, jpeg.Cr), jpeg.samp_factor[1:3], strict=True):
        if not cy or not cx or sy % cy or sx % cx:
            raise ValueError("chroma sampling requires integer block strides")
        fy, fx = sy // int(cy), sx // int(cx)
        vr, vc = jpeg.height // 8, jpeg.width // 8
        if not fy or not fx or SIDE % fy or SIDE % fx or plane.shape[0] * fy < vr or plane.shape[1] * fx < vc:
            raise ValueError("chroma plane does not cover the visible JPEG window grid")
        steps.append((fy, fx))
    return tuple(steps)


def on_chroma_grid(at, steps):
    """Move the top-left block onto both chroma grids."""
    if not steps:
        return at
    fy, fx = (math.lcm(*axis) for axis in zip(*steps))
    return at[0] - at[0] % fy, at[1] - at[1] % fx


def chroma_blocks(jpeg, r, c, steps):
    return tuple(plane[r // fy:(r + SIDE) // fy, c // fx:(c + SIDE) // fx]
                 for plane, (fy, fx) in zip((jpeg.Cb, jpeg.Cr), steps, strict=True))


def save_chroma(tiles, key, jpeg, r, c, steps):
    """Write both chroma planes and their component quantization tables."""
    if steps:
        for name, blocks in zip(("cb", "cr"), chroma_blocks(jpeg, r, c, steps), strict=True):
            save(os.path.join(tiles, f"{key}.{name}.npy"), np.ascontiguousarray(blocks).astype(np.int16))
        save(os.path.join(tiles, key + ".cqt.npy"), chroma_qts(jpeg).astype(np.int16))


def chroma_changes(cover, saved, r, c, steps):
    if not steps:
        return 0
    return sum(np.count_nonzero(x != y) for x, y in
               zip(chroma_blocks(cover, r, c, steps), chroma_blocks(saved, r, c, steps), strict=True))


def window_files(work, variant, key):
    """Relative paths for the arrays that represent a saved window pair."""
    tile = os.path.join("tiles", key)
    codes = os.path.join("codes", variant, key)
    suffixes = (".cb.npy", ".cr.npy", ".cqt.npy")
    paths = [tile + ".npy", tile + ".qt.npy", codes + ".npy"]
    paths.extend(stem + suffix for stem in (tile, codes) for suffix in suffixes)
    return paths


def window_hash(work, variant, key, known=None):
    """Digest the arrays under their names, including chroma for both halves."""
    known = {} if known is None else known
    entries = []
    for path in window_files(work, variant, key):
        if path not in known:
            known[path] = file_hash(os.path.join(work, "windows", path))
        entries.append((path, known[path]))
    return hashlib.sha256(json.dumps(entries).encode()).hexdigest()


def expected_changes(costs, target):
    """Per-coefficient change probability p = 1 / (1 + exp(lambda * cost)) with sum p = target."""
    finite = np.isfinite(costs)
    rho = costs[finite].astype(np.float64)
    # lambda from a sample of at most 500,000 sites, the target scaled to the sample.
    sample = rho if rho.size <= 500_000 else np.random.default_rng(0).choice(rho, 500_000, replace=False)
    goal = target * sample.size / max(1, rho.size)
    lo, hi = 1e-6, 1e6
    for _ in range(80):
        lam = (lo * hi) ** 0.5
        total = (1.0 / (1.0 + np.exp(np.minimum(lam * sample, 700)))).sum()
        lo, hi = (lam, hi) if total > goal else (lo, lam)
    p = np.zeros(costs.shape, np.float64)
    p[finite] = 1.0 / (1.0 + np.exp(np.minimum(lam * rho, 700)))
    return p


def cost_map(tool, y, qt):
    with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
        y.astype("<i2").tofile(os.path.join(d, "y.bin"))
        qt.astype("<i2").tofile(os.path.join(d, "qt.bin"))
        subprocess.run([tool, os.path.join(d, "y.bin"), str(y.shape[0]), str(y.shape[1]),
                        os.path.join(d, "qt.bin"), os.path.join(d, "costs.bin")], check=True)
        return np.fromfile(os.path.join(d, "costs.bin"), "<f4").reshape(y.shape)


def apply_codes(tile, work, variant, key):
    """The window `tile` with one variant's changes (the change codes this script writes:
    (flat index << 1) | (1 for +1, 0 for -1))."""
    codes = np.load(os.path.join(work, "windows", "codes", variant, key + ".npy"))
    out = tile.copy()
    out.reshape(-1)[codes >> 1] += np.where(codes & 1, 1, -1).astype(np.int16)
    return out


def save(path, array):
    """np.save through a temporary name: a worker stopped mid-write leaves no partial tile behind."""
    part = f"{path[:-4]}.{os.getpid()}.part.npy"
    np.save(part, array)
    os.replace(part, path)


def one_photo(task):
    a, row, records, peers = task
    path = row["path"]
    pid = photo_id(path)
    jpeg = jpeglib.read_dct(os.path.join(a.photos, path))
    y, qt = jpeg.Y, luma_qt(jpeg)
    vr, vc = jpeg.height // 8, jpeg.width // 8
    if vr < SIDE or vc < SIDE:
        raise ValueError("photo is smaller than one full visible window")
    rng = np.random.default_rng(int(pid, 16) % (2**32))
    # The analyst's map: expected changes of a 1 KiB record at the module's default density,
    # about 3 per 10,000 nonzero AC coefficients (measured on whole phone photos, 2026-11-10).
    random = [(int(rng.integers(0, vr - SIDE + 1)), int(rng.integers(0, vc - SIDE + 1)))
              for _ in range(a.random)]
    out = []
    loaded, pmaps = {}, {}
    cover = file_hash(os.path.join(a.photos, path))
    for v, record in records.items():
        if cover != record["cover_sha256"]:
            raise ValueError(f"{path}: cover differs from the writer receipt")
        verify_writer_files(a.work, record)
        f = os.path.join(a.work, "changes", v, path + ".npz")
        with np.load(f) as z:
            loaded[v] = z["index"], z["delta"]
        pmaps[v] = np.load(f[:-4] + ".pmap.npy")
    p = None
    if a.sca_maps:
        nonzero_ac = np.count_nonzero(y[:vr, :vc]) - np.count_nonzero(y[:vr, :vc, 0, 0])
        p = expected_changes(cost_map(a.costs_tool, y[:vr, :vc], qt), max(1.0, 3e-4 * nonzero_ac))
    steps = chroma_steps(jpeg)
    random = [on_chroma_grid(w, steps) for w in random]
    for v in loaded.keys() & a.null_of.keys():
        coin = a.null_of[v]
        peer = peers.get(coin)
        if peer is not None:
            verify_writer_files(a.work, peer)
            if coin not in pmaps:
                pmaps[coin] = np.load(os.path.join(a.work, "changes", coin, path + ".pmap.npy"))
    est = {v: [on_chroma_grid(w, steps) for w in best_windows(window_sums(pmaps.get(a.null_of.get(v), pmaps[v])),
                                                             a.estimated)]
           for v in loaded}
    windows = {("random", w) for w in random} | {("estimated", w) for v in loaded for w in est[v]}
    oracle = {}
    for v, (index, _) in loaded.items():
        per_block = np.bincount(index // 64, minlength=y.shape[0] * y.shape[1]).reshape(y.shape[:2])
        oracle[v] = [on_chroma_grid(w, steps) for w in best_windows(window_sums(per_block[:vr, :vc]), a.oracle)]
        windows |= {("oracle", w) for w in oracle[v]}
    tiles = os.path.join(a.work, "windows", "tiles")
    os.makedirs(tiles, exist_ok=True)
    for r, c in sorted({at for _, at in windows}):
        key = f"{pid}-{r}-{c}"
        save(os.path.join(tiles, key + ".qt.npy"), qt.astype(np.int16))
        save_chroma(tiles, key, jpeg, r, c, steps)
        save(os.path.join(tiles, key + ".npy"), np.ascontiguousarray(y[r:r + SIDE, c:c + SIDE]).astype(np.int16))
        if p is not None:
            save(os.path.join(tiles, key + ".p.npy"), p[r:r + SIDE, c:c + SIDE].astype(np.float32))
    cols = y.shape[1]
    for v, (index, delta) in loaded.items():
        saved = jpeglib.read_dct(os.path.join(a.work, "stego", v, path))
        rows_, cols_ = np.divmod(index // 64, cols)
        codes_dir = os.path.join(a.work, "windows", "codes", v)
        os.makedirs(codes_dir, exist_ok=True)
        kinds = [("oracle", w) for w in oracle[v]] + [("estimated", w) for w in est[v]] + [("random", w) for w in random]
        for kind, (r, c) in kinds:
            inside = (rows_ >= r) & (rows_ < r + SIDE) & (cols_ >= c) & (cols_ < c + SIDE)
            local = ((rows_[inside] - r) * SIDE + (cols_[inside] - c)) * 64 + index[inside] % 64
            codes = (local.astype(np.int64) << 1) | (delta[inside] > 0)
            key = f"{pid}-{r}-{c}"
            save_chroma(codes_dir, key, saved, r, c, steps)
            save(os.path.join(codes_dir, key + ".npy"), codes.astype(np.int32))
            out.append(dict(variant=v, key=key, path=path, split=row["split"], band=row["band"],
                            device=row["device"], kind=kind, row=r, col=c,
                            luma_changes=int(inside.sum()),
                            changes=int(inside.sum()) + chroma_changes(jpeg, saved, r, c, steps),
                            arrays_sha256=window_hash(a.work, v, key),
                            map_sha256=file_hash(os.path.join(tiles, key + ".p.npy")) if p is not None else ""))
    return out


def window_rows_digest(rows):
    normalized = {json.dumps({k: str(v) for k, v in row.items()}, sort_keys=True) for row in rows}
    return hashlib.sha256("\n".join(sorted(normalized)).encode()).hexdigest()


def verify_completed_windows(a, variants, path):
    root = os.path.dirname(path)
    recipe_path = os.path.join(root, "recipe.json")
    recipe = dict(oracle=a.oracle, estimated=a.estimated, random=a.random, sca_maps=a.sca_maps,
                  costs_tool=file_hash(a.costs_tool) if a.sca_maps else None)
    if os.path.isfile(recipe_path):
        with open(recipe_path) as stream:
            if json.load(stream) != recipe:
                raise ValueError("window generation settings changed; use a fresh work directory")
    else:
        if os.path.exists(os.path.join(root, "done.txt")):
            raise ValueError("older window receipts cannot verify these windows; use a fresh work directory")
        with open(recipe_path + ".part", "w") as stream:
            json.dump(recipe, stream)
        os.replace(recipe_path + ".part", recipe_path)
    recover_appended_record(path)
    expected = {(r["path"], r["variant"]): r for r, _ in jsonl_records(path, strict=True)}
    rows = {}
    known = {}
    # Every finished window's arrays are hashed here, before the photos are: a tick at least every 10
    # seconds keeps the supervisor's idle limit from stopping a resume on a large or slow volume
    # (AUD-020-FUN004).
    checked, ticked = 0, None
    for name in variants:
        index = os.path.join(root, f"{name}.csv")
        if not os.path.isfile(index):
            continue
        for row in read_csv(index):
            key = row["path"], name
            if key not in expected:
                continue
            checked += 1
            if ticked is None or time.monotonic() - ticked >= 10:
                tick(checked, None, "windows: finished windows checked")
                ticked = time.monotonic()
            if window_hash(a.work, name, row["key"], known) != row["arrays_sha256"]:
                raise ValueError(f"{key}: window arrays changed")
            if a.sca_maps:
                relative = os.path.join("tiles", row["key"] + ".p.npy")
                if relative not in known:
                    known[relative] = file_hash(os.path.join(root, relative))
                if known[relative] != row["map_sha256"]:
                    raise ValueError(f"{key}: window selection map changed")
            rows.setdefault(key, []).append(row)
    for key, receipt in expected.items():
        if window_rows_digest(rows.get(key, [])) != receipt["rows_sha256"]:
            raise ValueError(f"{key}: completed window index changed or is incomplete")
    return expected


def writer_generation(record, peer):
    inputs = [record["cover_sha256"], record["files_sha256"], peer["files_sha256"] if peer else None]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--census", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--photos", required=True)
    ap.add_argument("--costs-tool", required=True)
    ap.add_argument("--oracle", type=int, default=2)
    ap.add_argument("--estimated", type=int, default=2)
    ap.add_argument("--random", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--max-failed-share", type=float, default=0.0,
                    help="exit 0 when at most this share of the photos fails (they get no windows)")
    ap.add_argument("--sca-maps", action="store_true",
                    help="also save the analyst's change map of each window (for train.py --sca; ~0.5 MB a window)")
    a = ap.parse_args()
    ok = {}
    for r, _ in jsonl_records(os.path.join(a.work, "stego.jsonl"), strict=True):
        if r.get("status") == "ok":
            variants = ok.setdefault(r["path"], {})
            previous = variants.setdefault(r["variant"], r)
            if previous != r:
                raise ValueError(f"conflicting writer records for {r['path']} / {r['variant']}")
    manifest = os.path.join(a.work, "variants.json")
    with open(manifest) as stream:
        a.null_of = {v["name"]: v.get("null_of") or v["seed_of"] for v in json.load(stream)
                     if v.get("null_of") or v.get("seed_of")}
    rows = [r for r in read_rows(a.census) if r["path"] in ok]
    for name in {v for variants in ok.values() for v in variants}:
        index = os.path.join(a.work, "windows", f"{name}.csv")
        if os.path.isfile(index):
            with open(index, newline="") as stream:
                header = next(csv.reader(stream), [])
            if "arrays_sha256" not in header:
                raise ValueError(f"{index}: window receipts are absent; use a fresh work directory")
    done_path = os.path.join(a.work, "windows", "done.jsonl")
    os.makedirs(os.path.dirname(done_path), exist_ok=True)
    done = verify_completed_windows(a, {v for variants in ok.values() for v in variants}, done_path)
    # Hash order spreads the 100 MP photos (a few GB each here) across the run.
    tasks = []
    # A resume checks every finished photo's files once and ticks while it does, so that the idle limit
    # of its supervisor cannot stop a run that is still checking a large or slow volume (AUD-020-FUN004).
    ticked = None
    for n, row in enumerate(rows, 1):
        path = row["path"]
        records = ok[path]
        completed = {v for v in records if (path, v) in done}
        if completed:
            cover = file_hash(os.path.join(a.photos, path))
            checked = set()
            for variant in completed:
                record = records[variant]
                if cover != record["cover_sha256"]:
                    raise ValueError(f"{path}: cover differs from the writer receipt")
                peer = records.get(a.null_of.get(variant))
                for name, writer in ((variant, record), (a.null_of.get(variant), peer)):
                    if writer is not None and name not in checked:
                        verify_writer_files(a.work, writer)
                        checked.add(name)
                if done[path, variant].get("inputs_sha256") != writer_generation(record, peer):
                    raise ValueError(f"{path} / {variant}: writer generation changed; use a fresh work directory")
            if ticked is None or time.monotonic() - ticked >= 10:
                tick(n, len(rows), "windows: finished photos checked")
                ticked = time.monotonic()
        pending = {v: records[v] for v in sorted(records.keys() - completed)
                   if v not in a.null_of or a.null_of[v] in records}
        if pending:
            peers = {coin: records[coin] for v in pending if (coin := a.null_of.get(v)) in records}
            tasks.append((a, row, pending, peers))
    tasks.sort(key=lambda t: hashlib.sha256(t[1]["path"].encode()).hexdigest())
    failed = 0
    writers = {}
    # The whole-photo cost map takes about as much memory as a writer: jobs start while their
    # estimates fit the pod (base.budgeted).
    items = [(one_photo, t, memory_of(t[1]), t[1]["path"]) for t in tasks]
    by_photo = {t[1]["path"]: t[2] for t in tasks}
    # The window tables close however the loop ends (AUD-017-ARC001).
    with ExitStack() as tables, ProcessPoolExecutor(a.jobs) as pool, open_append(done_path) as log:
        for i, (f, photo) in enumerate(budgeted(pool, items, memory_budget(), a.jobs), 1):
            tick(i, len(items), "windows: photos")
            try:
                recs = f.result()
            except Exception as error:  # noqa: BLE001 - recorded; the photo is retried on a rerun
                failed += 1
                with open(os.path.join(a.work, "windows", "errors.jsonl"), "a") as err:
                    err.write(json.dumps(dict(path=photo, error=repr(error)[:400])) + "\n")
                continue
            generated = {v: [] for v in by_photo[photo]}
            for rec in recs:
                v = rec.pop("variant")
                generated[v].append(rec)
                if v not in writers:
                    csv_path = os.path.join(a.work, "windows", f"{v}.csv")
                    new = not os.path.exists(csv_path)
                    fh = tables.enter_context(open_append(csv_path, newline=""))
                    w = csv.DictWriter(fh, fieldnames=list(rec))
                    if new:
                        w.writeheader()
                    writers[v] = (fh, w)
                writers[v][1].writerow(rec)
                writers[v][0].flush()
            for variant, outcomes in generated.items():
                records = ok[photo]
                peer = records.get(a.null_of.get(variant))
                receipt = dict(path=photo, variant=variant, rows_sha256=window_rows_digest(outcomes),
                               inputs_sha256=writer_generation(records[variant], peer))
                log.write(json.dumps(receipt) + "\n")
            log.flush()
            if i % 100 == 0 or i == len(tasks):
                print(f"windows: {i}/{len(tasks)} photos", flush=True)
    if failed:
        print(f"windows: {failed} of {len(rows)} photos failed, see windows/errors.jsonl", flush=True)
        if failed > a.max_failed_share * len(rows):
            print("windows: rerun to retry them", flush=True)
            return 1
        print(f"WINDOWS: going on without these {failed} photos (at most {a.max_failed_share:.1%} may fail): "
              "they are neither trained on nor scored", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
