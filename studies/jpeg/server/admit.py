# long: retain the complete admission rule and both stage decisions beside their statistical definitions.
"""The admitted payload (protocol 3.4, sections 8.1, 9.2 and 9.3) from whole-photo scores.

Score files: WORK/scores/<run>.jsonl, one line per photo and variant ("original" for the clean photo)
with the part (A, B, test), the device, the band and the pooled scores max, mean and top5
(score_grid.py for judges B and C; the CPU judges D and E write the same lines). Runs are named
B1-<family>-<load>, B2-..., C-..., D-..., E-...; the learning curve's B<seed>-<family>-<photos>-<load>.

The cohort (AUD-003): of every scene (near-identical photos, scenes.py) one photo per part stands for
it, chosen from the census by the hash order of its path before any score (base.representatives).
Estimates, thresholds, bootstrap, bounds, the choice of model and pooling and the learning curve all
read these photos only, and a comparison of clean and stego scores is made on the photos that have
both. The support rule counts them against every photo assigned to the cohort, scored or not. The
other photos of a scene are scored like any other and stay in the descriptive tables.

  python3 -I admit.py --work /workspace/real-stego --stage dev
      Development only; the test is never read. Per finalist and judge: the pooling, chosen on half A
      (highest mean share caught at 1 % false alarms at loads 0.05 and 0.1, ties by P_E); per rung the
      judge's model, chosen on A among those fine-tuned on that rung and its neighbours (both seeds for
      B); the threshold on B's clean photos; the excess E = TPR - FPR on A with its one-sided 95 % upper
      bound U (a bootstrap over devices, B resampled in the same rounds, so that the threshold's
      uncertainty is carried); the false-alarm corridor (0.5-2 %); the excess at exactly 1 % false
      alarms from A's own ROC; informativeness at 0.2; the learning-curve margin m on whole photos; the
      tolerance U + m <= 2 pp for every judge; the bracket (intermediate rungs to add) and the proposed
      payload L*; and the winner of each mode (and of each band decided on its own). Also the coverage
      of the upper bound on half-size studies of A (a widening factor where it falls short) and the
      power: the interval's half-width projected to the test. A mode-2 finalist is proposed only when
      both the CNN and classical null tests were judged and passed (section 8.4): a
      missing, failed or incoherent judgement leaves every rung inconclusive. Writes admit-dev.json
      and admit-dev.md. Both are recorded before the test is opened.
  python3 -I admit.py --work /workspace/real-stego --stage confirm --open-test
      The confirmation, once: the winners frozen in admit-dev.json, rungs from the bottom up to L* on
      the test, every judge's U at 0.05 / (k + 1) for k separate decisions of the mode, stopping at the first
      rung that does not pass. Needs the test scores of the chosen models (it names the missing ones).
      A mode-2 winner whose null-test judgement is missing, failed or no longer the file the
      development read is not confirmed.
      Writes admit-confirm.json and admit-confirm.md.
"""
import argparse
import hashlib
import json
import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import (  # noqa: E402
    FALSE_ALARMS, MIN_B_DEVICES, MIN_B_PHOTOS, at_resolution, bootstrap, over, pe_auc, reaches, representatives,
    threshold_at)
from logs import development_frozen, read_bytes, read_json, records_lock, score_rows, write_text  # noqa: E402
from null_net import CRITERION as NULL_CRITERION, MIN_PAIRS as NULL_MIN_PAIRS, classical_passes  # noqa: E402
from main_variants import bracket, curve_family as registered_curve_family  # noqa: E402,F401
import seal  # noqa: E402

POOLS = ("max", "mean", "top5")
FA = FALSE_ALARMS[0]
# The registered tolerance (section 9.3) and the one a rehearsal record is decided with: constants a reader
# can take a record's tolerance from, whatever its own environment (AUD-022-API002).
REGISTERED_TOLERANCE, REHEARSAL_TOLERANCE = 0.02, 2.0
TOLERANCE = REGISTERED_TOLERANCE
GUARD = 0.005  # L* moves one rung down when its bound is this close to the tolerance, or closer
CORRIDOR = (0.005, 0.02)
# Successful stego support of a decision cell (AUD-002-FUN004): scored stego photos at least this share
# of the cell's clean photos (capacity refusals and errors count against it) and at least this many
# devices among them; otherwise the cell is inconclusive.
STEGO_MIN_SHARE, MIN_STEGO_DEVICES = 0.95, 30
BAND_DEVICES, BAND_PHOTOS = 30, 1000
POOL_LOADS = ("0.05", "0.1")
CURVE_SIZES = (2500, 5000, 10000)
DECIDE_PP = 0.01
# A curve run must have trained on nearly its nominal list (AUD-001-FUN011): the census assigns the list
# before the writer, and a refused photo stays missing. REHEARSAL_CURVE_MIN_SHARE: tiny rehearsals only.
CURVE_MIN_SHARE = float(os.environ.get("REHEARSAL_CURVE_MIN_SHARE", "0.9"))
CURVE_MIN_PHOTOS = int(os.environ.get("REHEARSAL_CURVE_MIN_PHOTOS", "100"))
ROUNDS = 10000
JUDGES = ("B", "C", "D", "E")
COVERAGE_STUDIES, COVERAGE_ROUNDS = 200, 2000  # the coverage check on development data (section 9.3)
POWER_TARGET = 0.01  # half-width of E's interval on the test (section 9.3, power)
# REHEARSAL_ADMIT_RELAXED=1 is for a rehearsal of the whole flow on a handful of photos and one-epoch
# networks, which can meet no real threshold: without a proposal the confirmation would have nothing to
# run. It relaxes every threshold, so that each step is exercised; its output is marked as a rehearsal
# and means nothing. The stage scripts never set it; a paid run must not have it in its environment.
RELAXED = os.environ.get("REHEARSAL_ADMIT_RELAXED") == "1"
if RELAXED:
    TOLERANCE, GUARD, CORRIDOR, POWER_TARGET = REHEARSAL_TOLERANCE, 0.0, (0.0, 1.0), 10.0
    MIN_B_PHOTOS = MIN_B_DEVICES = MIN_STEGO_DEVICES = 1
    STEGO_MIN_SHARE, CURVE_MIN_SHARE, CURVE_MIN_PHOTOS = 0.0, 0.0, 1
    BAND_DEVICES = BAND_PHOTOS = 10**9  # no band is decided on its own
    COVERAGE_STUDIES, COVERAGE_ROUNDS, ROUNDS = 3, 100, 200


def load_of(variant):
    return variant.rsplit("-", 1)[1]


# ---- bootstrap over devices ---------------------------------------------------------------------

def by_device(scores, devices, names):
    """Per device of `names`: its sorted scores."""
    index = {d: i for i, d in enumerate(names)}
    groups = [[] for _ in names]
    for s, d in zip(scores, devices):
        groups[index[d]].append(s)
    return [np.sort(np.asarray(g, np.float64)) for g in groups]


def above(groups, weights, thresholds):
    """Weighted share of scores strictly above each round's threshold: weights (R, D), thresholds (R,)."""
    hit = np.zeros(len(thresholds))
    total = np.zeros(len(thresholds))
    for d, g in enumerate(groups):
        if g.size:
            hit += weights[:, d] * (g.size - np.searchsorted(g, thresholds, side="right"))
            total += weights[:, d] * g.size
    return hit / np.maximum(total, 1)


def at_least(groups, weights, thresholds):
    """Weighted share of scores at or above each round's threshold: weights (R, D), thresholds (R,)."""
    hit = np.zeros(len(thresholds))
    total = np.zeros(len(thresholds))
    for d, g in enumerate(groups):
        if g.size:
            hit += weights[:, d] * (g.size - np.searchsorted(g, thresholds, side="left"))
            total += weights[:, d] * g.size
    return hit / np.maximum(total, 1)


def exact_roc(cg, sg, weights, thresholds, fa):
    """TPR and FPR at exactly `fa` false alarms of the clean scores' own ROC (AUD-002-FUN002): flag a
    score above the threshold, and one equal to it with the probability q that brings the clean
    false alarms to `fa` exactly (the randomized test of a tied boundary). Per round of weights."""
    c_gt, c_ge = above(cg, weights, thresholds), at_least(cg, weights, thresholds)
    s_gt, s_ge = above(sg, weights, thresholds), at_least(sg, weights, thresholds)
    tie = c_ge - c_gt
    q = np.where(tie > 0, np.clip((fa - c_gt) / np.maximum(tie, 1e-12), 0.0, 1.0), 0.0)
    return s_gt + q * (s_ge - s_gt), c_gt + q * tie


