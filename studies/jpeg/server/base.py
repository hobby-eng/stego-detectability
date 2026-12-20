"""Shared rules without heavy imports (no torch): the validation halves, the luminance table, seeds.

census.py, make_stego.py, windows.py and targeted.py run on CPU pods where torch may be missing;
common.py (train/evaluate) re-exports what it needs from here, so every step uses one definition.
"""
import hashlib
import math
import os
import re
from concurrent.futures import FIRST_COMPLETED, Future, wait
from fractions import Fraction
from concurrent.futures.process import BrokenProcessPool

import numpy as np

VAL_SHARE = 0.2  # share of training devices kept out of training, for model choice and thresholds
# The common training list: every family (v0 included) trains on the first TRAIN_PHOTOS photos of the
# training part in hash order. The learning-curve run trains one family on the first half of it.
TRAIN_PHOTOS = int(os.environ.get("REHEARSAL_TRAIN_PHOTOS", "10000"))  # the override: tiny rehearsals only

PRIMARY = "primary"  # the census group of the primary cohort
# The census groups outside the primary cohort whose test photos the confirmation scores and reports as rows
# that decide nothing (protocol section 5.3; AUD-021-FUN011): processed files ("edited", census.py) and the
# diagnostic ALASKA and Unsplash photos.
REPORTED_GROUPS = ("edited", "diagnostic")
# The registered false-alarm points (the first is the primary one) and the calibration-sufficiency rule of
# half B (protocol 9.2), defined here once for admit.py, parts.py and report.py (AUD-020-ARC003).
FALSE_ALARMS = (0.01, 0.05)
MIN_B_PHOTOS, MIN_B_DEVICES = 1000, 30


def hash_order(path):
    """The one fixed order in which photo lists are cut: SHA-256 of the path."""
    return hashlib.sha256(path.encode()).hexdigest()


def training_eligible(row):
    """Primary covers with permission to contribute to training or development."""
    permitted = row.get("train_ok", True)
    return (row.get("group") or PRIMARY) == PRIMARY and str(permitted).casefold() in ("true", "1")


def training_list(rows):
    """The training part of a census (split "train", halves A and B left out) in hash order, assigned
    before any stego: the common training list is its first TRAIN_PHOTOS, the screening photos follow
    them, and the learning curve's smaller lists are its first N (nested, whatever the writer did)."""
    return sorted({r["path"] for r in rows if r["split"] == "train" and training_eligible(r)
                   and part_of("train", r["device"]) == "train"},
                  key=hash_order)


# The screening's photos follow the common training list (the same number as screen_variants.py).
SCREEN_PHOTOS = 2000


def scenes_of(rows):
    """The scene of every photo of a census: its "scene" column (census.py, the key of its group of
    near-identical photos, scenes.py), or the photo itself when it is in no group or the rows carry no
    such column."""
    return {r["path"]: r.get("scene") or r["path"] for r in rows}


def screening_photos(rows, count=SCREEN_PHOTOS):
    """The screening's photos: the first `count` (SCREEN_PHOTOS) photos of the training list after its
    first TRAIN_PHOTOS whose scene has no photo in that common list, so that no scene is both trained on
    and screened (AUD-017-FUN002)."""
    ordered = training_list(rows)
    if not TRAIN_PHOTOS:
        return ordered[:count]
    scene = scenes_of(rows)
    common = {scene[p] for p in ordered[:TRAIN_PHOTOS]}
    return [p for p in ordered[TRAIN_PHOTOS:] if scene[p] not in common][:count]


def common_training(rows, count):
    """The first `count` photos of the training list without the screening's photos and the other photos
    of their scenes. Up to TRAIN_PHOTOS this is the plain start of the list (the common list and the
    learning curve's smaller ones); a larger list grows past the screening photos and their scenes
    instead of into them (AUD-005-FUN004, AUD-017-FUN002)."""
    if not TRAIN_PHOTOS:
        # REHEARSAL_TRAIN_PHOTOS=0, tiny rehearsals only: no common list, the screening reuses the whole
        # training part, and so does every list.
        return training_list(rows)[:count]
    scene = scenes_of(rows)
    reserved = {scene[p] for p in screening_photos(rows)}
    return [p for p in training_list(rows) if scene[p] not in reserved][:count]


