"""Judges D and E (protocol 3.4, sections 8.1 and 8.3): DCTR and SCA-DCTR with Kodovsky's ensemble on
the CPU, trained per finalist and rung, scored on the full window grid of whole photos.

- D: DCTR features; E: SCA-DCTR, whose selection channel is the steganalyst's, computed from the
  observed photo itself, clean or stego, with the finalist's writer at the rung's load (`stego-lab selection`).
  Both by `stego-next/examples/sca_dctr` (--sca-tool), equal to dctr_fast.py, which matches sealwatch's
  DCTR (within 3e-8) and a transcription of DDE Lab's SCA_DCTR.m (with sealwatch's rounding of
  residuals next to a half; the Matlab code itself was not run). The comparison is of the extractor's
  output, float32, which is also what is stored and what the ensembles read (PRECISION).

Training: the rung variant's training windows that hold changes (windows/<variant>.csv, the training
part, halves A and B left out) of the first --train-photos photos of the training list as the census
assigned it (10,000 by default, using the same photo list as the networks), as clean/stego pairs; a photo the
writer refused stays missing. Scoring: every photo of the chosen parts, the original and the rung's stego, on the grid of
score_grid.py (the same windows as judges B and C); per photo the window confidences and their pooling,
one line per photo and variant in scores/D-<family>-<load>.jsonl and scores/E-<family>-<load>.jsonl,
the format admit.py reads. The test is scored only with --open-test, with the reported processed and
diagnostic photos beside the cohort (base.scored_photos), whose rows decide nothing. Every step resumes
after a stop.

  python3 -I dctr_judge.py features --work W --photos P --census C --family F --lab LAB --sca-tool SCA [--jobs N]
  python3 -I dctr_judge.py train --work W --family F [--jobs N]
  python3 -I dctr_judge.py score --work W --photos P --census C --family F --lab LAB --sca-tool SCA --parts A,B [--open-test]
"""
import argparse
import hashlib
import json
import os
import pickle
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor

import jpeglib
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves the script's folder out
from seal import test_scopes
from base import budgeted, common_training, ensemble_gb, luma_qt, memory_budget, memory_of, part_of, scored_photos  # noqa: E402
from base import partition_settings
from make_stego import file_hash, lab_profile
from logs import (  # noqa: E402
    jsonl_records, open_append, read_csv, read_json, read_jsonl, read_rows, read_text, recover_appended_record,
    write_text)
from workdone import tick  # noqa: E402
from score_grid import corners, pooled  # noqa: E402
from windows import SIDE  # noqa: E402

JUDGES = ("D", "E")
# The four feature arrays of a photo and load: judge D's and E's, of the clean and the stego windows.
KINDS = ("dc", "ds", "ec", "es")
# The training features are stored as the tool writes them, float32, and scored photos' features reach
# the ensemble at the same precision. Half precision, used before, is avoided: rounding each vector to
# float16 changes the difference between a window's stego and clean features by 7 % of its norm at 512
# changed coefficients and by 40 % at 8 (random +-1 changes of non-zero AC coefficients in windows of
# real photos; float32: under 0.01 %; what that costs a classifier was not measured), and the ensemble
# was trained on rounded features and applied to unrounded ones. A feature file names its precision by
# an empty array of this name, and an ensemble's record states it, so that neither a file nor a model
# of another precision is taken for a current one.
PRECISION = "float32"
TICK_SECONDS = 10  # at most this long between ticks while inputs are hashed (AUD-021-FUN001)
TRAIN_COUNTS = (5000, 10000)  # the training sizes of judges D and E the protocol allows (section 8.1)
FEATURES = 8000  # DCTR's and SCA-DCTR's feature count, for the memory estimate of an ensemble's training
# The subspace width the memory of an ensemble's training is planned for. The search of the subspace
# size starts at 200 features and may widen up to all of them, and how far it goes depends on the data;
# the default plans for the widest. It plans memory only and never limits the search. Every ensemble's
# record states the widest subspace it tried and the peak memory of its process, and
# DCTR_PLAN_SUBSPACE lets a later start plan narrower.
PLAN_SUBSPACE = int(os.environ.get("DCTR_PLAN_SUBSPACE", str(FEATURES)))


def assigned(a, windows):
    """The photos a family's ensembles train on: the first --train-photos of the training list as the
    census assigned it before any stego (base.common_training, the list the networks train on). A photo
    the writer refused, or one with no training window that holds changes, stays missing instead of
    being replaced by a later photo, so that every family is assigned the same photos (the rule of
    AUD-001-FUN011 for the networks; AUD-003 for these judges). Returns (photos assigned, those of
    them with windows, in the list's order)."""
    listed = common_training(read_rows(a.census), a.train_photos)
    return len(listed), [p for p in listed if p in windows]