def weighted_thresholds(scores, devices, names, weights, fa):
    """threshold_at for every round of device weights (R, D): the (allowed + 1)-th largest weighted
    score, allowed = floor(fa * total weight)."""
    order = np.argsort(-np.asarray(scores, np.float64), kind="stable")
    desc = np.asarray(scores, np.float64)[order]
    index = {d: i for i, d in enumerate(names)}
    dev = np.array([index[devices[i]] for i in order])
    out = np.empty(weights.shape[0])
    for lo in range(0, weights.shape[0], 1000):
        w = weights[lo:lo + 1000][:, dev].astype(np.float32)
        cum = np.cumsum(w, axis=1)
        allowed = np.floor(fa * cum[:, -1] + 1e-6)
        k = np.minimum((cum <= allowed[:, None]).sum(axis=1), desc.size - 1)
        out[lo:lo + 1000] = desc[k]
    return out


def resample(names, rounds, rng):
    return rng.multinomial(len(names), np.full(len(names), 1 / len(names)), size=rounds)


def average_bound(k, n, alpha, upper=True):
    """One-sided (1 - alpha) bound of the average success probability of n independent Bernoulli units
    that need not share one probability (cameras differ), from k events among them: Mattner and Tasto,
    "Confidence intervals for average success probabilities" (arXiv:1403.0229), Theorem 1.2 for the
    lower bound and Remark 1.8 for the upper. It is the Clopper-Pearson bound except in one cell each:
    the lower bound at k = 1 is alpha / n, and the upper bound at k = n - 1 is 1 - alpha / n; plain
    Clopper-Pearson is too narrow there when the probabilities differ. The theorem asks for a
    confidence of at least beta_n = P(Bin(n, 1/n) <= 1), which is at most 3/4 from n = 2 on (for n = 1
    the bound is the elementary one); the admission uses 0.95 or more."""
    from scipy.stats import beta
    if n < 1 or not 0 <= k <= n:
        raise ValueError(f"{k} events among {n} units")
    if 1 - alpha < 0.75:
        raise ValueError("the bound is proven for a confidence of at least 3/4")
    if upper:
        if k == n:
            return 1.0
        return 1.0 - alpha / n if k == n - 1 else float(beta.ppf(1 - alpha, k + 1, n - k))
    if k == 0:
        return 0.0
    return alpha / n if k == 1 else float(beta.ppf(alpha, k, n - k + 1))


def exact_bound(caught, stego, flagged, clean, alpha):
    """The one-sided (1 - alpha) upper bound of E = TPR - FPR at a fixed threshold for the declared scope
    (AUD-002-FUN001): the photos the listed devices produce under the listed conditions. The units are
    the cohort's photos, one per scene (base.representatives): independent within the scope, each with
    its own probability of being flagged. `caught` of `stego` stego photos and `flagged` of `clean`
    clean ones are over the threshold. Bonferroni: the upper bound of the stego photos' average
    probability at alpha / 2 minus the lower bound of the clean photos' at alpha / 2 (average_bound);
    the two counts may depend on each other in any way, and they do: they are the same photos."""
    return average_bound(caught, stego, alpha / 2) - average_bound(flagged, clean, alpha / 2, upper=False)


def excess(cov, st, bcov, alpha, rng, rounds=ROUNDS):
    """E = TPR - FPR at the 1 % threshold of B's clean scores, and its one-sided (1 - alpha) upper bound
    by a bootstrap over the devices of the assessed photos (a photo's clean and stego versions together)
    and, in the same rounds, over B's devices. Also the excess at exactly 1 % false alarms of the
    assessed photos' own ROC (its threshold from their clean scores), with its bound. cov and st: the
    clean and stego scores of the same photos (judge_data), bcov: B's clean ones; lists of (score,
    device, ...)."""
    cs, cd = [x[0] for x in cov], [x[1] for x in cov]
    ss, sd = [x[0] for x in st], [x[1] for x in st]
    bs, bd = [x[0] for x in bcov], [x[1] for x in bcov]
    t = threshold_at(bs, FA)
    tpr, fpr = float(np.mean(np.asarray(ss) > t)), float(np.mean(np.asarray(cs) > t))
    names = sorted(set(cd) | set(sd))
    bnames = sorted(set(bd))
    w, wb = resample(names, rounds, rng), resample(bnames, rounds, rng)
    tb = weighted_thresholds(bs, bd, bnames, wb, FA)
    cg, sg = by_device(cs, cd, names), by_device(ss, sd, names)
    e_star = above(sg, w, tb) - above(cg, w, tb)
    # The ROC guard at exactly 1 % (ties randomized), the same functional in every round.
    ones = np.ones((1, len(names)))
    t_roc = threshold_at(cs, FA)
    tpr_roc, fpr_roc = (float(x[0]) for x in exact_roc(cg, sg, ones, np.array([t_roc]), FA))
    tr = weighted_thresholds(cs, cd, names, w, FA)
    tpr_star, fpr_star = exact_roc(cg, sg, w, tr, FA)
    roc_star = tpr_star - fpr_star
    boot_upper, roc_boot_upper = float(np.quantile(e_star, 1 - alpha)), float(np.quantile(roc_star, 1 - alpha))
    # The exact bound for the declared scope at the frozen threshold; the device bootstrap, which also
    # carries the variation between devices and the threshold's from B, is kept: the larger one decides.
    # Both are about the same photos, one per scene, so both bound the same E.
    exact = exact_bound(int(np.sum(np.asarray(ss) > t)), len(ss), int(np.sum(np.asarray(cs) > t)), len(cs), alpha)
    # The ROC guard at the assessed photos' own 1 % (the randomized TPR at exactly 1 %, rounded up to
    # whole photos, minus the nominal 1 %): a guard that can only fail a rung, never admit one.
    roc_exact = average_bound(min(len(ss), int(np.ceil(tpr_roc * len(ss) - 1e-9))), len(ss), alpha) - FA
    upper, roc_upper = max(boot_upper, exact), max(roc_boot_upper, roc_exact)
    return dict(threshold=float(t), tpr=tpr, fpr=fpr, excess=tpr - fpr,
                upper=upper, upper_bootstrap=boot_upper, upper_exact=exact,
                roc_tpr=tpr_roc, roc_fpr=fpr_roc, roc_excess=tpr_roc - fpr_roc, roc_upper=roc_upper,
                roc_upper_bootstrap=roc_boot_upper, roc_upper_exact=roc_exact,
                half_width=float(upper - (tpr - fpr)),
                stego_photos=len(ss), clean_photos=len(cs), devices=len(names), stego_devices=len(set(sd)),
                clean_devices=len(set(cd)), b_photos=len(bs),
                b_devices=len(bnames), alpha=alpha)


def paired(rows, variant):
    """The clean and the stego rows of the photos that have both, in one order (AUD-002-FUN004): a
    comparison of clean and stego scores is made on the same photos, never on every clean photo against
    the stego that happened to be written and scored."""
    clean = {r["path"]: r for r in rows if r["variant"] == "original"}
    stego = {r["path"]: r for r in rows if r["variant"] == variant}
    both = sorted(set(clean) & set(stego))
    return [clean[p] for p in both], [stego[p] for p in both]


def caught_on_a(rows, variant, pool):
    """Share of the variant's stego caught at 1 % false alarms, the threshold from the clean versions of
    the same photos (half A)."""
    cov, st = paired(rows, variant)
    if not cov:
        return None
    return float(np.mean(np.asarray([r[pool] for r in st]) > threshold_at([r[pool] for r in cov], FA)))


def pe_on_a(rows, variant, pool):
    cov, st = paired(rows, variant)
    if not cov:
        return None
    return pe_auc(np.r_[[r[pool] for r in cov], [r[pool] for r in st]], np.r_[np.zeros(len(cov)), np.ones(len(st))])[0]


# ---- the runs and their scores ------------------------------------------------------------------

class Scores:
    def __init__(self, work, census=None):
        self.work, self.cache = work, {}
        # The analysis cohort (AUD-003, ready-4): one photo per scene and part, chosen from the census
        # before any score (base.representatives). Everything below reads these photos only.
        self.eligible = representatives(census or os.path.join(work, "census.csv"), os.path.join(work, "scenes.json"))

    def eligible_photos(self, part, band=None):
        """The cohort's photos of a part (of one quality band): {path: census row}. The denominator of
        the support rule: every photo assigned to the analysis, scored or not."""
        return {p: r for p, r in self.eligible.get(part, {}).items() if band is None or r["band"] == band}

    def rows(self, run, part):
        """The score lines of a run for the cohort's photos of a part."""
        if run not in self.cache:
            path = os.path.join(self.work, "scores", run + ".jsonl")
            # Only the pooled scores are needed here: the per-window lists (kept for secondary.py)
            # would take tens of GB over a hundred runs.
            self.cache[run] = [{k: v for k, v in r.items() if k not in ("scores", "grid", "plane")}
                               for r in score_rows(path)] if os.path.exists(path) else None
            # A non-finite pooled score stops the analysis: it must never count as a photo (AUD-009-FUN001).
            for r in self.cache[run] or []:
                if not all(isinstance(r.get(k), (int, float)) and np.isfinite(r[k]) for k in ("max", "mean", "top5")):
                    sys.exit(f"{path}: non-finite pooled score for {r.get('path')} ({r.get('variant')}); the analysis stops")
        rows = self.cache[run]
        chosen = self.eligible.get(part, {})
        return None if rows is None else [r for r in rows if r["part"] == part and r["path"] in chosen]

    def result(self, run):
        path = os.path.join(self.work, "runs", run, "results.json")
        return read_json(path) if os.path.exists(path) else {}


