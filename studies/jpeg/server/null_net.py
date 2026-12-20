"""The convolutional part of mode 2's deniability null test (protocol 3.5, section 8.4).

Judge B1 of the mode-2 finalist, fine-tuned on "decoy with coin directions - the same decoy with the
hidden record" window pairs at load 0.02 (gpu_stage.sh, run B1-FAMILY-null; its epoch chosen on half
A), scores both files of every photo of halves A and B on the full grid (score_grid.py). The test reads
the admission's cohort, one photo per scene and half (base.representatives). Half A then
chooses the pooling (max, mean, top five), the orientation and the threshold that separate best (the
smallest folded error, so a reversed ordering counts as much as a forward one); half B, which chose
nothing, gives the result at that threshold: P_E = (false alarms on coin files + misses on hidden-record
files) / 2, folded as min(P_E, 1 - P_E), with a 95 % interval from a bootstrap over devices. The
criterion: the lower bound at least 0.45. A choice and a result on the same photos would pull P_E down
under the null and fail a correct implementation too often (as the classic detector's null test did on
500 photos, change 10 of version 3.4).

  python3 -I null_net.py --work /workspace/real-stego --family FAMILY [--scores scores/B1-FAMILY-null.jsonl]
Writes null-net-FAMILY.json; exit 0 when it passes, 1 when it fails, 2 when the pairs or devices are too
few, 3 when the evidence does not identify itself (a score that names no verified pair, scores of
another checkpoint, a family without a twin): an error of the evidence is not a failed test
(AUD-020-FUN015). The errors are counted exactly and folded exactly (base.folded, AUD-021-FUN002), and
admit.py recomputes the judgement with judgement() before it takes it (AUD-021-API002).
"""
import argparse
import os
import sys
from fractions import Fraction

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import bootstrap, folded, pe_auc, representatives  # noqa: E402
from logs import read_json, read_jsonl, score_rows, write_sealed_json  # noqa: E402

POOLS = ("max", "mean", "top5")
CRITERION = 0.45
MIN_PAIRS = 30  # scored photo pairs each half needs before the test says anything
# A rehearsal on a handful of photos has fewer. A judgement made with this setting says so, and
# admit.py takes it in a relaxed rehearsal only (REHEARSAL_ADMIT_RELAXED), never in a real analysis.
REHEARSAL_MIN_PAIRS = int(os.environ.get("REHEARSAL_NULL_MIN_PAIRS", "0"))
ROUNDS = 10000


class Insufficient(ValueError):
    """Too few pairs or devices for the test to say anything (exit 2)."""


class EvidenceError(ValueError):
    """The evidence does not identify itself (exit 3)."""


def classical_passes(row):
    """The classical null test at one load (written by screen.py, checked by admit.py): the lower bound of
    the classifier's folded error at least CRITERION, and the hidden directions' p at least 0.01."""
    ci = (row.get("classifier") or {}).get("folded_pe_ci")
    p = (row.get("hidden_directions") or {}).get("p")
    return bool(ci and ci[0] >= CRITERION and p is not None and p >= 0.01)


def rule_error(scores, labels, sign, t, exact=False):
    """P_E of the frozen rule "hidden record when sign * score >= t", counted exactly: a Fraction with
    `exact`, else the nearest float."""
    scores, labels = sign * np.asarray(scores, float), np.asarray(labels, bool)
    flagged = scores >= t
    if labels.all() or not labels.any():
        error = Fraction(1, 2)
    else:
        error = (Fraction(int((flagged & ~labels).sum()), int((~labels).sum()))
                 + Fraction(int((~flagged & labels).sum()), int(labels.sum()))) / 2
    return error if exact else float(error)


def best_rule(scores, labels):
    """(P_E, sign, t): of both orientations (AUD-002-FUN008), the rule "hidden record when
    sign * score >= t" that separates best, by the folded error min(P_E, 1 - P_E); ties never split.
    A reversed ordering is thus as strong a separation as a forward one."""
    best = None
    for sign in (1.0, -1.0):
        s, y = sign * np.asarray(scores, float), np.asarray(labels, float)
        unique, inverse = np.unique(s, return_inverse=True)
        pos_at = np.bincount(inverse, weights=y, minlength=unique.size)
        neg_at = np.bincount(inverse, weights=1 - y, minlength=unique.size)
        tp = np.concatenate([np.cumsum(pos_at[::-1])[::-1], [0.0]])
        fp = np.concatenate([np.cumsum(neg_at[::-1])[::-1], [0.0]])
        pe = (fp / neg_at.sum() + 1 - tp / pos_at.sum()) / 2
        k = int(np.argmin(pe))
        t = float(unique[k]) if k < unique.size else float("inf")
        if best is None or pe[k] < best[0]:
            best = (float(pe[k]), sign, t)
    return best