def train_gb(pairs, subspace=None):
    """The planning estimate of the memory of one ensemble's training, GB (base.ensemble_gb: read from
    sealwatch's code, neither a measurement nor a proven bound), for a subspace of PLAN_SUBSPACE
    features unless another width is given."""
    return ensemble_gb(pairs, FEATURES, subspace or PLAN_SUBSPACE)


def dctr_step(quality):
    """DCTR's quantization step for a JPEG quality (Holub and Fridrich 2015, Eq. 10; as sealwatch)."""
    qf = float(quality)
    return min(8 * (50 / qf), 100) if qf < 50 else max(8 * (2 - qf / 50), 0.2)


def basis():
    k = np.arange(8)
    m = np.sqrt(2 / 8) * np.cos(np.pi * (2 * k[None, :] + 1) * k[:, None] / 16)
    m[0] = np.sqrt(1 / 8)
    return m


B = basis()


def pixels(y, qt):
    """The luminance plane decompressed without rounding or clipping, minus 128 (AUD-002-API001): the
    input of DDE Lab's DCTR.m and SCA_DCTR.m (idct2 of the dequantized blocks) and of sealwatch's
    dctr.extract_from_file; rounding would erase the small residuals the features count."""
    return np.einsum("ky,rckl,lx->rycx", B, y.astype(np.float64) * qt, B).reshape(y.shape[0] * 8, y.shape[1] * 8)


def family_of(work, name):
    for f in read_json(os.path.join(work, "families.json")):
        if f["name"] == name:
            return f
    sys.exit(f"no family {name} in families.json")


def load_of(variant):
    return variant.rsplit("-", 1)[1]


def selection_channels(a, fam, source, vis, loads, scratch, tag):
    profile = lab_profile(dict(rule=fam["profile"], model=fam["model"]))
    out = {}
    for load in loads:
        path = os.path.join(scratch, f"{tag}-{load}.beta")
        result = subprocess.run([a.lab, "selection", source, profile, load, path],
                                capture_output=True, text=True, timeout=3600)
        if result.returncode == 3 and json.loads(result.stdout).get("error") == (
                "the message does not fit into this photo in this mode"):
            print(f"selection unavailable at {load}: {source}", file=sys.stderr, flush=True)
            continue
        result.check_returncode()
        if os.path.getsize(path) != vis[0] * vis[1] * 64 * 4:
            raise ValueError(f"invalid stego-lab selection map at {load}")
        out[load] = path
    return out


def tool_features(a, scratch, tag, px, places, step, beta=None):
    """(len(places), 8000) float32 features of the windows at `places` of the pixel plane px: DCTR, or
    SCA-DCTR with the change-probability file `beta`."""
    pix = os.path.join(scratch, tag + ".px")
    if not os.path.exists(pix):
        px.astype("<f8").tofile(pix)
    corners_file = os.path.join(scratch, tag + ".corners")
    write_text(corners_file, "".join(f"{r} {c}\n" for r, c in places))
    out = os.path.join(scratch, tag + ".f")
    cmd = [a.sca_tool, pix, str(px.shape[0]), str(px.shape[1]), repr(float(step)), corners_file, out]
    if beta:
        cmd += [beta, os.path.join(scratch, "q")]
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if run.returncode:
        raise RuntimeError(f"sca_dctr failed: {run.stderr[-300:]}")
    f = np.fromfile(out, "<f4")
    os.remove(out)
    if f.size != len(places) * 8000 or not np.isfinite(f).all():
        raise ValueError("sca_dctr returned invalid feature values or dimensions")
    return f.reshape(len(places), 8000)


def stego_file(a, variant, path):
    return os.path.join(a.work, "stego", variant, path)


# ---- training features --------------------------------------------------------------------------

def file_for_features(folder, photo):
    return os.path.join(folder, hashlib.sha256(photo.encode()).hexdigest()[:12] + ".npz")


def loads_in(path):
    """Identify cached arrays by load and by the inputs used to compute them."""
    try:
        with np.load(path) as arrays:
            names = set(arrays.files)
            if PRECISION not in names:
                return {}
            return {load: arrays[f"{load}|input"].item()
                    for load in {name.split("|")[0] for name in names}
                    if f"{load}|input" in names and all(f"{load}|{k}" in names for k in ("dc", "ds"))
                    and (f"{load}|no_selection" in names or all(f"{load}|{k}" in names for k in ("ec", "es")))}
    except (OSError, ValueError):
        return {}


def features_recipe(a, fam):
    tools = [a.lab, a.sca_tool, __file__]
    tools += [os.path.join(os.path.dirname(__file__), p)
              for p in ("dctr_fast.py", "score_grid.py", "base.py", "windows.py")]
    return [fam["model"], fam["profile"], PRECISION, os.environ.get("STEGO_PYTHON_LOCK_SHA256", ""),
            *[file_hash(path) for path in tools]]