def candidates(judge, family, loads, i):
    """The runs a judge's model for rung i is chosen from: fine-tuned on that rung and its neighbours
    (both seeds for B); the ensembles D and E have one per rung."""
    if judge in ("D", "E"):
        return [f"{judge}-{family}-{loads[i]}"]
    near = [loads[j] for j in (i - 1, i, i + 1) if 0 <= j < len(loads)]
    heads = ("B1", "B2") if judge == "B" else ("C",)
    return [f"{h}-{family}-{load}" for h in heads for load in near]


def choose_pool(sc, judge, family, loads, rungs):
    """The pooling of a finalist's judge on half A: the highest mean share caught at 1 % false alarms
    over the rungs 0.05 and 0.1 (each scored by the models fine-tuned on it), ties by the lower mean P_E."""
    best = None
    table = {}
    by_load = dict(zip(loads, rungs, strict=True))
    if not set(POOL_LOADS) <= by_load.keys():
        return None, table
    heads = ("B1", "B2") if judge == "B" else (judge,)
    inputs = [(sc.rows(f"{head}-{family}-{load}", "A"), by_load[load])
              for load in POOL_LOADS for head in heads]
    if any(not rows for rows, _ in inputs):
        return None, table
    for pool in POOLS:
        caught = [caught_on_a(rows, variant, pool) for rows, variant in inputs]
        pes = [pe_on_a(rows, variant, pool) for rows, variant in inputs]
        if all(x is not None for x in caught + pes):
            table[pool] = dict(caught=float(np.mean(caught)), pe=float(np.mean(pes)))
            key = (table[pool]["caught"], -table[pool]["pe"])
            if best is None or key > best[0]:
                best = (key, pool)
    return (best[1] if best else None), table


def informative(rows, variant, pool, rng):
    """Protocol 8.1 on whole photos of half A at load 0.2: at least 50 % caught at 1 % false alarms,
    AUC >= 0.75 and the upper bound of the 95 % interval of P_E < 0.45."""
    cov, st = paired(rows, variant)
    if not cov:
        return dict(informative=False, reason="no scores at 0.2")
    s = np.array([r[pool] for r in cov] + [r[pool] for r in st])
    y = np.r_[np.zeros(len(cov)), np.ones(len(st))]
    groups = np.array([r["device"] for r in cov] + [r["device"] for r in st])
    pe, auc = pe_auc(s, y)
    hi = bootstrap(lambda i: pe_auc(s[i], y[i])[0] if 0 < y[i].sum() < i.size else 0.5, groups, rounds=1000,
                   seed=int(rng.integers(1 << 30)))[1]
    tpr1 = caught_on_a(rows, variant, pool)
    return dict(tpr1=tpr1, auc=auc, pe=pe, pe_upper=hi, informative=bool(tpr1 >= 0.5 and auc >= 0.75 and hi < 0.45))


def control_judge(pick, rows, variant, pool, rng):
    """One judge's positive control at the registered 0.2 load (protocol 8.1): informative only with
    the support a rung needs, the matched share of the assigned half-A photos and the devices
    (AUD-017-FUN003): a handful of pairs cannot show that the judge works."""
    support = dict(pick.get("support") or {}, devices=pick.get("devices", 0))
    if not rows:
        return dict(informative=False, reason="no half-A scores at 0.2", support=support)
    if (not support.get("eligible") or support.get("matched", 0) < STEGO_MIN_SHARE * support["eligible"]
            or support["devices"] < MIN_STEGO_DEVICES):
        return dict(informative=False, support=support,
                    reason=f"support too small ({support.get('matched', 0)} photos with a clean and a stego score of the "
                           f"{support.get('eligible', 0)} assigned, {support['devices']} devices)")
    return dict(informative(rows, variant, pool, rng), support=support)


def curve_run_problem(model, result):
    """Why a fine-tune cannot be a learning-curve point, or None. Only finished fine-tunes trace the
    curve: a run stopped by its epoch or time limit under-reports what more photos buy (AUD-017-FUN004;
    protocol 9.3). The relaxed rehearsal mode, whose one-epoch runs never reach a plateau, leaves this out."""
    if RELAXED or (result.get("stopped") == "converged" and result.get("plateau_reached") is True):
        return None
    return (f"{model} stopped at {result.get('stopped')!r} without reaching its plateau: a curve point "
            f"needs a finished fine-tune")


def network_batches(sc, families, curve_family):
    """The batch (pairs per step) of every finished network run a decision reads: judges B1, B2 and C on
    every rung of every finalist, the mode-2 null network of a finalist with a null twin, and the
    learning-curve runs of the registered curve family (another family's curve runs, left from before a
    rerun, decide nothing). All finalists keep one batch (protocol 8.1,
    amended on 16 December 2026): a rerun with another batch retrains every run whose recipe differs,
    and a run kept from an earlier batch would compare judges trained differently (AUD-017-DOC001).
    Returns {batch: [runs]} over the runs that have a record."""
    runs = []
    for f in families:
        name, loads = f["name"], [load_of(v) for v in f["rungs"]]
        runs += [f"{head}-{name}-{load}" for head in ("B1", "B2", "C") for load in loads]
        if f.get("null_twin"):
            runs.append(f"B1-{name}-null")
        if name == curve_family:
            runs += [f"{seed}-{name}-{size}-{load}" for seed in ("B1", "B2") for size in CURVE_SIZES
                     for load in POOL_LOADS]
    batches = {}
    for run in runs:
        args = sc.result(run).get("args") or {}
        if "batch_pairs" in args:
            batches.setdefault(args["batch_pairs"], []).append(run)
    return batches


def held_back(margin_value, margin_error, control, batches, gate):
    """Why an otherwise passing rung cannot pass, as reasons; none when it can. A failing rung remains a
    failure. Without a learning-curve margin (AUD-002-FUN003), without a positive control (protocol 8.1,
    AUD-017-FUN003), with networks trained on different batches (AUD-017-DOC001) or, in mode 2, without
    a passing null test (protocol 8.4), the rung is inconclusive."""
    reasons = []
    if margin_value is None:
        reasons.append(f"no learning-curve margin: {margin_error}")
    if not control:
        reasons.append("no positive control: no judge is informative at the registered 0.2 load with full support "
                       "(protocol 8.1)")
    if len(batches) > 1:
        reasons.append("networks trained with different batches: "
                       + "; ".join(f"{b} pairs ({len(r)} runs, e.g. {r[0]})" for b, r in sorted(batches.items())))
    if not gate["passes"]:
        reasons.append("null test: " + gate["reason"])
    return reasons


# ---- the learning-curve margin on whole photos --------------------------------------------------

