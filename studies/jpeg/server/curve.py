"""The learning-curve margin on windows: a training-time diagnostic. The margin the admission uses is
computed by admit.py on whole photos of half A (full grid, the frozen pooling; protocol 3.4, 9.3,
AUD-001 FUN010); gpu_stage.sh still runs this one as soon as the curve's runs end, for an early look.

How much would an adversary with more data gain (protocol 3.3, section 9.3)?

Judge B of one finalist is trained on the first 2,500, 5,000 and all 10,000 photos of the common
training list (gpu_stage.sh: runs B<seed>-<family>[-<photos>]-<rung>), with two seeds, at the rungs
0.05 and 0.1. Each run scores the same pairs of half A (half_a_scores.npz), never the test. The measure
y(n) is the share of stego caught at 1 % false alarms (threshold from that run's clean half-A scores),
the mean over the two seeds and the two rungs.

- d = y(10,000) - y(5,000): the gain of one doubling.
- With sizes doubling, a power law y(n) = a - b n^-g fitted through the three points gives the ratio
  r = (y(10,000) - y(5,000)) / (y(5,000) - y(2,500)) = 2^-g; two more doublings, to 40,000 photos, add
  (y(10,000) - y(5,000)) (r + r^2). The diagnostic retains the same extrapolation for r >= 1. The admission uses its own whole-photo estimate described in section 9.3.
- The margin m is the larger of 2 max(d, 0) and that extrapolation (the law does not fit: 2 max(d, 0)).
  It is a product heuristic outside the 95 % statement.
- If d > 1 pp, a decision recorded before the test says whether the training list grows to 20,000 photos.
Writes WORK/curve.json; also the gain d with a 95 % interval from a bootstrap over devices.

  python3 -I curve.py --work /workspace/real-stego --family m1ju-grow1_loop8
"""
import argparse
import json
import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import at_resolution, bootstrap, over, threshold_at  # noqa: E402
from logs import write_sealed_json  # noqa: E402

SIZES = (2500, 5000, 10000)
RUNGS = ("0.05", "0.1")
SEEDS = ("B1", "B2")
FALSE_ALARM = 0.01
DECIDE_PP = 0.01  # a gain of more than 1 pp per doubling calls for that decision (20,000 photos?)


def run_name(work, seed, family, size, rung):
    numbered = f"{seed}-{family}-{size}-{rung}"
    if size != SIZES[-1] or os.path.isfile(os.path.join(work, "runs", numbered, "results.json")):
        return numbered
    return f"{seed}-{family}-{rung}"


def load(work, name, size):
    directory = os.path.join(work, "runs", name)
    with open(os.path.join(directory, "results.json")) as stream:
        result = json.load(stream)
    if not 0 < result["photos"]["train"] <= size:
        raise ValueError(f"{name} is not a run of at most {size} training photos")
    with np.load(os.path.join(directory, "half_a_scores.npz")) as z:
        return {k: (float(c), float(s), str(d)) for k, c, s, d in zip(z["key"], z["cover"], z["stego"], z["device"])}


def caught(cover, stego):
    return float((np.asarray(stego) > threshold_at(cover, FALSE_ALARM)).mean())


def margin_of(y):
    """The margin from y(2,500), y(5,000), y(10,000): (d, r, extrapolated gain or None, m)."""
    y1, y2, y3 = y
    d, back = at_resolution(y3 - y2), at_resolution(y2 - y1)
    gain, r = None, None
    if back > 0 and d > 0:
        r = d / back
        gain = d * (r + r * r)
    m = max(2 * max(d, 0.0), gain if gain is not None else 0.0)
    return d, r, gain, m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--family", required=True, help="the finalist whose judge B was trained at three sizes")
    a = ap.parse_args()
    runs = {(seed, size, rung): load(a.work, run_name(a.work, seed, a.family, size, rung), size)
            for seed in SEEDS for size in SIZES for rung in RUNGS}
    # The pairs every run scored, per rung (the half-A pairs are the same for every size and seed).
    keys = {rung: sorted(set.intersection(*(set(runs[(s, n, rung)]) for s in SEEDS for n in SIZES))) for rung in RUNGS}
    if not all(keys.values()):
        sys.exit("curve: the runs share no half-A pairs at some rung")

    def y_at(size, idx=None):
        values = []
        for rung in RUNGS:
            k = keys[rung] if idx is None else [keys[rung][i] for i in idx[rung]]
            for seed in SEEDS:
                r = runs[(seed, size, rung)]
                values.append(caught([r[x][0] for x in k], [r[x][1] for x in k]))
        return float(np.mean(values))

    y = [y_at(n) for n in SIZES]
    d, r, gain, m = margin_of(y)
    # The interval of d by a bootstrap over devices, the pairs of each rung resampled together.
    devices = {rung: np.array([runs[(SEEDS[0], SIZES[-1], rung)][k][2] for k in keys[rung]]) for rung in RUNGS}
    pairs = [(rung, i) for rung in RUNGS for i in range(len(keys[rung]))]
    groups = np.array([devices[rung][i] for rung, i in pairs])

    def d_of(sample):
        idx = {rung: [pairs[j][1] for j in sample if pairs[j][0] == rung] for rung in RUNGS}
        if not all(idx.values()):
            return 0.0
        return y_at(SIZES[-1], idx) - y_at(SIZES[1], idx)
    d_ci = bootstrap(d_of, groups, rounds=1000)
    out = dict(family=a.family, sizes=list(SIZES), caught_at_1pct=dict(zip(map(str, SIZES), y)),
               gain_per_doubling=d, gain_95=list(d_ci), ratio=r, exponent=(-np.log2(r) if r else None),
               extrapolated_gain_to_40000=gain, margin=m, decide_20000=bool(over(d, DECIDE_PP)),
               pairs={rung: len(keys[rung]) for rung in RUNGS},
               devices=len(set(groups)))
    write_sealed_json(a.work, os.path.join(a.work, "curve.json"), out, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
