# long: Screening feature preparation and evidence publication share the same cohort and feature schema.
"""Screening of the v3 candidates on CPU (protocol 3.3, section 4.4): which profiles become finalists.

Input: the screening stego that make_stego.py wrote for the variants of screen_variants.py on the
"screen" photos (WORK/stego.jsonl, WORK/changes/<variant>/<photo>.npz with its .pmap.npy).

features: per photo, for every variant written there,
  - DCTR (sealwatch, 8,000 features) of two 512 x 512 windows, original and stego: "map", where the
    variant's own change map expects the most changes (the window an analyst of that algorithm looks
    at), and "random", one random window common to all variants of the photo;
  - the change of the counts of |q| = 0..5 and >= 6 at every AC mode; the photo's own counts;
  - for a binary variant, the share of its changes at |q| >= 2, the ones with a free direction;
  - per AC mode and |q| class of the original, the changes at |q| >= 2 and how many of them raise |q|;
  - for mode-1 variants at load 0.05 (the convolutional ranking, section 4.4), the map window and the
    random window as training windows in the layout of windows.py: WORK/windows/tiles/<key>.npy
    (luminance), .qt.npy, and for a colour photo .cb.npy, .cr.npy, .cqt.npy (chroma blocks of the same
    area, the window moved to the chroma grid); WORK/windows/codes/<variant>/<key>.npy; one row per
    window in WORK/windows/<variant>.csv.
  One file per photo in WORK/screen/features. A rerun adds only the variants a photo's file lacks
  (the J-MiPOD follow-up after the first screening), so the change lists of variants already in it
  may be deleted.
assess: devices are split 3:1 by a hash (training, assessment). For each load, only photos that
  every variant of that load wrote are used, so that a tighter rule does not win through a different
  set of photos; refusals are published per variant. Per variant, Kodovský's FLD ensemble is trained
  on map-window pairs of the training devices and scores the assessment devices: P_E, AUC and the
  share caught at 5 % false alarms (threshold from the assessment originals: a guide, not a test),
  with 95 % intervals from a bootstrap over devices; the random window as a secondary row. Count
  shifts: (1) per photo and variant, the change of the share of |q| = 0..3 at each AC mode divided
  by the spread of that share among originals of the same class (quality band x size band), as a
  root mean square over the 63 x 4 cells; (2) the within-photo shift, the mean over (mode, class)
  cells of change^2 / (count + 1) (the writer's `shift`, here over all AC coefficients; about 1 =
  count noise). Then the finalist rule of section 4.4. The mode 2 null test (section 8.4) on the
  twins with a hidden record ("null_of"): a chi-square test of the directions against a coin, per
  (mode, class) cell pooled over the photos, for the twin and for its coin variant, and an FLD
  ensemble on map-window pairs "with the hidden record - with coins" (the same changed sites), in a
  4-fold cross-validation by device so that every photo is scored, and judged at the ensemble's own
  decision threshold (a majority vote), never at a threshold tuned on the scored photos; it passes
  when the lower 95 % bound of the folded error min(P_E, 1 - P_E) is at least 0.45 (a classifier with
  its labels the wrong way round separates as well as one with them right) and the twin's chi-square
  p-value at least 0.01. Photos are grouped by cost function and load,
  so a later J-MiPOD run does not change the J-UNIWARD numbers. Writes WORK/screen/summary.json and
  summary.md; the per-variant training sets go to WORK/screen/sets (deleted after scoring).

  python3 -I screen.py features --census census.csv --variants screen-variants.json \
      --photos /workspace/photos --work /workspace/real-stego [--jobs N]
  python3 -I screen.py assess --census census.csv --variants screen-variants.json \
      --work /workspace/real-stego [--jobs N]
  python3 -I screen.py rerank --census census.csv --variants screen-variants.json \
      --work /workspace/real-stego --cnn-ranking cnn_ranking.json   (the ranking again, no retraining)

Synthetic messages only (make_stego.py); nothing here reads or writes a secret.
"""
import argparse
import csv
import hashlib
import json
from importlib.metadata import version
import os
import resource
import sys
import time
from contextlib import ExitStack
from concurrent.futures import ProcessPoolExecutor, as_completed

import jpeglib
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves the script's folder out
from base import (bootstrap, budgeted, capped, ensemble_gb, is_assessment, luma_qt, memory_budget, pe_auc,  # noqa: E402
                  rss_gb, threshold_at, pair_metrics)
from logs import jsonl_records, read_json, read_rows  # noqa: E402
from make_stego import file_hash, verify_writer_files  # noqa: E402
from workdone import tick  # noqa: E402
from report import size_band  # noqa: E402
from targeted import D  # noqa: E402
from logs import open_append  # noqa: E402
from windows import (SIDE, best_windows, chroma_changes, chroma_steps, on_chroma_grid, photo_id,  # noqa: E402
                     save, save_chroma, window_hash, window_sums)

CLASSES = 7  # |q| = 0..5 one by one, >= 6 pooled, as the writer's balancing
SHIFT_CLASSES = 4  # the protocol's count shifts: |q| = 0..3
FALSE_ALARM = 0.05
TIE_PP = 0.01  # finalists within 1 pp of P_E are ordered by the count shift
MIN_CLASS_PHOTOS = 20  # originals a (quality band, size band) class needs for its own spread
CNN_LOAD = 0.05  # the load of the convolutional ranking's windows


def class_of(q):
    return np.minimum(np.abs(q), CLASSES - 1)


def dctr_step(quality):
    """DCTR's quantization step for a JPEG quality (Holub and Fridrich 2015, Eq. 10; as sealwatch)."""
    qf = float(quality)
    return min(8 * (50 / qf), 100) if qf < 50 else max(8 * (2 - qf / 50), 0.2)


def pixels(window, qt):
    """A (SIDE, SIDE, 8, 8) block of coefficients decompressed without rounding or clipping, minus 128,
    as sealwatch's dctr.extract_from_file and DDE Lab's DCTR.m feed DCTR (AUD-002-API001)."""
    return np.einsum("ky,rckl,lx->rycx", D, window.astype(np.float64) * qt, D).reshape(SIDE * 8, SIDE * 8)


# The precision of the stored DCTR features. Half precision, used before, is avoided: rounding each
# vector to float16 changes the difference between a window's stego and clean features by 7 % of its
# norm at 512 changed coefficients and by 40 % at 8 (random +-1 changes of non-zero AC coefficients in
# windows of real photos; float32: under 0.01 %; what that costs a classifier was not measured). A
# photo's file of another precision is not reused, and the assessment refuses one.
PRECISION = np.dtype(np.float32)


def dctr(window, qt, step):
    import sealwatch as sw  # a heavy import, only where features are made
    f = sw.dctr.extract(pixels(window, qt), q=step)
    return np.concatenate([np.asarray(v, np.float64) for v in f.values()]).astype(PRECISION)