def margin(sc, families, pools):
    """y(n): the share caught at 1 % false alarms, at the family's frozen pooling of judge B, mean over
    the seeds and the rungs 0.05 and 0.1, for 2,500, 5,000 and 10,000 training photos, all on one
    cohort: the half-A photos that have a clean and a stego score from every one of the twelve models
    (three sizes, two seeds, two rungs). A photo whose stego is missing for one model must not stay in
    another model's count through its clean score, and the six models of a rung must have scored the
    very same photos: a difference is missing data, not a smaller cohort (AUD-003). Each run must be
    the one the curve names: its variant, its seed and the size of its training list, with the record
    of the photos it trained on, the same for the two seeds of a point. m = 2 max(d, 0) while the gains diminish;
    d (r + r^2) with r = their ratio when they do not (protocol 3.4, 9.3). Missing scores, a run other
    than the named one, or a cohort under the support rule give no margin, and without a margin nothing
    is admitted: an absent curve is not a curve without gain."""
    try:
        with open(os.path.join(sc.work, "curve.json")) as handle:
            selected = json.load(handle)["family"]
    except (OSError, ValueError, KeyError, TypeError):
        return dict(error="missing or invalid selected learning-curve family")
    try:
        registered = registered_curve_family(sc.work, families)
    except ValueError as error:
        return dict(error=f"the registered B1 selection cannot be read: {error}")
    if selected is None or selected != registered:
        return dict(error="learning-curve family differs from the registered B1 selection")
    for f in families:
        name = f["name"]
        if name != selected:
            continue
        if not os.path.exists(os.path.join(sc.work, "scores", f"B1-{name}-{CURVE_SIZES[0]}-0.05.jsonl")):
            continue
        pool = pools.get((name, "B"))
        if pool is None:
            return dict(family=name, error="no pooling for judge B (no half-A scores)")
        rungs = {load_of(v): v for v in f["rungs"]}

        def run(seed, size, load):
            # The 10,000 point is the full run while the common list has 10,000 photos; after an expansion
            # it is the run kept under its own size, never the larger full run (AUD-005-FUN003).
            kept = f"{seed}-{name}-{size}-{load}"
            if size == CURVE_SIZES[-1] and not os.path.exists(os.path.join(sc.work, "scores", kept + ".jsonl")):
                return f"{seed}-{name}-{load}"
            return kept
        tables, usable, common, support, trained_on = {}, {}, None, {}, {}
        for size in CURVE_SIZES:
            for load in POOL_LOADS:
                if load not in rungs:
                    return dict(family=name, error=f"the family has no rung {load}")
                for seed in ("B1", "B2"):
                    model = run(seed, size, load)
                    rows = sc.rows(model, "A")
                    if not rows:
                        return dict(family=name, error=f"missing scores of {model}")
                    result = sc.result(model)
                    problem = curve_run_problem(model, result)
                    if problem:
                        return dict(family=name, error=problem)
                    trained = (result.get("photos") or {}).get("train", 0)
                    usable[model] = trained
                    if trained < CURVE_MIN_SHARE * size:
                        return dict(family=name, error=f"{model} trained on {trained} photos, "
                                                       f"under {CURVE_MIN_SHARE:.0%} of its {size}")
                    if trained > size:
                        return dict(family=name, error=f"{model} trained on {trained} photos, more than its point of "
                                                       f"{size}: keep the {size}-photo runs under their own names")
                    args = result.get("args")
                    if not args:
                        return dict(family=name, error=f"{model} has no record of its training arguments (results.json)")
                    named = dict(variants=rungs[load], seed=int(seed[1:]), train_photos=0 if model == f"{seed}-{name}-{load}" else size)
                    # A full run of the 10,000-photo list kept under the numbered name before an expansion
                    # was trained with train_photos 0; its photo count above bounds it to the point (AUD-006).
                    if size == CURVE_SIZES[-1] and args.get("train_photos") == 0:
                        named["train_photos"] = 0
                    wrong = [f"{k} {args.get(k)!r}, not {v!r}" for k, v in named.items() if args.get(k) != v]
                    if wrong:
                        return dict(family=name, error=f"{model} is not the run the curve names: " + "; ".join(wrong))
                    # Both seeds of a point trained on the same photos: train.py records the SHA-256 of
                    # the sorted paths it trained on. A run without that record (an earlier pack's) cannot
                    # show it and is trained again, not given a digest after the fact (AUD-003).
                    digest = (result.get("photos") or {}).get("train_ids")
                    if not (isinstance(digest, str) and len(digest) == 64 and set(digest) <= set("0123456789abcdef")):
                        return dict(family=name, error=f"{model} has no record of the photos it trained on "
                                                       f"(results.json, photos.train_ids): train it again with this pack")
                    other = trained_on.setdefault((size, load), (model, digest))
                    if digest != other[1]:
                        return dict(family=name, error=f"{model} and {other[0]} did not train on the same photos")
                    have = {r["path"] for r in paired(rows, rungs[load])[0]}
                    # The six models of a rung score the same stego files: a photo that one of them
                    # lacks is missing data, and dropping it from the others would bias the curve.
                    first = support.setdefault(load, (model, have))
                    if have != first[1]:
                        return dict(family=name, error=f"{model} and {first[0]} did not score the same half-A photos "
                                                       f"({len(have)} and {len(first[1])} with a clean and a stego score, "
                                                       f"{len(have ^ first[1])} differ): finish the scoring")
                    common = have if common is None else common & have
                    tables[(size, seed, load)] = rows
        eligible = len(sc.eligible_photos("A"))
        if not common or len(common) < max(CURVE_MIN_PHOTOS, STEGO_MIN_SHARE * eligible):
            return dict(family=name, error=f"only {len(common or ())} of the cohort's {eligible} half-A photos have a clean and "
                                           f"a stego score from every curve model")
        ys = [float(np.mean([caught_on_a([r for r in tables[(size, seed, load)] if r["path"] in common], rungs[load], pool)
                             for load in POOL_LOADS for seed in ("B1", "B2")])) for size in CURVE_SIZES]
        d, back = at_resolution(ys[2] - ys[1]), at_resolution(ys[1] - ys[0])
        if d <= 0:
            m, r, note = 0.0, None, "no gain from 5,000 to 10,000"
        elif back > 0 and d / back < 1:
            r = d / back
            m, note = 2 * d, "gains diminish"
        elif back > 0:
            r = d / back
            m, note = d * (r + r * r), "gains do not diminish"
        else:
            m, r, note = 2 * d, None, "no gain from 2,500 to 5,000: the shape is unclear"
        return dict(family=name, pooling=pool, photos=len(common), eligible_photos=eligible, trained_photos=usable,
                    caught=dict(zip(map(str, CURVE_SIZES), ys)),
                    gain=d, ratio=r, margin=m, note=note, decide_20000=bool(over(d, DECIDE_PP)))
    return dict(error="no learning-curve scores")


def curve_family_choice(sc, families, pools, curve_family):
    """Descriptive, no decision reads it (AUD-001-FUN010). The family that gets the learning curve is
    named on the GPU pod before any whole photo is scored (gpu_stage.sh): the mode-1 finalist least
    caught by judge B1 at rungs 0.05 and 0.1, by the share caught at 1 % false alarms that its training
    reports on the validation windows of half A at its best epoch. That is a window-level value. Here
    the same B1 models are read on whole photos (the cohort of half A, the family's frozen pooling), so
    that the report shows whether whole photos name the same family; the margin itself is measured on
    whole photos either way."""
    per = {}
    for f in families:
        if f["mode"] != 1:
            continue
        name, rungs = f["name"], {load_of(v): v for v in f["rungs"]}
        pool, windows, whole = pools.get((name, "B")), {}, {}
        for load in POOL_LOADS:
            if load not in rungs:
                continue
            model = f"B1-{name}-{load}"
            windows[load] = sc.result(model).get("val_tpr1")
            rows = sc.rows(model, "A")
            whole[load] = caught_on_a(rows, rungs[load], pool) if rows and pool else None
        per[name] = dict(windows=windows, whole_photos=whole)

    def least(kind):
        means = {name: float(np.mean(list(v[kind].values()))) for name, v in per.items()
                 if len(v[kind]) == len(POOL_LOADS) and None not in v[kind].values()}
        return min(sorted(means), key=means.get) if means else None
    return dict(curve_family=curve_family, families=per, least_caught_on_windows=least("windows"),
                least_caught_on_whole_photos=least("whole_photos"),
                rule="chosen before whole photos are scored: the mode-1 finalist least caught by judge B1 on the "
                     "validation windows of half A (rungs 0.05 and 0.1, 1 % false alarms, best epoch)")


# ---- one decision: a finalist, the judges, the rungs --------------------------------------------

def judge_data(sc, run, variant, pool, part, band=None):
    """One model's primary cohort of `part` (of one band): the clean and the stego scores of the photos
    that have both, as (score, device, path) in one order; B's clean scores; and the support: how many
    of the cohort's photos were assigned, scored clean, scored stego and matched (AUD-002-FUN004)."""
    keep = (lambda r: r["band"] == band) if band else (lambda r: True)
    rows = [r for r in sc.rows(run, part) or [] if keep(r)]
    cov, st = paired(rows, variant)
    eligible = sc.eligible_photos(part, band)
    support = dict(eligible=len(eligible), eligible_devices=len({r["device"] for r in eligible.values()}),
                   clean_scored=len({r["path"] for r in rows if r["variant"] == "original"}),
                   stego_scored=len({r["path"] for r in rows if r["variant"] == variant}), matched=len(cov))
    bcov = [(r[pool], r["device"]) for r in sc.rows(run, "B") or [] if r["variant"] == "original"]
    return ([(r[pool], r["device"], r["path"]) for r in cov], [(r[pool], r["device"], r["path"]) for r in st],
            bcov, support)


def redraw(records, rng):
    """A bootstrap sample of whole devices (with replacement, the same number of devices); a device
    drawn twice enters twice under two names, so that the inner bootstrap sees two clusters."""
    groups = {}
    for x in records:
        groups.setdefault(x[1], []).append(x)
    names = sorted(groups)
    out = []
    for k, d in enumerate(rng.choice(names, len(names))):
        out += [(score, f"{d}#{k}") for score, _ in groups[d]]
    return out