def inputs_by_load(a, recipe, path, quality, by_rung):
    cover = file_hash(os.path.join(a.photos, path))
    return {load: hashlib.sha256(json.dumps([
        recipe, cover, file_hash(stego_file(a, variant, path)), variant, load, quality, places
    ]).encode()).hexdigest() for load, (variant, places) in by_rung.items()}


def feature_job(task):
    """One training photo: D and E features of its windows for the rungs given (clean and stego), added
    to the arrays its file already holds for other rungs (AUD-001-BLD002: a rung appended later is
    computed for every photo, and the earlier rungs' arrays stay as they are)."""
    a, fam, path, quality, by_rung, identities = task
    source = os.path.join(a.photos, path)
    jpeg = jpeglib.read_dct(source)
    vis = (jpeg.height // 8, jpeg.width // 8)
    y, qt = jpeg.Y[:vis[0], :vis[1]], luma_qt(jpeg).astype(np.float64)
    step = dctr_step(quality)
    loads = sorted(by_rung, key=float)
    scratch = tempfile.mkdtemp(prefix="dctr-")  # the pod's own disk, not the network volume
    try:
        qt.astype("<i2").tofile(os.path.join(scratch, "q"))
        cover_beta = selection_channels(a, fam, source, vis, loads, scratch, "c")
        px = pixels(y, qt)
        out = {}
        for load in loads:
            variant, places = by_rung[load]
            saved = stego_file(a, variant, path)
            sy = jpeglib.read_dct(saved).Y[:vis[0], :vis[1]]
            stego_beta = (selection_channels(a, fam, saved, vis, [load], scratch, f"s{load}").get(load)
                          if load in cover_beta else None)
            spx = pixels(sy, qt)
            out[load] = dict(dc=tool_features(a, scratch, "c", px, places, step),
                             ds=tool_features(a, scratch, f"s{load}", spx, places, step))
            if stego_beta is not None:
                out[load].update(ec=tool_features(a, scratch, "c", px, places, step, cover_beta[load]),
                                 es=tool_features(a, scratch, f"s{load}", spx, places, step, stego_beta))
                os.remove(stego_beta)
            else:
                out[load]["no_selection"] = np.empty(0, PRECISION)
            os.remove(os.path.join(scratch, f"s{load}.px"))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    dest = file_for_features(os.path.join(a.work, "dctr", fam["name"], "train"), path)
    arrays = {f"{load}|{k}": v.astype(PRECISION) for load, d in out.items() for k, v in d.items()}
    arrays.update({f"{load}|input": np.asarray(identities[load]) for load in loads})
    arrays[PRECISION] = np.zeros(0, PRECISION)
    if loads_in(dest):
        with np.load(dest) as old:
            arrays.update({name: old[name] for name in old.files if name.split("|")[0] not in out
                           and name not in arrays})
    np.savez(dest + ".part.npz", **arrays)
    os.replace(dest + ".part.npz", dest)
    return path


def training_windows(a, fam):
    """{photo: {load: (variant, [(row, col), ...])}} of the rungs' training windows holding changes."""
    from base import training_eligible

    allowed = {row["path"] for row in read_csv(a.census)
               if row["split"] == "train" and training_eligible(row)}
    out = {}
    for variant in fam["rungs"]:
        seen = set()
        for r in read_csv(os.path.join(a.work, "windows", f"{variant}.csv")):
            if (r["path"] not in allowed or r["split"] != "train"
                    or part_of("train", r["device"]) != "train" or int(r["luma_changes"]) <= 0):
                continue
            at = (int(r["row"]), int(r["col"]))
            if (r["path"], at) in seen:
                continue
            seen.add((r["path"], at))
            out.setdefault(r["path"], {}).setdefault(load_of(variant), (variant, []))[1].append(at)
    return out


def features(a):
    fam = family_of(a.work, a.family)
    quality = {r["path"]: r["quality"] for r in read_rows(a.census)}
    windows = training_windows(a, fam)
    listed, photos = assigned(a, windows)
    folder = os.path.join(a.work, "dctr", fam["name"], "train")
    os.makedirs(folder, exist_ok=True)
    # Per photo, the rungs its file does not hold yet: all of them for a new photo, the added ones for
    # a photo whose file was written before a rung was appended.
    tasks, patched = [], 0
    recipe = features_recipe(a, fam)
    # Every input is hashed before the pool starts: tick at the first photo and every TICK_SECONDS, so
    # that the stage's idle limit cannot stop a step that is still hashing (AUD-021-FUN001).
    ticked = None
    for count, p in enumerate(photos, 1):
        if ticked is None or time.monotonic() - ticked >= TICK_SECONDS:
            tick(count, len(photos), "D/E features: inputs checked")
            ticked = time.monotonic()
        have = loads_in(file_for_features(folder, p))
        try:
            identities = inputs_by_load(a, recipe, p, quality[p], windows[p])
        except OSError:
            identities = {}
        missing = {load: info for load, info in windows[p].items() if have.get(load) != identities.get(load) or load not in identities}
        if missing:
            tasks.append((a, fam, p, quality[p], missing, identities))
            patched += bool(have)
    print(f"dctr features {fam['name']}: {len(photos)} training photos of {listed} assigned, {len(tasks)} to do "
          f"({patched} of them only for rungs added since)", flush=True)
    failed, started = 0, time.time()
    rows = {r["path"]: r for r in read_rows(a.census)}
    items = [(feature_job, t, memory_of(rows[t[2]]), t[2]) for t in tasks]
    with ProcessPoolExecutor(a.jobs) as pool:
        for i, (f, path) in enumerate(budgeted(pool, items, memory_budget(), a.jobs), 1):
            tick(i, len(items), "D/E features: photos")
            try:
                f.result()
            except Exception as error:  # noqa: BLE001 - reported; a rerun retries the photo
                failed += 1
                print(f"dctr features: {path} FAILED: {error!r}"[:400], file=sys.stderr, flush=True)
            if i % 50 == 0 or i == len(tasks):
                print(f"dctr features: {i}/{len(tasks)}, {time.time() - started:.0f} s", flush=True)
    if failed > a.max_failed_share * max(1, len(photos)):
        sys.exit(f"dctr features: {failed} photos failed; rerun to retry them")


# ---- ensembles ----------------------------------------------------------------------------------

def train_one(task):
    """One ensemble; `files`: (feature file, its rows at this load by the windows list). The pairs are
    read straight into two float32 matrices of the final size, the trainer takes its own float64 copy
    (sealwatch casts with a copy), and the float32 matrices are let go before the training starts: 24
    bytes per pair and feature for a moment, 16 while it trains (train_gb). Before, the files' arrays,
    their concatenation and a float64 cast were all alive beside the trainer's copy (AUD-003)."""
    a, fam_name, load, judge, files, record = task
    from sealwatch.ensemble_classifier.fld_ensemble_trainer import FldEnsembleTrainer
    total, at, cover, stego = sum(n for _, n in files), 0, None, None
    for f, n in files:
        with np.load(f) as z:
            c, s = z[f"{load}|{judge.lower()}c"], z[f"{load}|{judge.lower()}s"]
        if c.dtype != PRECISION or s.dtype != PRECISION:
            raise RuntimeError(f"{f}: features stored as {c.dtype}/{s.dtype}, not {PRECISION}; "
                               f"run the features step again")
        if len(c) != n or len(s) != n:
            raise RuntimeError(f"{f}: {len(c)} clean and {len(s)} stego rows at load {load}, while the windows "
                               f"list has {n} windows of this photo: the list changed after the features were "
                               f"made; remove the file and run the features step again")
        if cover is None:
            cover, stego = np.empty((total, c.shape[1]), PRECISION), np.empty((total, c.shape[1]), PRECISION)
        cover[at:at + n], stego[at:at + n] = c, s
        at += n
    seed = int(hashlib.sha256(f"{judge}|{fam_name}|{load}".encode()).hexdigest()[:8], 16)
    began = time.time()
    trainer = FldEnsembleTrainer(cover, stego, seed=seed, verbose=0)
    del cover, stego  # the trainer holds its own float64 copies
    clf, tried = trainer.train()
    seconds = round(time.time() - began, 1)
    del trainer  # its matrices are not needed to store the ensemble
    dest = os.path.join(a.work, "dctr", fam_name, f"{judge}-{load}.pkl")
    with open(dest + ".part", "wb") as stream:
        pickle.dump(clf, stream)
    os.replace(dest + ".part", dest)
    # For the next plan: the widest subspace the search tried and the peak memory of this process so far
    # (a process trains several ensembles one after another, so the peak is that of the largest of them).
    measured = dict(pairs=total, planned_gb=round(train_gb(total), 2), train_seconds=seconds,
                    widest_subspace=max((int(r["d_sub"]) for r in tried or []), default=None),
                    peak_gb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20, 2))
    receipt = dest[:-4] + ".json"
    with open(receipt + ".part", "w") as stream:
        json.dump(dict(record, **measured, checkpoint_sha256=file_hash(dest)), stream)
    os.replace(receipt + ".part", receipt)
    return judge, load, total