def first_photos(paths, count):
    """The first `count` distinct paths in hash order (all of them when count is 0). Nested: the first
    5,000 are the first 5,000 of the first 10,000."""
    ordered = sorted(set(paths), key=hash_order)
    return set(ordered[:count] if count else ordered)


def is_val(device):
    """True for the training devices kept aside for model choice and test thresholds.
    REHEARSAL_VAL_DEVICES (comma-separated device keys) overrides the choice on a tiny rehearsal."""
    forced = os.environ.get("REHEARSAL_VAL_DEVICES")
    if forced:
        return device in forced.split(",")
    return int(hashlib.sha256(("val|" + device).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < VAL_SHARE


def val_half(device):
    """The half of the validation devices a device belongs to: "A" chooses the epoch and the way window
    scores are pooled, "B" sets the thresholds, so that no choice is tuned on the photos that set them.
    REHEARSAL_VAL_HALVES ("device=A,device=B") overrides on a tiny rehearsal."""
    forced = dict(x.split("=") for x in os.environ.get("REHEARSAL_VAL_HALVES", "").split(",") if "=" in x)
    if device in forced:
        return forced[device]
    return "A" if int(hashlib.sha256(("half|" + device).encode()).hexdigest()[:8], 16) % 2 == 0 else "B"


ASSESS_SHARE = 4  # screening: one device in four goes to the classic detector's assessment


def is_assessment(device):
    """Screening (protocol 3.3, section 4.4): one device in ASSESS_SHARE, by hash, assesses the
    screening detectors; the others train them. REHEARSAL_ASSESS_DEVICES (comma-separated device keys)
    overrides the choice on a tiny rehearsal."""
    forced = os.environ.get("REHEARSAL_ASSESS_DEVICES")
    if forced:
        return device in forced.split(",")
    return int(hashlib.sha256(f"screen|{device}".encode()).hexdigest()[:8], 16) % ASSESS_SHARE == 0


def part_of(split, device):
    """The part a photo belongs to: "train", "A", "B", "test", or the split itself when it is not one
    of those (for example "excluded")."""
    if split == "test":
        return "test"
    if split == "train":
        return val_half(device) if is_val(device) else "train"
    return split


def partition_settings():
    """Partition overrides that otherwise live only in the process environment."""
    return {key: os.environ[key] for key in (
        "REHEARSAL_VAL_DEVICES", "REHEARSAL_VAL_HALVES", "REHEARSAL_TRAIN_PHOTOS",
        "REHEARSAL_ASSESS_DEVICES", "REHEARSAL_TEST_DEVICES",
    ) if key in os.environ}


def representatives(census, scenes, groups=(PRIMARY,)):
    """The analysis cohort of each part (AUD-003, ready-4): {part: {path: census row}}. Of every scene (a
    group of near-identical photos, scenes.py; a photo outside every group is a scene of its own) one
    photo per part stands for it: the first in the hash order of its path among the part's primary
    photos. It is chosen from the census alone, before any score exists, and a representative that
    failed or was never scored is not replaced by another photo of its scene. Estimates, thresholds,
    bootstrap and bounds then rest on the same photos, each scene weighing once. `groups` names the census
    groups to choose from, each group on its own: one photo per part, group and scene, the first of that
    group in the same order. The default, the primary group alone, is the cohort every decision reads;
    reported_photos takes the groups outside it."""
    import csv
    import json
    with open(scenes) as f:
        scene_groups = json.load(f)["groups"]
    scene = {path: i for i, group in enumerate(scene_groups) for path in group}
    chosen = {}
    with open(census, newline="") as stream:
        census_rows = list(csv.DictReader(stream))
    for r in census_rows:
        group = r.get("group") or PRIMARY
        if group not in groups or (r["split"] == "train" and not training_eligible(r)):
            continue
        key = (part_of(r["split"], r["device"]), group, scene.get(r["path"], r["path"]))
        if key not in chosen or hash_order(r["path"]) < hash_order(chosen[key]["path"]):
            chosen[key] = r
    out = {}
    for (part, _, _), r in chosen.items():
        out.setdefault(part, {})[r["path"]] = r
    return out


def reported_photos(census, scenes):
    """The reported photos (protocol section 5.3; AUD-021-FUN011): the test photos of the REPORTED_GROUPS,
    one per scene within each group, chosen as the cohort's photos are (representatives), {path: census
    row}. The confirmation scores them beside the cohort and the report shows them by group; no decision
    reads them (admit.Scores reads the cohort only)."""
    return representatives(census, scenes, REPORTED_GROUPS).get("test", {})


def scored_photos(census, scenes):
    """The photos the judges and the targeted tests score, {part: {path: census row}}: the cohort of every
    part (representatives) and, in the test, the reported photos beside it (reported_photos). Halves A and
    B hold no reported photo, so the development scores the cohort alone."""
    cohort = representatives(census, scenes)
    return dict(cohort, test={**cohort.get("test", {}), **reported_photos(census, scenes)})


def chroma_qts(jpeg):
    """The quantization tables of Cb and Cr by their selectors, as (2, 8, 8); a missing table is
    refused, as for luminance."""
    out = []
    for component in (1, 2):
        index = int(jpeg.quant_tbl_no[component])
        if not 0 <= index < len(jpeg.qt):
            raise ValueError(f"chroma quantization table {index} is not in the file")
        out.append(jpeg.qt[index])
    return np.stack(out)


def luma_qt(jpeg):
    """The quantization table of the luminance component, by its table selector. A file whose
    luminance uses a table that is not present is refused rather than read with the wrong one."""
    index = int(jpeg.quant_tbl_no[0])
    if not 0 <= index < len(jpeg.qt):
        raise ValueError(f"luminance quantization table {index} is not in the file")
    return jpeg.qt[index]


def variant_seed(path, variant):
    """The seed of one photo and variant: it alone decides the +-1 writer's site order, message bits
    and STC columns, whatever else runs with it or before it."""
    return int(hashlib.sha256(f"seed|{path}|{variant}".encode()).hexdigest()[:12], 16)


def pair_metrics(cover, stego, devices, false_alarm):
    """Metrics of the retained, path-aligned screening pairs."""
    cover, stego = np.asarray(cover), np.asarray(stego)
    if (cover.ndim != 1 or cover.shape != stego.shape or len(cover) != len(devices)
            or not len(cover) or not np.isfinite(cover).all() or not np.isfinite(stego).all()
            or np.any((cover < 0) | (cover > 1)) or np.any((stego < 0) | (stego > 1))):
        raise ValueError("invalid paired CNN scores")
    pe, auc = pe_auc(np.r_[cover, stego], np.r_[np.zeros(len(cover)), np.ones(len(stego))])
    return dict(caught5=float((stego > threshold_at(cover, false_alarm)).mean()), pe=pe, auc=auc,
                pairs=len(cover), devices=len(set(devices)))


def pe_auc(scores, labels):
    """P_E (the error of the best threshold) and AUC of `scores` (higher = stego), with ties handled:
    thresholds lie only between distinct scores (a threshold cannot split equal scores), and AUC
    counts a tied stego/cover pair as one half (mid-ranks), so neither depends on record order."""
    scores, labels = np.asarray(scores, float), np.asarray(labels, float)
    pos, neg = labels.sum(), (1 - labels).sum()
    if pos == 0 or neg == 0:
        return 0.5, 0.5
    unique, inverse = np.unique(scores, return_inverse=True)
    pos_at = np.bincount(inverse, weights=labels, minlength=unique.size)
    neg_at = np.bincount(inverse, weights=1 - labels, minlength=unique.size)
    # "stego" when score >= unique[k], for k = 0 .. size (the last: nothing flagged).
    tp = np.concatenate([np.cumsum(pos_at[::-1])[::-1], [0.0]])
    fp = np.concatenate([np.cumsum(neg_at[::-1])[::-1], [0.0]])
    pe = float(np.min((fp / neg + 1 - tp / pos) / 2))
    neg_below = np.concatenate([[0.0], np.cumsum(neg_at)[:-1]])
    auc = float((pos_at * (neg_below + 0.5 * neg_at)).sum() / (pos * neg))
    return pe, auc


def threshold_at(cover_scores, false_alarm):
    """The lowest order statistic t of these covers with at most `false_alarm` of them strictly above
    it (callers flag scores > t): floor(false_alarm * n) above when there are no ties, fewer with ties
    at t. With fewer than 1 / false_alarm covers no cover may lie above: t is their maximum."""
    s = np.sort(np.asarray(cover_scores, float))
    above = int(math.floor(false_alarm * len(s) + 1e-9))
    return s[len(s) - 1 - above]


def bootstrap(stat, groups, rounds=1000, seed=7):
    """95 % interval of stat(index array) resampling whole groups (photos or devices)."""
    rng = np.random.default_rng(seed)
    groups = np.asarray(groups)
    unique = np.unique(groups)
    members = {g: np.flatnonzero(groups == g) for g in unique}
    values = []
    for _ in range(rounds):
        chosen = np.concatenate([members[g] for g in rng.choice(unique, unique.size)])
        values.append(stat(chosen))
    return float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))