# The three feature arrays of a photo's file, a row of 8,000 per variant. The assessment never holds
# them for every variant at once: at float32 that is about 20 GB for 2,000 photos and 100 variants, on a
# pod with 32 GB. It reads them for the variants of one load at a time (big_rows).
BIG = ("map_clean", "map_stego", "random_stego")


def big_rows(a, photos, names):
    """{photo: {array of BIG: {variant: its row}}} for the variants `names`, read from the photos' files."""
    wanted, out = set(names), {}
    for path, ph in photos.items():
        have = [(n, k) for n, k in ph["index"].items() if n in wanted]
        if not have:
            continue
        with np.load(os.path.join(a.work, "screen", "features", photo_id(path) + ".npz")) as z:
            # A copy of each row: a view would keep the file's whole array of every variant in memory.
            out[path] = {key: {n: rows[k].copy() for n, k in have} for key, rows in ((key, z[key]) for key in BIG)}
    return out


def screen_recipe():
    parts = ("screen.py", "make_stego.py", "windows.py", "base.py", "targeted.py")
    sources = [file_hash(os.path.join(os.path.dirname(__file__), name)) for name in parts]
    return sources + [str(PRECISION), version("jpeglib"), version("numpy"), version("sealwatch"),
                      os.environ.get("STEGO_PYTHON_LOCK_SHA256", "")]


def screen_input(a, row, written, records):
    path = row["path"]
    cover = file_hash(os.path.join(a.photos, path))
    identities = {}
    for name in written:
        record = records[path, name]
        if record.get("status") != "ok" or cover != record.get("cover_sha256"):
            raise ValueError(f"{path} / {name}: differs from the writer input")
        verify_writer_files(a.work, record)
        coin = records.get((path, a.null_of.get(name)))
        if coin and coin.get("status") == "ok":
            verify_writer_files(a.work, coin)
        identity = [a.feature_recipe, cover, row["quality"], record["files_sha256"],
                    coin.get("files_sha256") if coin else None]
        identities[name] = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return identities


def cached_inputs(path):
    if not os.path.isfile(path):
        return {}
    digest = file_hash(path)
    with open(path + "." + digest + ".json") as stream:
        receipt = json.load(stream)
    if receipt["sha256"] != digest:
        raise ValueError(f"{path}: screening features differ from their receipt")
    return receipt["inputs"]


def mode_counts(y):
    """Counts of |q| classes at every AC mode: (63, CLASSES)."""
    flat = class_of(y.reshape(-1, 64)[:, 1:].astype(np.int32))
    return np.stack([np.bincount(flat[:, m], minlength=CLASSES) for m in range(63)]).astype(np.int32)


def save_tile(a, jpeg, key, r, c, steps):
    """The original's window at block (r, c) with its chroma, written once (windows.py layout)."""
    tiles = os.path.join(a.work, "windows", "tiles")
    os.makedirs(tiles, exist_ok=True)
    save(os.path.join(tiles, key + ".qt.npy"), luma_qt(jpeg).astype(np.int16))
    save_chroma(tiles, key, jpeg, r, c, steps)
    # Written last: its presence means the tile is complete.
    save(os.path.join(tiles, key + ".npy"), np.ascontiguousarray(jpeg.Y[r:r + SIDE, c:c + SIDE]).astype(np.int16))


