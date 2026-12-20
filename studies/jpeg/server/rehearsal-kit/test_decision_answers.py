"""Known answers for the registered decision constants and boundaries that the rule tests left free
(AUD-022-ARC002): the informativeness thresholds, the support and calibration minimums, the bootstrap part
of U (its quantile, its rounds and the weighted threshold rank), the ROC guard's rounding and its tie
fraction, the network null test's recomputation, both null tests' device minimums and criterion, the
final cells, the coverage studies and the decision resolution of `over` and `reaches`. Every expected
value is worked out by hand or from a closed form; where a statistic would hide the rule, it is fixed and
the rule runs as written. Synthetic inputs."""
import inspect
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule  # noqa: E402,F401
from test_decision_rules import LOADS, Scores, null_work, rows, rungs_of  # noqa: E402

FAMILY, TWIN, PROFILE = "m2ju-grow1_binary", "nm2ju-grow1_binary-0.02", "grow1,coder=binary"


def informative_rows(stego):
    """Forty devices holding the same ten photos: clean 0, 0.1, ..., 0.9 and the stego scores `stego`, so
    that every bootstrap round gives the whole sample's P_E; the threshold at 1 % is the fifth largest of
    400 clean scores, 0.9."""
    out = []
    for d in range(40):
        for k in range(10):
            path = f"A/d{d:02d}-{k}.jpg"
            out += [dict(path=path, variant="original", device=f"d{d:02d}", max=k / 10),
                    dict(path=path, variant="f-0.2", device=f"d{d:02d}", max=stego[k])]
    return out


class InformativenessTests(unittest.TestCase):
    """Section 8.1: informative needs 50 % caught at 1 %, AUC >= 0.75 and the P_E interval's upper end < 0.45."""

    def test_an_auc_below_075_is_not_informative(self):
        """Five stego photos at 0.95 are caught; five at 0.35 beat the four clean scores below them, so AUC =
        (5 x 1 + 5 x 0.4) / 10 = 0.7 and P_E = 0.25 (flag above 0.9). At 0.45 they beat five: AUC 0.75 exactly."""
        from admit import informative

        for low, auc, expected in ((0.35, 0.7, False), (0.45, 0.75, True)):
            out = informative(informative_rows([0.95] * 5 + [low] * 5), "f-0.2", "max", np.random.default_rng(3))
            with self.subTest(auc=auc):
                self.assertEqual(out["tpr1"], 0.5)
                self.assertAlmostEqual(out["auc"], auc, places=12)
                self.assertAlmostEqual(out["pe_upper"], 0.25, places=12)
                self.assertIs(out["informative"], expected)

    def test_the_upper_end_of_p_e_must_be_below_045(self):
        """The same judge with AUC 0.75 and the P_E interval fixed: an upper end of 0.46 is not informative,
        0.4499 is."""
        import admit

        for upper, expected in ((0.46, False), (0.45, False), (0.4499, True)):
            with patch.object(admit, "bootstrap", return_value=(0.2, upper)):
                out = admit.informative(informative_rows([0.95] * 5 + [0.45] * 5), "f-0.2", "max",
                                        np.random.default_rng(3))
            with self.subTest(upper=upper):
                self.assertIs(out["informative"], expected)


class SupportAndCalibrationTests(unittest.TestCase):
    """Sections 8.1 and 9.2: 95 % of the assigned photos matched, and 1,000 clean photos of half B."""

    def test_the_positive_control_needs_95_percent_of_its_photos(self):
        import admit

        self.assertEqual((admit.STEGO_MIN_SHARE, admit.MIN_STEGO_DEVICES), (0.95, 30))
        with patch.object(admit, "informative", return_value=dict(informative=True)):
            for matched, expected in ((95, True), (94, False)):
                out = admit.control_judge(dict(support=dict(matched=matched, eligible=100), devices=30), [{}],
                                          "f-0.2", "max", np.random.default_rng(1))
                with self.subTest(matched=matched):
                    self.assertIs(out["informative"], expected)

    def test_a_rung_needs_1000_clean_photos_of_half_b(self):
        """judge_at with E and U fixed: 999 clean photos of half B make the cell inconclusive, 1,000 do not."""
        import admit
        import base

        self.assertEqual((base.MIN_B_PHOTOS, base.MIN_B_DEVICES, admit.MIN_B_PHOTOS, admit.MIN_B_DEVICES),
                         (1000, 30, 1000, 30))
        clean = [i / 100 for i in range(100)]
        scored = Scores({"D-f-0.05": rows("A", clean) + rows("A", [0.995] * 100, "f-0.05") + rows("B", clean)})
        for photos, too_small in ((999, True), (1000, False)):
            fixed = dict(upper=0.0, excess=0.0, fpr=0.01, devices=40, b_photos=photos, b_devices=40)
            with patch.object(admit, "excess", return_value=fixed):
                out = admit.judge_at(scored, "D", "f", list(LOADS), rungs_of("f"), 2, "max", "A", 0.05,
                                     np.random.default_rng(3))
            with self.subTest(photos=photos):
                self.assertIs(any(r.startswith("half B too small") for r in out["reasons"]), too_small)