def coverage_check(sc, families, pools, rng):
    """Coverage of the upper bound on development data (section 9.3), by a double bootstrap: A's and B's
    devices as they are play the population, whose excess (the threshold from all of B) is the truth;
    COVERAGE_STUDIES studies of the same size are drawn from them by devices with replacement, and each
    computes its own one-sided 95 % bound as the admission does. The share of studies whose bound
    reaches the truth is the coverage. Checked for every finalist, judge and rung whose excess on A is
    below 0.5 (where a bound can decide). Where coverage is below 0.95, bounds are widened:
    U' = E + f (U - E), f the 95th percentile over the studies of (truth - E) / (U - E); one factor, the
    largest over the cells (never below 1), for the development and the confirmation."""
    cells, factor = [], 1.0
    for f in families:
        loads, rungs = [load_of(v) for v in f["rungs"]], f["rungs"]
        for judge in JUDGES:
            pool = pools.get((f["name"], judge))
            for i, load in enumerate(loads):
                if not pool:
                    continue
                pick = judge_at(sc, judge, f["name"], loads, rungs, i, pool, "A", 0.05, rng)
                if "model" not in pick or "excess" not in pick or pick["excess"] >= 0.5:
                    continue
                cov, st, bcov, _ = judge_data(sc, pick["model"], rungs[i], pool, "A")
                truth = pick["excess"]
                # The clean and stego versions of a photo stay together: draw devices once for both.
                both = [(("c", x[0]), x[1]) for x in cov] + [(("s", x[0]), x[1]) for x in st]
                hits, ratios = 0, []
                for _ in range(COVERAGE_STUDIES):
                    drawn = redraw(both, rng)
                    c = [(s, d) for (kind, s), d in drawn if kind == "c"]
                    s_ = [(s, d) for (kind, s), d in drawn if kind == "s"]
                    if not c or not s_:
                        continue
                    e = excess(c, s_, redraw(bcov, rng), 0.05, rng, rounds=COVERAGE_ROUNDS)
                    hits += e["upper"] >= truth
                    width = e["upper"] - e["excess"]
                    ratios.append((truth - e["excess"]) / width if width > 1e-9 else (0.0 if truth <= e["excess"] else 10.0))
                if not ratios:
                    continue
                cell = dict(family=f["name"], judge=judge, load=load, model=pick["model"], truth=truth,
                            studies=len(ratios), coverage=hits / len(ratios),
                            factor_needed=max(1.0, float(np.quantile(ratios, 0.95))))
                cells.append(cell)
                if cell["coverage"] < 0.95:
                    factor = max(factor, cell["factor_needed"])
    return dict(cells=cells, factor=factor, studies=COVERAGE_STUDIES, rounds=COVERAGE_ROUNDS)


def power(fam, census, factor, band=None, cohort=None, rerun=None):
    """The interval's half-width at the proposed rung (section 9.3, power): per judge on A, and projected
    to the test by the square root of the ratio of device counts (of the band, for a band decided on
    its own). The target is POWER_TARGET."""
    if cohort is None:
        cohort = representatives(census, os.path.join(os.path.dirname(census), "scenes.json"))
    test = {row["device"] for row in cohort.get("test", {}).values()
            if band is None or row["band"] == band}
    at = fam["proposed"] if fam["proposed"] is not None else fam["last_passing"]
    if at is None:
        at = fam["loads"][0]
    rung = fam["rungs"][fam["loads"].index(at)]
    judges = {}
    for j, observed in rung["judges"].items():
        x = rerun(j, rung, observed) if rerun else observed
        if "half_width" in x and x.get("devices"):
            hw = factor * x["half_width"]
            judges[j] = dict(half_width_A=hw, devices_A=x["devices"],
                             projected_test=hw * (x["devices"] / max(1, len(test))) ** 0.5)
    worst = max((v["projected_test"] for v in judges.values()), default=None)
    return dict(load=at, test_devices=len(test), judges=judges, worst_projected=worst,
                target=POWER_TARGET, reached=bool(test) and set(judges) == set(JUDGES) and worst <= POWER_TARGET)


def judge_at(sc, judge, family, loads, rungs, i, pool, part, alpha, rng, chosen=None, band=None):
    """One judge at rung i: the model (chosen on A, or the frozen `chosen`), E and U on `part`."""
    variant = rungs[i]
    runs = [chosen] if chosen else candidates(judge, family, loads, i)
    best = None
    for run in runs:
        a = sc.rows(run, "A")
        if not a:
            continue
        c = caught_on_a(a, variant, pool)
        if c is not None and (best is None or c > best[0]):
            best = (c, run)
    if best is None:
        return dict(status="inconclusive", reason="no scores", candidates=runs)
    run = best[1]
    cov, st, bcov, support = judge_data(sc, run, variant, pool, part, band)
    out = dict(model=run, caught_on_a=best[0], support=support)
    if not cov or not bcov:
        # A cell is final when it has no eligible photo, or when the rung was scored and still no photo of
        # the cell has both scores; only scores still to come keep a bracket open (AUD-020-FUN003).
        scored = any(r.get("variant") == variant for r in sc.rows(run, part) or [])
        final = support["eligible"] == 0 or (scored and bool(bcov))
        return dict(out, status="inconclusive", final=final,
                    reason=f"no {part} photos with a clean and a stego score, or no B scores")
    out.update(excess(cov, st, bcov, alpha, rng))
    if support["eligible"]:
        observed = support["matched"] / support["eligible"]
        out["missingness_sensitivity_upper"] = observed * out["upper"] + (1 - observed)
    reasons = []
    if out["b_photos"] < MIN_B_PHOTOS or out["b_devices"] < MIN_B_DEVICES:
        reasons.append(f"half B too small ({out['b_photos']} photos, {out['b_devices']} devices)")
    # The support rule: against every photo assigned to the cohort, scored or not (AUD-002-FUN004).
    if support["matched"] < STEGO_MIN_SHARE * support["eligible"] or out["devices"] < MIN_STEGO_DEVICES:
        reasons.append(f"support too small ({support['matched']} photos with a clean and a stego score of the "
                       f"{support['eligible']} assigned, {out['devices']} devices)")
    if not CORRIDOR[0] <= out["fpr"] <= CORRIDOR[1]:
        reasons.append(f"false alarms {out['fpr']:.4f} outside the corridor")
    # A rehearsal's one-epoch networks never reach a plateau: the relaxed mode leaves that out too. The
    # selected model and every fine-tune of this rung itself, of either seed, must have stopped on their
    # plateau: an unconverged fine-tune of the rung is not replaced silently by a neighbour's model
    # (section 8.1, AUD-020-FUN001).
    if not RELAXED and judge in ("B", "C"):
        heads = ("B1", "B2") if judge == "B" else ("C",)
        for checked in dict.fromkeys([run, *(f"{h}-{family}-{loads[i]}" for h in heads)]):
            result = sc.result(checked)
            if result and result.get("stopped") not in (None, "converged"):
                reasons.append(f"the fine-tune {checked} stopped at {result.get('stopped')}, not on a plateau")
    out["reasons"] = reasons
    return out


def widened(excess, upper, factor):
    """An upper bound widened by the coverage factor: E + factor (U - E), and U itself at factor 1."""
    return upper if factor == 1 else excess + factor * (upper - excess)


def decide(judges, m, factor=1.0):
    """A rung's status from its judges: fails when one judge's bound (or its ROC bound), widened by the
    coverage factor, plus the margin is over the tolerance; inconclusive when no judge fails but one is
    inconclusive; passes otherwise."""
    status = "pass"
    for j in judges.values():
        if j.get("status") == "inconclusive" and "upper" not in j:
            status = "inconclusive" if status == "pass" else status
            continue
        # Without widening (factor 1) the bound is U itself, not E + (U - E) rounded (AUD-020-FUN005).
        j["bound"] = max(widened(j["excess"], j["upper"], factor), widened(j["roc_excess"], j["roc_upper"], factor)) + m
        j["status"] = "fail" if over(j["bound"], TOLERANCE) else ("inconclusive" if j["reasons"] else "pass")
        if j["status"] == "fail":
            status = "fail"
        elif j["status"] == "inconclusive" and status == "pass":
            status = "inconclusive"
    return status


def null_sources(work, family):
    from null_net import sources_of

    try:
        return sources_of(work, family, os.path.join(work, f"scores/B1-{family}-null.jsonl"),
                          os.path.join(work, "census.csv"))
    except (OSError, ValueError):
        return None


def classical_null(work, family):
    """Whether the classical null test passed at both registered loads for the family's profile, as
    recomputed here: each row's classifier result from the archived pair scores the summary names, its
    verdict from that result (AUD-021-API002)."""
    path = os.path.join(work, "screening", "screen", "summary.json")
    try:
        with open(path) as stream:
            summary = json.load(stream)
        scores = os.path.join(os.path.dirname(path), "pair_scores.npz")
        if summary.get("pair_scores_sha256") != seal.digest_of(scores):
            return False
        rows = [r for r in summary["null_test"] if r["profile"] == family["profile"]]
        if len(rows) != 2 or {r["load"] for r in rows} != {0.02, 0.05}:
            return False
        from base import vote_error

        with np.load(scores) as archive:
            for row in rows:
                classifier = row.get("classifier") or {}
                probability = row["hidden_directions"]["p"]
                folds = sorted({key.split("|")[0] for key in archive.files if key.startswith(row["hidden"] + "#")},
                               key=lambda k: int(k.rsplit("#", 1)[1]))
                if not folds:
                    return False
                again = vote_error(np.concatenate([archive[f"{k}|map|clean"] for k in folds]),
                                   np.concatenate([archive[f"{k}|map|stego"] for k in folds]),
                                   np.concatenate([archive[f"{k}|devices"] for k in folds]))
                again["folded_pe_ci"] = list(again["folded_pe_ci"])
                if any(again[key] != classifier.get(key) for key in ("pairs", "devices", "pe", "folded_pe", "folded_pe_ci")):
                    return False
                if not (row.get("passes") is True and classical_passes(row) and probability is not None
                        and 0.01 <= probability <= 1 and classifier.get("devices", 0) >= 30):
                    return False
        return True
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return False