def rung_feature_digest(path, load, judge):
    digest = hashlib.sha256()
    with np.load(path) as values:
        kinds = [kind for kind in KINDS if kind.startswith(judge.lower())]
        if not all(f"{load}|{kind}" in values.files for kind in kinds):
            return None
        for kind in kinds:
            data = values[f"{load}|{kind}"]
            digest.update(repr((kind, data.shape, data.dtype.str)).encode())
            digest.update(data.tobytes())
    return digest.hexdigest()


def train(a):
    """The ensembles of every rung. Each one records the photos whose features it was trained on; an
    ensemble whose record no longer names the photos at hand (a longer training list, a photo patched
    in) or another precision of the features is trained again, and the scores its predecessor wrote are
    set aside, so that no score of an old model is read as the new one's (AUD-001-BLD002)."""
    fam = family_of(a.work, a.family)
    folder = os.path.join(a.work, "dctr", fam["name"])
    windows = training_windows(a, fam)
    listed, photos = assigned(a, windows)
    tasks = []
    quality = {row["path"]: row["quality"] for row in read_csv(a.census)}
    recipe = features_recipe(a, fam)
    from importlib.metadata import version
    trainer = dict(source=file_hash(__file__), sealwatch=version("sealwatch"), numpy=np.__version__,
                   lock=os.environ.get("STEGO_PYTHON_LOCK_SHA256", ""))
    valid_loads = {}
    for path in photos:
        cache = file_for_features(os.path.join(folder, "train"), path)
        try:
            identities = inputs_by_load(a, recipe, path, quality[path], windows[path])
            stored = loads_in(cache)
            valid_loads[path] = {load for load, digest in identities.items() if stored.get(load) == digest}
        except OSError:
            valid_loads[path] = set()
    for v in fam["rungs"]:
        load = load_of(v)
        wanted = [p for p in photos if load in windows[p]]
        cached = [(file_for_features(os.path.join(folder, "train"), p), len(windows[p][load][1]))
                  for p in wanted if load in valid_loads[p]]
        for j in JUDGES:
            sources = [(f, n, rung_feature_digest(f, load, j)) for f, n in cached]
            files = [(f, n) for f, n, digest in sources if digest is not None]
            missing = len(wanted) - len(files)
            if not files or missing > a.max_failed_share * len(wanted):
                sys.exit(f"dctr train {fam['name']}: {j} at {load} has no features for {missing} of "
                         f"{len(wanted)} training photos (missing input or selection map unavailable)")
            provenance = sorted(f"{os.path.basename(f)}:{digest}:{n}" for f, n, digest in sources
                                if digest is not None)
            record = dict(photos=len(files), assigned=listed, precision=PRECISION, trainer=trainer,
                          features=hashlib.sha256("\n".join(provenance).encode()).hexdigest())
            stem = os.path.join(folder, f"{j}-{load}")
            try:
                known = read_json(stem + ".json")
            except (OSError, ValueError):
                known = None
            current = known is not None and all(known.get(k) == value for k, value in record.items())
            if current and os.path.isfile(stem + ".pkl") and known.get("checkpoint_sha256") == file_hash(stem + ".pkl"):
                continue
            # Trained on other photos: its scores are not this model's.
            scores = os.path.join(a.work, "scores", f"{j}-{fam['name']}-{load}.jsonl")
            if os.path.exists(scores):
                os.replace(scores, scores + ".superseded")
            for marker in ("score.done",):
                if os.path.exists(os.path.join(folder, marker)):
                    os.remove(os.path.join(folder, marker))
            print(f"dctr train {fam['name']}: {j} at {load} is trained again (its training photos or the "
                  f"features' precision changed); its earlier scores were set aside", flush=True)
            tasks.append((a, fam["name"], load, j, files, record))
    # As many ensembles at once as their matrices fit in the pod's memory (base.budgeted, as for the
    # photo jobs): the writers' rule of one process per 2 GB says nothing about these (AUD-003).
    items = [(train_one, t, train_gb(sum(n for _, n in t[4])), f"{t[3]}-{t[2]}") for t in tasks]
    budget = memory_budget()
    if items:
        largest = max(items, key=lambda i: i[2])
        print(f"dctr train {fam['name']}: {len(items)} ensembles, the largest planning estimate {largest[2]:.1f} GB "
              f"(for a subspace of {PLAN_SUBSPACE} features), memory budget {budget:.1f} GB", flush=True)
        # base.budgeted lets a job larger than the budget run alone; one that may not fit the pod at all
        # is refused here instead of being killed halfway.
        if largest[2] > budget / 0.85:
            sys.exit(f"dctr train {fam['name']}: ensemble {largest[3]} is planned for {largest[2]:.0f} GB "
                     f"({sum(n for _, n in largest[1][4])} pairs, a subspace of up to {PLAN_SUBSPACE} features) and this pod "
                     f"has {budget / 0.85:.0f} GB: use a pod with more memory or fewer training photos "
                     f"(DCTR_TRAIN_PHOTOS); DCTR_PLAN_SUBSPACE plans for a narrower subspace, once the records of "
                     f"ensembles already trained (widest_subspace, peak_gb) show how far the search goes")
    with ProcessPoolExecutor(min(a.jobs, max(1, len(tasks)))) as pool:
        for i, (f, _) in enumerate(budgeted(pool, items, budget, a.jobs), 1):
            tick(i, len(items), "D/E ensembles")
            judge, load, pairs = f.result()
            print(f"dctr train {fam['name']}: {judge} at {load} on {pairs} pairs", flush=True)


