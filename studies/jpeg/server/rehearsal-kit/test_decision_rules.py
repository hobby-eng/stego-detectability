"""Regressions for the registered decision rule (AUD-021-ARC001): the screening's finalists (protocol section
4.4), the split (5.3), the judges' schedule, model choice, informativeness and winner (8.1), the null tests
(8.4), pooling and threshold (9.2), and the admitted payload's bounds, tolerance, margin, coverage, power,
bracket, L* and confirmation (9.3). Every expected value is a known answer, worked out by hand, from a closed
form or from a published table, never taken from the code under test. Where admit.development or
admit.confirmation is driven, its statistics are fixed judge records and the rule itself runs as written.
Synthetic inputs."""
from contextlib import ExitStack
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server  # noqa: E402,F401

# What test_study_rules.py imports and runs; the helpers below stay here.
__all__ = ["ThresholdRuleTests", "RungRuleTests", "MarginRuleTests", "ProposalRuleTests", "ConfirmationRuleTests",
           "FinalistRuleTests", "NullRuleTests", "SplitAndScheduleRuleTests"]

SERVER = Path(__file__).resolve().parent.parent
LOADS = ("0.01", "0.02", "0.05", "0.1", "0.2")
JUDGES = ("B", "C", "D", "E")
POOLS = ("max", "mean", "top5")
OUTSIDE_CORRIDOR = "false alarms 0.0030 outside the corridor"


def rungs_of(name, loads=LOADS):
    return [f"{name}-{x}" for x in loads]


def record(upper, excess=0.0, reasons=(), **extra):
    """A judge's record at a rung as admit.judge_at returns it, the inputs of its bound fixed."""
    return dict(excess=excess, upper=upper, roc_excess=0.0, roc_upper=0.0, reasons=list(reasons), fpr=0.01,
                support=dict(matched=1, eligible=1), **extra)


def rows(part, scores, variant="original", devices=40, band="95-96"):
    """Score lines of `part` as score_grid.py writes them: photo i on device i % `devices`, every pooling
    holding the photo's score (or, for a dict, one score per pooling)."""
    return [dict(path=f"{part}/p{i:04d}.jpg", variant=variant, part=part, device=f"{part}{i % devices:02d}", band=band,
                 **(s if isinstance(s, dict) else dict.fromkeys(POOLS, s))) for i, s in enumerate(scores)]


class Scores:
    """admit.Scores on synthetic lines: each run's lines, the cohort (every photo they name) and run records."""

    def __init__(self, runs, results=None):
        self.runs, self.results, self.work, self.eligible = runs, results or {}, "", {}
        for lines in runs.values():
            for r in lines:
                self.eligible.setdefault(r["part"], {})[r["path"]] = dict(device=r["device"], band=r["band"])

    def rows(self, run, part):
        return None if run not in self.runs else [r for r in self.runs[run] if r["part"] == part]

    def eligible_photos(self, part, band=None):
        return {p: r for p, r in self.eligible.get(part, {}).items() if band is None or r["band"] == band}

    def result(self, run):
        return self.results.get(run, {})


def develop(families, judge, bands=(), cohort=None):
    """admit.development with its statistics fixed, as test_study_rules.py does: judge(family, judge, rung,
    band, alpha) gives a judge's record; the pooling, the margin (0), the coverage factor (1), the positive
    control and the null gate are fixed. decide, the bracket, the L* guard, the monotonicity report and the
    winners run as written, and so does power when the test cohort `cohort` is given. Returns the record and
    the judge_at calls as (family, judge, rung, part, alpha, band)."""
    import admit

    calls = []

    def judge_at(sc, j, name, loads, rungs, i, pool, part, alpha, rng, chosen=None, band=None):
        calls.append((name, j, i, part, alpha, band))
        return dict(judge(name, j, i, band, alpha), model=chosen or f"{j}-{name}-{loads[i]}")
    fixed = dict(separate_bands=dict(return_value=list(bands)), choose_pool=dict(return_value=("max", {})),
                 margin=dict(return_value=dict(family=families[0]["name"], margin=0.0)),
                 registered_curve_family=dict(return_value=families[0]["name"]),
                 coverage_check=dict(return_value=dict(factor=1.0, studies=0, cells=[])),
                 curve_family_choice=dict(return_value={}), judge_at=dict(side_effect=judge_at),
                 control_judge=dict(return_value=dict(informative=True)),
                 null_gate=dict(return_value=dict(required=False, passes=True)))
    if cohort is None:
        fixed["power"] = dict(return_value=dict(load=None, worst_projected=None, test_devices=0, reached=False))
    scores = SimpleNamespace(result=lambda run: {}, rows=lambda *a, **k: [{}], eligible=cohort, work="")
    with ExitStack() as stack:
        for name, how in fixed.items():
            stack.enter_context(patch.object(admit, name, **how))
        out = admit.development(SimpleNamespace(work="", census=""), scores, families, np.random.default_rng(1))
    return out, calls