# What admit.py recomputes of a null network's record before it takes its verdict (AUD-021-API002).
NULL_RECOMPUTED = ("pairs_A", "pairs_B", "cohort_A", "cohort_B", "devices_A", "devices_B", "pool", "orientation",
                   "threshold", "pe_B", "folded_B", "folded_B_95", "criterion", "passes")


def null_network_converged(work, family):
    """Whether the null test's network (B1-FAMILY-null) stopped on its plateau: a network stopped by its
    epoch limit or the time guard has not shown that it cannot tell the two files apart (AUD-020-FUN002)."""
    try:
        result = read_json(os.path.join(work, "runs", f"B1-{family}-null", "results.json"))
    except (OSError, ValueError):
        return False
    return isinstance(result, dict) and result.get("stopped") == "converged" and result.get("plateau_reached") is True


def null_recomputed(work, family, twin):
    """The null network's judgement recomputed from the scores, census, scenes and writer receipts the
    record binds (null_net.judgement), or None when it cannot be made."""
    from null_net import EvidenceError, Insufficient, judgement

    try:
        return judgement(work, family["name"], twin)
    except (Insufficient, EvidenceError, OSError, ValueError, KeyError, TypeError):
        return None


def null_gate(work, family):
    """Protocol 8.4: a Mode 2 finalist must pass the CNN and classical null tests at the
    registered loads. The judgement must be about this family and its twin, rest on
    enough pairs, and say what its own numbers say: the file's presence alone proves nothing
    (AUD-003). Returns dict(required, passes[, reason, sha256, result])."""
    twin = family.get("null_twin")
    if family.get("mode") == 2 and not twin:
        return dict(required=True, passes=False, reason="Mode 2 has no null twin")
    if not twin:
        return dict(required=False, passes=True)
    name = f"null-net-{family['name']}.json"
    try:
        raw = read_bytes(os.path.join(work, name))
        res = json.loads(raw)
    except (OSError, ValueError) as error:
        gate = dict(required=True, passes=False, reason=f"no usable {name} ({type(error).__name__})")
    else:
        digest = hashlib.sha256(raw).hexdigest()
        low = (res.get("folded_B_95") or [None])[0] if isinstance(res, dict) else None
        problems = []
        if not isinstance(res, dict) or res.get("family") != family["name"] or res.get("twin") != twin:
            problems.append("it is about another family or twin")
        elif not classical_null(work, family):
            problems.append("no passing classical null test for this profile and load")
        elif not res.get("sources") or res["sources"] != null_sources(work, family["name"]):
            problems.append("the null scores, census, scenes or writer receipts changed")
        elif res.get("rehearsal_min_pairs"):
            problems.append("it is a rehearsal's judgement (REHEARSAL_NULL_MIN_PAIRS)")
        elif min(res.get("pairs_A") or 0, res.get("pairs_B") or 0) < NULL_MIN_PAIRS:
            problems.append(f"fewer than {NULL_MIN_PAIRS} pairs on a half")
        elif any(res.get(f"devices_{part}", 0) < 30
                 or res[f"pairs_{part}"] < 0.95 * res.get(f"cohort_{part}", float("inf"))
                 or res[f"pairs_{part}"] > res[f"cohort_{part}"] for part in ("A", "B")):
            problems.append("less than 95% matched or fewer than 30 devices on a half")
        elif res.get("criterion") != NULL_CRITERION or not isinstance(low, (int, float)) \
                or not isinstance(res.get("passes"), bool) or res["passes"] != (low >= NULL_CRITERION):
            problems.append("its verdict does not follow from its numbers")
        elif not RELAXED and not null_network_converged(work, family["name"]):
            problems.append("the null network stopped before its plateau (section 8.4)")
        elif (fresh := null_recomputed(work, family, twin)) is not None and any(
                fresh.get(k) != res.get(k) for k in NULL_RECOMPUTED):
            problems.append("the scores it binds give another judgement: "
                            + ", ".join(k for k in NULL_RECOMPUTED if fresh.get(k) != res.get(k)))
        elif fresh is None:
            problems.append("its judgement cannot be recomputed from the scores it binds")
        if problems:
            gate = dict(required=True, passes=False, sha256=digest, reason=f"{name} is incoherent: " + "; ".join(problems))
        elif not res["passes"]:
            gate = dict(required=True, passes=False, sha256=digest, result=res,
                        reason=f"the null test failed: lower bound {low:.3f} of the folded P_E is below {NULL_CRITERION}")
        else:
            gate = dict(required=True, passes=True, sha256=digest, result=res)
    if RELAXED and not gate["passes"]:
        gate.update(passes=True, relaxed=True)
    return gate