def cnn_windows(a, jpeg, row, name, places, index, delta, steps):
    """Training windows of one variant: tiles, change codes and the CSV records."""
    pid, out = photo_id(row["path"]), []
    saved = jpeglib.read_dct(os.path.join(a.work, "stego", name, row["path"]))
    rows_, cols_ = np.divmod(index // 64, jpeg.Y.shape[1])
    for kind, (r, c) in places:
        r, c = on_chroma_grid((r, c), steps)
        key = f"{pid}-{r}-{c}"
        save_tile(a, jpeg, key, r, c, steps)
        inside = (rows_ >= r) & (rows_ < r + SIDE) & (cols_ >= c) & (cols_ < c + SIDE)
        local = ((rows_[inside] - r) * SIDE + (cols_[inside] - c)) * 64 + index[inside] % 64
        codes = (local.astype(np.int64) << 1) | (delta[inside] > 0)
        folder = os.path.join(a.work, "windows", "codes", name)
        os.makedirs(folder, exist_ok=True)
        save_chroma(folder, key, saved, r, c, steps)
        save(os.path.join(folder, key + ".npy"), codes.astype(np.int32))
        out.append(dict(variant=name, key=key, path=row["path"], split=row["split"], band=row["band"],
                        device=row["device"], kind=kind, row=r, col=c,
                        luma_changes=int(inside.sum()),
                        changes=int(inside.sum()) + chroma_changes(jpeg, saved, r, c, steps),
                        arrays_sha256=window_hash(a.work, name, key), map_sha256=""))
    return out


PER_VARIANT = ("map_at", "map_clean", "map_stego", "map_changes", "random_stego", "random_changes", "delta", "free",
               "dir_up", "dir_all")


def features_of(task):
    """Features of one photo for the variants `names` that its file WORK/screen/features/<id>.npz
    lacks, added to that file. Returns the photo's path, a reason when it is skipped, and the window
    records of the convolutional ranking."""
    a, row, names, identities, prior = task
    path = row["path"]
    dest = os.path.join(a.work, "screen", "features", photo_id(path) + ".npz")
    jpeg = jpeglib.read_dct(os.path.join(a.photos, path))
    y, qt = jpeg.Y.astype(np.int16), luma_qt(jpeg).astype(np.float64)
    visible_rows, visible_cols = jpeg.height // 8, jpeg.width // 8
    if min(visible_rows, visible_cols) < SIDE:
        return path, "smaller than a window", []
    step = dctr_step(row["quality"])
    rng = np.random.default_rng(int(photo_id(path), 16) % 2**32)
    random_at = (int(rng.integers(0, visible_rows - SIDE + 1)), int(rng.integers(0, visible_cols - SIDE + 1)))
    clean = {}

    def clean_at(at):
        if at not in clean:
            clean[at] = dctr(y[at[0]:at[0] + SIDE, at[1]:at[1] + SIDE], qt, step)
        return clean[at]

    flat = y.reshape(-1)
    have = None
    if prior:
        with np.load(dest) as stored:
            have = dict(stored)
    done = list(have["names"]) if have is not None else []
    out = {key: [] for key in PER_VARIANT}
    todo = [n for n in names if n not in done]
    steps, windows = chroma_steps(jpeg), []
    for name in todo:
        with np.load(os.path.join(a.work, "changes", name, path + ".npz")) as z:
            index, delta = z["index"].astype(np.int64), z["delta"].astype(np.int16)
        pmap = np.load(os.path.join(a.work, "changes", name, path + ".pmap.npy")).astype(np.float32)
        coin = a.null_of.get(name)
        if coin in identities:
            pmap = np.load(os.path.join(a.work, "changes", coin, path + ".pmap.npy")).astype(np.float32)
        at = best_windows(window_sums(pmap), 1)[0]
        old = flat[index].astype(np.int32)
        new = old + delta
        modes = index % 64
        d = np.zeros((64, CLASSES), np.int32)
        np.add.at(d, (modes, class_of(old)), -1)
        np.add.at(d, (modes, class_of(new)), 1)
        out["delta"].append(d[1:])
        out["free"].append(float((np.abs(old) >= 2).mean()) if index.size else 0.0)
        # Directions of the changes at |q| >= 2: up means |q| grows.
        two = (np.abs(old) >= 2) & (np.abs(old) < 1023)
        cells = (modes[two], class_of(old[two]))
        up, every = np.zeros((64, CLASSES), np.int32), np.zeros((64, CLASSES), np.int32)
        np.add.at(every, cells, 1)
        np.add.at(up, cells, (old[two] * delta[two] > 0).astype(np.int32))
        out["dir_up"].append(up[1:])
        out["dir_all"].append(every[1:])
        rows_, cols_ = np.divmod(index // 64, y.shape[1])
        for kind, (r, c) in (("map", at), ("random", random_at)):
            inside = (rows_ >= r) & (rows_ < r + SIDE) & (cols_ >= c) & (cols_ < c + SIDE)
            window = y[r:r + SIDE, c:c + SIDE].copy()
            w = window.reshape(-1)
            w[((rows_[inside] - r) * SIDE + (cols_[inside] - c)) * 64 + index[inside] % 64] += delta[inside]
            out[f"{kind}_stego"].append(dctr(window, qt, step))
            out[f"{kind}_changes"].append(int(inside.sum()))
        out["map_at"].append(at)
        out["map_clean"].append(clean_at(at))
        if name in a.cnn:
            windows += cnn_windows(a, jpeg, row, name, (("estimated", at), ("random", random_at)), index,
                                   delta.astype(np.int64), steps)
    merged = dict(counts=mode_counts(y[:visible_rows, :visible_cols]), names=np.array(done + todo), random_clean=clean_at(random_at))
    for key in PER_VARIANT:
        new = np.asarray(out[key])
        merged[key] = new if have is None else np.concatenate([have[key], new.reshape((-1,) + have[key].shape[1:])])
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = f"{dest[:-4]}.{os.getpid()}.part.npz"
    np.savez(part, **merged)
    # The parent renames it to `dest` after writing the window rows, so that a stop in between
    # repeats the photo rather than losing its rows (train.py drops repeated rows).
    pending = dest[:-4] + ".pending.npz"
    with open(pending + ".json.part", "w") as stream:
        json.dump(dict(sha256=file_hash(part), inputs=identities), stream, sort_keys=True)
    os.replace(part, pending)
    os.replace(pending + ".json.part", pending + ".json")
    return path, None, windows


def screening_records(work, names):
    """Index the recorded screening writes by photo and variant."""
    wanted = set(names)
    out = {}
    for record, _ in jsonl_records(os.path.join(work, "stego.jsonl"), strict=True):
        path, name = record["path"], record["variant"]
        if name in wanted and out.setdefault((path, name), record) != record:
            raise ValueError(f"{path} / {name}: conflicting screening writer receipts")
    return out


def features(a, variants):
    names = [v["name"] for v in variants]
    a.cnn = {v["name"] for v in variants if v["mode"] == 1 and v["load"] == CNN_LOAD and "null_of" not in v and "sweep_of" not in v}
    records = screening_records(a.work, names)
    ok = {}
    for (path, name), r in records.items():
        if r.get("status") == "ok":
            ok.setdefault(path, []).append(name)
    rows = {r["path"]: r for r in read_rows(a.census)}
    done_dir = os.path.join(a.work, "screen", "features")
    tasks = []
    for path, written in sorted(ok.items(), key=lambda kv: hashlib.sha256(kv[0].encode()).hexdigest()):
        written = sorted(written, key=names.index)
        f = os.path.join(done_dir, photo_id(path) + ".npz")
        have = cached_inputs(f)
        identities = screen_input(a, rows[path], written, records)
        if any(identities.get(n) != identity for n, identity in have.items()):
            raise ValueError(f"{path}: cached screening inputs changed; use a fresh screening workspace")
        if identities != have:
            tasks.append((a, rows[path], written, identities, have))
    print(f"features: {len(tasks)} photos to do, {len(ok) - len(tasks)} done", flush=True)
    failed = 0
    writers = {}
    # The window tables close however the loop ends (AUD-017-ARC001).
    with ExitStack() as tables, ProcessPoolExecutor(a.jobs) as pool:
        futures = {pool.submit(features_of, t): t[1]["path"] for t in tasks}
        for i, f in enumerate(as_completed(futures), 1):
            tick(i, len(tasks), "screening features: photos")
            try:
                done_path, skipped, windows = f.result()
                if skipped:
                    print(f"features: {futures[f]} skipped: {skipped}", flush=True)
                for rec in windows:
                    name = rec.pop("variant")
                    if name not in writers:
                        path = os.path.join(a.work, "windows", f"{name}.csv")
                        new = not os.path.exists(path)
                        fh = tables.enter_context(open_append(path, newline=""))
                        writer = csv.DictWriter(fh, fieldnames=list(rec))
                        if new:
                            writer.writeheader()
                        writers[name] = (fh, writer)
                    writers[name][1].writerow(rec)
                    writers[name][0].flush()
                pending = os.path.join(done_dir, photo_id(done_path) + ".pending.npz")
                if os.path.exists(pending):
                    final = pending.replace(".pending.npz", ".npz")
                    identity = file_hash(pending)
                    os.replace(pending + ".json", final + "." + identity + ".json")
                    os.replace(pending, final)
            except Exception as error:  # noqa: BLE001 - reported; a rerun retries the photo
                failed += 1
                print(f"features: {futures[f]} failed: {error!r}"[:400], file=sys.stderr, flush=True)
            if i % 50 == 0 or i == len(tasks):
                print(f"features: {i}/{len(tasks)}", flush=True)
    if failed:
        print(f"features: {failed} of {len(ok)} photos failed (see above)", flush=True)
        if failed > a.max_failed_share * len(ok):
            return 1
        print(f"FEATURES: going on without these {failed} photos (at most {a.max_failed_share:.1%} may fail): "
              "they take no part in the screening", flush=True)
    return 0


def class_spread(photos):
    """Per (quality band, size band): the spread (standard deviation over originals) of the share of
    |q| = 0..3 at each AC mode, (63, SHIFT_CLASSES); classes with fewer than MIN_CLASS_PHOTOS fall
    back to their quality band, then to all photos."""
    def share(p):
        c = p["counts"].astype(np.float64)
        return c[:, :SHIFT_CLASSES] / c.sum(axis=1, keepdims=True)

    groups = {}
    for p in photos.values():
        s = share(p)
        for key in ((p["band"], p["size"]), (p["band"], None), (None, None)):
            groups.setdefault(key, []).append(s)
    spread = {k: np.std(np.stack(v), axis=0) for k, v in groups.items() if len(v) >= MIN_CLASS_PHOTOS}
    if (None, None) not in spread:
        spread[(None, None)] = np.std(np.stack(groups[(None, None)]), axis=0)

    def of(p):
        for key in ((p["band"], p["size"]), (p["band"], None), (None, None)):
            if key in spread:
                return spread[key]
    return of


def shifts(p, k, spread_of):
    """Both count shifts of variant k of photo p: (class-spread RMS z, within-photo mean)."""
    counts = p["counts"].astype(np.float64)
    d = p["delta"][k].astype(np.float64)
    sd = spread_of(p)
    total = counts.sum(axis=1, keepdims=True)
    # One count at this photo's sample size is the minimum resolvable change.
    fractions = np.divide(d[:, :SHIFT_CLASSES], total, out=np.zeros_like(sd), where=total > 0)
    floor = 1 / np.maximum(total, 1)
    z = fractions / np.where(sd > 0, sd, floor)
    rms = float(np.sqrt(np.mean(z ** 2)))
    # Cells the original occupies or the record changes: a class appearing at a mode counts.
    occupied = (counts > 0) | (d != 0)
    within = float((d[occupied] ** 2 / (counts[occupied] + 1)).mean()) if occupied.any() else 0.0
    return rms, within


# The subspace width the memory of the assessment's ensembles is planned for (base.ensemble_gb): by
# default every feature. It plans memory only; the search of the subspace size is sealwatch's own.
PLAN_SUBSPACE = int(os.environ.get("DCTR_PLAN_SUBSPACE", "8000"))


def train_and_score(task):
    """One variant: FLD ensemble on the training pairs of its set file, scores of the assessment pairs,
    and what the training took: its pairs, its time, the widest subspace the search tried and the peak
    memory of this process so far (a process trains several ensembles, so the peak is the largest of them).
    The pairs go to the trainer as stored, float32: it makes its own float64 copy, and a float64 cast
    made here would stand beside that copy while the trainer is set up (32 bytes per pair and feature
    instead of 24). The trainer is let go once the ensemble is trained, so that its matrices are not
    held while the assessment pairs are scored."""
    name, seed, path = task[:3]
    from sealwatch.ensemble_classifier.fld_ensemble_trainer import FldEnsembleTrainer
    with np.load(path) as z:
        train_c, train_s = z["train_c"], z["train_s"]
        pairs, width = train_c.shape
        began = time.time()
        trainer = FldEnsembleTrainer(train_c, train_s, seed=seed, verbose=0)
        del train_c, train_s  # the trainer holds its own float64 copies
        clf, tried = trainer.train()
        seconds = round(time.time() - began, 1)
        del trainer  # and they are not needed for the scoring
        scores = {kind: (clf.predict_confidence(z[f"{kind}_c"].astype(np.float64)),
                         clf.predict_confidence(z[f"{kind}_s"].astype(np.float64))) for kind in ("map", "random")
                  if len(z[f"{kind}_c"])}
    os.remove(path)
    took = dict(pairs=int(pairs), planned_gb=round(ensemble_gb(pairs, width, PLAN_SUBSPACE), 2), train_seconds=seconds,
                widest_subspace=max((int(r["d_sub"]) for r in tried or []), default=None),
                peak_gb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20, 2))
    return name, scores, took


def detection(clean, stego, devices):
    """P_E, AUC and the share caught at FALSE_ALARM of paired scores, with device-bootstrap intervals."""
    clean, stego, devices = np.asarray(clean), np.asarray(stego), np.asarray(devices)

    def pe(idx):
        return pe_auc(np.concatenate([clean[idx], stego[idx]]), np.r_[np.zeros(idx.size), np.ones(idx.size)])[0]

    def caught(idx):
        return float((stego[idx] > threshold_at(clean[idx], FALSE_ALARM)).mean())

    everything = np.arange(clean.size)
    p, auc = pe_auc(np.concatenate([clean, stego]), np.r_[np.zeros(clean.size), np.ones(stego.size)])
    return dict(pairs=int(clean.size), devices=int(np.unique(devices).size), pe=p, auc=auc,
                pe_ci=bootstrap(pe, devices), caught=caught(everything), caught_ci=bootstrap(caught, devices))


def directions_chi2(photos, name):
    """Chi-square of the directions of a variant's changes at |q| >= 2 against a fair coin, per
    (mode, class) cell with at least 10 changes, pooled over the photos: statistic, cells, p-value."""
    from scipy.stats import chi2
    up, every = np.zeros((63, CLASSES), np.int64), np.zeros((63, CLASSES), np.int64)
    for p in photos:
        if name in p["index"]:
            up += p["dir_up"][p["index"][name]]
            every += p["dir_all"][p["index"][name]]
    cells = every >= 10
    stat = float((((2 * up - every) ** 2) / np.maximum(every, 1))[cells].sum())
    dof = int(cells.sum())
    return dict(chi2=stat, cells=dof, p=float(chi2.sf(stat, dof)) if dof else None,
                up_share=float(up[cells].sum() / max(1, every[cells].sum())))


NULL_FOLDS = 4


def null_fold(device):
    return int(hashlib.sha256(f"null-fold|{device}".encode()).hexdigest()[:8], 16) % NULL_FOLDS


def null_test(a, photos, pair, sets, big, assigned):
    """Section 8.4 on each (coin variant, hidden twin) pair: the records and one ensemble task per
    cross-validation fold (`<hidden>#<fold>`: trained on the other folds' devices, scoring this fold's).
    `big`: the feature rows of the pairs' variants (big_rows)."""
    out, tasks = [], []
    receipts = screening_records(a.work, pair)
    coin, hidden = pair
    eligible = sorted(assigned)
    both = []
    for p in eligible:
        if p not in big or p not in photos or coin not in photos[p]["index"] or hidden not in photos[p]["index"]:
            continue
        left, right = receipts.get((p, coin), {}), receipts.get((p, hidden), {})
        at = photos[p]["map_at"]
        if not np.array_equal(at[photos[p]["index"][coin]], at[photos[p]["index"][hidden]]):
            raise ValueError(f"{p}: null cases use different windows")
        if (left.get("recovered") and right.get("recovered") and left["stats"]["secret_bytes"] == 0
                and right["stats"]["secret_bytes"] > 0 and left["luma_sites_sha256"] == right["luma_sites_sha256"]):
            both.append(p)
    both.sort()

    def stack(paths, name):
        return np.stack([big[p]["map_stego"][name] for p in paths])
    folds = [[p for p in both if null_fold(photos[p]["device"]) == k] for k in range(NULL_FOLDS)]
    r = dict(coin=coin, hidden=hidden, photos=len(both), eligible=len(eligible), folds=[len(f) for f in folds],
             hidden_directions=directions_chi2([photos[p] for p in both], hidden),
             coin_directions=directions_chi2([photos[p] for p in both], coin),
             fold_devices=[[photos[p]["device"] for p in f] for f in folds], fold_paths=folds)
    out.append(r)
    if (len(both) < 0.95 * len(eligible) or len({photos[p]["device"] for p in both}) < 30
            or min(len(f) for f in folds) < max(1, a.min_photos // NULL_FOLDS)):
        return out, tasks
    empty = np.zeros((0, 8000), PRECISION)
    for k, scored in enumerate(folds):
        fitted = [p for j, f in enumerate(folds) if j != k for p in f]
        path = os.path.join(sets, f"{hidden}.null{k}.npz")
        np.savez(path, train_c=stack(fitted, coin), train_s=stack(fitted, hidden), map_c=stack(scored, coin),
                 map_s=stack(scored, hidden), random_c=empty, random_s=empty)
        tasks.append((f"{hidden}#{k}", int(hashlib.sha256(f"null|{hidden}|{k}".encode()).hexdigest()[:8], 16), path,
                      len(fitted)))
    return out, tasks


def vote_error(clean, stego, devices):
    """P_E at the ensemble's own threshold (vote > 0 means stego, a tie counts half), AUC, and the
    folded error min(P_E, 1 - P_E) with its 95 % interval from a bootstrap over devices: a classifier
    that separates the two kinds with the labels the wrong way round separates them just as well, so
    the null test judges the folded error."""
    clean, stego, devices = np.asarray(clean), np.asarray(stego), np.asarray(devices)

    def pe(idx):
        c, s = clean[idx], stego[idx]
        return float(((c > 0).mean() + 0.5 * (c == 0).mean() + (s < 0).mean() + 0.5 * (s == 0).mean()) / 2)

    def folded(idx):
        e = pe(idx)
        return min(e, 1 - e)

    everything = np.arange(clean.size)
    auc = pe_auc(np.concatenate([clean, stego]), np.r_[np.zeros(clean.size), np.ones(stego.size)])[1]
    return dict(pairs=int(clean.size), devices=int(np.unique(devices).size), pe=pe(everything), auc=auc,
                folded_pe=folded(everything), folded_pe_ci=bootstrap(folded, devices))


def places_of(values):
    """1-based places by ascending value; equal values get the mean of the places they span."""
    ordered = sorted(values, key=lambda k: values[k])
    out, i = {}, 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and values[ordered[j + 1]] == values[ordered[i]]:
            j += 1
        for k in ordered[i:j + 1]:
            out[k] = (i + j) / 2 + 1
        i = j + 1
    return out


def finalists(rows, candidates, cnn=None):
    """Section 4.4. With the convolutional ranking `cnn` ({variant name: {"caught5": ...}} at load
    0.05): every candidate gets a place by mean DCTR P_E at loads 0.05 and 0.1 (higher is better) and
    a place by the share the network caught at 0.05 (lower is better); the smallest sum of places wins,
    an equal sum goes to the smaller class-spread count shift. Without it: the best by mean P_E, and
    among candidates within 1 pp of the best the smaller shift."""
    score = {}
    for profile in candidates:
        cells = [r for r in rows if r["profile"] == profile and r["load"] in (0.05, 0.1) and r.get("map")]
        if len(cells) == 2:
            score[profile] = (float(np.mean([c["map"]["pe"] for c in cells])),
                              float(np.mean([c["shift_rms"] for c in cells])))
    if cnn is not None:
        caught = {}
        for profile in score:
            names = [r["name"] for r in rows if r["profile"] == profile and r["load"] == 0.05]
            if names and names[0] in cnn:
                caught[profile] = cnn[names[0]]["caught5"]
        if caught.keys() != score.keys():
            raise ValueError(f"missing CNN scores for {sorted(score.keys() - caught.keys())}")
        # Equal values share a place so neither input order nor name decides.
        pe_place = places_of({p: -score[p][0] for p in score})
        cnn_place = places_of(caught)
        places = {p: pe_place[p] + cnn_place[p] for p in score}
        order = sorted(score, key=lambda p: (places[p], score[p][1], p))
        return [dict(profile=p, pe=score[p][0], shift_rms=score[p][1], cnn_caught5=caught.get(p),
                     places=places[p]) for p in order]
    chosen, left = [], dict(score)
    while left:
        top = max(v[0] for v in left.values())
        near = [p for p, v in left.items() if v[0] >= top - TIE_PP]
        best = min(near, key=lambda p: left[p][1])
        chosen.append(dict(profile=best, pe=left[best][0], shift_rms=left[best][1]))
        del left[best]
    return chosen


def assessment_features(a, rows, records):
    photos = {}
    for path, r in rows.items():
        f = os.path.join(a.work, "screen", "features", photo_id(path) + ".npz")
        if not os.path.exists(f):
            continue
        cached = cached_inputs(f)
        if cached != screen_input(a, rows[path], cached, records):
            raise ValueError(f"{path}: screening features were computed on different inputs")
        with np.load(f) as z:
            if set(z["names"].tolist()) != cached.keys():
                raise ValueError(f"{path}: screening feature rows differ from their receipt")
            if z["random_clean"].dtype != PRECISION:
                sys.exit(f"assess: {f} holds features stored as {z['random_clean'].dtype}, not {PRECISION} "
                         f"(an earlier pack's); run `screen.py features` again with the change lists in place")
            # Everything but the three large arrays, which are read per load below.
            photos[path] = dict({key: z[key] for key in z.files if key not in BIG}, device=r["device"], band=r["band"],
                                size=size_band(r["megapixels"]), index={n: k for k, n in enumerate(z["names"])})
    if not photos:
        sys.exit("assess: no features; run `screen.py features` first")
    return photos


def assess(a, variants):
    by_name = {v["name"]: v for v in variants}
    # The null test's twins are not candidates: they have their own analysis (null_test).
    names = [n for n, v in by_name.items() if "null_of" not in v]
    pairs = [(v["null_of"], n) for n, v in by_name.items() if "null_of" in v and v["null_of"] in by_name]
    rows = {r["path"]: r for r in read_rows(a.census)}
    records = screening_records(a.work, list(by_name))
    photos = assessment_features(a, rows, records)
    spread_of = class_spread(photos)
    sets = os.path.join(a.work, "screen", "sets")
    os.makedirs(sets, exist_ok=True)
    paths_of, rows_of, tasks_of, commons, nulls_of = {}, {}, {}, {}, {}
    # One load at a time: the feature rows of its variants are read, its sets written, and the rows let go.
    for load in sorted({v["load"] for v in variants}):
        at_load = {n for n, v in by_name.items() if v["load"] == load}
        its_pairs = [(coin, hidden) for coin, hidden in pairs if coin in at_load or hidden in at_load]
        big = big_rows(a, photos, at_load | {n for pair in its_pairs for n in pair})
        for group_key in sorted({(by_name[n]["model"], load) for n in at_load}):
            group = [n for n in names if (by_name[n]["model"], by_name[n]["load"]) == group_key]
            common = sorted(p for p, ph in photos.items() if all(n in ph["index"] for n in group))
            commons[group_key] = common
            train = [p for p in common if not is_assessment(photos[p]["device"])]
            test = [p for p in common if is_assessment(photos[p]["device"])]
            rows_of[group_key], tasks_of[group_key] = [], []
            for n in group:
                def stack(paths, key, n=n):
                    if key in BIG:
                        return np.stack([big[p][key][n] for p in paths])
                    return np.stack([photos[p][key][photos[p]["index"][n]] for p in paths])
                r = dict(name=n, mode=by_name[n]["mode"], profile=by_name[n]["profile"], model=by_name[n]["model"],
                         load=by_name[n]["load"], train_photos=len(train), test_photos=len(test),
                         test_devices=[photos[p]["device"] for p in test])
                if by_name[n].get("sweep_of"):  # the STC parameter sweep (protocol 4.5): reported, never ranked
                    r.update(sweep_of=by_name[n]["sweep_of"], height=by_name[n]["height"], segment=by_name[n]["segment"])
                if by_name[n].get("sigma_of"):  # the σ check (protocol 3.9): ranked like any candidate, also reported apart
                    r.update(sigma_of=by_name[n]["sigma_of"], sigma=by_name[n]["sigma"])
                rows_of[group_key].append(r)
                if len(train) < a.min_photos or len(test) < a.min_photos:
                    continue
                moved = stack(train, "map_changes") > 0
                path = os.path.join(sets, n + ".npz")
                np.savez(path, train_c=stack(train, "map_clean")[moved], train_s=stack(train, "map_stego")[moved],
                         map_c=stack(test, "map_clean"), map_s=stack(test, "map_stego"),
                         random_c=np.stack([photos[p]["random_clean"] for p in test]), random_s=stack(test, "random_stego"))
                r["train_pairs"] = int(moved.sum())
                paths_of[n] = test
                tasks_of[group_key].append((n, int(hashlib.sha256(f"screen|{n}".encode()).hexdigest()[:8], 16), path,
                                            r["train_pairs"]))
        # A pair belongs to its coin's load (its twin has the same one).
        for pair in its_pairs:
            if by_name[pair[0]]["load"] == load:
                limit = by_name[pair[1]]["max_photos"]["screen"]
                eligible = capped(rows.values(), "screen", limit)
                nulls_of[pair] = null_test(a, photos, pair, sets, big, eligible)
        del big
    # The rows, the tasks and the null test's records in the order the summary always had: by model, then
    # load; the pairs as the variant list names them.
    out = [r for key in sorted(rows_of) for r in rows_of[key]]
    tasks = [task for key in sorted(tasks_of) for task in tasks_of[key]]
    common_of = {key: commons[key] for key in sorted(commons)}
    nulls = [r for pair in pairs for r in nulls_of[pair][0]]
    null_tasks = [task for pair in pairs for task in nulls_of[pair][1]]
    # The ensembles are admitted by a planning estimate of their memory (base.ensemble_gb, from each
    # one's pairs), within what the pod has left beside this process: at most --jobs at once, and fewer
    # when the estimates do not fit. This spaces the ensembles out; it is no hard limit of the pod's
    # memory: an ensemble that alone is over the budget still runs, alone (base.budgeted), the budget is
    # never taken below 1 GB, and nothing here checks the number of pairs against a ceiling.
    items = [(train_and_score, t, ensemble_gb(t[3], 8000, PLAN_SUBSPACE), t[0]) for t in tasks + null_tasks]
    budget = max(1.0, memory_budget() - rss_gb())
    print(f"assess: {len(tasks)} ensembles to train, {len(null_tasks)} for the null test; planning estimates "
          f"{min((i[2] for i in items), default=0):.1f} to {max((i[2] for i in items), default=0):.1f} GB each "
          f"(for a subspace of {PLAN_SUBSPACE} features), memory budget {budget:.1f} GB", flush=True)
    scores, failed, took = {}, [], {}
    with ProcessPoolExecutor(a.jobs) as pool:
        for i, (f, key) in enumerate(budgeted(pool, items, budget, a.jobs), 1):
            tick(i, len(items), "screening ensembles")
            try:
                name, s, took[key] = f.result()
                scores[name] = s
            except Exception as error:  # noqa: BLE001 - that variant gets no detector row; reported
                failed.append(key)
                print(f"assess: {key} FAILED: {error!r}"[:400], file=sys.stderr, flush=True)
            print(f"assess: {key} done ({i}/{len(items)})", flush=True)
    # Every ensemble score of every assessment pair, the evidence behind the summary's numbers (small:
    # the features stay on the volume).
    evidence = {}
    for name, by_kind in scores.items():
        for kind, (c, s) in by_kind.items():
            evidence[f"{name}|{kind}|clean"], evidence[f"{name}|{kind}|stego"] = np.asarray(c), np.asarray(s)
        if name in paths_of:
            evidence[f"{name}|paths"] = np.array(paths_of[name])
    # Each null fold's photos and devices in the order of its scores, so that the device-clustered
    # interval can be rebuilt from the archive alone (AUD-009-FUN002).
    for r in nulls:
        for k, (paths, devices) in enumerate(zip(r["fold_paths"], r["fold_devices"])):
            evidence[f"{r['hidden']}#{k}|paths"] = np.array(paths)
            evidence[f"{r['hidden']}#{k}|devices"] = np.array(devices)
    pair_archive = os.path.join(a.work, "screen", "pair_scores.npz")
    pending = pair_archive + ".part.npz"
    np.savez_compressed(pending, **evidence)
    for r in nulls:
        r.update(profile=by_name[r["coin"]]["profile"], load=by_name[r["coin"]]["load"])
        fold_devices = r.pop("fold_devices")
        r.pop("fold_paths")
        keys = [f"{r['hidden']}#{k}" for k in range(NULL_FOLDS)]
        r["ensembles"] = [took[k] for k in keys if k in took]
        if all(k in scores for k in keys):
            c = np.concatenate([scores[k]["map"][0] for k in keys])
            s = np.concatenate([scores[k]["map"][1] for k in keys])
            r["classifier"] = vote_error(c, s, [d for devices in fold_devices for d in devices])
            p = r["hidden_directions"]["p"]
            r["passes"] = bool(r["classifier"]["folded_pe_ci"][0] >= 0.45 and p is not None and p >= 0.01)
    for r in out:
        n, devices = r["name"], r.pop("test_devices")
        statuses, stats = {}, []
        for (_, name), rec in records.items():
            if name == n:
                statuses[rec.get("status")] = statuses.get(rec.get("status"), 0) + 1
                if rec.get("status") == "ok":
                    stats.append(rec.get("stats") or {})
        r["status"] = statuses
        written = sum(statuses.values())
        r["refused_share"] = statuses.get("refused-capacity", 0) / written if written else None
        for key in ("changes", "distortion", "shift"):
            values = ([sum(record["distortion"] for record in st["records"])
                       for st in stats if st.get("records") and all(
                           record.get("distortion") is not None for record in st["records"])]
                      if key == "distortion" else [st[key] for st in stats if key in st])
            r[f"writer_{key}_median"] = float(np.median(values)) if values else None
        common = common_of[(r["model"], r["load"])]
        sh = [shifts(photos[p], photos[p]["index"][n], spread_of) for p in common]
        r["shift_rms"] = float(np.mean([x[0] for x in sh])) if sh else None
        r["shift_within"] = float(np.mean([x[1] for x in sh])) if sh else None
        r["free_share"] = float(np.mean([photos[p]["free"][photos[p]["index"][n]] for p in common])) if common else None
        if n in scores:
            for kind, (c, s) in scores[n].items():
                r[kind] = detection(c, s, devices)
        if n in took:  # the training's size and memory, for planning the next runs
            r["ensemble"] = took[n]
    summary = dict(rows=out, null_test=nulls, failed_ensembles=failed,
                   common_photos={f"{m} {load}": len(v) for (m, load), v in common_of.items()},
                   common_paths={f"{m} {load}": v for (m, load), v in common_of.items()})
    cnn = verified_ranking(summary, a.cnn_ranking, a.census, a.work) if a.cnn_ranking else None
    rank(summary, cnn)
    summary["pair_scores_sha256"] = file_hash(pending)
    if not failed:
        os.replace(pending, pair_archive)
    else:
        os.replace(pending, os.path.join(a.work, "screen", "pair_scores.partial.npz"))
    # A run with failed ensembles does not replace a complete summary.
    write_summary(a.work, summary, "summary.partial" if failed else "summary")
    if not os.listdir(sets):
        os.rmdir(sets)
    return 1 if failed else 0


def rank(summary, cnn):
    """The finalist rule of section 4.4 on the summary's rows, with the network ranking `cnn` when
    given (the rank-sum rule), else by DCTR alone; fills the summary's ranking fields."""
    # The STC parameter sweep's variants share their profile with the screening variant they vary;
    # stc_sweep.py compares them, the finalist rule never sees them.
    out = [r for r in summary["rows"] if not r.get("sweep_of")]
    summary["cnn_ranking"] = bool(cnn)
    mode1 = sorted({r["profile"] for r in out if r["mode"] == 1 and r["model"] == "juniward"
                    and (r["profile"].split(",")[0] not in ("keep2", "full") or r.get("sigma_of") == "full")})
    ranked1 = finalists([r for r in out if r["model"] == "juniward"], mode1, cnn)
    summary["mode1_ranking"] = ranked1
    summary["mode1_finalists"] = [c["profile"] for c in ranked1[:2]]
    # σ is J-UNIWARD's own constant: J-MiPOD follows a σ finalist's base profile (protocol 3.9).
    jmipod = list(dict.fromkeys(",".join(x for x in p.split(",") if not x.startswith("sigma=")) for p in summary["mode1_finalists"]))
    summary["jmipod_next"] = ("python3 -I screen_variants.py --model jmipod --mode1 \""
                              + ";".join(jmipod) + "\" > screen-jmipod.json") if ranked1 else None
    jm = [r for r in out if r["model"] == "jmipod" and r["mode"] == 1]
    summary["mode1_jmipod_ranking"] = finalists(jm, sorted({r["profile"] for r in jm}))
    summary["mode1_third_finalist"] = (f"jmipod {summary['mode1_jmipod_ranking'][0]['profile']}"
                                       if summary["mode1_jmipod_ranking"] else None)
    ju = [r for r in out if r["model"] == "juniward"]
    mode2 = sorted({r["profile"] for r in ju if r["mode"] == 2})
    ranked2 = finalists(ju, mode2)
    summary["mode2_ranking"] = ranked2
    summary["mode2_finalist"] = ranked2[0]["profile"] if ranked2 else None
    # The σ check (protocol 3.9): each base profile beside its σ variants, as measured; the ranking
    # above already treats a σ variant as a candidate like any other.
    sigma = []
    for r in out:
        base = r.get("sigma_of")
        if base:
            for e, row in ((r["sigma"], r), (-6, next((x for x in out if x["profile"] == base and x["load"] == r["load"]
                                                      and x["model"] == "juniward" and not x.get("sigma_of")), None))):
                if row and not any(s["profile"] == base and s["sigma"] == e and s["load"] == r["load"] for s in sigma):
                    sigma.append(dict(profile=base, sigma=e, load=r["load"], name=row["name"],
                                      pe=(row.get("map") or {}).get("pe"), pe_ci=(row.get("map") or {}).get("pe_ci"),
                                      cnn_caught5=(cnn or {}).get(row["name"], {}).get("caught5"),
                                      refused_share=row.get("refused_share"), changes=row.get("writer_changes_median")))
    summary["sigma_check"] = sorted(sigma, key=lambda s: (s["profile"], s["load"], s["sigma"]))


def write_summary(work, summary, name):
    os.makedirs(os.path.join(work, "screen"), exist_ok=True)
    with open(os.path.join(work, "screen", name + ".json"), "w") as f:
        json.dump(summary, f, indent=1)
    with open(os.path.join(work, "screen", name + ".md"), "w") as f:
        f.write(markdown(summary))
    print(markdown(summary), flush=True)


def verified_ranking(summary, path, census, work=None):
    """A rank sum compares CNN and DCTR on exactly the same assessment photos."""
    with open(path) as stream:
        report = json.load(stream)
    common = set(summary["common_paths"]["juniward 0.05"])
    with open(census) as stream:
        expected = {r["path"]: r["device"] for r in csv.DictReader(stream)
                    if r["path"] in common and is_assessment(r["device"])}
    names = {r["name"] for r in summary["rows"] if r["mode"] == 1 and r["model"] == "juniward"
             and r["load"] == 0.05 and not r.get("sweep_of")}
    if not expected or names != set(report["ranking"]):
        raise ValueError("CNN and classical assessment declarations differ")
    if work is not None:
        indexes = {name: file_hash(os.path.join(work, "windows", f"{name}.csv")) for name in names}
        if report.get("window_indexes") != indexes:
            raise ValueError("CNN ranking windows differ from the current screening windows")
    verified = {}
    for name in sorted(names):
        with np.load(os.path.join(os.path.dirname(path), "scores", name + ".npz")) as scores:
            paths, devices = scores["path"].tolist(), scores["device"].tolist()
            if len(paths) != len(expected) or set(paths) != expected.keys() or devices != [expected[p] for p in paths]:
                raise ValueError(f"{name}: CNN and DCTR were scored on different assessment photos or devices")
            actual = pair_metrics(scores["cover"], scores["stego"], devices, FALSE_ALARM)
        stated = report["ranking"][name]
        if stated.keys() != actual.keys() or any(not np.isclose(stated[k], v, rtol=0, atol=1e-12) for k, v in actual.items()):
            raise ValueError(f"{name}: CNN ranking differs from its retained scores")
        verified[name] = actual
    return verified


def rerank(a):
    """The ranking again from the saved summary with the network's ranking: no ensemble is retrained."""
    summary = read_json(os.path.join(a.work, "screen", "summary.json"))
    if summary.get("pair_scores_sha256") != file_hash(os.path.join(a.work, "screen", "pair_scores.npz")):
        raise ValueError("screening summary and paired scores are from different generations")
    rank(summary, verified_ranking(summary, a.cnn_ranking, a.census, a.work) if a.cnn_ranking else None)
    write_summary(a.work, summary, "summary")
    return 0


def fmt(x, digits=3):
    return "-" if x is None else f"{x:.{digits}f}"


def markdown(summary):
    lines = ["# Screening (protocol 3.3, section 4.4)", "",
             "Common photos per load: " + ", ".join(f"{k}: {v}" for k, v in summary["common_photos"].items()), "",
             ("ENSEMBLES THAT FAILED (no detector row; see the log): " + ", ".join(summary["failed_ensembles"]) + "\n")
             if summary["failed_ensembles"] else "",
             "| Variant | Load | Train / test photos | Refused | Changes | P_E map [95 %] | Caught at 5 % map | AUC map | P_E random | "
             "Shift (class spread) | Shift (within photo) | Free direction |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in summary["rows"]:
        m, rnd = r.get("map") or {}, r.get("random") or {}
        ci = m.get("pe_ci")
        lines.append(f"| {r['name']} | {r['load']} | {r['train_photos']} / {r['test_photos']} | {fmt(r['refused_share'], 2)} | "
                     f"{fmt(r['writer_changes_median'], 0)} | {fmt(m.get('pe'))} [{fmt(ci[0]) if ci else '-'}, {fmt(ci[1]) if ci else '-'}] | "
                     f"{fmt(m.get('caught'))} | {fmt(m.get('auc'))} | {fmt(rnd.get('pe'))} | {fmt(r['shift_rms'])} | "
                     f"{fmt(r['shift_within'])} | {fmt(r['free_share'], 2) if r['mode'] == 2 else '-'} |")
    def cnn_note(c):
        if not c.get("places"):
            return ""
        caught = "-" if c.get("cnn_caught5") is None else f"{c['cnn_caught5']:.3f}"
        return f", network caught {caught}, places {c['places']}"

    lines += ["", "Mode 1 ranking (J-UNIWARD, without keep2 and full; "
              + ("DCTR and the convolutional network" if summary.get("cnn_ranking") else "DCTR only") + "): " +
              ", ".join(f"{c['profile']} (P_E {c['pe']:.3f}, shift {c['shift_rms']:.3f}{cnn_note(c)})"
                        for c in summary["mode1_ranking"]),
              f"Mode 1 finalists: {', '.join(summary['mode1_finalists'])}",
              f"Next, the J-MiPOD run of these two: `{summary['jmipod_next']}`" if summary["jmipod_next"] else "",
              "Mode 1 with J-MiPOD: " + ", ".join(f"{c['profile']} (P_E {c['pe']:.3f}, shift {c['shift_rms']:.3f})"
                                                   for c in summary["mode1_jmipod_ranking"]),
              f"Mode 1 third finalist: {summary['mode1_third_finalist'] or 'after the J-MiPOD run'}",
              "Mode 2 ranking: " + ", ".join(f"{c['profile']} (P_E {c['pe']:.3f}, shift {c['shift_rms']:.3f})"
                                              for c in summary["mode2_ranking"]),
              f"Mode 2 finalist: {summary['mode2_finalist']}", ""]
    lines += ["## Null test of mode 2 (section 8.4)", "",
              "| Hidden twin | Photos (by fold) | Directions chi2 / cells, p (hidden) | p (coins) | "
              "Up share (hidden) | Classifier min(P_E, 1 - P_E) [95 %] | AUC | Passes |", "|---|---|---|---|---|---|---|---|"]
    for r in summary["null_test"]:
        h, c, k = r["hidden_directions"], r["coin_directions"], r.get("classifier") or {}
        ci = k.get("folded_pe_ci")
        lines.append(f"| {r['hidden']} | {' / '.join(map(str, r['folds']))} | {h['chi2']:.1f} / {h['cells']}, "
                     f"{fmt(h['p'])} | {fmt(c['p'])} | {fmt(h['up_share'])} | {fmt(k.get('folded_pe'))} "
                     f"[{fmt(ci[0]) if ci else '-'}, {fmt(ci[1]) if ci else '-'}] | {fmt(k.get('auc'))} | "
                     f"{r.get('passes', '-')} |")
    lines += ["", "Passes: the lower 95 % bound of the classifier's folded error min(P_E, 1 - P_E) (4-fold "
              "cross-validation by device, at the ensemble's own threshold) is at least 0.45 and the directions' "
              "chi-square p-value at least 0.01. A failure means a fault in the implementation; mode 2 then goes "
              "no further until it is found.", ""]
    if summary.get("sigma_check"):
        lines += ["", "## σ check (protocol 3.9)", "", "| Profile | Load | σ | P_E map [95 %] | Network caught at 5 % | Refused | Changes |",
                  "|---|---|---|---|---|---|---|"]
        for c in summary["sigma_check"]:
            ci = c["pe_ci"]
            lines.append(f"| {c['profile']} | {c['load']} | 2^{c['sigma']} | {fmt(c['pe'])} [{fmt(ci[0]) if ci else '-'}, "
                         f"{fmt(ci[1]) if ci else '-'}] | {fmt(c['cnn_caught5'])} | {fmt(c['refused_share'], 2)} | {fmt(c['changes'], 0)} |")
        lines.append("")
    lines.append("P_E and the 5 % share are a screening guide (a classic detector on about 1,500 photos), not "
                 "the admission test; the threshold is set on the assessment originals.")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["features", "assess", "rerank"])
    ap.add_argument("--census", required=True)
    ap.add_argument("--variants", required=True, help="screen-variants.json, optionally joined with screen-jmipod.json "
                    "(comma-separated files)")
    ap.add_argument("--photos", default="")
    ap.add_argument("--work", required=True)
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--cnn-ranking", default="", help="assess: cnn_ranking.json of screen_cnn.py (the rank-sum rule)")
    ap.add_argument("--max-failed-share", type=float, default=0.0,
                    help="features: exit 0 when at most this share of the photos fails (they get no features)")
    ap.add_argument("--min-photos", type=int, default=20,
                    help="training and assessment photos a variant needs for its ensemble (assess)")
    a = ap.parse_args()
    variants = [v for f in a.variants.split(",") for v in read_json(f)]
    if any(v.get("sweep_of") for v in variants):
        ap.error("archived STC experiments cannot enter the product comparison")
    if a.step == "rerank":
        return rerank(a)
    if not a.photos:
        ap.error(f"{a.step} requires --photos to verify the writer inputs")
    a.feature_recipe = screen_recipe()
    a.null_of = {v["name"]: v["null_of"] for v in variants if v.get("null_of")}
    return features(a, variants) if a.step == "features" else assess(a, variants)


if __name__ == "__main__":
    sys.exit(main())