class ThresholdRuleTests(unittest.TestCase):
    """Sections 9.2 and 9.3: the threshold on half B's clean scores, and the bounds of E = TPR - FPR."""

    def test_the_threshold_is_the_floor_001n_plus_first_largest_clean_score(self):
        """Section 9.2: the (floor(0.01 n) + 1)-th largest clean score, and only scores strictly above it are
        flagged. Of the scores 1, 2, ..., n the k-th largest is n + 1 - k: ranks 1, 2 and 11 for n = 99, 100
        and 1,000."""
        from base import threshold_at

        for n, expected in ((99, 99.0), (100, 99.0), (1000, 990.0)):
            with self.subTest(n=n):
                self.assertEqual(threshold_at(np.arange(1.0, n + 1), 0.01), expected)
        self.assertEqual(threshold_at(np.random.default_rng(5).permutation(np.arange(1.0, 1001)), 0.01), 990.0)
        # Ties lower the false alarms: the second largest of 1, ..., 97, 100, 100, 100 is 100, and none lies above.
        self.assertEqual(threshold_at(np.r_[np.arange(1.0, 98), [100.0] * 3], 0.01), 100.0)

    def test_the_average_bounds_are_mattner_tasto_cells_and_clopper_pearson_elsewhere(self):
        """Section 9.3, the exact bound for unequal probabilities: alpha / n at k = 1 (lower) and 1 - alpha / n
        at k = n - 1 (upper), Mattner and Tasto (arXiv:1403.0229); 0 and 1 at k = 0 and k = n; elsewhere
        Clopper-Pearson, here the published 95 % exact intervals of 0, 5 and 10 events in 10 trials:
        (0, 0.3085), (0.1871, 0.8129) and (0.6915, 1)."""
        from admit import average_bound

        self.assertAlmostEqual(average_bound(1, 10, 0.025, upper=False), 0.0025, places=15)
        self.assertAlmostEqual(average_bound(9, 10, 0.025), 0.9975, places=15)
        self.assertAlmostEqual(average_bound(1, 1000, 0.025, upper=False), 0.000025, places=15)
        self.assertAlmostEqual(average_bound(999, 1000, 0.025), 0.999975, places=15)
        self.assertEqual((average_bound(0, 10, 0.025, upper=False), average_bound(10, 10, 0.025)), (0.0, 1.0))
        for k, upper, expected in ((0, True, 0.3085), (5, True, 0.8129), (5, False, 0.1871), (10, False, 0.6915)):
            with self.subTest(k=k, upper=upper):
                self.assertAlmostEqual(average_bound(k, 10, 0.025, upper=upper), expected, places=4)
        for k, n, alpha in ((-1, 10, 0.05), (11, 10, 0.05), (0, 0, 0.05), (5, 10, 0.3)):
            with self.subTest(k=k, n=n, alpha=alpha), self.assertRaises(ValueError):
                average_bound(k, n, alpha)

    def test_the_exact_bound_takes_half_the_alpha_for_each_rate(self):
        """Section 9.3: the upper bound of TPR at half the allocated alpha minus the lower bound of FPR at half
        that alpha."""
        from admit import exact_bound

        self.assertAlmostEqual(exact_bound(9, 10, 1, 10, 0.05), 0.9975 - 0.0025, places=12)
        self.assertAlmostEqual(exact_bound(5, 10, 5, 10, 0.05), 0.8129 - 0.1871, places=4)
        self.assertAlmostEqual(exact_bound(0, 1000, 0, 1000, 0.05), 0.003682084, places=9)  # 1 - 0.025^(1/1000)

    def test_a_seeded_excess_meets_its_closed_form_bounds(self):
        """Section 9.3 on 40 devices of 25 photos (half A) and 40 devices of 25 clean photos (half B), each
        device scoring 0, 0.04, ..., 0.96: B's threshold is its 11th largest score, 0.96, and a score equal to
        it is not flagged. The stego scores are the clean ones with 0.96 lowered to 0.5, so no photo is
        flagged: E = 0, and U is the exact bound for 0 of 1,000 stego photos at alpha / 2, 1 - 0.025^(1/1000)
        = 0.003682084, above the bootstrap's 0. The ROC guard at exactly 1 % (a quarter of the 40 ties at
        0.96) has FPR 0.01 and TPR 0; its bound is that of 0 of 1,000 at alpha, 1 - 0.05^(1/1000) =
        0.0029912495, minus 0.01. Every device holds the same scores, so every bootstrap round gives these
        values, whatever the seed."""
        from admit import excess

        steps = [k / 25 for k in range(25)]
        cov = [(s, f"a{d:02d}", f"A/{d}-{k}") for d in range(40) for k, s in enumerate(steps)]
        st = [(0.5 if s == steps[-1] else s, d, p) for s, d, p in cov]
        bcov = [(s, f"b{d:02d}") for d in range(40) for s in steps]
        expected = dict(threshold=0.96, tpr=0.0, fpr=0.0, excess=0.0, upper=0.003682084, upper_bootstrap=0.0,
                        upper_exact=0.003682084, half_width=0.003682084, roc_tpr=0.0, roc_fpr=0.01, roc_excess=-0.01,
                        roc_upper=0.0029912495 - 0.01, roc_upper_bootstrap=-0.01, roc_upper_exact=0.0029912495 - 0.01)
        for seed in (20261112, 7):
            out = excess(cov, st, bcov, 0.05, np.random.default_rng(seed))
            for key, value in expected.items():
                with self.subTest(seed=seed, key=key):
                    self.assertAlmostEqual(out[key], value, places=9)
            self.assertEqual((out["stego_photos"], out["clean_photos"], out["devices"], out["b_photos"],
                              out["b_devices"], out["alpha"]), (1000, 1000, 40, 1000, 40, 0.05))