# Decision values are shares of photo counts: a value closer than RESOLUTION to a threshold equals it, so
# that floating-point rounding never decides a boundary case (AUD-020-FUN005, AUD-021-FUN003, AUD-021-FUN004).
# One definition, in screen_rule.py, which runs without numpy.
from screen_rule import RESOLUTION, at_resolution  # noqa: E402,F401


def over(value, limit):
    """value > limit at the decision resolution: a value equal to the limit is not over it."""
    return value > limit + RESOLUTION


def reaches(value, limit):
    """value >= limit at the decision resolution."""
    return value >= limit - RESOLUTION


def folded(error):
    """The folded error min(P_E, 1 - P_E) of an exact P_E (a Fraction of counts), as the nearest float: a
    P_E of exactly 0.55 folds to exactly 0.45, which `1 - 0.55` in floating point does not, so that both
    null tests and the gate compare one value with the criterion (AUD-021-FUN002)."""
    error = Fraction(error)
    return float(min(error, 1 - error))


def vote_error(clean, stego, devices):
    """P_E at the ensemble's own threshold (vote > 0 means stego, a tie counts half), AUC, and the
    folded error min(P_E, 1 - P_E) with its 95 % interval from a bootstrap over devices: a classifier
    that separates the two kinds with the labels the wrong way round separates them just as well, so
    the null test judges the folded error. P_E is counted exactly over the pairs (`clean` and `stego`
    one score each per pair); screen.py's null test writes it and admit.py recomputes it from the
    archived scores (AUD-021-API002)."""
    clean, stego, devices = np.asarray(clean), np.asarray(stego), np.asarray(devices)

    def exact(idx):
        c, s = clean[idx], stego[idx]
        halves = (2 * int((c > 0).sum()) + int((c == 0).sum()) + 2 * int((s < 0).sum()) + int((s == 0).sum()))
        return Fraction(halves, 4 * c.size)

    everything = np.arange(clean.size)
    auc = pe_auc(np.concatenate([clean, stego]), np.r_[np.zeros(clean.size), np.ones(stego.size)])[1]
    return dict(pairs=int(clean.size), devices=int(np.unique(devices).size), pe=float(exact(everything)), auc=auc,
                folded_pe=folded(exact(everything)), folded_pe_ci=bootstrap(lambda idx: folded(exact(idx)), devices))