def development(a, sc, families, rng):
    bands = separate_bands(sc)
    alpha = 0.05
    projected_alpha = alpha / (1 + len(bands))
    pools, judges_pool = {}, {}

    def projection(family, band):
        if projected_alpha == alpha:
            return None
        name = family["name"]
        rungs = family["rungs"]
        loads = [load_of(v) for v in rungs]

        def bound(judge, rung, current):
            model = current.get("model")
            pool = pools[name, judge]
            if model and pool:
                return judge_at(sc, judge, name, loads, rungs, loads.index(rung["load"]),
                                pool, "A", projected_alpha, rng, chosen=model, band=band)
            return current
        return bound
    for f in families:
        loads = [load_of(v) for v in f["rungs"]]
        for judge in JUDGES:
            pool, table = choose_pool(sc, judge, f["name"], loads, f["rungs"])
            pools[(f["name"], judge)] = pool
            judges_pool[f"{f['name']}|{judge}"] = dict(pool=pool, table=table)
    mg = margin(sc, families, pools)
    # Without a valid learning-curve margin nothing is admitted (AUD-002-FUN003): every rung is
    # inconclusive, and the confirmation refuses to run.
    m = mg.get("margin") if "error" not in mg else None
    try:
        curve = registered_curve_family(a.work, families)
    except ValueError:  # a malformed B1 record: margin() reported it, so no rung passes
        curve = None
    batches = network_batches(sc, families, curve)
    cover = coverage_check(sc, families, pools, rng)
    factor = cover["factor"]
    out = dict(stage="dev", rehearsal_relaxed=RELAXED, margin=mg, coverage=cover, pooling=judges_pool, families={}, winners={},
               network_batches={str(b): len(r) for b, r in sorted(batches.items())},
               curve_family_choice=curve_family_choice(sc, families, pools, mg.get("family")))
    for f in families:
        name, loads, rungs = f["name"], [load_of(v) for v in f["rungs"]], f["rungs"]
        fam = dict(mode=f["mode"], loads=loads, rungs=[], informative={})
        top = loads.index("0.2") if "0.2" in loads else None
        for judge in JUDGES:
            pool = pools[(name, judge)]
            if pool is None or top is None:
                fam["informative"][judge] = dict(informative=False, reason="no scores at the registered 0.2 load")
                continue
            pick = judge_at(sc, judge, name, loads, rungs, top, pool, "A", alpha, rng)
            rows = sc.rows(pick["model"], "A") if "model" in pick else None
            fam["informative"][judge] = control_judge(pick, rows, rungs[top], pool, rng)
        control = RELAXED or any(v.get("informative") for v in fam["informative"].values())
        gate = null_gate(a.work, f)
        statuses = []
        for i in range(len(loads)):
            js = {}
            for judge in JUDGES:
                pool = pools[(name, judge)]
                js[judge] = judge_at(sc, judge, name, loads, rungs, i, pool, "A", alpha, rng) if pool else \
                    dict(status="inconclusive", reason="no pooling (no scores)")
            status = decide(js, m or 0.0, factor)
            reasons = held_back(m, mg.get("error"), control, batches, gate) if status == "pass" else []
            if reasons:
                status = "inconclusive"
            statuses.append(status)
            fam["rungs"].append(dict(load=loads[i], variant=rungs[i], status=status, judges=js, reasons=reasons))
        last, add = bracket(loads, statuses)
        proposed = last
        if last is not None:
            bound = max(j.get("bound", 1.0) for j in fam["rungs"][last]["judges"].values())
            if reaches(bound, TOLERANCE - GUARD):  # 1.5 pp or more, inclusive (section 9.3; AUD-021-FUN003)
                proposed = last - 1 if last > 0 else None
        # Per judge (AUD-002-FUN007): a fall of a judge's excess from one rung to the next, with the
        # models involved (each rung's model is chosen on its own, so a change of model can cause it).
        violations = {}
        for judge in JUDGES:
            seq = [(r["load"], r["judges"][judge].get("excess"), r["judges"][judge].get("model")) for r in fam["rungs"]]
            for (l0, e0, m0), (l1, e1, m1) in zip(seq, seq[1:]):
                if e0 is not None and e1 is not None and e1 < e0 - 0.005:
                    violations.setdefault(judge, []).append(dict(load=l1, fall=e0 - e1, models=[m0, m1]))
        fam.update(positive_control=control, null_test=gate, last_passing=loads[last] if last is not None else None,
                   add_rungs=add, proposed=loads[proposed] if proposed is not None else None,
                   monotonicity_violations=violations,
                   chosen_models={r["load"]: {j: v.get("model") for j, v in r["judges"].items()} for r in fam["rungs"]})
        fam["power"] = power(fam, a.census, factor, cohort=sc.eligible, rerun=projection(f, None))
        out["families"][name] = fam
    for mode in sorted({f["mode"] for f in families}):
        best = None
        for f in families:
            fam = out["families"][f["name"]]
            if f["mode"] != mode or fam["proposed"] is None:
                continue
            i = fam["loads"].index(fam["proposed"])
            bound = max(j.get("upper", 1.0) for j in fam["rungs"][i]["judges"].values())
            key = (float(fam["proposed"]), -bound)
            if best is None or key > best[0]:
                best = (key, f["name"])
        out["winners"][str(mode)] = best[1] if best else None

    # Every band decided on its own gets its own development decision (protocol 9.3 and 8.1,
    # AUD-001-FUN017): the same frozen models and poolings, the band's half-A photos, its own rung
    # statuses, bracket, L*, winner and power.
    out["bands"] = bands
    out["band_results"] = {}
    for band in out["bands"]:
        res = dict(families={}, winners={})
        for f in families:
            name, loads, rungs = f["name"], [load_of(v) for v in f["rungs"]], f["rungs"]
            whole = out["families"][name]
            steps, statuses = [], []
            for i in range(len(loads)):
                js = {}
                for judge in JUDGES:
                    pool, model = pools[(name, judge)], whole["chosen_models"][loads[i]].get(judge)
                    js[judge] = judge_at(sc, judge, name, loads, rungs, i, pool, "A", alpha, rng, chosen=model, band=band) \
                        if pool and model else dict(status="inconclusive", reason="no model frozen")
                status = decide(js, m or 0.0, factor)
                reasons = (held_back(m, mg.get("error"), whole["positive_control"], batches, whole["null_test"])
                           if status == "pass" else [])
                if reasons:
                    status = "inconclusive"
                statuses.append(status)
                steps.append(dict(load=loads[i], variant=rungs[i], status=status, judges=js, reasons=reasons))
            last, add = bracket(loads, statuses)
            proposed = last
            if last is not None and reaches(max(j.get("bound", 1.0) for j in steps[last]["judges"].values()), TOLERANCE - GUARD):
                proposed = last - 1 if last > 0 else None
            bfam = dict(mode=f["mode"], loads=loads, rungs=steps, last_passing=loads[last] if last is not None else None,
                        proposed=loads[proposed] if proposed is not None else None, add_rungs=add)
            bfam["power"] = power(bfam, a.census, factor, band=band, cohort=sc.eligible, rerun=projection(f, band))
            res["families"][name] = bfam
        for mode in sorted({f["mode"] for f in families}):
            best = None
            for f in families:
                bfam = res["families"][f["name"]]
                if f["mode"] != mode or bfam["proposed"] is None:
                    continue
                i = bfam["loads"].index(bfam["proposed"])
                key = (float(bfam["proposed"]), -max(j.get("upper", 1.0) for j in bfam["rungs"][i]["judges"].values()))
                if best is None or key > best[0]:
                    best = (key, f["name"])
            res["winners"][str(mode)] = best[1] if best else None
        out["band_results"][band] = res
    return out


def separate_bands(sc):
    """Quality bands decided on their own: at least 30 devices and 1,000 test photos of the cohort
    (census counts, no scores)."""
    photos, devices = {}, {}
    for r in sc.eligible_photos("test").values():
        photos[r["band"]] = photos.get(r["band"], 0) + 1
        devices.setdefault(r["band"], set()).add(r["device"])
    return sorted(b for b in photos if photos[b] >= BAND_PHOTOS and len(devices[b]) >= BAND_DEVICES)


def confirmation(a, sc, families, dev, rng):
    if "error" in dev["margin"] or dev["margin"].get("margin") is None:
        sys.exit(f"no valid learning-curve margin in admit-dev.json ({dev['margin'].get('error')}): nothing can be confirmed")
    if dev["margin"].get("family") != registered_curve_family(a.work, families):
        sys.exit("confirmation requires the registered learning-curve family")
    m = dev["margin"]["margin"]
    factor = dev.get("coverage", {}).get("factor", 1.0)
    bands = dev.get("bands", [])
    k = len(bands)
    alpha = 0.05 / (k + 1) if k else 0.05  # the overall decision and every band decided on its own
    if bool(dev.get("rehearsal_relaxed")) != RELAXED:
        sys.exit("admit-dev.json and this run disagree on REHEARSAL_ADMIT_RELAXED: a rehearsal's analysis never "
                 "feeds a real confirmation, nor the reverse")
    out = dict(stage="confirm", rehearsal_relaxed=RELAXED, margin=m, coverage_factor=factor, decisions={})
    modes = sorted(dev["winners"])
    for mode in modes:
        # The overall decision with the overall winner; each separate band with its own winner, L* and
        # power from the development (AUD-001-FUN017).
        plans = [(None, dev["winners"][mode], dev["families"])]
        plans += [(b, dev["band_results"][b]["winners"].get(mode), dev["band_results"][b]["families"]) for b in bands]
        for band, winner, fams in plans:
            key = f"{mode}|{band or 'all bands'}"
            if winner is None:
                # A band decided on its own has its own decision (protocol 9.3): without a proposal no
                # load is confirmed for it. The overall rung is for the bands too small to be decided
                # separately, never for this one.
                out["decisions"][key] = dict(winner=None, admitted=None, note="nothing proposed on development"
                                             + ("" if band is None else ": no load is confirmed for this band, "
                                                "which is decided on its own and does not take the overall rung"))
                continue
            f = next(f for f in families if f["name"] == winner)
            fam, whole = fams[winner], dev["families"][winner]
            # The null test as it is now, and as the development read it (protocol 8.4, AUD-003).
            gate, recorded = null_gate(a.work, f), whole.get("null_test") or {}
            if not gate["passes"] or gate.get("sha256") != recorded.get("sha256"):
                reason = gate.get("reason") or "the judgement is not the one the development read"
                out["decisions"][key] = dict(winner=winner, admitted=None, null_test=gate,
                                             note="null test: " + reason + "; mode 2 is not confirmed")
                continue
            if not fam.get("power", {}).get("reached", False):
                # Section 9.3, power: without the target half-width the conclusion is "inconclusive",
                # not "admitted", unless the test cohort is first extended (an external source).
                out["decisions"][key] = dict(winner=winner, admitted=None, power=fam.get("power"),
                                             note="power target not reached on development: inconclusive")
                continue
            loads, rungs = fam["loads"], f["rungs"]
            top = loads.index(fam["proposed"])
            admitted, steps = None, []
            for i in range(top + 1):
                js = {}
                for judge in JUDGES:
                    pool = dev["pooling"][f"{winner}|{judge}"]["pool"]
                    model = whole["chosen_models"][loads[i]].get(judge)
                    if not pool or not model:
                        js[judge] = dict(status="inconclusive", reason="no model frozen on development")
                        continue
                    if not sc.rows(model, "test"):
                        js[judge] = dict(status="inconclusive", reason="no numeric test scores in verified receipts")
                        continue
                    js[judge] = judge_at(sc, judge, winner, loads, rungs, i, pool, "test", alpha, rng, chosen=model,
                                         band=band)
                status = decide(js, m, factor)
                steps.append(dict(load=loads[i], status=status, judges=js))
                if status != "pass":
                    break
                admitted = loads[i]
            out["decisions"][key] = dict(winner=winner, alpha=alpha, proposed=fam["proposed"], admitted=admitted,
                                         steps=steps)
    return out


# Beside an admission of the top rung (protocol section 2: a passing top rung leaves the upper endpoint open;
# AUD-021-DOC002).
OPEN_ENDPOINT = ("The top rung of the ladder is admitted: the upper endpoint is open, as no load above 0.2 bits "
                 "per non-zero AC was tested (protocol section 2).")


def open_endpoint(decision):
    """Whether a confirmation decision admits the top rung of the registered ladder."""
    from main_variants import LADDER

    admitted = decision.get("admitted")
    return admitted is not None and float(admitted) == LADDER[-1]