# ---- whole-photo scoring ------------------------------------------------------------------------

ENSEMBLES = {}


def ensemble(work, fam_name, judge, load):
    stem = os.path.join(os.path.realpath(work), "dctr", fam_name, f"{judge}-{load}")
    if stem not in ENSEMBLES:
        with open(stem + ".json") as stream:
            expected = json.load(stream).get("checkpoint_sha256")
        with open(stem + ".pkl", "rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"{stem}.pkl differs from its training receipt")
            stream.seek(0)
            ENSEMBLES[stem] = pickle.load(stream)
    return ENSEMBLES[stem]


SELECT_LOAD = "0.05"  # the record-size hypothesis declared for the secondary window mode (section 9.1)


def window_sums(beta_path, shape, places):
    """Per window of `places`: the sum of the change probabilities of a pmap file."""
    beta = np.fromfile(beta_path, "<f4").reshape(shape[0], shape[1], 8, 8).sum(axis=(2, 3))
    return [round(float(beta[r:r + SIDE, c:c + SIDE].sum()), 4) for r, c in places]


def score_job(task):
    """One photo: the grid's D and E confidences of the original and of each rung's stego, and for the
    secondary mode (protocol 9.1, mode 2) every observed file's own change-probability sums per window
    at the declared hypothesis SELECT_LOAD (judge "S")."""
    a, fam, row, part, wanted, hashes = task
    path = row["path"]
    source = os.path.join(a.photos, path)
    jpeg = jpeglib.read_dct(source)
    vis = (jpeg.height // 8, jpeg.width // 8)
    y, qt = jpeg.Y[:vis[0], :vis[1]], luma_qt(jpeg).astype(np.float64)
    places = corners(vis[0], vis[1])  # the visible blocks, as score_grid.py
    if not places:
        return []
    step = dctr_step(row["quality"])
    select = {v for j, _, v in wanted if j == "S"}
    cover_loads = sorted({load for j, load, v in wanted if j == "E" and v == "original"}
                         | ({SELECT_LOAD} if "original" in select else set()), key=float)
    base = dict(path=path, part=part, device=row["device"], band=row["band"], megapixels=row["megapixels"],
                set=row.get("set", "?"), group=row.get("group") or "primary", windows=len(places),
                plane=list(jpeg.Y.shape[:2]), grid=[list(x) for x in places])
    rows = []
    scratch = tempfile.mkdtemp(prefix="dctr-")  # the pod's own disk, not the network volume
    try:
        px = pixels(y, qt)
        d_cover = None
        qt.astype("<i2").tofile(os.path.join(scratch, "q"))
        cover_beta = selection_channels(a, fam, source, vis, cover_loads, scratch, "c") if cover_loads else {}
        if "original" in select:
            beta = cover_beta.get(SELECT_LOAD)
            record = dict(base, variant="original", load=SELECT_LOAD)
            if beta:
                record["sums"] = window_sums(beta, y.shape, places)
            else:
                record["status"] = "selection-unavailable"
            rows.append((f"S-{fam['name']}", record))
        for judge, load, variant in wanted:
            if judge == "S":
                if variant != "original":
                    saved = stego_file(a, variant, path)
                    beta = selection_channels(a, fam, saved, vis, [SELECT_LOAD], scratch, "sel").get(SELECT_LOAD)
                    record = dict(base, variant=variant, load=SELECT_LOAD)
                    if beta:
                        record["sums"] = window_sums(beta, y.shape, places)
                    else:
                        record["status"] = "selection-unavailable"
                    rows.append((f"S-{fam['name']}", record))
                continue
            if variant == "original":
                if judge == "D":
                    d_cover = tool_features(a, scratch, "c", px, places, step) if d_cover is None else d_cover
                    feats = d_cover
                else:
                    if load not in cover_beta:
                        rows.append((f"E-{fam['name']}-{load}", dict(base, variant=variant, status="selection-unavailable")))
                        continue
                    feats = tool_features(a, scratch, "c", px, places, step, cover_beta[load])
            else:
                saved = stego_file(a, variant, path)
                sy = jpeglib.read_dct(saved).Y[:vis[0], :vis[1]]
                spx = pixels(sy, qt)
                beta = selection_channels(a, fam, saved, vis, [load], scratch, f"s{load}").get(load) if judge == "E" else None
                if judge == "E" and beta is None:
                    rows.append((f"E-{fam['name']}-{load}", dict(base, variant=variant, status="selection-unavailable")))
                    continue
                feats = tool_features(a, scratch, f"s{load}", spx, places, step, beta)
            s = ensemble(a.work, fam["name"], judge, load).predict_confidence(feats.astype(np.float64))
            if not np.isfinite(s).all():  # a failed photo, counted as one, never a score (AUD-009-FUN001)
                raise ValueError(f"non-finite {judge} scores")
            rows.append((f"{judge}-{fam['name']}-{load}", dict(base, variant=variant,
                                                             scores=[round(float(x), 6) for x in s], **pooled(s))))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return [(name, dict(r, input_sha256=hashes[r["variant"]])) for name, r in rows]


def score(a):
    fam = family_of(a.work, a.family)
    parts = set(a.parts.split(","))
    if "test" in parts and not a.open_test:
        sys.exit("the test is opened once: add --open-test only for the confirmation")
    loads = [load_of(v) for v in fam["rungs"]]
    variants = dict(zip(loads, fam["rungs"]))
    if a.loads:  # the confirmation: only the frozen winner's rungs up to L*
        keep = {float(x) for x in a.loads.split(",")}
        loads = [load for load in loads if float(load) in keep]
    scopes = {}
    if "test" in parts:
        if parts != {"test"} or a.limit:
            sys.exit("score the sealed test separately and without a photo limit")
        if os.path.realpath(a.census) != os.path.realpath(os.path.join(a.work, "census.csv")):
            sys.exit("confirmation must use the sealed census")
        scopes = test_scopes(a.work, "cpu", a.family)
        if not loads or not {variants[load] for load in loads}.issubset(scopes):
            sys.exit("requested test loads are outside the sealed family plan")
    scenes = os.path.join(a.work, "scenes.json")
    # The cohort of each part and, in the test, the reported photos beside it (base.scored_photos), which the
    # confirmation's receipts expect and no decision reads (AUD-021-FUN011).
    chosen = scored_photos(a.census, scenes)
    receipt = os.path.join(a.work, "photo-digests.json")
    corpus = read_json(receipt) if os.path.isfile(receipt) or "test" in parts else {}
    ok = {}
    for r in read_jsonl(os.path.join(a.work, "stego.jsonl")):
        if r.get("status") == "ok" and r["variant"] in fam["rungs"]:
            ok[r["path"], r["variant"]] = r
    files = {f"{j}-{fam['name']}-{load}": os.path.join(a.work, "scores", f"{j}-{fam['name']}-{load}.jsonl")
             for j in JUDGES for load in loads}
    files[f"S-{fam['name']}"] = os.path.join(a.work, "scores", f"S-{fam['name']}.jsonl")  # the secondary mode's maps
    os.makedirs(os.path.join(a.work, "scores"), exist_ok=True)
    recipe = features_recipe(a, fam)
    recipe += [partition_settings(), file_hash(a.census), file_hash(scenes), file_hash(receipt) if corpus else ""]
    done = {}
    folder = os.path.join(a.work, "dctr", fam["name"])
    for name, path in files.items():
        stem = name.replace(f"-{fam['name']}", "", 1)
        checkpoint = os.path.join(folder, stem + ".pkl")
        checkpoint_hash = file_hash(checkpoint) if stem != "S" else None
        key = hashlib.sha256(json.dumps(recipe + ([checkpoint_hash] if checkpoint_hash else [])).encode()).hexdigest()
        mark = path + ".recipe"
        known = read_text(mark).strip() if os.path.isfile(mark) else ""
        if known != key and "test" in parts:
            sys.exit(f"{name}: development score recipe differs from confirmation")
        if known != key and os.path.isfile(path):
            os.replace(path, path + ".superseded")
        if known != key:
            with open(mark + ".part", "w") as out:
                out.write(key + "\n")
            os.replace(mark + ".part", mark)
        if checkpoint_hash and "test" not in parts:
            with open(path + ".model.part", "w") as out:
                out.write(checkpoint_hash + "\n")
            os.replace(path + ".model.part", path + ".model")
        recover_appended_record(path)
        done[name] = {(r["path"], r["variant"]): r.get("input_sha256")
                      for r, _ in jsonl_records(path, strict=True)}
    if "test" in parts:
        from seal import recorded_plan
        recorded_plan(a.work, opening=True)
    tasks, count = [], {}
    census_rows, ticked = read_rows(a.census), None
    for checked, row in enumerate(census_rows, 1):
        if ticked is None or time.monotonic() - ticked >= TICK_SECONDS:
            tick(checked, len(census_rows), "D/E scores: inputs checked")  # AUD-021-FUN001
            ticked = time.monotonic()
        part = part_of(row["split"], row["device"])
        if part not in parts or row["path"] not in chosen.get(part, {}):
            continue
        count[part] = count.get(part, 0) + 1
        if a.limit and count[part] > a.limit:
            continue
        photo = row["path"]
        hashes = {"original": file_hash(os.path.join(a.photos, photo))}
        if corpus and corpus.get(photo) != hashes["original"]:
            raise ValueError(f"{photo}: differs from the verified photo inventory")
        wanted = []
        for load in loads:
            variant = variants[load]
            if part == "test" and None not in scopes[variant] and row["band"] not in scopes[variant]:
                continue
            for v in ("original", variant):
                # Half B only sets thresholds: its clean photos.
                if v != "original" and ((row["path"], v) not in ok or part == "B"):
                    continue
                if v != "original" and v not in hashes:
                    rec = ok[photo, v]
                    hashes[v] = file_hash(stego_file(a, v, photo))
                    if rec["jpeg_sha256"] != hashes[v] or rec["cover_sha256"] != hashes["original"]:
                        raise ValueError(f"{photo} / {v}: differs from the verified writer output")
                for j, rung in [(j, load) for j in JUDGES] + [("S", None)]:
                    target = f"{j}-{fam['name']}" + (f"-{rung}" if rung else "")
                    prior = done[target]
                    if (photo, v) in prior and prior[photo, v] != hashes[v]:
                        raise ValueError(f"{photo} / {v}: changed after scoring; use a new run")
                    if (photo, v) not in prior and (j, rung, v) not in wanted:
                        wanted.append((j, rung, v))
        if wanted:
            tasks.append((a, fam, row, part, wanted, hashes))
    print(f"dctr score {fam['name']}: {len(tasks)} photos to score", flush=True)
    from contextlib import ExitStack
    from confirmation import append_score, score_checkpoint

    failed, started = 0, time.time()
    with ExitStack() as stack:
        logs = {name: stack.enter_context(open_append(path)) for name, path in files.items()}
        checkpoints = {name: stack.enter_context(score_checkpoint(a.work, path, "test" in parts))
                       for name, path in files.items()}
        items = [(score_job, t, memory_of(t[2]), t[2]["path"]) for t in tasks]
        with ProcessPoolExecutor(a.jobs) as pool:
            for i, (f, path) in enumerate(budgeted(pool, items, memory_budget(), a.jobs), 1):
                tick(i, len(items), "D/E scores: photos")
                try:
                    for name, rec in f.result():
                        append_score(logs[name], rec, checkpoints[name])
                    for log in logs.values():
                        log.flush()
                except Exception as error:  # noqa: BLE001 - reported; a rerun retries the photo
                    failed += 1
                    print(f"dctr score: {path} FAILED: {error!r}"[:400], file=sys.stderr, flush=True)
                if i % 20 == 0 or i == len(tasks):
                    print(f"dctr score: {i}/{len(tasks)}, {time.time() - started:.0f} s", flush=True)
    if failed > a.max_failed_share * max(1, len(tasks)):
        sys.exit(f"dctr score: {failed} photos failed; rerun to retry them")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("features", "train", "score"))
    ap.add_argument("--work", required=True)
    ap.add_argument("--photos", default="")
    ap.add_argument("--census", default="")
    ap.add_argument("--family", required=True)
    ap.add_argument("--lab", default="")
    ap.add_argument("--sca-tool", default="", help="stego-next's sca_dctr example")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--train-photos", type=int, default=10000,
                    help="the ensembles train on the first N photos of the census's training list")
    ap.add_argument("--parts", default="A,B")
    ap.add_argument("--open-test", action="store_true")
    ap.add_argument("--loads", default="", help="score: only these rungs (comma-separated loads)")
    ap.add_argument("--limit", type=int, default=0, help="at most N photos per part (a rehearsal)")
    ap.add_argument("--max-failed-share", type=float, default=0.0)
    a = ap.parse_args()
    if a.jobs < 1 or a.train_photos < 1 or a.limit < 0 or not 0 <= a.max_failed_share <= 1:
        ap.error("invalid job, training, limit or failure-share option")
    # The protocol's two training sizes; another only in a rehearsal marked by its partition overrides
    # (AUD-021-FUN012).
    from base import partition_settings
    if a.train_photos not in TRAIN_COUNTS and not partition_settings():
        ap.error(f"--train-photos must be one of {', '.join(map(str, TRAIN_COUNTS))}, not {a.train_photos}")
    if not set(a.parts.split(",")) <= {"A", "B", "test"}:
        ap.error("--parts allows only A, B and test")
    a.census = a.census or os.path.join(a.work, "census.csv")
    {"features": features, "train": train, "score": score}[a.step](a)


if __name__ == "__main__":
    main()