class BootstrapTests(unittest.TestCase):
    """Section 9.3: U's bootstrap part is the (1 - alpha) quantile of 10,000 rounds, each round's threshold the
    (floor(0.01 W) + 1)-th largest of B's weighted clean scores."""

    def test_the_bootstrap_takes_10000_rounds_and_the_coverage_check_200_studies(self):
        import admit

        self.assertEqual((admit.ROUNDS, inspect.signature(admit.excess).parameters["rounds"].default), (10000, 10000))
        self.assertEqual((admit.COVERAGE_STUDIES, admit.COVERAGE_ROUNDS), (200, 2000))

    def test_the_weighted_threshold_is_the_floor_001w_plus_first_largest(self):
        """Scores 1, ..., 100 on distinct devices. Unit weights: W = 100, the second largest, 99. The top
        device drawn 0 times: W = 99, floor(0.99) = 0, the largest left, 99. Drawn 3 times: W = 102, the
        largest, 100. Every device twice: W = 200, two allowed, the second largest, 99."""
        from admit import weighted_thresholds

        scores = np.arange(1.0, 101.0)
        devices = [f"d{i:03d}" for i in range(100)]
        weights = np.array([np.ones(100), np.r_[np.ones(99), 0], np.r_[np.ones(99), 3], np.full(100, 2.0)])
        self.assertEqual(list(weighted_thresholds(scores, devices, devices, weights, 0.01)), [99.0, 99.0, 100.0, 99.0])

    def test_the_bootstrap_part_is_the_095_quantile(self):
        """Two devices of half A, fifty photos each: device a0's stego photos are all caught, a1's none, and no
        clean photo is flagged (B's threshold is 0.96 in every round, every B device holding 0, 0.04, ...,
        0.96). The rounds are fixed: 93 draw a1 twice (E = 0) and 7 draw a0 twice (E = 1). Their 0.95
        quantile is 1 and their 0.9 quantile 0."""
        import admit

        rounds = np.array([[0, 2]] * 93 + [[2, 0]] * 7)

        def drawn(names, count, rng):
            return rounds if len(names) == 2 else np.ones((count, len(names)), int)
        cov = [(k / 100, f"a{d}") for d in range(2) for k in range(50)]
        st = [(1.0 if d == 0 else 0.5, f"a{d}") for d in range(2) for k in range(50)]
        bcov = [(k / 25, f"b{d:02d}") for d in range(40) for k in range(25)]
        with patch.object(admit, "resample", side_effect=drawn):
            out = admit.excess(cov, st, bcov, 0.05, np.random.default_rng(1), rounds=100)
        self.assertEqual((out["threshold"], out["tpr"], out["fpr"]), (0.96, 0.5, 0.0))
        self.assertEqual(out["upper_bootstrap"], 1.0)
        self.assertEqual(out["upper"], 1.0)


class RocGuardTests(unittest.TestCase):
    """Section 9.3: the ROC guard randomizes the clean scores tied at the assessed photos' own 1 % threshold,
    and rounds the caught stego photos up to whole photos."""

    def test_the_guard_takes_the_tie_fraction_and_rounds_up(self):
        """Forty devices of 25 photos scoring 0, 0.04, ..., 0.96 (A clean and B): the 1 % threshold of 1,000
        clean scores is 0.96, with 40 ties, of which a quarter are flagged to reach exactly 1 %. Six stego
        photos stay at 0.96, the others are lowered: TPR at exactly 1 % = 0.25 x 6 / 1,000 = 0.0015, 1.5
        photos, rounded up to 2: the guard's exact bound is the 95 % Clopper-Pearson upper bound of 2 events in
        1,000, beta(0.95; 3, 998), minus 0.01."""
        from admit import excess

        steps = [k / 25 for k in range(25)]
        cov = [(s, f"a{d:02d}") for d in range(40) for s in steps]
        st = [(s if (s == steps[-1] and d < 6) else (0.5 if s == steps[-1] else s), f"a{d:02d}")
              for d in range(40) for s in steps]
        bcov = [(s, f"b{d:02d}") for d in range(40) for s in steps]
        out = excess(cov, st, bcov, 0.05, np.random.default_rng(1), rounds=200)
        self.assertAlmostEqual(out["roc_tpr"], 0.0015, places=12)
        self.assertAlmostEqual(out["roc_fpr"], 0.01, places=12)
        self.assertAlmostEqual(out["roc_upper_exact"], float(beta.ppf(0.95, 3, 998)) - 0.01, places=12)


def null_record(**changed):
    """A network null test's record that follows from its own numbers."""
    record = dict(family=FAMILY, twin=TWIN, sources={"scores": "s"}, pairs_A=40, pairs_B=40, cohort_A=40,
                  cohort_B=40, devices_A=40, devices_B=40, pool="max", orientation=1.0, threshold=1.0, pe_B=0.5,
                  folded_B=0.5, folded_B_95=[0.45, 0.5], criterion=0.45, passes=True)
    return dict(record, **changed)