def pairs(rows, part, coin, twin):
    """Per photo of `part` with both files scored: (device, coin row, twin row)."""
    by = {}
    for r in rows:
        if r.get("part") == part and r["variant"] in (coin, twin):
            by.setdefault(r["path"], {})[r["variant"]] = r
    return [(v[coin]["device"], v[coin], v[twin]) for v in by.values() if coin in v and twin in v]


def sources_of(work, family, scores, census):
    from seal import digest_of

    run = f"B1-{family}-null"
    best = digest_of(os.path.join(work, "runs", run, "best.pt"))
    with open(scores + ".model") as marker:
        if marker.read().strip() != best:
            raise ValueError("null scores and checkpoint differ")
    return dict(scores=digest_of(scores), census=digest_of(census), checkpoint=best,
                recipe=digest_of(scores + ".recipe"), scenes=digest_of(os.path.join(work, "scenes.json")),
                writer=digest_of(os.path.join(work, "stego.jsonl")))


def judgement(work, family, twin, scores=None, census=None):
    """The null test's network judgement of `family` (its twin `twin`) from the bound scores: the record
    null-net-FAMILY.json holds, without writing it. Insufficient or EvidenceError when it cannot be made."""
    coin = twin[1:]  # main_variants.py names the twin "n" + its coin variant
    scores = scores or os.path.join(work, "scores", f"B1-{family}-null.jsonl")
    census = census or os.path.join(work, "census.csv")
    scenes = os.path.join(work, "scenes.json")
    writer = os.path.join(work, "stego.jsonl")
    try:
        sources = sources_of(work, family, scores, census)
    except (OSError, ValueError) as error:
        raise EvidenceError(f"the null scores cannot be bound to their checkpoint and inputs: {error}") from error
    rows = list(score_rows(scores))
    # The same cohort as the admission's (base.representatives): one photo per scene and half.
    cohort = representatives(census, scenes)
    receipts = {(r["path"], r["variant"]): r for r in read_jsonl(writer)
                if r.get("status") == "ok" and r.get("recovered") is True and r["variant"] in (coin, twin)}
    valid = set()
    for (path, variant), hidden in receipts.items():
        if variant != twin:
            continue
        plain = receipts.get((path, coin), {})
        if (plain.get("stats", {}).get("secret_bytes") == 0 and hidden["stats"]["secret_bytes"] > 0
                and plain.get("cover_sha256") == hidden["cover_sha256"]
                and plain.get("luma_sites_sha256") == hidden["luma_sites_sha256"]):
            valid.add(path)
    verified = []
    for row in rows:
        path, variant = row["path"], row["variant"]
        census_row = cohort.get(row["part"], {}).get(path)
        if path not in valid or variant not in (coin, twin) or census_row is None:
            continue
        if (row.get("input_sha256") != receipts[path, variant]["jpeg_sha256"]
                or row.get("device") != census_row["device"] or row.get("band") != census_row["band"]):
            raise EvidenceError(f"null score does not identify its verified pair: {path}")
        verified.append(row)
    rows = verified
    dev, held = pairs(rows, "A", coin, twin), pairs(rows, "B", coin, twin)
    least = REHEARSAL_MIN_PAIRS or MIN_PAIRS
    support = [(len(pairs), len(cohort.get(part, {})), len({p[0] for p in pairs}))
               for part, pairs in (("A", dev), ("B", held))]
    if any(n < least or (not REHEARSAL_MIN_PAIRS and (n < 0.95 * eligible or devices < 30))
           for n, eligible, devices in support):
        raise Insufficient(f"insufficient pair and device support (matched, eligible, devices): {support}")

    # Scores a broken network gave (NaN, infinite) are a failed null test, never a pass (AUD-009-FUN001).
    bad = [p for ps in (dev, held) for p in ps for r in p[1:3] for k in POOLS
           if not (isinstance(r.get(k), (int, float)) and np.isfinite(r[k]))]
    if bad:
        return dict(family=family, coin=coin, twin=twin, pairs_A=len(dev), pairs_B=len(held), devices_B=None,
                    pool=None, orientation=None, threshold=None, pe_A_chosen=None, pe_B=None, folded_B=None,
                    folded_B_95=None, auc_B=None, criterion=CRITERION, passes=False,
                    reason=f"{len(bad)} non-finite pooled scores: the network is broken")

    def arrays(ps, pool):
        scores = np.array([p[1][pool] for p in ps] + [p[2][pool] for p in ps])
        labels = np.array([0] * len(ps) + [1] * len(ps))
        devices = np.array([p[0] for p in ps] * 2)
        return scores, labels, devices

    # Half A chooses: the pooling and threshold that separate best (the adversary's best try).
    choice = None
    for pool in POOLS:
        pe, sign, t = best_rule(*arrays(dev, pool)[:2])
        if choice is None or pe < choice[1]:
            choice = (pool, pe, sign, t)
    pool, pe_a, sign, t = choice
    scores, labels, devices = arrays(held, pool)
    error = rule_error(scores, labels, sign, t, exact=True)
    low, high = bootstrap(lambda i: folded(rule_error(scores[i], labels[i], sign, t, exact=True)), devices,
                          rounds=ROUNDS, seed=29)
    _, auc = pe_auc(scores, labels)
    out = dict(family=family, coin=coin, twin=twin, pairs_A=len(dev), pairs_B=len(held),
               cohort_A=len(cohort.get("A", {})), cohort_B=len(cohort.get("B", {})),
               devices_A=support[0][2], devices_B=support[1][2], pool=pool, orientation=sign, threshold=t, pe_A_chosen=pe_a,
               pe_B=float(error), folded_B=folded(error), folded_B_95=[low, high], auc_B=auc, criterion=CRITERION,
               passes=bool(low >= CRITERION), sources=sources,
               paths_B=sorted(pair[1]["path"] for pair in held))
    if REHEARSAL_MIN_PAIRS:
        out["rehearsal_min_pairs"] = REHEARSAL_MIN_PAIRS
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--family", required=True)
    ap.add_argument("--scores", default="", help="default: WORK/scores/B1-FAMILY-null.jsonl")
    ap.add_argument("--census", default="", help="default: WORK/census.csv")
    a = ap.parse_args()
    # Exit 1 is a failed test and nothing else: evidence that cannot be read or bound, of any kind, is exit 3
    # (AUD-020-FUN015), and too few pairs exit 2.
    try:
        families = {f["name"]: f for f in read_json(os.path.join(a.work, "families.json"))}
        twin = (families.get(a.family) or {}).get("null_twin")
        if not twin:
            print(f"null_net: {a.family} has no null-test twin (not a mode-2 finalist)")
            sys.exit(3)
        out = judgement(a.work, a.family, twin, a.scores, a.census)
    except Insufficient as error:
        print(f"null_net: {error}")
        sys.exit(2)
    except Exception as error:  # noqa: BLE001 - anything but a judgement is no test result (AUD-020-FUN015)
        print(f"null_net: EVIDENCE ERROR, not a test result: {error!r}")
        sys.exit(3)
    try:
        write_sealed_json(a.work, os.path.join(a.work, f"null-net-{a.family}.json"), out, indent=1, allow_nan=False)
    except (SystemExit, Exception) as refused:  # noqa: BLE001 - a record not written is no test result either
        print(f"null_net: NOT RECORDED, not a test result: {refused!r}")
        sys.exit(3)
    if out.get("reason"):
        print(f"null_net: FAILS, {out['reason']}")
        sys.exit(1)
    print(f"null_net {a.family}: pooling {out['pool']} chosen on A (P_E {out['pe_A_chosen']:.3f}); on B {out['pairs_B']} "
          f"pairs from {out['devices_B']} devices: folded P_E {out['folded_B']:.3f} [{out['folded_B_95'][0]:.3f}, "
          f"{out['folded_B_95'][1]:.3f}], AUC {out['auc_B']:.3f}; {'passes' if out['passes'] else 'FAILS'} "
          f"(lower bound >= {CRITERION})")
    sys.exit(0 if out["passes"] else 1)


if __name__ == "__main__":
    main()