def bootstrap_p(stat, groups, rounds=10000, seed=13):
    """Two-sided bootstrap p-value of H0: stat = 0, resampling whole groups (devices): twice the
    smaller of the shares of resamples with stat <= 0 and >= 0, and the 95 % interval."""
    rng = np.random.default_rng(seed)
    groups = np.asarray(groups)
    unique = np.unique(groups)
    members = {g: np.flatnonzero(groups == g) for g in unique}
    values = np.array([stat(np.concatenate([members[g] for g in rng.choice(unique, unique.size)]))
                       for _ in range(rounds)])
    p = min(1.0, 2 * min((values <= 0).mean(), (values >= 0).mean()))
    return float(p), float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))


def holm(pvalues, alpha=0.05):
    """Holm's step-down decisions for a family of tests: list of (adjusted p, rejected)."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adjusted[i] = running
    return [(adjusted[i], adjusted[i] <= alpha) for i in range(len(pvalues))]


# A reference writer's peak memory grows with the photo: 1.5-2.85 GB on a 20 MP photo (measured 12
# November, hfz8 the largest), so a 48 MP photo needs about 7 GB; `pm1_ref pmap` costs the same.
# Jobs start while their estimates fit the pod (budgeted).
MEMORY_GB_BASE, MEMORY_GB_PER_MP = 0.5, 0.15


def memory_of(row):
    return MEMORY_GB_BASE + MEMORY_GB_PER_MP * float(row.get("megapixels") or 0)


def ac_positions(row):
    """The luminance AC coefficients of a photo's full 8x8 blocks: every position a reference writer's
    STC can be given (pm1_ref.rs, sites_of). By the census's width and height; without them, from its
    megapixels, which the census rounds to two places (so half a hundredth is added)."""
    width, height = int(float(row.get("width") or 0)), int(float(row.get("height") or 0))
    if width and height:
        return 63 * (width // 8) * (height // 8)
    return math.ceil(63 / 64 * (float(row.get("megapixels") or 0) + 0.005) * 1e6)


FRAMING_BYTES = 61  # pm1_ref.rs: what a payload given in bytes carries besides its content


def every_coefficient(rule):
    """True for a rule whose STC positions are every AC coefficient (pm1_ref.rs, is_site); a rule this
    plan does not know counts as one, which plans no less."""
    name = rule.split(",")[0]
    return name not in ("grow1", "frozen1", "keep2")


def rate_bits(rate, nonzero):
    """A rate's message in bits: the rate times the non-zero AC coefficients, rounded half up as Rust's
    f64::round does for a positive number (pm1_ref.rs, payload_bits). Python's round would round a half
    to the even number."""
    exact = rate * nonzero
    whole = math.floor(exact)
    return whole + 1 if exact - whole >= 0.5 else whole


def path_needs_count(rule, payloads):
    """True for a reference-writer job whose trellis path depends on the photo's number of non-zero
    coefficients: a finite segment, the binary coder or split=half, a rate among the payloads, and a
    rule whose positions are every coefficient. Elsewhere the plan holds whatever the photo."""
    found = re.search(r"segment=(\w+)", rule)
    return ((found.group(1) if found else "128") != "whole" and ("coder=binary" in rule or "split=half" in rule)
            and every_coefficient(rule) and any(str(p).startswith("rate:") for p in payloads))


def segment_positions(positions, segment, rule, payload, nonzero=None):
    """The most STC positions that one segment of `segment` message bits covers in a layer of a
    reference writer (stc.rs, binary_embed: the columns are dealt to the bits evenly, so in a layer of b
    bits a segment covers ceil(segment * positions / b) of them, and all of them when b is no more than
    a segment). The layers: one with all the message's bits for the binary coder, two with half of them
    each for the ternary coder's split=half, which run one after the other, so the shorter one counts;
    a layer without bits has no path. With the ternary coder's own split a layer may get a few bits, so
    one segment may cover the photo: every position is planned.
    A payload in bytes is (bytes + FRAMING_BYTES) * 8 bits whatever the photo. A rate's message is the
    rate times the photo's non-zero AC coefficients (rate_bits). Where the positions are the non-zero
    coefficients or fewer (grow1, frozen1, keep2), a segment then covers segment / (rate * the layer's
    share) positions whatever the photo, and one hundredth and two more are planned for the rounding.
    Where every coefficient is a position, it takes the photo's count `nonzero` (make_stego.py reads it
    before it plans): with it the figure is the writer's own, without it every position is planned."""
    binary, half = "coder=binary" in rule, "split=half" in rule
    if not binary and not half:
        return positions
    text = str(payload)
    if text.startswith("rate:"):
        rate = float(text[5:])
        if rate <= 0:
            return 0
        if not every_coefficient(rule):
            return min(positions, math.ceil(1.01 * segment / (rate * (1.0 if binary else 0.5))) + 2)
        if nonzero is None:
            return positions
        message = rate_bits(rate, nonzero)
    elif text.isdigit():
        message = 8 * (int(text) + FRAMING_BYTES)
    else:
        return positions  # a payload of a form this plan does not know: one segment may cover the photo
    layers = [message] if binary else [message // 2, message - message // 2]
    return max((min(positions, -(-min(segment, bits) * positions // bits)) for bits in layers if bits), default=0)


def trellis_gb(row, rule, payloads=(), nonzero=None):
    """Extra memory of a reference writer for its STC's trellis path. One layer's path is a vector of
    ceil(2^height / 64) 64-bit words per STC position that one segment covers (stc.rs, viterbi). With
    segment=whole (the STC parameter sweep) that is every position of the photo; with a finite segment,
    what segment_positions gives for the job's payloads, the largest of them. The positions of a photo
    are counted as every luminance AC coefficient of the full blocks: the exact number for the rules
    that take every coefficient (full, hfz, shrink1), an upper bound for those that take the non-zero
    or the larger ones (grow1, frozen1, keep2), whose number is not known before the photo is read. A
    position whose moves are all wet stays a position and stays in the path. The layers of the ternary
    coder run one after the other, each over all the positions however the message is split, so one
    path counts: neither half of it nor two; the binary coder has one layer over the same positions.
    A hidden record (hidden=max) is no layer of the STC: a wet-paper code over the changes with a free
    direction, at most 32,768 bits, whose system takes about 135 MB at most whatever the photo.
    `nonzero` is the photo's count of non-zero AC coefficients, where the job needs it
    (path_needs_count). This is the size of one known array, not the writer's peak, which was never
    measured with a large path."""
    height = int(re.search(r"height=(\d+)", rule).group(1)) if "height=" in rule else 10
    positions = ac_positions(row)
    found = re.search(r"segment=(\w+)", rule)
    segment = found.group(1) if found else "128"
    if segment == "whole":
        covered = positions
    else:
        covered = max((segment_positions(positions, int(segment), rule, p, nonzero) for p in payloads), default=0)
    return covered * math.ceil(2 ** height / 64) * 8 / 2 ** 30


def ensemble_gb(pairs, features, subspace=None):
    """A planning estimate of the memory of one FLD ensemble's training, GB, read from sealwatch 2026.6
    as it is written; neither a measurement nor a proven bound of the process's peak (AUD-003-DOC003).
    `pairs` clean/stego pairs of `features` features, handed to the trainer as float32. At the start
    the pairs are held twice: the caller's float32 matrices (8 bytes per pair and feature for clean and
    stego together) and the trainer's own float64 copy (16). While it trains, the float64 copy stays,
    and one base learner at a time works on a bootstrap sample of the pairs in a subspace of d
    features: the two gathered matrices, their concatenation, the two class copies and the two centred
    copies (8 values of 8 bytes per pair and subspace feature), and up to eight d x d matrices (the two
    classes' covariances, their sum, the identity and the regularised sum, the submatrix after constant
    features are dropped, the solver's factorisation and one spare). d = `subspace`, by default every
    feature, the widest the search of the subspace size can go: the number plans memory only and never
    limits that search. One GB on top for the interpreter and what is not counted."""
    d = subspace or features
    start = 24 * pairs * features
    training = 16 * pairs * features + 64 * pairs * d + 64 * d * d
    return max(start, training) / 2**30 + 1.0


def rss_gb():
    """The resident memory of this process now, GB (0 where /proc is not there)."""
    try:
        with open("/proc/self/statm") as stream:
            return int(stream.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**30
    except (OSError, ValueError, IndexError):
        return 0.0


def memory_budget():
    """85 % of the memory this process may use (its cgroup's limit, or the machine's), in GB."""
    limit = None
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            with open(path) as stream:
                text = stream.read().strip()
            if text != "max":
                limit = int(text)
                break
        except (OSError, ValueError):
            continue
    total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    return 0.85 * min(limit or total, total) / 2**30


def budgeted(pool, items, budget, jobs, watch=None):
    """Runs (function, argument, estimated GB, key) items on `pool`, at most `jobs` at once and with the
    running estimates within `budget`; yields (future, key) as they finish. A job larger than the budget
    runs alone. Smaller jobs may pass one that does not fit yet, but only until `jobs` jobs have
    finished meanwhile; then nothing new starts until it fits, so that a large photo is not starved.
    `watch`, when given, is told of every job as it starts (`started(future, key)`: no more than `jobs`
    are ever handed to the pool, so a job handed over is in work) and ends (`finished(future)`)."""
    pending, running, used, waited = list(items), {}, 0.0, 0
    while pending or running:
        while pending and len(running) < jobs:
            pick = None
            if not running or used + pending[0][2] <= budget:
                pick = 0
            elif waited < jobs:
                pick = next((i for i, item in enumerate(pending) if used + item[2] <= budget), None)
            if pick is None:
                break
            if pick == 0:
                waited = 0
            function, argument, estimate, key = pending.pop(pick)
            try:
                future = pool.submit(function, argument)
            except BrokenProcessPool as error:
                # A worker died (out of memory, say) and the pool refuses new work (AUD-002-BLD001):
                # every job not yet finished comes back as lost, the way a running one does, so that
                # the caller records nothing for them and its rerun with fewer processes retries them.
                for item in [(function, argument, estimate, key)] + pending:
                    lost = Future()
                    lost.set_exception(error)
                    yield lost, item[3]
                pending = []
                break
            running[future] = (estimate, key)
            used += estimate
            if watch:
                watch.started(future, key)
        if not running:
            continue
        done, _ = wait(running, return_when=FIRST_COMPLETED)
        for f in done:
            estimate, key = running.pop(f)
            used -= estimate
            waited += 1
            if watch:
                watch.finished(f)
            yield f, key


# In base so that the report can rebuild the assignment without the writer's imports (make_stego.py).
def capped(rows, split, count):
    """The photos of a split that a variant with "max_photos" writes. For "train": the first `count`
    photos of the training part in hash order (the common training list, the same photos for every
    family) and every photo of halves A and B, which choose the epoch and set the thresholds. For
    another split: its first `count` photos in hash order. For "screen" (protocol 3.3, section 4.4):
    the `count` training-part photos that follow the common training list in hash order and share no
    scene with it, without halves A and B; they are written under the split "train". For "B": every
    photo of half B (v0, the targeted tests' baseline, protocol 3.4 section 6), also written under the
    split "train"."""
    if split == "B":
        return {r["path"] for r in rows if r["split"] == "train" and training_eligible(r)
                and part_of("train", r["device"]) == "B"}
    if split == "screen":
        if count > SCREEN_PHOTOS:
            raise ValueError(f"a screening variant asks for {count} photos; the screening has {SCREEN_PHOTOS}")
        screen = screening_photos(rows, count)
        # A training part too small for both: fewer screening photos, never the common training list's.
        if len(screen) < count:
            print(f"screen: the training part has {len(training_list(rows))} photos, so {len(screen)} of the {count} "
                  f"screening photos are left after the common training list of {TRAIN_PHOTOS} and its scenes "
                  f"(they never overlap)", flush=True)
        return set(screen)
    in_split = [r for r in rows if r["split"] == split and (split != "train" or training_eligible(r))]
    if split != "train":
        return first_photos([r["path"] for r in in_split], count)
    training = [r["path"] for r in in_split if part_of(split, r["device"]) == "train"]
    held_out = {r["path"] for r in in_split if part_of(split, r["device"]) != "train"}
    # The training photos never include the screening's or their scenes, whatever the cap, and no cap
    # (0) means the whole training part without them (AUD-005-FUN004, AUD-017-API001).
    chosen = set(common_training(rows, count or len(training)))
    if TRAIN_PHOTOS:
        assert not chosen & set(screening_photos(rows)), "the training list overlaps the screening photos"
    return chosen | held_out
