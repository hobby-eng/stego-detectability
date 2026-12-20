"""Regressions of the development and confirmation records: fine-tunes and the null network at their plateau, exact
boundaries, the 20,000-photo decision, final cells, the records lock and whole writes, recomputed null tests and
the seal's partition checks. Synthetic inputs."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server  # noqa: F401


class DecisionRecordTests(unittest.TestCase):
    """The decision's own records: fine-tunes, null tests, bounds at their thresholds, sealed records."""

    def scores(self, stopped):
        """A Scores stand-in: 1,000 half-A and half-B photos on 40 devices, the stego scores of every model a
        little above the clean ones on a tenth of the photos; `stopped` maps a run to its stop reason."""
        rng = np.random.default_rng(3)
        loads = ["0.02", "0.05", "0.1"]
        rungs = [f"f-{x}" for x in loads]
        a = {f"A/{i}": dict(path=f"A/{i}", device=f"a{i % 40}", band="x") for i in range(1000)}
        b = {f"B/{i}": dict(path=f"B/{i}", device=f"b{i % 40}", band="x") for i in range(1000)}
        base = {p: float(rng.random()) for p in [*a, *b]}

        class Scores:
            def rows(self, run, part):
                lift = 0.0 if run.startswith("B1-") else 0.002
                out = []
                for p, r in (a if part == "A" else b).items():
                    out.append(dict(path=p, variant="original", part=part, device=r["device"], band="x",
                                    max=base[p], mean=base[p], top5=base[p]))
                    if part == "A":
                        for v in rungs:
                            s = base[p] + (lift if p.endswith("7") else 0.0)
                            out.append(dict(path=p, variant=v, part=part, device=r["device"], band="x", max=s, mean=s, top5=s))
                return out

            def eligible_photos(self, part, band=None):
                return dict(dict(A=a, B=b).get(part, {}))

            def result(self, run):
                return dict(stopped=stopped.get(run, "converged"), plateau_reached=run not in stopped)
        return Scores(), loads, rungs

    def test_an_unconverged_finetune_of_the_rung_holds_the_judge_back(self):
        """AUD-020-FUN001: a fine-tune of the rung itself, of either seed, that stopped without its plateau
        makes the judge inconclusive there whichever model is selected; converged ones keep the selection."""
        import admit

        for stopped, held in (({}, False), ({"B1-f-0.05": "max epochs"}, True), ({"B2-f-0.05": "time guard"}, True),
                              ({"B1-f-0.1": "max epochs"}, False)):
            sc, loads, rungs = self.scores(stopped)
            judge = admit.judge_at(sc, "B", "f", loads, rungs, 1, "max", "A", 0.05, np.random.default_rng(3))
            with self.subTest(stopped=stopped):
                self.assertTrue(judge["model"].startswith("B2-"), judge["model"])  # the stronger seed is selected
                self.assertEqual(any("not on a plateau" in r for r in judge["reasons"]), held, judge["reasons"])

    def test_the_null_network_must_end_on_its_plateau(self):
        """AUD-020-FUN002: every stop reason but the plateau fails the null gate's network check."""
        import admit

        with TemporaryDirectory() as work:
            run = Path(work) / "runs/B1-m2ju-x-null"
            run.mkdir(parents=True)
            for stopped, plateau, expected in (("converged", True, True), ("max epochs", False, False),
                                               ("time guard", False, False), ("converged", False, False)):
                (run / "results.json").write_text(json.dumps(dict(stopped=stopped, plateau_reached=plateau)))
                with self.subTest(stopped=stopped, plateau=plateau):
                    self.assertIs(admit.null_network_converged(work, "m2ju-x"), expected)
            (run / "results.json").unlink()
            self.assertFalse(admit.null_network_converged(work, "m2ju-x"))

    def test_the_null_gate_holds_back_a_network_stopped_before_its_plateau(self):
        """AUD-020-FUN002: the gate takes the network's stop into account: a record that holds in every other
        respect fails while its network stopped at its epoch limit, and passes once it converged."""
        import admit
        from null_net import CRITERION

        with TemporaryDirectory() as work:
            res = dict(family="m2ju-x", twin="nm2ju-x-0.02", sources={"scores": "d"}, pairs_A=40, pairs_B=40,
                       cohort_A=40, cohort_B=40, devices_A=30, devices_B=30, criterion=CRITERION,
                       folded_B_95=[0.47, 0.5], passes=True)
            (Path(work) / "null-net-m2ju-x.json").write_text(json.dumps(res))
            run = Path(work) / "runs/B1-m2ju-x-null"
            run.mkdir(parents=True)
            family = dict(name="m2ju-x", mode=2, null_twin="nm2ju-x-0.02", profile="grow1,coder=binary")
            with patch.object(admit, "classical_null", return_value=True), \
                    patch.object(admit, "null_sources", return_value={"scores": "d"}), \
                    patch.object(admit, "null_recomputed", return_value={k: res.get(k) for k in admit.NULL_RECOMPUTED}):
                for stopped, plateau, passes in (("max epochs", False, False), ("converged", True, True)):
                    (run / "results.json").write_text(json.dumps(dict(stopped=stopped, plateau_reached=plateau)))
                    gate = admit.null_gate(work, family)
                    with self.subTest(stopped=stopped):
                        self.assertIs(gate["passes"], passes, gate.get("reason"))
                        self.assertEqual("before its plateau" in (gate.get("reason") or ""), not passes)

    def test_the_seal_is_not_built_without_the_decision_on_20000_photos(self):
        """AUD-021-FUN004: when the development record asks for the decision on 20,000 photos, the seal is
        not built until the work folder records it, and then it binds the file."""
        import seal

        with TemporaryDirectory() as work:
            for name, text in (("families.json", "[]"), ("variants.json", "[]"), ("census.csv", "path\n"),
                               ("scenes.json", '{"groups": []}'), ("stego.jsonl", ""), ("census-partition.json", "{}")):
                (Path(work) / name).write_text(text)
            dev = dict(analysis_seed=20261112, analysis_inputs=seal.development_inputs(work), winners={}, families={},
                       band_results={}, margin=dict(gain=0.0125, decide_20000=True))
            (Path(work) / "admit-dev.json").write_text(json.dumps(dev))
            with self.assertRaisesRegex(ValueError, "record the decision on 20,000 photos"):
                seal.build(work)
            (Path(work) / "decision-20000.json").write_text(json.dumps(dict(gain=0.0125, decision="keep-10000")))
            self.assertIn("decision-20000.json", json.dumps(seal.build(work)))

    def test_an_empty_cell_closes_and_an_unscored_one_stays_open(self):
        """AUD-020-FUN003: a judge without a bound keeps a rung pending only while scores are to come."""
        from seal import open_rungs

        def dev(final):
            judge = dict(status="inconclusive", final=final)
            rung = dict(load="0.0707", judges={j: judge for j in "BCDE"})
            return dict(families={"m1ju-full": dict(rungs=[rung], add_rungs=[])}, band_results={})
        self.assertEqual(open_rungs(dev(True)), {})
        self.assertEqual(open_rungs(dev(False)), {"m1ju-full": ["0.0707"]})

    def test_bounds_at_their_thresholds(self):
        """AUD-020-FUN005, AUD-021-FUN004: a bound of exactly 2 pp passes at factor 1; caught shares 0.49,
        0.50 and 0.51 give a gain of exactly 1 pp, which asks for no decision, and one resolution step more does."""
        import admit
        import curve
        from base import over

        judge = dict(status="pass", excess=0.002, upper=0.02, roc_excess=0.0, roc_upper=0.0, reasons=[])
        self.assertEqual(admit.decide({"B": judge}, 0.0, 1.0), "pass")
        judge = dict(judge, upper=0.0200001)
        self.assertEqual(admit.decide({"B": judge}, 0.0, 1.0), "fail")
        d = curve.margin_of([0.49, 0.50, 0.51])[0]
        self.assertEqual(d, 0.01)
        self.assertFalse(over(d, curve.DECIDE_PP))
        self.assertTrue(over(curve.margin_of([0.49, 0.50, 0.510000000002])[0], curve.DECIDE_PP))

    def test_a_folded_error_of_exactly_045_passes_both_null_tests(self):
        """AUD-021-FUN002: both null tests fold exact counts: P_E 0.55 folds to exactly 0.45."""
        from base import folded, vote_error
        import null_net

        devices = np.repeat(np.arange(40), 10)
        coin = np.tile(np.r_[np.ones(6), np.zeros(4)], 40)
        hidden = np.tile(np.r_[np.ones(5), np.zeros(5)], 40)
        votes = vote_error(np.where(coin == 1, 1.0, -1.0), np.where(hidden == 1, 1.0, -1.0), devices)
        self.assertEqual((votes["folded_pe"], list(votes["folded_pe_ci"])), (0.45, [0.45, 0.45]))
        scores, labels = np.r_[coin, hidden], np.r_[np.zeros(coin.size), np.ones(hidden.size)]
        self.assertEqual(folded(null_net.rule_error(scores, labels, 1.0, 0.5, exact=True)), 0.45)
        self.assertTrue(null_net.classical_passes(dict(classifier=dict(folded_pe_ci=[0.45, 0.5]), hidden_directions=dict(p=0.5))))
        self.assertFalse(null_net.classical_passes(dict(classifier=dict(folded_pe_ci=[0.449, 0.5]), hidden_directions=dict(p=0.5))))

    def test_a_classical_null_row_is_recomputed_from_its_archived_scores(self):
        """AUD-021-API002: a classifier result that the archived pair scores give is taken, and one they do
        not give is refused."""
        import admit
        from base import vote_error

        with TemporaryDirectory() as work:
            screen = Path(work) / "screening/screen"
            screen.mkdir(parents=True)
            rng = np.random.default_rng(5)
            arrays, rows = {}, []
            for load in (0.02, 0.05):
                hidden = f"nm2-x-{load}"
                # 4,000 pairs on 80 devices that cannot be told apart: the folded error's lower bound is above 0.45.
                clean, stego = rng.normal(size=4000), rng.normal(size=4000)
                devices = np.repeat([f"d{k}" for k in range(80)], 50)
                for k in range(2):
                    part = slice(2000 * k, 2000 * (k + 1))
                    arrays[f"{hidden}#{k}|map|clean"], arrays[f"{hidden}#{k}|map|stego"] = clean[part], stego[part]
                    arrays[f"{hidden}#{k}|devices"] = devices[part]
                result = vote_error(clean, stego, devices)
                result["folded_pe_ci"] = list(result["folded_pe_ci"])
                rows.append(dict(profile="grow1,coder=binary", load=load, hidden=hidden, passes=result["folded_pe_ci"][0] >= 0.45,
                                 classifier=result, hidden_directions=dict(p=0.5)))
            np.savez(screen / "pair_scores.npz", **arrays)
            digest = hashlib.sha256((screen / "pair_scores.npz").read_bytes()).hexdigest()
            family = dict(profile="grow1,coder=binary")

            def summary(rows_):
                (screen / "summary.json").write_text(json.dumps(dict(null_test=rows_, pair_scores_sha256=digest)))
            summary(rows)
            self.assertTrue(all(r["passes"] for r in rows))
            self.assertIs(admit.classical_null(work, family), True)
            forged = [dict(r, passes=True, classifier=dict(r["classifier"], folded_pe=0.5, folded_pe_ci=[0.47, 0.53]))
                      for r in rows]
            summary(forged)
            self.assertFalse(admit.classical_null(work, family))

    def test_the_null_test_reports_evidence_errors_apart_from_failures(self):
        """AUD-020-FUN015: a family without a twin and scores that identify no checkpoint exit 3, not 1."""
        with TemporaryDirectory() as work:
            (Path(work) / "families.json").write_text(json.dumps([dict(name="m1ju-x"), dict(name="m2ju-y", null_twin="nm2ju-y-0.02")]))
            self.assertEqual(run_server("null_net.py", "--work", work, "--family", "m1ju-x").returncode, 3)
            self.assertEqual(run_server("null_net.py", "--work", work, "--family", "m2ju-y").returncode, 3)
            # AUD-020-FUN015: an error of the evidence that the judgement does not classify is exit 3 too.
            (Path(work) / "families.json").unlink()
            self.assertEqual(run_server("null_net.py", "--work", work, "--family", "m2ju-y").returncode, 3)

    def test_the_learning_curve_family_is_not_replaced(self):
        """AUD-021-FUN005: while a Mode 1 finalist lacks a B1 record, no curve family is chosen."""
        from main_variants import curve_family, curve_records_missing

        families = [dict(name="m1ju-a", mode=1), dict(name="m1ju-b", mode=1), dict(name="m2ju-c", mode=2)]
        with TemporaryDirectory() as work:
            for name, load, value in (("m1ju-a", "0.05", 0.1), ("m1ju-a", "0.1", 0.2), ("m1ju-b", "0.05", 0.3), ("m1ju-b", "0.1", 0.4)):
                folder = Path(work) / "runs" / f"B1-{name}-{load}"
                folder.mkdir(parents=True)
                (folder / "results.json").write_text(json.dumps(dict(val_tpr1=value)))
            self.assertEqual(curve_family(work, families), "m1ju-a")
            (Path(work) / "runs/B1-m1ju-a-0.05/results.json").unlink()
            self.assertIsNone(curve_family(work, families))
            self.assertEqual(curve_records_missing(work, families), ["B1-m1ju-a-0.05"])

    def test_records_are_written_whole_and_frozen_after_the_opening(self):
        """AUD-021-FUN007, FUN006: a failed write keeps the previous record, and the development record is not
        replaced once the test is opened or the seal recorded."""
        from logs import development_frozen, write_json

        with TemporaryDirectory() as work:
            path = os.path.join(work, "null-net-m2ju-x.json")
            write_json(path, dict(passes=True), indent=1, allow_nan=False)
            before = Path(path).read_bytes()
            with self.assertRaises(ValueError):
                write_json(path, dict(passes=False, auc=float("nan")), indent=1, allow_nan=False)
            self.assertEqual(Path(path).read_bytes(), before)
            self.assertEqual(sorted(os.listdir(work)), ["null-net-m2ju-x.json"])
            with patch.dict(os.environ, VOLUME=work):
                self.assertIsNone(development_frozen(work))
                (Path(work) / "RECORDED-dev").write_text("x\n")
                self.assertRegex(development_frozen(work), "recorded")
                (Path(work) / "RECORDED-dev").unlink()
                (Path(work) / "test-opened").write_text("x\n")
                self.assertRegex(development_frozen(work), "opened")
                (Path(work) / "test-opened").unlink()
                # A development analysis that ends after the seal was recorded does not replace the record.
                (Path(work) / "admit-dev.json").write_text('{"sealed": true}\n')
                (Path(work) / "census.csv").write_text("path,split,device,group,part,band\n")
                (Path(work) / "families.json").write_text("[]")
                (Path(work) / "scenes.json").write_text('{"groups": []}')
                (Path(work) / "RECORDED-dev").write_text("x\n")
                done = run_server("admit.py", "--work", work, "--stage", "dev")
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("is not replaced", done.stderr)
                self.assertEqual((Path(work) / "admit-dev.json").read_text(), '{"sealed": true}\n')
                (Path(work) / "RECORDED-dev").unlink()

                # Nor does one during which the test was opened: the check holds the opening's lock.
                import admit

                def opened_meanwhile(*_args):
                    (Path(work) / "test-opened").write_text("x\n")
                    return dict(stage="dev", families={})
                with patch.object(admit, "development", side_effect=opened_meanwhile), \
                        patch.object(sys, "argv", ["admit.py", "--work", work, "--stage", "dev"]):
                    with self.assertRaises(SystemExit) as refused:
                        admit.main()
                self.assertIn("is not replaced", str(refused.exception.code))
                self.assertEqual((Path(work) / "admit-dev.json").read_text(), '{"sealed": true}\n')

    def test_a_frozen_run_keeps_the_pair_scores_its_seal_binds(self):
        """AUD-021-FUN006: the screening's pair scores are replaced with its summary, after the freeze check;
        a refused run leaves both as they were."""
        import screen

        with TemporaryDirectory() as directory, patch.dict(os.environ, VOLUME=directory):
            work = Path(directory) / "screening"
            (work / "screen").mkdir(parents=True)
            final, staged = work / "screen/pair_scores.npz", work / "screen/pair_scores.npz.part.npz"
            final.write_bytes(b"sealed scores")
            staged.write_bytes(b"new scores")
            (Path(directory) / "test-opened").write_text("x\n")
            with patch("sys.stdout", io.StringIO()), self.assertRaises(SystemExit):
                screen.write_summary(str(work), dict(rows=[], null_test=[]), "summary", scores=(str(staged), str(final)))
            self.assertEqual(final.read_bytes(), b"sealed scores")
            self.assertFalse(staged.exists())
            (Path(directory) / "test-opened").unlink()
            staged.write_bytes(b"new scores")
            with patch("sys.stdout", io.StringIO()), patch.object(screen, "markdown", return_value="summary\n"):
                screen.write_summary(str(work), dict(rows=[], null_test=[]), "summary", scores=(str(staged), str(final)))
            self.assertEqual(final.read_bytes(), b"new scores")

    def test_the_seal_needs_the_recorded_decision_on_20000_photos(self):
        """AUD-021-FUN004: with the flag set, the decision file must name the gain and a decision."""
        from seal import read_decision

        with TemporaryDirectory() as work:
            path = os.path.join(work, "decision-20000.json")
            with self.assertRaisesRegex(ValueError, "record the decision"):
                read_decision(path, 0.0125)
            for record in (dict(gain=0.0125, decision="later"), dict(gain=0.012, decision="keep-10000"), ["keep-10000"]):
                Path(path).write_text(json.dumps(record))
                with self.subTest(record=record), self.assertRaises(ValueError):
                    read_decision(path, 0.0125)
            Path(path).write_text(json.dumps(dict(gain=0.0125, decision="expand-20000")))
            self.assertEqual(read_decision(path, 0.0125)["decision"], "expand-20000")

    def test_an_empty_plan_names_its_reason(self):
        """AUD-021-FUN013: no proposal because a rung fails, is held back, the L* guard moves L* below the
        ladder, or power is short, per mode and scope."""
        from seal import empty_plan

        failing = dict(mode=1, rungs=[dict(load="0.01", status="fail")], last_passing=None, proposed=None)
        held = dict(mode=2, rungs=[dict(load="0.01", status="inconclusive", reasons=["no margin"])],
                    last_passing=None, proposed=None)
        short = dict(mode=1, rungs=[], proposed="0.05", power=dict(reached=False, worst_projected=0.013, target=0.01))
        # 0.01 passes with a bound of 1.7 pp, so the guard moves L* below it; 0.02 fails.
        guarded = dict(mode=2, rungs=[dict(load="0.01", status="pass"), dict(load="0.02", status="fail")],
                       last_passing="0.01", proposed=None)
        dev = dict(winners={"1": None, "2": None}, families={"m1ju-a": failing, "m2ju-b": held},
                   band_results={"95-96": dict(winners={"1": "m1ju-a", "2": None},
                                               families={"m1ju-a": short, "m2ju-b": guarded})})
        sentences = empty_plan(dev)
        self.assertEqual(sentences[0], "Mode 1, all bands: no rung is proposed: m1ju-a: rung 0.01 fails.")
        self.assertEqual(sentences[1], "Mode 2, all bands: no rung is proposed: m2ju-b: rung 0.01 is held back (no margin).")
        self.assertIn("power target is not reached", sentences[2])
        self.assertEqual(sentences[3], "Mode 2, band 95-96: no rung is proposed: m2ju-b: rung 0.01 passes, but its bound is "
                                       "within 0.5 pp of the tolerance, so L* moves below the lowest rung.")

    def test_judges_d_and_e_train_on_the_protocols_sizes_only(self):
        """AUD-021-FUN012: 2,500 and 7,000 are refused before any work; 5,000 and 10,000 pass the check."""
        with TemporaryDirectory() as work:
            for count, refused in (("2500", True), ("7000", True), ("5000", False), ("10000", False)):
                done = run_server("dctr_judge.py", "features", "--work", work, "--family", "m1ju-x", "--train-photos", count)
                with self.subTest(count=count):
                    self.assertEqual("--train-photos must be one of" in done.stderr, refused, done.stderr[-300:])

    def test_training_rows_do_not_depend_on_their_written_order(self):
        """AUD-020-FUN009: two orders of the window tables give the same rows, so the same batches."""
        from train import load_negatives, load_rows

        header = "key,path,split,kind,band,device,changes,luma_changes,row,col\n"
        lines = [f"k{i},p{i}.jpg,train,{'random' if i % 3 else 'oracle'},90-94,d{i % 5},{1 if i % 3 else 2},{1},0,0\n"
                 for i in range(12)]
        orders = []
        for order in (lines, lines[::-1]):
            with TemporaryDirectory() as work:
                (Path(work) / "windows").mkdir()
                (Path(work) / "windows/v.csv").write_text(header + "".join(order))
                rows = load_rows(work, ["v"], {"oracle", "random"}, set())
                negatives = load_negatives(work, ["v"], set())
                orders.append(([r["key"] for r in rows], [r["key"] for r in negatives]))
        self.assertEqual(orders[0], orders[1])

    def test_a_held_out_test_photo_is_no_fixture(self):
        """AUD-020-FUN010: the census's test photos, by path or by digest, are not public fixtures."""
        from export_model import held_out_photos

        with TemporaryDirectory() as work:
            (Path(work) / "census.csv").write_text("path,split,device\nt.jpg,test,d1\ntr.jpg,train,d2\n")
            (Path(work) / "photo-digests.json").write_text(json.dumps({"t.jpg": "a" * 64, "tr.jpg": "b" * 64}))
            self.assertEqual(held_out_photos(work), {"t.jpg": "a" * 64})

    def test_every_sealed_record_is_refused_after_the_opening_and_the_recording(self):
        """AUD-022-FUN003: logs.write_sealed replaces a sealed record whole while the test is closed and the seal
        unrecorded, and refuses once either has happened, leaving the record as it was; seal.py write refuses a
        recorded development seal."""
        from logs import write_sealed_json

        for event in ("test-opened", "RECORDED-dev"):
            with TemporaryDirectory() as volume:
                work = Path(volume, "real-stego")
                work.mkdir()
                record = work / "curve.json"
                with patch.dict(os.environ, VOLUME=volume):
                    write_sealed_json(str(work), str(record), dict(n=1))
                    self.assertEqual(json.loads(record.read_text()), dict(n=1))
                    (Path(volume, event) if event == "RECORDED-dev" else work / event).write_text("x\n")
                    with self.subTest(event=event), self.assertRaises(SystemExit):
                        write_sealed_json(str(work), str(record), dict(n=2))
                    self.assertEqual(json.loads(record.read_text()), dict(n=1))
                    self.assertEqual(sorted(p.name for p in work.iterdir() if p.name.endswith(".part")), [])
        with TemporaryDirectory() as volume:
            work = Path(volume, "real-stego")
            work.mkdir()
            sealed = work / "dev-seal.json"
            sealed.write_text("{}\n")
            Path(volume, "RECORDED-dev").write_text("x\n")
            with patch.dict(os.environ, VOLUME=volume), patch("seal.build", return_value=dict(plan=[], files={}, scores={})):
                import seal

                with patch.object(sys, "argv", ["seal.py", "write", "--work", str(work)]), self.assertRaises(SystemExit):
                    seal.main()
            self.assertEqual(sealed.read_text(), "{}\n")

    def test_the_seal_compares_every_runs_partition_with_the_census(self):
        """AUD-022-FUN004: a learning-curve run trained with other partition settings than the census is refused
        by the seal although no planned model names it, and the seal needs census-partition.json."""
        import seal

        with TemporaryDirectory() as work:
            work = Path(work)
            for name, text in (("families.json", "[]"), ("variants.json", "[]"), ("census.csv", "path\n"),
                               ("scenes.json", '{"groups": []}'), ("stego.jsonl", ""), ("census-partition.json", "{}")):
                (work / name).write_text(text)
            run = work / "runs" / "B1-m1ju-full-5000-0.05"
            run.mkdir(parents=True)
            for name in seal.TRAINING_FILES:
                (run / name).write_bytes(json.dumps(dict(stopped="converged", plateau_reached=True,
                                                         partition={"REHEARSAL_VAL_DEVICES": "d1"})).encode()
                                         if name == "results.json" else b"x")
            (run / "checkpoints.sha256").write_text("".join(
                f"{hashlib.sha256((run / n).read_bytes()).hexdigest()}  {n}\n" for n in seal.TRAINING_FILES))
            dev = dict(analysis_seed=1, analysis_inputs=seal.development_inputs(str(work)), winners={}, families={},
                       band_results={}, margin=dict(gain=0.0, decide_20000=False))
            (work / "admit-dev.json").write_text(json.dumps(dev))
            with self.assertRaisesRegex(ValueError, "other partition settings than the census"):
                seal.build(str(work))
            (work / "census-partition.json").unlink()
            with self.assertRaisesRegex(ValueError, "census-partition.json is missing"):
                seal.build(str(work))

    def test_fixtures_need_the_result_folder(self):
        """AUD-020-FUN010: --fixtures without --work is refused, for an uncalibrated export too."""
        with TemporaryDirectory() as work:
            done = run_server("export_model.py", "--run", work, "--out", Path(work) / "out", "--uncalibrated",
                              "--fixtures", "a.jpg")
            self.assertEqual(done.returncode, 2)
            self.assertIn("--fixtures requires --work", done.stderr)

    def test_training_refuses_partition_settings_other_than_the_census(self):
        """AUD-020-FUN008: a run whose partition settings differ from the census's stops before training."""
        with TemporaryDirectory() as work:
            (Path(work) / "census-partition.json").write_text(json.dumps({"REHEARSAL_VAL_DEVICES": "d1"}))
            done = run_server("train.py", "--work", work, "--variants", "v", "--out", Path(work) / "run")
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("partition settings", done.stderr)


if __name__ == "__main__":
    from suite import main
    main()