def markdown(res):
    lines = [f"# Admission, {res['stage']}", "",
             "Detectability estimates apply to the matched, successfully written, verified and scored JPEG pairs "
             "in each declared scope. The support counts include assigned photos without a matched score. "
             "The JSON reports a sensitivity upper bound that assigns the maximum excess to each missing pair.", ""]
    if res.get("rehearsal_relaxed"):
        lines += ["**REHEARSAL: every threshold was relaxed (REHEARSAL_ADMIT_RELAXED=1). These numbers mean nothing.**", ""]
    if res.get("nothing_to_confirm"):
        return "\n".join(lines + ["No development proposal qualified for confirmation.", ""])
    if res["stage"] == "dev":
        mg = res["margin"]
        cv = res["coverage"]
        ch = res.get("curve_family_choice") or {}
        lines += [f"Learning-curve margin: {json.dumps(mg)}", "",
                  f"The curve's family ({ch.get('curve_family')}) was {ch.get('rule', 'chosen on the GPU pod')}. Least caught on "
                  f"those windows: {ch.get('least_caught_on_windows')}; on whole photos of half A (cohort, frozen pooling, the same "
                  f"B1 models): {ch.get('least_caught_on_whole_photos')}. Per family, windows and whole photos: "
                  + ("; ".join(f"{n}: {json.dumps(v['windows'])} and {json.dumps(v['whole_photos'])}"
                               for n, v in (ch.get('families') or {}).items()) or "no mode-1 family") + "."
                  + ("" if ch.get("least_caught_on_whole_photos") in (None, ch.get("curve_family")) else
                     " WHOLE PHOTOS NAME ANOTHER FAMILY than the one the curve was measured on: the margin is that of "
                     f"{ch.get('curve_family')}; a curve on {ch.get('least_caught_on_whole_photos')} needs a decision of its own."), "",
                  f"Coverage of the upper bound on development data (double bootstrap, {cv['studies']} studies per cell): "
                  + (", ".join(f"{c['family']} {c['judge']} {c['load']}: {c['coverage']:.3f}" for c in cv["cells"]) or "no cells")
                  + f"; widening factor {cv['factor']:.3f}.", ""]
        for name, fam in res["families"].items():
            lines += [f"## {name} (mode {fam['mode']})", "",
                      f"Positive control caught by an informative judge: {fam['positive_control']}; "
                      f"last passing rung {fam['last_passing']}; proposed L* {fam['proposed']}; rungs to add "
                      f"{fam['add_rungs'] or 'none'}; monotonicity violations "
                      + ("; ".join(f"{j} at {', '.join(str(v['load']) for v in vs)}" for j, vs in fam['monotonicity_violations'].items()) or "none")
                      + ".", "",
                      "Null test: " + ("not needed (no hidden record)" if not fam["null_test"]["required"] else
                                                   "passed" + (" (REHEARSAL: relaxed)" if fam["null_test"].get("relaxed") else "")
                                                   if fam["null_test"]["passes"] else "NOT PASSED: " + fam["null_test"]["reason"]), "",
                      f"Power at {fam['power']['load']}: worst projected half-width on the test "
                      + (f"{fam['power']['worst_projected']:.4f}" if fam['power']['worst_projected'] is not None else "-")
                      + f" ({fam['power']['test_devices']} test devices; target {POWER_TARGET}): "
                      + ("reached" if fam['power']['reached'] else "NOT REACHED: extend the test cohort or the conclusion is inconclusive"), "",
                      "Per judge: E [U], FPR, status; then the photos with a clean and a stego score of those assigned.", "",
                      "| load | status | " + " | ".join(f"{j}: E [U], FPR" for j in JUDGES) + " |",
                      "| --- | --- | " + " | ".join("---" for _ in JUDGES) + " |"]
            for r in fam["rungs"]:
                cells = []
                for j in JUDGES:
                    x = r["judges"][j]
                    cells.append(f"{x['excess']:.4f} [{x['upper']:.4f}], {x['fpr']:.4f} ({x['status']}); "
                                 f"{x['support']['matched']} of {x['support']['eligible']}" if "excess" in x
                                 else x.get("reason", x.get("status", "-")))
                lines.append(f"| {r['load']} | {r['status']} | " + " | ".join(cells) + " |")
            lines.append("")
            held = [f"{r['load']}: {'; '.join(r['reasons'])}" for r in fam["rungs"] if r.get("reasons")]
            if held:
                lines += ["Held back although every judge passed: " + " / ".join(held) + ".", ""]
        lines += [f"Network batches (pairs per step: runs): {res.get('network_batches')}",
                  f"Winners on development (confirmed alone): {res['winners']}",
                  f"Bands decided on their own: {res['bands'] or 'none'}", ""]
    else:
        for key, d in res["decisions"].items():
            lines += [f"## Mode {key}: {d.get('winner')}, admitted {d.get('admitted')} (alpha {d.get('alpha')})", ""]
            if open_endpoint(d):
                lines += [OPEN_ENDPOINT, ""]
            if d.get("note"):
                lines += [d["note"], ""]
            for s in d.get("steps", []):
                lines.append(f"- {s['load']}: {s['status']}")
            lines.append("")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--stage", choices=("dev", "confirm"), required=True)
    ap.add_argument("--open-test", action="store_true")
    ap.add_argument("--census", default="")
    ap.add_argument("--seed", type=int, help="development bootstrap seed (default: 20261112)")
    a = ap.parse_args()
    a.census = a.census or os.path.join(a.work, "census.csv")
    if not os.path.samefile(a.census, os.path.join(a.work, "census.csv")):
        ap.error("analysis requires the work directory's census.csv")
    if a.stage == "dev":
        if a.seed is None:
            a.seed = 20261112
        rng = np.random.default_rng(a.seed)
        if os.path.exists(os.path.join(a.work, "test-opened")):
            ap.error("cannot change development after opening the test")
        inputs = seal.development_inputs(a.work)
        with open(os.path.join(a.work, "families.json")) as stream:
            families = json.load(stream)
        res = development(a, Scores(a.work, a.census), families, rng)
        if inputs != seal.development_inputs(a.work):
            sys.exit("development inputs changed during analysis; rerun on stable inputs")
        res.update(analysis_inputs=inputs, analysis_seed=a.seed)
    else:
        if not a.open_test:
            sys.exit("the confirmation opens the test once: add --open-test")
        dev_path = os.path.join(a.work, "admit-dev.json")
        if not os.path.exists(dev_path):
            sys.exit("no admit-dev.json: run --stage dev and record it first")
        # Everything read below is what the record froze (seal.py; AUD-003), whoever starts this.
        recorded = os.path.join(os.environ.get("VOLUME", "/workspace"), "RECORDED-dev")
        problems, sealed, plan = seal.check(a.work, recorded)
        if problems:
            sys.exit("the seal of the development analysis does not hold; nothing is confirmed:\n  " + "\n  ".join(problems))
        from confirmation import check_decision, receipts

        with open(dev_path) as stream:
            dev = json.load(stream)
        if a.seed is not None and a.seed != dev["analysis_seed"]:
            ap.error(f"confirmation requires the frozen analysis seed {dev['analysis_seed']}")
        rng = np.random.default_rng(dev["analysis_seed"])
        if os.path.exists(os.path.join(a.work, "confirm.decided")):
            check_decision(a.work)
            print("The confirmation of this seal is already decided.")
            return
        # Construct the cohort only after verifying the seal and test scoring receipts.
        if plan:
            seal.recorded_plan(a.work)
            with open(os.path.join(a.work, "families.json")) as stream:
                families = json.load(stream)

            try:
                frozen_scores = receipts(a.work, plan)
            except (OSError, ValueError, KeyError, TypeError) as error:
                sys.exit(f"confirmation score evidence is incomplete: {error}")
            res = confirmation(a, Scores(a.work, a.census), families, dev, rng)
            res["score_receipts"] = frozen_scores
        else:
            res = dict(stage="confirm", nothing_to_confirm=True, decisions={}, score_receipts={})
        res["seal"] = sealed  # the report uses a confirmation only with the seal it was made for (AUD-005-FUN001)
    name = "admit-dev" if a.stage == "dev" else "admit-confirm"
    # A development record is replaced only while the test is closed and the seal unrecorded, checked
    # under the lock the test's opening takes, just before the replacement (AUD-021-FUN006).
    with records_lock(a.work):
        if a.stage == "dev" and (frozen := development_frozen(a.work)):
            sys.exit(f"admit-dev.json is not replaced: {frozen}")
        # The JSON goes first and comes last: the stages take the analysis by it, so it stands only beside its
        # own Markdown (AUD-023-BLD003).
        if os.path.exists(earlier := os.path.join(a.work, name + ".json")):
            os.remove(earlier)
        for suffix, body in ((".md", markdown(res)), (".json", json.dumps(res, indent=1, default=float))):
            write_text(os.path.join(a.work, name + suffix), body)
    print(markdown(res))


if __name__ == "__main__":
    main()