class NullTests(unittest.TestCase):
    """Section 8.4: both null tests need 30 devices, the criterion is a lower bound of at least 0.45, and the
    network test's record is the one its scores give."""

    family = dict(name=FAMILY, mode=2, null_twin=TWIN, profile=PROFILE)

    def gate(self, record, fresh):
        import admit

        with TemporaryDirectory() as work:
            Path(work, f"null-net-{FAMILY}.json").write_text(json.dumps(record))
            with patch.object(admit, "classical_null", return_value=True), \
                    patch.object(admit, "null_sources", return_value=record["sources"]), \
                    patch.object(admit, "null_network_converged", return_value=True), \
                    patch.object(admit, "null_recomputed", return_value=fresh):
                return admit.null_gate(work, self.family)

    def test_the_gate_takes_the_network_record_only_as_its_scores_give_it(self):
        """A record at the criterion exactly (lower bound 0.45) passes when its scores give it again; the same
        record whose scores give a lower bound of 0.4 does not."""
        self.assertTrue(self.gate(null_record(), null_record())["passes"])
        out = self.gate(null_record(), null_record(folded_B_95=[0.4, 0.5], passes=False))
        self.assertFalse(out["passes"])
        self.assertIn("give another judgement", out["reason"])

    def test_the_gate_needs_30_devices_on_each_half(self):
        for devices, passes in ((30, True), (29, False)):
            record = null_record(devices_B=devices)
            with self.subTest(devices=devices):
                self.assertIs(self.gate(record, record)["passes"], passes)

    def test_the_network_judgement_needs_30_devices_and_takes_045_as_passing(self):
        """Two photos per device: 29 devices (58 pairs) are too few, 30 are enough; a lower bound of exactly
        0.45 passes."""
        import null_net

        with TemporaryDirectory() as work:
            null_work(work, FAMILY, TWIN, 20, 0, per_half=29, photos=2)
            with self.assertRaises(null_net.Insufficient):
                null_net.judgement(work, FAMILY, TWIN)
        with TemporaryDirectory() as work:
            null_work(work, FAMILY, TWIN, 20, 0, per_half=30, photos=2)
            with patch.object(null_net, "bootstrap", return_value=(0.45, 0.5)):
                out = null_net.judgement(work, FAMILY, TWIN)
        self.assertEqual((out["devices_B"], out["folded_B_95"], out["passes"]), (30, [0.45, 0.5], True))

    def test_the_classical_test_needs_30_devices(self):
        """Two folds' scores that never separate (every vote 0, P_E 0.5 in every round) on 30 devices pass at
        both loads; on 29 devices the same scores do not."""
        import admit
        from base import vote_error
        from seal import digest_of

        for devices, expected in ((30, True), (29, False)):
            with TemporaryDirectory() as work:
                folder = Path(work, "screening", "screen")
                folder.mkdir(parents=True)
                archive, nulls = {}, []
                for load, hidden in ((0.02, "h02"), (0.05, "h05")):
                    owners = np.array([f"d{i % devices:02d}" for i in range(2 * devices)])
                    zeros = np.zeros(owners.size)
                    archive.update({f"{hidden}#0|map|clean": zeros, f"{hidden}#0|map|stego": zeros,
                                    f"{hidden}#0|devices": owners})
                    found = vote_error(zeros, zeros, owners)
                    found["folded_pe_ci"] = list(found["folded_pe_ci"])
                    nulls.append(dict(profile=PROFILE, load=load, hidden=hidden, classifier=found,
                                      hidden_directions=dict(p=0.5), passes=True))
                np.savez(folder / "pair_scores.npz", **archive)
                summary = dict(null_test=nulls, pair_scores_sha256=digest_of(folder / "pair_scores.npz"))
                (folder / "summary.json").write_text(json.dumps(summary))
                with self.subTest(devices=devices):
                    self.assertIs(admit.classical_null(work, self.family), expected)


class FinalCellTests(unittest.TestCase):
    """Section 9.3 (AUD-020-FUN003): a cell is final only when no scores are to come."""

    def test_a_scored_cell_without_b_scores_is_not_final(self):
        """Half A was scored at the rung, but half B has no clean scores yet: the cell waits."""
        from admit import judge_at

        clean = [i / 100 for i in range(100)]
        scored = Scores({"D-f-0.05": rows("A", clean) + rows("A", [0.995] * 100, "f-0.05")})
        out = judge_at(scored, "D", "f", list(LOADS), rungs_of("f"), 2, "max", "A", 0.05, np.random.default_rng(3))
        self.assertEqual(out["status"], "inconclusive")
        self.assertIs(out["final"], False)


class ResolutionTests(unittest.TestCase):
    """Decision values closer than RESOLUTION (1e-12) to a threshold equal it (AUD-020-FUN006)."""

    def test_over_and_reaches_take_the_resolution(self):
        from base import over, reaches

        self.assertFalse(over(0.02 + 5e-13, 0.02))
        self.assertTrue(over(0.02 + 2e-12, 0.02))
        self.assertTrue(reaches(0.015 - 5e-13, 0.015))
        self.assertFalse(reaches(0.015 - 2e-12, 0.015))


if __name__ == "__main__":
    from suite import main
    main()