class RungRuleTests(unittest.TestCase):
    """Sections 8.1, 9.2 and 9.3: what decides one rung."""

    @staticmethod
    def judge(upper, excess=0.002, roc_upper=0.0, reasons=()):
        return dict(excess=excess, upper=upper, roc_excess=0.0, roc_upper=roc_upper, reasons=list(reasons))

    def test_a_rung_passes_while_every_bound_plus_the_margin_is_at_most_two_points(self):
        """Section 9.3: the larger of a judge's two bounds plus the margin, compared with 2 pp; every judge
        must pass; an excess fails even outside the corridor, and a passing bound with a calibration reason
        is inconclusive."""
        from admit import decide

        for upper, m, expected in ((0.01, 0.0, "pass"), (0.02, 0.0, "pass"), (0.015, 0.005, "pass"),
                                   (0.015, 0.0051, "fail"), (0.0201, 0.0, "fail"), (0.021, 0.0, "fail"),
                                   (0.029, 0.0, "fail")):
            with self.subTest(upper=upper, margin=m):
                self.assertEqual(decide({"B": self.judge(upper)}, m), expected)
        self.assertEqual(decide({"B": self.judge(0.001, roc_upper=0.021)}, 0.0), "fail")
        self.assertEqual(decide({"B": self.judge(0.015, reasons=[OUTSIDE_CORRIDOR])}, 0.0), "inconclusive")
        self.assertEqual(decide({"B": self.judge(0.025, reasons=[OUTSIDE_CORRIDOR])}, 0.0), "fail")
        missing = dict(status="inconclusive", reason="no scores")
        self.assertEqual(decide({"B": self.judge(0.01), "C": self.judge(0.021)}, 0.0), "fail")
        self.assertEqual(decide({"B": self.judge(0.01), "C": dict(missing)}, 0.0), "inconclusive")
        self.assertEqual(decide({"B": self.judge(0.021), "C": dict(missing)}, 0.0), "fail")

    def test_a_widened_bound_is_e_plus_the_factor_times_u_minus_e(self):
        """Section 9.3: U' = E + f (U - E), U itself at f = 1: 0.004 + 1.25 x 0.012 = 0.019 passes,
        0.004 + 1.25 x 0.014 = 0.0215 fails."""
        from admit import decide, widened

        self.assertEqual(widened(0.004, 0.016, 1.0), 0.016)
        self.assertAlmostEqual(widened(0.004, 0.016, 1.25), 0.019, places=15)
        self.assertEqual(decide({"B": self.judge(0.016, excess=0.004)}, 0.0, 1.25), "pass")
        self.assertEqual(decide({"B": self.judge(0.018, excess=0.004)}, 0.0, 1.25), "fail")
        self.assertEqual(decide({"B": self.judge(0.018, excess=0.004)}, 0.0, 1.0), "pass")

    def test_coverage_below_95_percent_widens_bounds_by_the_largest_factor_a_cell_needs(self):
        """Section 9.3: where the double bootstrap covers the truth in fewer than 95 % of the studies, every
        bound is widened by f, the 95th percentile over a cell's studies of (truth - E) / (U - E), never below
        1, the largest over the cells. Each study's bound is a fixed record (E = 0 and U as listed, the truth
        0.01): judge B covers 0.90 (ratios 0.5, and 1.25 where U = 0.008 misses: f = 1.25), C exactly 0.95
        (ratios 1 and 10: f = 1 + 0.05 x 9 = 1.45, not taken), D 0.60 (ratios 0.5 and 1.4: f = 1.4); E, whose
        excess is 0.5, is not checked. So f = 1.4."""
        import admit

        n = admit.COVERAGE_STUDIES
        self.assertEqual(n % 20, 0, "the fixture splits the studies in twentieths")
        bounds = {"B": [0.02] * (18 * n // 20) + [0.008] * (2 * n // 20),
                  "C": [0.01] * (19 * n // 20) + [0.001] * (n // 20),
                  "D": [0.02] * (12 * n // 20) + [0.01 / 1.4] * (8 * n // 20)}
        studies = iter([dict(excess=0.0, upper=u) for judge in ("B", "C", "D") for u in bounds[judge]])
        cell = ([(0.1, "d1", "p1"), (0.2, "d2", "p2")], [(0.3, "d1", "p1"), (0.4, "d2", "p2")],
                [(0.1, "b1"), (0.2, "b2")], {})

        def pick(sc, judge, *args, **kwargs):
            return dict(model=f"{judge}-f-0.05", excess=0.5 if judge == "E" else 0.01)
        with patch.object(admit, "judge_at", side_effect=pick), patch.object(admit, "judge_data", return_value=cell), \
                patch.object(admit, "excess", side_effect=lambda *a, **k: next(studies)):
            out = admit.coverage_check(SimpleNamespace(), [dict(name="f", rungs=["f-0.05"])],
                                       {("f", j): "max" for j in JUDGES}, np.random.default_rng(1))
        self.assertIsNone(next(studies, None), "every study's record is read")
        self.assertAlmostEqual(out["factor"], 1.4, places=9)
        cells = {c["judge"]: c for c in out["cells"]}
        self.assertEqual(sorted(cells), ["B", "C", "D"])
        for judge, coverage, factor in (("B", 0.9, 1.25), ("C", 0.95, 1.45), ("D", 0.6, 1.4)):
            with self.subTest(judge=judge):
                self.assertEqual((cells[judge]["coverage"], cells[judge]["studies"]), (coverage, n))
                self.assertAlmostEqual(cells[judge]["factor_needed"], factor, places=9)

    def test_power_needs_every_judges_projected_half_width_at_most_one_point(self):
        """Section 9.3: the half-width of E's interval at the proposed rung, times the coverage factor,
        projected to the test by the square root of the ratio of device counts (the band's own, for a band
        decided on its own), at most 1 pp for every judge. 40 devices on A, 160 on the test (40 of them in
        band 95-96): sqrt(40 / 160) = 0.5."""
        from admit import power

        cohort = {"test": {f"T/p{i:03d}.jpg": dict(device=f"t{i % 160:03d}", band="95-96" if i % 160 < 40 else "97-98")
                           for i in range(320)}}

        def fam(widths, proposed="0.05", last="0.1"):
            judges = {j: dict(half_width=w, devices=40) for j, w in zip(JUDGES, widths)}
            at = proposed or last or LOADS[0]
            return dict(proposed=proposed, last_passing=last, loads=list(LOADS),
                        rungs=[dict(load=x, judges=judges if x == at else {}) for x in LOADS])
        for widths, factor, band, worst, devices, reached in (
                ((0.02, 0.01, 0.01, 0.01), 1.0, None, 0.01, 160, True),
                ((0.021, 0.01, 0.01, 0.01), 1.0, None, 0.0105, 160, False),
                ((0.012,) * 4, 1.5, None, 0.009, 160, True),
                ((0.014,) * 4, 1.5, None, 0.0105, 160, False),
                ((0.01,) * 4, 1.0, "95-96", 0.01, 40, True),
                ((0.0101,) * 4, 1.0, "95-96", 0.0101, 40, False),
                ((0.01,) * 3, 1.0, None, 0.005, 160, False)):  # judge E has no projection
            out = power(fam(widths), "", factor, band=band, cohort=cohort)
            with self.subTest(widths=widths, factor=factor, band=band):
                self.assertAlmostEqual(out["worst_projected"], worst, places=12)
                self.assertEqual((out["load"], out["test_devices"], out["reached"]), ("0.05", devices, reached))
        self.assertEqual(power(fam((0.01,) * 4, proposed=None), "", 1.0, cohort=cohort)["load"], "0.1")
        self.assertEqual(power(fam((0.01,) * 4, proposed=None, last=None), "", 1.0, cohort=cohort)["load"], "0.01")

    def test_false_alarms_outside_05_to_2_percent_hold_a_passing_rung_back(self):
        """Section 9.3: the clean photos' FPR at B's threshold must lie in the 0.5-2 % corridor, ends
        included. Half B's 1,000 clean photos on 40 devices score 0, 0.04, ..., 0.96 on every device
        (threshold 0.96); half A's are the same with `raised` of them at 0.99, and the stego equal to the
        clean, so that FPR = raised / 1,000 and E = 0."""
        from admit import decide, judge_at

        steps = [(i // 40) / 25 for i in range(1000)]
        for raised, outside in ((3, True), (5, False), (20, False), (21, True)):
            clean = [0.99 if 960 <= i < 960 + raised else s for i, s in enumerate(steps)]
            sc = Scores({"D-f-0.05": rows("A", clean) + rows("A", clean, "f-0.05") + rows("B", steps)})
            out = judge_at(sc, "D", "f", list(LOADS), rungs_of("f"), 2, "max", "A", 0.05, np.random.default_rng(3))
            with self.subTest(raised=raised):
                self.assertEqual((out["threshold"], out["fpr"], out["excess"]), (0.96, raised / 1000, 0.0))
                self.assertEqual(out["reasons"], [f"false alarms {raised / 1000:.4f} outside the corridor"] if outside else [])
                # With 3 or 5 false alarms the bound is about 1 pp, so the reason alone decides the rung.
                if raised in (3, 5):
                    self.assertEqual(decide({"D": out}, 0.0), "inconclusive" if outside else "pass")

    def test_each_rung_takes_the_strongest_model_on_half_a_among_its_own_and_its_neighbours(self):
        """Section 8.1: judge B's model for rung 0.05 is chosen among both seeds' fine-tunes on 0.02, 0.05 and
        0.1 by the share of the rung's stego caught at 1 % false alarms on half A (clean scores 0, 0.01, ...,
        0.99: threshold 0.98; a stego score of 0.995 is caught, 0.5 is not), and the choice is then frozen."""
        from admit import judge_at

        caught = {"B1-f-0.02": 10, "B1-f-0.05": 20, "B1-f-0.1": 30, "B2-f-0.02": 40, "B2-f-0.05": 25, "B2-f-0.1": 5,
                  "B1-f-0.01": 90, "B2-f-0.2": 80}  # 0.01 and 0.2 are not neighbours of 0.05
        clean = [i / 100 for i in range(100)]
        sc = Scores({run: rows("A", clean) + rows("A", [0.995] * k + [0.5] * (100 - k), "f-0.05")
                     for run, k in caught.items()})
        out = judge_at(sc, "B", "f", list(LOADS), rungs_of("f"), 2, "max", "A", 0.05, np.random.default_rng(3))
        self.assertEqual((out["model"], out["caught_on_a"]), ("B2-f-0.02", 0.4))
        out = judge_at(sc, "B", "f", list(LOADS), rungs_of("f"), 2, "max", "A", 0.05, np.random.default_rng(3),
                       chosen="B1-f-0.1")
        self.assertEqual((out["model"], out["caught_on_a"]), ("B1-f-0.1", 0.3))

    def test_the_pooling_catches_most_on_half_a_and_a_tie_goes_to_the_lower_p_e(self):
        """Section 9.2: the pooling with the largest share caught at 1 % false alarms on half A, mean over the
        rungs 0.05 and 0.1 (clean scores 0, 0.01, ..., 0.99: threshold 0.98), ties by the lower mean P_E."""
        from admit import choose_pool

        clean = [i / 100 for i in range(100)]

        def scores(caught, missed):
            stego = [{pool: 0.995 if i < caught[pool] else missed[pool] for pool in POOLS} for i in range(100)]
            return Scores({f"D-f-{load}": rows("A", clean) + rows("A", stego, f"f-{load}") for load in ("0.05", "0.1")})
        pool, table = choose_pool(scores(dict(max=30, mean=50, top5=40), dict.fromkeys(POOLS, 0.5)), "D", "f",
                                  list(LOADS), rungs_of("f"))
        self.assertEqual(pool, "mean")
        self.assertEqual({p: v["caught"] for p, v in table.items()}, dict(max=0.3, mean=0.5, top5=0.4))
        # max and top5 catch half each. max's misses score -1: P_E = (0 + 0.5) / 2 = 0.25 at 0.995; top5's
        # score 0.975, just under the threshold: P_E = (2 % false alarms + 0) / 2 = 0.01 at 0.975.
        pool, table = choose_pool(scores(dict(max=50, mean=30, top5=50), dict(max=-1.0, mean=0.5, top5=0.975)), "D", "f",
                                  list(LOADS), rungs_of("f"))
        self.assertEqual(pool, "top5")
        self.assertEqual((table["max"]["caught"], table["top5"]["caught"]), (0.5, 0.5))
        self.assertAlmostEqual(table["max"]["pe"], 0.25, places=12)
        self.assertAlmostEqual(table["top5"]["pe"], 0.01, places=12)

    def test_a_judge_is_informative_from_half_of_the_stego_caught_at_one_percent(self):
        """Section 8.1 at load 0.2 on half A: at least 50 % caught at 1 % false alarms, AUC >= 0.75 and the
        upper bound of P_E's 95 % interval below 0.45. Forty devices hold the same ten photos, clean 0, 0.1,
        ..., 0.9 (the threshold is the fifth largest of 400 clean scores, 0.9), so that every bootstrap round
        gives the whole sample's P_E. Three stego photos of ten at 0.95 and seven at 0.85: TPR 0.3, AUC
        0.3 + 0.7 x 0.9 = 0.93, P_E 0.05 (at 0.85: 10 % false alarms, no miss)."""
        from admit import informative

        def scored(stego):
            out = []
            for d in range(40):
                for k in range(10):
                    path = f"A/d{d:02d}-{k}.jpg"
                    out += [dict(path=path, variant="original", device=f"d{d:02d}", max=k / 10),
                            dict(path=path, variant="f-0.2", device=f"d{d:02d}", max=stego[k])]
            return out
        for stego, tpr1, auc, pe, expected in (([0.95] * 3 + [0.85] * 7, 0.3, 0.93, 0.05, False),
                                               ([0.95] * 5 + [0.85] * 5, 0.5, 0.95, 0.05, True),
                                               ([0.95] * 5 + [-1.0] * 5, 0.5, 0.5, 0.25, False)):
            out = informative(scored(stego), "f-0.2", "max", np.random.default_rng(3))
            with self.subTest(tpr1=tpr1, auc=auc):
                self.assertEqual(out["tpr1"], tpr1)
                self.assertAlmostEqual(out["auc"], auc, places=12)
                self.assertAlmostEqual(out["pe"], pe, places=12)
                self.assertAlmostEqual(out["pe_upper"], pe, places=12)
                self.assertIs(out["informative"], expected)


class MarginRuleTests(unittest.TestCase):
    """Section 9.3: the heuristic margin m from the learning curve on whole photos of half A."""

    def margin(self, caught):
        """admit.margin on the twelve curve runs, each catching caught[size] of 100 half-A photos at 1 % false
        alarms, for both seeds and both rungs: the clean scores 0, 0.01, ..., 0.99 put the threshold at 0.98,
        and a stego score of 0.995 is caught, 0.5 is not."""
        import admit

        name = "m1ju-full"
        clean = [i / 100 for i in range(100)]
        sizes = {"2500": 2500, "5000": 5000}

        def size_of(run):
            return sizes.get(run.split("-")[-2], 10000)  # B1-m1ju-full-0.05 is the full 10,000-photo run

        def lines(run, part):
            k = round(100 * caught[size_of(run)])
            return rows("A", clean) + rows("A", [0.995] * k + [0.5] * (100 - k), f"{name}-{run.rsplit('-', 1)[1]}")

        def result(run):
            seed, size, load = run.split("-")[0], size_of(run), run.rsplit("-", 1)[1]
            return dict(stopped="converged", plateau_reached=True,
                        photos=dict(train=size, train_ids=hashlib.sha256(str(size).encode()).hexdigest()),
                        args=dict(variants=f"{name}-{load}", seed=int(seed[1:]),
                                  train_photos=0 if run == f"{seed}-{name}-{load}" else size))
        with TemporaryDirectory() as work:
            (Path(work) / "curve.json").write_text(json.dumps(dict(family=name)))
            (Path(work) / "scores").mkdir()
            (Path(work) / "scores" / f"B1-{name}-2500-0.05.jsonl").write_text("")
            sc = SimpleNamespace(work=work, rows=lines, result=result,
                                 eligible_photos=lambda part, band=None: {f"A/p{i:04d}.jpg": {} for i in range(100)})
            with patch.object(admit, "registered_curve_family", return_value=name):
                out = admit.margin(sc, [dict(name=name, mode=1, rungs=rungs_of(name))], {(name, "B"): "max"})
        self.assertNotIn("error", out)
        self.assertEqual((out["photos"], out["eligible_photos"]), (100, 100))
        return out

    def test_each_branch_of_the_margin(self):
        """m = 2 max(d, 0) while the gains diminish (r < 1); d (r + r^2) when they do not (r >= 1); 0 without a
        gain from 5,000 to 10,000; 2d when 2,500 to 5,000 gained nothing (the shape is unclear). A gain of
        more than 1 pp calls for the decision on 20,000 photos; exactly 1 pp does not."""
        for caught, gain, ratio, m, note, decide in (
                ((0.30, 0.34, 0.36), 0.02, 0.5, 0.04, "gains diminish", True),
                ((0.30, 0.32, 0.36), 0.04, 2.0, 0.24, "gains do not diminish", True),
                ((0.30, 0.32, 0.34), 0.02, 1.0, 0.04, "gains do not diminish", True),
                ((0.30, 0.31, 0.32), 0.01, 1.0, 0.02, "gains do not diminish", False),
                ((0.30, 0.32, 0.31), -0.01, None, 0.0, "no gain from 5,000 to 10,000", False),
                ((0.32, 0.30, 0.34), 0.04, None, 0.08, "no gain from 2,500 to 5,000: the shape is unclear", True)):
            out = self.margin(dict(zip((2500, 5000, 10000), caught)))
            with self.subTest(caught=caught):
                self.assertEqual(list(out["caught"]), ["2500", "5000", "10000"])
                for value, expected in zip(out["caught"].values(), caught):
                    self.assertAlmostEqual(value, expected, places=12)
                self.assertAlmostEqual(out["gain"], gain, places=12)
                if ratio is None:
                    self.assertIsNone(out["ratio"])
                else:
                    self.assertAlmostEqual(out["ratio"], ratio, places=12)
                self.assertAlmostEqual(out["margin"], m, places=12)
                self.assertEqual((out["note"], out["decide_20000"]), (note, decide))


class ProposalRuleTests(unittest.TestCase):
    """Sections 8.1 and 9.3 on development: the bracket, L*, the winners, the monotonicity report, the
    bands decided on their own and the power projection."""

    def test_a_cell_that_can_get_no_more_scores_is_final(self):
        """Section 9.3 (AUD-020-FUN003): a judge's cell keeps a bracket open only while scores are to come. A
        cell of a rung that was scored, none of whose eligible photos has both scores, is final, and so is a
        cell without eligible photos; a rung not scored yet is not."""
        from admit import judge_at

        clean = [i / 100 for i in range(100)]
        scored = Scores({"D-f-0.05": rows("A", clean) + rows("A", [0.995] * 100, "f-0.05") + rows("B", clean)})
        scored.eligible["A"]["A/never-scored.jpg"] = dict(device="A99", band="99-100")
        for band in ("99-100", "90-94"):  # eligible but unscored; no eligible photo at all
            out = judge_at(scored, "D", "f", list(LOADS), rungs_of("f"), 2, "max", "A", 0.05, np.random.default_rng(3),
                           band=band)
            with self.subTest(band=band):
                self.assertEqual((out["status"], out.get("final")), ("inconclusive", True))
        waiting = Scores({"D-f-0.05": rows("A", clean) + rows("B", clean)})
        out = judge_at(waiting, "D", "f", list(LOADS), rungs_of("f"), 2, "max", "A", 0.05, np.random.default_rng(3))
        self.assertEqual(out["status"], "inconclusive")
        self.assertFalse(out.get("final"))

    def test_the_bracket_adds_the_registered_subdivisions_after_the_passing_prefix(self):
        """Section 9.3: between the last rung of the passing prefix and the first rung that does not pass, the
        geometric mean (three significant figures); two points on a log scale when the ends differ more than
        four times; nothing in an interval that already holds a tested intermediate rung."""
        from main_variants import bracket, subdivide

        P, I, F = "pass", "inconclusive", "fail"
        for statuses, expected in (((P, F, F, F, F), (0, [0.0141])),  # sqrt(0.01 x 0.02) = 0.014142
                                   ((P, P, I, F, F), (1, [0.0316])),  # sqrt(0.02 x 0.05) = 0.031623
                                   ((P, P, P, F, P), (2, [0.0707])),  # sqrt(0.05 x 0.1) = 0.070711
                                   ((P, P, P, P, F), (3, [0.141])),  # sqrt(0.1 x 0.2) = 0.141421
                                   ((P, P, P, P, P), (4, [])), ((F, P, P, P, P), (None, [])), ((I, P, P, P, P), (None, []))):
            with self.subTest(statuses=statuses):
                self.assertEqual(bracket(list(LOADS), list(statuses)), expected)
        self.assertEqual(bracket(["0.01", "0.02", "0.0316", "0.05"], [P, P, P, F]), (2, []))
        self.assertEqual(subdivide(0.01, 0.05), [0.0171, 0.0292])  # 0.01 x 5^(1/3) = 0.017100, 0.01 x 5^(2/3) = 0.029240

    def test_l_star_moves_one_rung_down_within_half_a_point_of_the_tolerance(self):
        """Section 9.3: L* is the last rung of the passing prefix, one rung lower when its bound is within 0.5 pp
        of the 2 pp tolerance (1.5 pp included), overall and in a band decided on its own, each on its own
        bound; at the bottom rung the guard leaves nothing to propose."""
        name = "m1ju-full"

        def proposed(overall, band):
            def judge(_, j, i, scope, alpha):
                return record((band if scope else overall) if i == 4 else 0.001)
            out, _ = develop([dict(name=name, mode=1, rungs=rungs_of(name))], judge, bands=["95-96"])
            return out["families"][name]["proposed"], out["band_results"]["95-96"]["families"][name]["proposed"]
        for overall, band, expected in ((0.015, 0.015, ("0.1", "0.1")), (0.0149, 0.0149, ("0.2", "0.2")),
                                        (0.0175, 0.0149, ("0.1", "0.2")), (0.0149, 0.0175, ("0.2", "0.1")),
                                        (0.02, 0.02, ("0.1", "0.1"))):
            with self.subTest(overall=overall, band=band):
                self.assertEqual(proposed(overall, band), expected)
        out, _ = develop([dict(name=name, mode=1, rungs=rungs_of(name))],
                         lambda _, j, i, scope, alpha: record(0.016 if i == 0 else 0.03))
        self.assertEqual((out["families"][name]["last_passing"], out["families"][name]["proposed"]), ("0.01", None))

    def test_the_winner_of_a_mode_has_the_largest_l_star_and_a_tie_goes_to_the_lower_bound(self):
        """Section 8.1: of a mode's finalists, the one with the largest proposed L* on half A wins, in every band
        decided on its own too; at an equal L* the lower upper bound U at L* wins."""
        def judge_of(plan):
            def judge(name, j, i, scope, alpha):
                last, upper = plan[name]
                return record(0.03 if i > last else upper if i == last else 0.001)
            return judge
        plan = {"m1ju-a": (3, 0.01), "m1ju-b": (2, 0.01), "m2ju-c": (1, 0.01)}
        out, _ = develop([dict(name=n, mode=int(n[1]), rungs=rungs_of(n)) for n in plan], judge_of(plan), bands=["95-96"])
        self.assertEqual({n: (f["proposed"], f["add_rungs"]) for n, f in out["families"].items()},
                         {"m1ju-a": ("0.1", [0.141]), "m1ju-b": ("0.05", [0.0707]), "m2ju-c": ("0.02", [0.0316])})
        self.assertEqual(out["winners"], {"1": "m1ju-a", "2": "m2ju-c"})
        self.assertEqual(out["band_results"]["95-96"]["winners"], {"1": "m1ju-a", "2": "m2ju-c"})
        plan = {"m1ju-a": (3, 0.012), "m1ju-b": (3, 0.008)}
        out, _ = develop([dict(name=n, mode=1, rungs=rungs_of(n)) for n in plan], judge_of(plan), bands=["95-96"])
        self.assertEqual((out["winners"], out["band_results"]["95-96"]["winners"]), ({"1": "m1ju-b"}, {"1": "m1ju-b"}))

    def test_falls_of_a_judges_excess_of_more_than_half_a_point_are_reported(self):
        """Section 9.3: for each judge, the decreases of the observed excess greater than 0.5 pp between adjacent
        rungs, with the models involved: B falls 0.6 pp from 0.01 to 0.02, C exactly 0.5 pp, E 0.4 pp."""
        excess = {"B": (0.010, 0.004, 0.0035, 0.0035, 0.0035), "C": (0.010, 0.005, 0.005, 0.005, 0.005),
                  "D": (0.0, 0.001, 0.002, 0.003, 0.004), "E": (0.004, 0.0, 0.0, 0.0, 0.0)}
        name = "m1ju-full"
        out, _ = develop([dict(name=name, mode=1, rungs=rungs_of(name))],
                         lambda _, j, i, scope, alpha: record(0.01, excess=excess[j][i]))
        violations = out["families"][name]["monotonicity_violations"]
        self.assertEqual(sorted(violations), ["B"])
        self.assertEqual([(v["load"], v["models"]) for v in violations["B"]], [("0.02", [f"B-{name}-0.01", f"B-{name}-0.02"])])
        self.assertAlmostEqual(violations["B"][0]["fall"], 0.006, places=12)

    def test_a_band_is_decided_on_its_own_from_1000_test_photos_and_30_devices(self):
        """Section 9.3, the per-band rule: a separate band needs at least 1,000 test scene representatives and
        30 device groups."""
        from admit import separate_bands

        test = {}
        for band, photos, devices in (("90-94", 1000, 30), ("95-96", 999, 40), ("97-98", 1200, 29), ("99-100", 2000, 60)):
            test.update({f"{band}/p{i}.jpg": dict(band=band, device=f"{band}-d{i % devices}") for i in range(photos)})
        sc = SimpleNamespace(eligible_photos=lambda part, band=None: test if part == "test" else {})
        self.assertEqual(separate_bands(sc), ["90-94", "99-100"])

    def test_power_is_projected_from_bounds_at_the_confirmation_allocation(self):
        """Section 9.3: with k bands decided on their own, each judge's bound at L* is made again at
        alpha = 0.05 / (k + 1) for the power projection: with one band, its half-width 0.02 (0.016 at 0.05)
        gives 0.02 x sqrt(40 / 160) = 0.01 overall (reached) and 0.02 x sqrt(40 / 40) = 0.02 in the band (not
        reached). Without a band the development's own bound is projected: 0.016 x 0.5 = 0.008."""
        name = "m1ju-full"
        cohort = {"test": {f"T/p{i:03d}.jpg": dict(device=f"t{i % 160:03d}", band="95-96" if i % 160 < 40 else "97-98")
                           for i in range(320)}}

        def judge(_, j, i, scope, alpha):
            return record(0.001, half_width=0.02 if alpha == 0.025 else 0.016, devices=40)
        out, calls = develop([dict(name=name, mode=1, rungs=rungs_of(name))], judge, bands=["95-96"], cohort=cohort)
        whole, band = out["families"][name]["power"], out["band_results"]["95-96"]["families"][name]["power"]
        self.assertEqual((whole["load"], whole["test_devices"], whole["reached"]), ("0.2", 160, True))
        self.assertAlmostEqual(whole["worst_projected"], 0.01, places=12)
        self.assertEqual((band["load"], band["test_devices"], band["reached"]), ("0.2", 40, False))
        self.assertAlmostEqual(band["worst_projected"], 0.02, places=12)
        self.assertEqual({(alpha, b) for *_, alpha, b in calls if alpha != 0.05}, {(0.025, None), (0.025, "95-96")})
        out, calls = develop([dict(name=name, mode=1, rungs=rungs_of(name))], judge, cohort=cohort)
        self.assertAlmostEqual(out["families"][name]["power"]["worst_projected"], 0.008, places=12)
        self.assertEqual({alpha for *_, alpha, _ in calls}, {0.05})


class ConfirmationRuleTests(unittest.TestCase):
    """Section 9.3, the one confirmation: from the bottom rung up to L*, each judge at 0.05 / (k + 1)."""

    @staticmethod
    def confirm(statuses, bands=(), proposed="0.1"):
        """admit.confirmation of one frozen winner whose judges' records on the test give each rung the status
        statuses[band][i] (pass, inconclusive or fail); decide and the sequential stop run as written. Returns
        the record and the judge_at calls as (band, rung, part, alpha)."""
        import admit

        name = "m1ju-full"
        frozen = dict(loads=list(LOADS), proposed=proposed, power=dict(reached=True))
        dev = dict(margin=dict(family=name, margin=0.0), coverage=dict(factor=1.0), bands=list(bands),
                   rehearsal_relaxed=False, winners={"1": name}, pooling={f"{name}|{j}": dict(pool="max") for j in JUDGES},
                   families={name: dict(frozen, null_test=dict(required=False, passes=True),
                                        chosen_models={x: {j: f"{j}-{name}-{x}" for j in JUDGES} for x in LOADS})},
                   band_results={b: dict(winners={"1": name}, families={name: dict(frozen)}) for b in bands})
        calls = []

        def judge_at(sc, j, family, loads, rungs, i, pool, part, alpha, rng, chosen=None, band=None):
            calls.append((band, i, part, alpha))
            status = statuses[band][i]
            return record(0.03 if status == "fail" else 0.01, reasons=[OUTSIDE_CORRIDOR] if status == "inconclusive" else [])
        with patch.object(admit, "registered_curve_family", return_value=name), \
                patch.object(admit, "null_gate", return_value=dict(required=False, passes=True)), \
                patch.object(admit, "judge_at", side_effect=judge_at):
            out = admit.confirmation(SimpleNamespace(work=""), SimpleNamespace(rows=lambda run, part: [{}]),
                                     [dict(name=name, mode=1, rungs=rungs_of(name))], dev, np.random.default_rng(1))
        return out, calls

    def test_testing_stops_at_the_first_rung_that_does_not_pass(self):
        """The admitted payload is the last rung that passed before the first failure or inconclusive result,
        and no rung above L* is tested."""
        P, I, F = "pass", "inconclusive", "fail"
        for statuses, admitted, tested in (((P, I, P, P, P), "0.01", 2), ((P, P, F, P, P), "0.02", 3),
                                           ((P, P, P, P, P), "0.1", 4), ((I, P, P, P, P), None, 1),
                                           ((F, P, P, P, P), None, 1)):
            out, calls = self.confirm({None: statuses})
            decision = out["decisions"]["1|all bands"]
            with self.subTest(statuses=statuses):
                self.assertEqual(decision["admitted"], admitted)
                self.assertEqual([s["status"] for s in decision["steps"]], list(statuses[:tested]))
                self.assertEqual(sorted({i for _, i, _, _ in calls}), list(range(tested)))
                self.assertEqual({part for *_, part, _ in calls}, {"test"})

    def test_every_decision_takes_alpha_005_over_k_plus_1(self):
        """The overall decision and each of k bands decided on their own: 0.05, 0.025 and 0.05 / 3."""
        for bands, alpha in (((), 0.05), (("95-96",), 0.025), (("95-96", "97-98"), 0.0166666666667)):
            out, calls = self.confirm({b: ("pass",) * 5 for b in (None, *bands)}, bands)
            with self.subTest(bands=bands):
                self.assertEqual(sorted(out["decisions"]), sorted(["1|all bands", *(f"1|{b}" for b in bands)]))
                for value in [d["alpha"] for d in out["decisions"].values()] + [a for *_, a in calls]:
                    self.assertAlmostEqual(value, alpha, places=12)
                self.assertEqual({b for b, *_ in calls}, {None, *bands})


class FinalistRuleTests(unittest.TestCase):
    """Section 4.4: the screening's finalist rule, as screen.finalists applies it."""

    @staticmethod
    def screened(candidates):
        """Screening rows: each candidate's P_E (the same at loads 0.05 and 0.1) and normalized count shift."""
        return [dict(profile=p, load=load, name=f"{p}-{load}", map=dict(pe=pe), shift_rms=shift)
                for p, (pe, shift) in candidates.items() for load in (0.05, 0.1)]

    def test_with_the_network_the_smallest_sum_of_places_wins(self):
        """Places by mean P_E (higher is better) and by the share the network caught at 0.05 (lower is
        better); the smallest sum wins, an equal sum goes to the smaller shift, and equal values share
        their places."""
        from screen import finalists

        def ranked(candidates, caught):
            cnn = {f"{p}-0.05": dict(caught5=c) for p, c in caught.items()}
            return [(r["profile"], r["places"]) for r in finalists(self.screened(candidates), sorted(candidates), cnn)]
        # P_E places a 1, b 2, c 3; network places b 1, c 2, a 3.
        self.assertEqual(ranked(dict(a=(0.45, 0.9), b=(0.43, 0.5), c=(0.40, 0.1)), dict(a=0.30, b=0.10, c=0.20)),
                         [("b", 3), ("a", 4), ("c", 5)])
        self.assertEqual(ranked(dict(x=(0.45, 0.5), y=(0.43, 0.2)), dict(x=0.2, y=0.1)), [("y", 3), ("x", 3)])
        # p and q share P_E places 1 and 2: 1.5 each.
        self.assertEqual(ranked(dict(p=(0.45, 0.1), q=(0.45, 0.2), r=(0.40, 0.3)), dict(p=0.2, q=0.1, r=0.3)),
                         [("q", 2.5), ("p", 3.5), ("r", 6)])

    def test_without_the_network_p_e_less_than_one_point_below_the_best_is_a_tie_for_the_smaller_shift(self):
        """By mean P_E; among the candidates less than 1 pp below the best, the smaller shift; one finalist at
        a time."""
        from screen import finalists

        for candidates, order in ((dict(a=(0.45, 0.9), b=(0.42, 0.1)), ["a", "b"]),
                                  (dict(a=(0.45, 0.9), b=(0.44, 0.1)), ["a", "b"]),
                                  (dict(a=(0.45, 0.9), b=(0.445, 0.1)), ["b", "a"]),
                                  (dict(a=(0.45, 0.9), b=(0.4405, 0.2), c=(0.43, 0.1)), ["b", "a", "c"])):
            with self.subTest(candidates=candidates):
                self.assertEqual([r["profile"] for r in finalists(self.screened(candidates), sorted(candidates))], order)


def null_work(work, family, twin, hidden_a, hidden_b, per_half=40, photos=1):
    """The evidence of mode 2's network null test (null_net.judgement) for `per_half` devices of half A and as
    many of half B, picked by the census's own partition, `photos` photos each, every photo its own scene: coin
    files score 0, and the first `hidden_a` (A) or `hidden_b` (B) hidden-record files score 1, the others 0."""
    from base import part_of

    coin, devices = twin[1:], {"A": [], "B": []}
    for device in (f"null-{i:04d}" for i in range(4000)):
        part = part_of("train", device)
        if part in devices and len(devices[part]) < per_half:
            devices[part].append(device)
        if len(devices["A"]) == len(devices["B"]) == per_half:
            break
    work = Path(work)
    (work / "runs" / f"B1-{family}-null").mkdir(parents=True)
    (work / "runs" / f"B1-{family}-null" / "best.pt").write_bytes(b"weights")
    (work / "scores").mkdir()
    census, receipts, lines = [], [], []
    for part, hidden in (("A", hidden_a), ("B", hidden_b)):
        files = [(device, f"{part}/{device}.jpg" if photos == 1 else f"{part}/{device}-{j}.jpg")
                 for device in devices[part] for j in range(photos)]
        for k, (device, path) in enumerate(files):
            census.append(dict(path=path, split="train", device=device, group="primary", train_ok="True", band="90-94"))
            for variant, secret, score in ((coin, 0, 0.0), (twin, 1024, 1.0 if k < hidden else 0.0)):
                digest = hashlib.sha256(f"{variant}|{path}".encode()).hexdigest()
                receipts.append(dict(path=path, variant=variant, status="ok", recovered=True, stats=dict(secret_bytes=secret),
                                     cover_sha256="c" * 64, luma_sites_sha256="l" * 64, jpeg_sha256=digest))
                lines.append(dict(path=path, variant=variant, part=part, device=device, band="90-94",
                                  max=score, mean=score, top5=score, input_sha256=digest))
    with open(work / "census.csv", "w", newline="", encoding="utf-8") as stream:
        table = csv.DictWriter(stream, fieldnames=list(census[0]))
        table.writeheader()
        table.writerows(census)
    (work / "scenes.json").write_text(json.dumps(dict(groups=[])))
    (work / "stego.jsonl").write_text("".join(json.dumps(r) + "\n" for r in receipts))
    scores = work / "scores" / f"B1-{family}-null.jsonl"
    scores.write_text("".join(json.dumps(r) + "\n" for r in lines))
    Path(f"{scores}.recipe").write_text("recipe\n")
    Path(f"{scores}.model").write_text(hashlib.sha256(b"weights").hexdigest() + "\n")
    return devices


class NullRuleTests(unittest.TestCase):
    """Section 8.4: the criteria of mode 2's deniability null test."""

    def test_the_classical_test_needs_a_bound_of_045_and_a_chi_square_p_of_001(self):
        """The lower bound of the classifier's folded error at least 0.45 and the chi-square p at least 0.01."""
        from null_net import classical_passes

        for low, p, expected in ((0.46, 0.5, True), (0.45, 0.01, True), (0.449, 0.5, False), (0.46, 0.0099, False),
                                 (0.46, 0.005, False), (0.46, 0.0, False), (0.46, None, False)):
            with self.subTest(low=low, p=p):
                self.assertIs(classical_passes(dict(classifier=dict(folded_pe_ci=[low, 0.5]), hidden_directions=dict(p=p))),
                              expected)
        self.assertFalse(classical_passes(dict(hidden_directions=dict(p=0.5))))

    def test_the_network_test_needs_the_lower_bound_of_the_folded_error_at_045(self):
        """Half A (twenty of 40 hidden-record files at 1) chooses the rule "hidden record when the score is at
        least 1", P_E 0.25 on A. On half B four of the 40 hidden-record files score 1: P_E = (0 + 36 / 40) / 2 =
        0.45, and over devices the bootstrap gives X / 80 with X ~ Bin(40, 0.9), whose 2.5 % and 97.5 %
        quantiles are 32 and 39: [0.4, 0.4875]. The lower bound decides, so the test fails although the folded
        error is 0.45 and the upper bound above it. With no hidden-record file of B at 1 every round gives 0.5,
        and the test passes."""
        from null_net import judgement

        family, twin = "m2ju-grow1_binary", "nm2ju-grow1_binary-0.02"
        for hidden_b, pe, interval, passes in ((4, 0.45, [0.4, 0.4875], False), (0, 0.5, [0.5, 0.5], True)):
            with TemporaryDirectory() as work:
                devices = null_work(work, family, twin, 20, hidden_b)
                self.assertEqual([len(devices["A"]), len(devices["B"])], [40, 40])
                out = judgement(work, family, twin)
            with self.subTest(hidden_b=hidden_b):
                self.assertEqual((out["pool"], out["orientation"], out["threshold"], out["pe_A_chosen"]), ("max", 1.0, 1.0, 0.25))
                self.assertEqual((out["pairs_A"], out["pairs_B"], out["devices_B"]), (40, 40, 40))
                self.assertEqual((out["pe_B"], out["folded_B"], out["folded_B_95"]), (pe, pe, interval))
                self.assertEqual((out["criterion"], out["passes"]), (0.45, passes))


class SplitAndScheduleRuleTests(unittest.TestCase):
    """Section 5.3, the split by device, and section 8.1, the schedule of the rung fine-tunes."""

    def test_test_devices_are_20_percent_of_keys_by_hash_and_csafe_units_9_and_10(self):
        """A key goes to the test when the first 32 bits of its SHA-256, as a share of 0xFFFFFFFF, are below
        0.2: 0x04077554 is 0.016, 0x19ef3907 0.101, 0x359eeb45 0.209, 0x490515b8 0.285, 0x4dfb056a 0.305. CSAFE
        units 9 and 10 of every model go to the test instead of the hash (iPhone12_3 hashes to 0.126,
        iPhone12_9 to 0.207)."""
        from census import device_of, held_out

        for key, prefix, expected in (("vision:D01", "04077554", True), ("vision:D08", "19ef3907", True),
                                      ("floreview:D34", "359eeb45", False), ("vision:D15", "490515b8", False),
                                      ("vision:D07", "4dfb056a", False)):
            with self.subTest(key=key):
                self.assertEqual(hashlib.sha256(key.encode()).hexdigest()[:8], prefix)
                self.assertIs(held_out(key), expected)
        for unit, expected in (("iPhone12_1", False), ("iPhone12_3", False), ("iPhone12_8", False), ("iPhone12_9", True),
                               ("iPhone12_10", True)):
            key = device_of(f"csafe-2026-11-09/iPhone12/iPhone12/{unit}/natural/wide/IMG_0001.JPG", "Apple", "iPhone 12")
            with self.subTest(unit=unit):
                self.assertEqual(key, f"csafe:{unit}")
                self.assertIs(held_out(key), expected)

    def test_rung_fine_tunes_keep_the_registered_schedule(self):
        """Section 8.1: every rung's fine-tune of judges B (both seeds) and C starts from its chain's stage 2,
        is chosen by the share caught at 1 % false alarms (tpr1), halves its step after two checks without a
        new best, stops after three or at epoch 15; a learning-curve chain fine-tunes the rungs 0.05 and 0.1
        only. gpu_stage.sh's chain() runs with its training runs recorded instead of started."""
        text = (SERVER / "gpu_stage.sh").read_text()
        chain = re.search(r"\nchain\(\) \{.*?\n\}\n", text, re.S).group(0)
        stubs = r"""B_MODEL=efficientnet_b4 C_MODEL=srnet-jin
rehearsal_train=()
fam() {
  case $2 in
    stage1) echo "$1-0.2" ;;
    stage2) echo "$1-0.02,$1-0.05,$1-0.1" ;;
    rungs) echo "$1-0.01,$1-0.02,$1-0.05,$1-0.1,$1-0.2" ;;
    *) echo "" ;;
  esac
}
run() { printf '%s\037' "$@"; printf '\n'; }
invalidate() { :; }
say() { :; }
"""
        specs = ("B1:m1ju-full", "B2:m1ju-full", "C:m1ju-full", "B1:m1ju-full:5000")
        environment = {k: v for k, v in os.environ.items() if k not in ("RUNG_EPOCHS", "STAGE_EPOCHS")}
        with TemporaryDirectory() as work:
            script = f"WORK={shlex.quote(work)}\n{stubs}{chain}\n" + "".join(f"chain {spec} 0\n" for spec in specs)
            done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=environment)
        self.assertEqual(done.returncode, 0, done.stderr)
        runs = {}
        for line in done.stdout.splitlines():
            name, _, *arguments = line.split("\037")[:-1]
            options, key = {}, None
            for argument in arguments:
                if argument.startswith("--"):
                    key = argument
                    options[key] = True
                elif key:
                    options[key], key = argument, None
            runs[name] = options
        tuned = {name: options for name, options in runs.items() if not name.endswith(("-stage1", "-stage2"))}
        expected = {f"{judge}-m1ju-full-{x}" for judge in ("B1", "B2", "C") for x in LOADS}
        expected |= {f"B1-m1ju-full-5000-{x}" for x in ("0.05", "0.1")}
        self.assertEqual(set(tuned), expected)
        for name, options in tuned.items():
            tag, load = name.rsplit("-", 1)
            with self.subTest(run=name):
                self.assertEqual((options["--metric"], options["--epochs"], options["--patience"], options["--plateau"]),
                                 ("tpr1", "15", "3", "2"))
                self.assertEqual(options["--variants"], f"m1ju-full-{load}")
                self.assertTrue(options["--init"].endswith(f"/runs/{tag}-stage2/best.pt"), options["--init"])


if __name__ == "__main__":
    from suite import main
    main()
