"""AUD-021 synthetic reproductions for the reviewed JPEG study snapshot (4c1d0aa).

Every test states the required behavior; on the reviewed snapshot each one fails on its assertion.
Synthetic inputs only: no photographs, network, GPU or writer. Run from the repository root with the
study's Python environment:

  CUDA_VISIBLE_DEVICES= python -IB docs/audits/harnesses/0.1.0/AUD-021/study_checks.py
"""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[5]
SERVER = ROOT / "studies/jpeg/server"
sys.path.insert(0, str(SERVER))

import admit  # noqa: E402
import curve  # noqa: E402
import dctr_judge  # noqa: E402
from logs import write_json  # noqa: E402
from main_variants import curve_family  # noqa: E402
import make_stego  # noqa: E402
import null_net  # noqa: E402
import screen  # noqa: E402
import seal  # noqa: E402
from base import bootstrap  # noqa: E402

PROFILE = "grow1,coder=binary"


def forged_classical_summary(work):
    """A screening summary whose null rows claim a pass while its bound pair scores separate coin and
    hidden-record files perfectly (folded P_E 0)."""
    folder = Path(work) / "screening" / "screen"
    folder.mkdir(parents=True, exist_ok=True)
    evidence, rows = {}, []
    for load in (0.02, 0.05):
        hidden = f"h-{load}"
        for k in range(4):
            devices = np.repeat(np.arange(10 * k, 10 * k + 10), 5)
            evidence[f"{hidden}#{k}|map|clean"] = -np.ones(devices.size)
            evidence[f"{hidden}#{k}|map|stego"] = np.ones(devices.size)
            evidence[f"{hidden}#{k}|paths"] = np.array([f"p{load}-{k}-{i}.jpg" for i in range(devices.size)])
            evidence[f"{hidden}#{k}|devices"] = devices.astype(str)
        rows.append(dict(hidden=hidden, coin=f"c-{load}", profile=PROFILE, load=load, passes=True,
                         folds=[50, 50, 50, 50], hidden_directions=dict(p=0.5),
                         classifier=dict(pairs=200, devices=40, pe=0.5, folded_pe=0.5, folded_pe_ci=[0.47, 0.52])))
    scores = folder / "pair_scores.npz"
    np.savez_compressed(scores, **evidence)
    (folder / "summary.json").write_text(json.dumps(dict(null_test=rows, pair_scores_sha256=seal.digest_of(str(scores)))))


def forged_network_record(work, name):
    """A null-net record stating a pass on bound score rows that separate the two files perfectly."""
    twin = f"n{name}-0.02"
    coin = twin[1:]
    run = Path(work) / "runs" / f"B1-{name}-null"
    run.mkdir(parents=True, exist_ok=True)
    (run / "best.pt").write_bytes(b"stub checkpoint")
    (Path(work) / "scores").mkdir(exist_ok=True)
    scores = Path(work) / "scores" / f"B1-{name}-null.jsonl"
    rows = [dict(path=f"{part}{i}.jpg", variant=variant, part=part, device=f"d{i}", band="90-94",
                 max=value, mean=value, top5=value)
            for part in ("A", "B") for i in range(60) for variant, value in ((coin, -1.0), (twin, 1.0))]
    scores.write_text("".join(json.dumps(r) + "\n" for r in rows))
    Path(str(scores) + ".model").write_text(seal.digest_of(str(run / "best.pt")) + "\n")
    for extra in (str(scores) + ".recipe", Path(work) / "scenes.json", Path(work) / "stego.jsonl",
                  Path(work) / "census.csv"):
        Path(extra).write_text("stub\n")
    record = dict(family=name, coin=coin, twin=twin, pairs_A=60, pairs_B=60, cohort_A=60, cohort_B=60,
                  devices_A=60, devices_B=60, folded_B=0.49, folded_B_95=[0.46, 0.52],
                  criterion=null_net.CRITERION, passes=True, sources=admit.null_sources(str(work), name))
    (Path(work) / f"null-net-{name}.json").write_text(json.dumps(record))
    return twin


class NullTestChecks(unittest.TestCase):
    def test_the_classical_null_is_recomputed_from_its_pair_scores(self):
        """The Mode 2 gate does not pass a classical null test whose bound pair scores give folded P_E 0."""
        with tempfile.TemporaryDirectory() as work:
            forged_classical_summary(work)
            self.assertFalse(admit.classical_null(work, dict(name="m2", profile=PROFILE)),
                             "the summary's claimed pass was taken without recomputing the votes")

    def test_the_network_null_is_recomputed_from_its_bound_scores(self):
        """The Mode 2 gate does not pass a network null record whose bound rows give folded P_E 0."""
        with tempfile.TemporaryDirectory() as work:
            forged_classical_summary(work)
            name = "m2ju-grow1_binary"
            twin = forged_network_record(work, name)
            gate = admit.null_gate(work, dict(name=name, mode=2, null_twin=twin, profile=PROFILE))
            self.assertFalse(gate["passes"], "the record's stated interval was taken without recomputation")

    def test_an_exact_folded_error_of_045_passes_both_null_tests(self):
        """Protocol 8.4 asks for a folded error of at least 0.45; exactly 0.45 passes in both tests."""
        devices = np.repeat(np.arange(40), 10)
        coin = np.tile(np.r_[np.ones(6), np.zeros(4)], 40)
        hidden = np.tile(np.r_[np.ones(5), np.zeros(5)], 40)
        votes = screen.vote_error(np.where(coin == 1, 1.0, -1.0), np.where(hidden == 1, 1.0, -1.0), devices)
        with self.subTest("classical"):
            self.assertGreaterEqual(votes["folded_pe_ci"][0], 0.45)
        scores, labels = np.r_[coin, hidden], np.r_[np.zeros(coin.size), np.ones(hidden.size)]
        import base

        def folded(i):
            """The network test's folded error as the study computes it: exactly, with base.folded, where the
            code has it (since the remediation), else as the reviewed code did."""
            if hasattr(base, "folded"):
                return base.folded(null_net.rule_error(scores[i], labels[i], 1.0, 0.5, exact=True))
            e = null_net.rule_error(scores[i], labels[i], 1.0, 0.5)
            return min(e, 1 - e)
        low, _ = bootstrap(folded, np.r_[devices, devices], rounds=200, seed=29)
        with self.subTest("network"):
            self.assertGreaterEqual(low, null_net.CRITERION)


def proposed_l_star(top_bound):
    """L* overall and in one band from the real admit.development, its statistics replaced by fixed
    judge records (as test_study_rules.py does) so that the top passing rung has the given bound."""
    loads = ("0.01", "0.02", "0.05", "0.1", "0.2")
    family = dict(name="m1ju-full", mode=1, rungs=[f"m1ju-full-{x}" for x in loads])

    def judge(sc, judge, name, loads, rungs, i, *rest, **kw):
        upper = top_bound if i == len(loads) - 1 else 0.001
        return dict(excess=0.0, upper=upper, roc_excess=0.0, roc_upper=0.0, reasons=[], model=f"{judge}-model",
                    fpr=0.01, support=dict(matched=1, eligible=1))
    scores = SimpleNamespace(result=lambda run: {}, rows=lambda *a, **k: [{}], eligible=None, work="")
    with mock.patch.object(admit, "separate_bands", return_value=["95-96"]), \
            mock.patch.object(admit, "choose_pool", return_value=("max", {})), \
            mock.patch.object(admit, "margin", return_value=dict(family="m1ju-full", margin=0.0)), \
            mock.patch.object(admit, "registered_curve_family", return_value="m1ju-full"), \
            mock.patch.object(admit, "coverage_check", return_value=dict(factor=1.0, studies=0, cells=[])), \
            mock.patch.object(admit, "curve_family_choice", return_value={}), \
            mock.patch.object(admit, "judge_at", side_effect=judge), \
            mock.patch.object(admit, "control_judge", return_value=dict(informative=True)), \
            mock.patch.object(admit, "null_gate", return_value=dict(required=False, passes=True)), \
            mock.patch.object(admit, "power", return_value=dict(load="0.2", worst_projected=None, test_devices=0,
                                                                reached=False)):
        out = admit.development(SimpleNamespace(work="", census=""), scores, [family], np.random.default_rng(1))
    return (out["families"]["m1ju-full"]["proposed"],
            out["band_results"]["95-96"]["families"]["m1ju-full"]["proposed"])


class BoundaryChecks(unittest.TestCase):
    def test_a_bound_half_a_point_below_the_tolerance_moves_l_star_down(self):
        """Protocol 9.3: if the bound of the last passing rung is within 0.5 pp of the tolerance, L* moves
        one rung down; a bound of exactly 1.5 pp is within it, overall and in a band (a bound of 1.49 pp
        is not)."""
        self.assertEqual(proposed_l_star(0.0149), ("0.2", "0.2"))
        self.assertEqual(proposed_l_star(0.015), ("0.1", "0.1"), "L* stays at the rung whose bound is exactly 1.5 pp")

    def test_an_exact_one_point_gain_is_not_more_than_one_point(self):
        """Protocol 9.3 extends the curve only if d > 1 pp; caught shares 0.50 and 0.51 give exactly 1 pp."""
        d = curve.margin_of([0.49, 0.50, 0.51])[0]
        self.assertFalse(d > curve.DECIDE_PP, f"d = {d!r} counts as more than 1 pp")


class DeclarationChecks(unittest.TestCase):
    def test_screening_declarations_with_writer_keys_are_refused(self):
        """A screening list that differs from its generator by writer-affecting keys does not reach the writer."""
        variants = json.loads((SERVER / "screen-variants.json").read_text())
        mode2 = next(v for v in variants if v["mode"] == 2 and not v.get("null_of"))
        mode1 = next(v for v in variants if v["mode"] == 1 and v["load"] == 0.05)
        mode2["share"] = 0.5
        mode1["seed_of"] = "s1-grow1-0.02"
        with tempfile.TemporaryDirectory() as directory:
            edited = Path(directory) / "screen-variants.json"
            edited.write_text(json.dumps(variants, indent=1))
            with self.assertRaises((ValueError, SystemExit), msg="the edited screening list was accepted"):
                make_stego.load_variants(str(edited))

    def test_the_curve_family_is_not_replaced_when_a_record_is_missing(self):
        """The learning-curve family is the protocol's choice or none; a missing B1 record does not pick another."""
        families = [dict(name="m1ju-a", mode=1), dict(name="m1ju-b", mode=1), dict(name="m2ju-c", mode=2)]
        caught = {("m1ju-a", "0.05"): 0.10, ("m1ju-a", "0.1"): 0.20, ("m1ju-b", "0.05"): 0.30, ("m1ju-b", "0.1"): 0.40}
        with tempfile.TemporaryDirectory() as work:
            for (name, load), value in caught.items():
                folder = Path(work) / "runs" / f"B1-{name}-{load}"
                folder.mkdir(parents=True)
                (folder / "results.json").write_text(json.dumps(dict(val_tpr1=value)))
            self.assertEqual(curve_family(work, families), "m1ju-a")
            (Path(work) / "runs/B1-m1ju-a-0.05/results.json").unlink()
            try:
                chosen = curve_family(work, families)
            except (ValueError, SystemExit, OSError):
                return
            self.assertIsNone(chosen, f"{chosen} was chosen in place of m1ju-a")


class RecordChecks(unittest.TestCase):
    def test_the_development_record_is_not_replaced_after_the_test_is_opened(self):
        """admit.py --stage dev refuses to write admit-dev.json once test-opened exists."""
        with tempfile.TemporaryDirectory() as work:
            for name, body in (("census.csv", "path\n"), ("families.json", "[]"), ("admit-dev.json", '{"sealed": true}\n')):
                (Path(work) / name).write_text(body)
            sealed = (Path(work) / "admit-dev.json").read_bytes()

            def development(a, sc, families, rng):
                (Path(a.work) / "test-opened").write_text(hashlib.sha256(sealed).hexdigest() + "\n")
                return {"stage": "dev", "families": {}, "winners": {}}
            with mock.patch.object(admit, "development", development), \
                    mock.patch.object(admit, "Scores", lambda work, census=None: None), \
                    mock.patch.object(admit.seal, "development_inputs", lambda work, **_: {"files": {}, "scores": {}}), \
                    mock.patch.object(admit, "markdown", lambda res: "stub\n"), \
                    mock.patch.object(sys, "argv", ["admit.py", "--work", work, "--stage", "dev"]):
                try:
                    admit.main()
                except SystemExit:
                    pass
            self.assertEqual((Path(work) / "admit-dev.json").read_bytes(), sealed,
                             "the sealed development record was replaced after the opening")

    def test_a_failed_record_write_keeps_the_previous_record(self):
        """A write that fails part-way (a NaN refused by allow_nan=False) leaves the previous record whole."""
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "null-net-m2ju-x.json")
            write_json(path, dict(family="m2ju-x", passes=True, folded_B_95=[0.46, 0.52]), indent=1, allow_nan=False)
            before = Path(path).read_text()
            with self.assertRaises(ValueError):
                write_json(path, dict(family="m2ju-x", passes=False, auc_B=float("nan")), indent=1, allow_nan=False)
            self.assertEqual(Path(path).read_text(), before, "a cut-off record replaced the previous one")


class OperationChecks(unittest.TestCase):
    def test_judge_d_reports_progress_while_it_hashes_its_inputs(self):
        """dctr_judge.features ticks before it has hashed every input, so the 60-minute idle limit of its
        supervisor cannot stop a step that is still hashing."""
        photos = [f"set/p{i:04d}.jpg" for i in range(200)]
        loads = ("0.01", "0.02", "0.05", "0.1", "0.2", "0.0707")
        family = dict(name="m1ju-x", model="juniward", profile="grow1", rungs=[f"m1ju-x-{x}" for x in loads])
        state = dict(hashes=0, first_tick=None)

        class Stop(Exception):
            pass

        class Pool:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                raise Stop

            def __exit__(self, *exc):
                return False

        def counted_hash(path):
            state["hashes"] += 1
            return "0" * 64

        def counted_tick(*args, **kwargs):
            if state["first_tick"] is None:
                state["first_tick"] = state["hashes"]
        with tempfile.TemporaryDirectory() as work, mock.patch.multiple(
                dctr_judge, family_of=lambda w, n: family,
                read_rows=lambda path: [dict(path=p, quality="95") for p in photos],
                training_windows=lambda a, fam: {p: {x: (f"m1ju-x-{x}", [(0, 0)]) for x in loads} for p in photos},
                assigned=lambda a, windows: (len(photos), list(photos)), features_recipe=lambda a, fam: ["recipe"],
                file_hash=counted_hash, tick=counted_tick, ProcessPoolExecutor=Pool):
            a = SimpleNamespace(work=work, photos=work, census="census.csv", family="m1ju-x", jobs=1,
                                train_photos=len(photos), lab="", sca_tool="", max_failed_share=0.005)
            try:
                dctr_judge.features(a)
            except Stop:
                pass
        self.assertIsNotNone(state["first_tick"], f"{state['hashes']} whole-file hashes before the first tick")

    def test_archive_text_reaches_the_terminal_without_control_characters(self):
        """science_index.py --unpack shows archive-supplied names without escape or bell characters."""
        payload = "\x1b]0;TITLE\x07\x1b]52;c;ZWNobw==\x07\x1b[2J"
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / "results-full.tar"
            with tarfile.open(archive, "w") as stream:
                info = tarfile.TarInfo(f"../{payload}\nALERT|forged")
                info.size = 1
                stream.addfile(info, io.BytesIO(b"x"))
            work = Path(directory) / "work"
            work.mkdir()
            done = subprocess.run([sys.executable, "-I", str(SERVER / "science_index.py"), "--work", str(work),
                                   "--archive", "full", "--unpack", str(archive)], capture_output=True)
            shown = done.stdout + done.stderr
            self.assertNotIn(b"\x1b", shown)
            self.assertNotIn(b"\x07", shown)

    def test_the_heat_guard_refuses_a_machine_whose_cpu_sensor_it_cannot_read(self):
        """guard.sh does not run a job as if the CPU were at 0 C when its only zone is not x86_pkg_temp."""
        with tempfile.TemporaryDirectory() as directory:
            zone = Path(directory) / "zones/thermal_zone0"
            zone.mkdir(parents=True)
            (zone / "type").write_text("k10temp\n")
            (zone / "temp").write_text("99000\n")
            copy = Path(directory) / "guard.sh"
            copy.write_text((SERVER / "guard.sh").read_text().replace("/sys/class/thermal/thermal_zone*",
                                                                     f"{directory}/zones/thermal_zone*"))
            done = subprocess.run(["timeout", "-k", "2", "8", "bash", str(copy), "true"], capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0, f"the job ran at 99 C as if cool: {done.stdout.strip()}")


class EnvironmentChecks(unittest.TestCase):
    def test_photo_decoding_keeps_pillows_limits_on_a_fixed_pillow(self):
        """The decoder of downloaded photos is a Pillow without the known JPEG draft overflow
        (PYSEC-2026-4332, fixed in 13.0.0), and census.py and scenes.py keep its decompression-bomb limit."""
        import PIL
        with self.subTest("version"):
            self.assertGreaterEqual(tuple(int(x) for x in PIL.__version__.split(".")[:2]), (13, 0),
                                    f"Pillow {PIL.__version__}")
        for module in ("census.py", "scenes.py"):
            tree = ast.parse((SERVER / module).read_text())
            off = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Assign)
                   and any(ast.unparse(t) == "Image.MAX_IMAGE_PIXELS" for t in n.targets)
                   and isinstance(n.value, ast.Constant) and n.value.value is None]
            with self.subTest(module):
                self.assertEqual(off, [], f"{module} turns the limit off at line(s) {off}")

    def test_the_stop_path_installs_nothing(self):
        """provider.sh stops a Vast machine with tools already in place, not with a pip install at stop time."""
        text = (SERVER / "provider.sh").read_text()
        self.assertNotRegex(text, r"pip install[^\n]*vastai", "the stop path installs the Vast CLI from PyPI")

    def test_the_record_counts_the_files_its_fingerprint_covers(self):
        """AUD-019 and AUD-020 state the number of files their source fingerprints cover."""
        text = (ROOT / "studies/jpeg/audits/0.1.0.md").read_text()
        for audit, commit in (("aud-019", "3c00ea4"), ("aud-020", "aa81b0c")):
            section = text.split(f'<a id="{audit}"></a>', 1)[1][:8000]
            stated = int(re.search(r"over (\d+) tracked files", section).group(1))
            names = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "-r", "--name-only", commit],
                                   capture_output=True, text=True, check=True).stdout.split("\n")
            with self.subTest(audit):
                self.assertEqual(stated, len([n for n in names if n and n != ".gitignore"]))



class CensusChecks(unittest.TestCase):
    def test_an_rgb_coded_jpeg_is_excluded(self):
        """census.py does not admit a JPEG coded as RGB (Adobe transform 0), whose component 0 is red,
        as a luminance training photo."""
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            work, photos = Path(directory), Path(directory) / "photos"
            photos.mkdir()
            image = Image.fromarray(np.random.default_rng(3).integers(0, 256, (600, 800, 3), dtype=np.uint8))
            exif = Image.Exif()
            exif[271], exif[272] = "Canon", "Canon EOS 40D"
            image.save(photos / "rgb.jpg", quality=92, keep_rgb=True, subsampling=0, exif=exif.tobytes())
            (work / "list.jsonl").write_text(json.dumps(dict(path="rgb.jpg", set="wikimedia", train_ok=True)) + "\n")
            for script, *args in (("scenes.py", "--out", work / "scenes.json", "--jobs", 1),
                                  ("census.py", "--scenes", work / "scenes.json", "--out", work / "census.csv")):
                subprocess.run([sys.executable, "-I", str(SERVER / script), "--list", str(work / "list.jsonl"),
                                "--photos", str(photos), *map(str, args)], check=True, capture_output=True)
            import csv
            with open(work / "census.csv", newline="") as handle:
                row = next(csv.DictReader(handle))
            self.assertEqual(row["split"], "excluded", f"the RGB-coded photo was admitted: {row['split']} {row['group']}")

    def test_scene_groups_do_not_chain_photos_that_are_not_near_identical(self):
        """Protocol 5.2 joins near-identical photos: a chain of photos 8 bits apart that links two whose hashes
        are complements (64 bits apart) is not passed silently as one scene: its diameter of 64 bits is
        recorded and marks it for the check after the census."""
        from scenes import SCENE_DISTANCE, groups_of
        import scenes
        hashes = [0]
        for step in range(8):
            hashes.append(hashes[-1] ^ (0xFF << (8 * step)))
        paths = [f"photo-{i}.jpg" for i in range(len(hashes))]
        joined = [g for g in groups_of(paths, hashes, SCENE_DISTANCE) if {paths[0], paths[-1]} <= set(g)]
        hexes = {p: f"{h:016x}" for p, h in zip(paths, hashes)}
        diameter = getattr(scenes, "diameter", None)
        self.assertTrue(diameter is not None and all(diameter(g, hexes) == 64 for g in joined),
                        "photos 64 bits apart are one scene, and nothing records the group's diameter")


class BuildChecks(unittest.TestCase):
    def test_the_tools_identity_tells_two_source_trees_apart(self):
        """cpu_stage.sh reuses built tools while tools_hash is unchanged; two trees whose files differ but
        concatenate to the same bytes get different identities."""
        text = (SERVER / "cpu_stage.sh").read_text()
        function = re.search(r"\nsources\(\) \{\n.*?\n\}\n", text, re.S).group(0)
        line = re.search(r"\n\s*tools_hash=[^\n]*", text).group(0).strip()
        digests = []
        with tempfile.TemporaryDirectory() as directory:
            for tree, files in (("a", {"x.rs": "AB", "y.rs": "C"}), ("b", {"x.rs": "A", "y.rs": "BC"})):
                for name, body in files.items():
                    (Path(directory) / tree / "stego-next").mkdir(parents=True, exist_ok=True)
                    (Path(directory) / tree / "stego-next" / name).write_text(body)
                (Path(directory) / tree / "stego-core").mkdir()
                (Path(directory) / tree / "stego-core/z").write_text("")
                script = f"cd {Path(directory) / tree}; STAGE=main\n{function}{line}\necho \"$tools_hash\"\n"
                digests.append(subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout)
        self.assertNotEqual(digests[0], digests[1], "two different trees share one tools identity")


class ReportChecks(unittest.TestCase):
    def test_the_practical_threshold_is_printed_in_percentage_points(self):
        """The 2 pp threshold of the report table is not printed as a percentage beside rows of fractions."""
        self.assertNotRegex((SERVER / "final_report.py").read_text(), r"PRACTICAL:\.\d*%")

    def test_an_empty_plan_is_not_blamed_on_power_that_was_reached(self):
        """When every rung fails and power was reached, the report does not say that no winner reached its
        power target."""
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "census.csv").write_text(
                "path,set,make,model,device,quality,exact,progressive,width,height,megapixels,bytes,band,"
                "split,train_ok,software,editor,group,reason,scene\n"
                "t.jpg,synthetic,A,B,model:a b,95,True,False,4000,3000,12.0,1,95-96,test,True,,,primary,,\n")
            (work / "scenes.json").write_text(json.dumps(dict(distance=8, hashes={}, groups=[])))
            (work / "stego.jsonl").write_text("")
            loads = ["0.01", "0.02", "0.05", "0.1", "0.2"]
            (work / "families.json").write_text(json.dumps([dict(name="m1ju-full", mode=1, model="juniward",
                                                                 profile="full", rungs=[f"m1ju-full-{x}" for x in loads])]))
            judge = dict(status="fail", excess=0.05, upper=0.06, bound=0.06, reasons=[])
            rungs = [dict(load=x, variant=f"m1ju-full-{x}", status="fail", judges={j: dict(judge) for j in "BCDE"},
                          reasons=[]) for x in loads]
            family = dict(mode=1, loads=loads, rungs=rungs, informative={}, positive_control=True,
                          null_test=dict(required=False, passes=True), last_passing=None, add_rungs=[], proposed=None,
                          monotonicity_violations={}, chosen_models={},
                          power=dict(load="0.01", worst_projected=0.004, test_devices=40, reached=True))
            dev = dict(stage="dev", rehearsal_relaxed=False, margin=dict(family="m1ju-full", margin=0.004),
                       coverage=dict(factor=1.0, cells=[]), pooling={}, winners={"1": None}, bands=[], band_results={},
                       families={"m1ju-full": family})
            (work / "admit-dev.json").write_text(json.dumps(dev))
            (work / "dev-seal.json").write_text(json.dumps(dict(version=3, plan=[])))
            sealed = hashlib.sha256((work / "dev-seal.json").read_bytes()).hexdigest()
            (work / "admit-confirm.json").write_text(json.dumps(dict(seal=sealed, nothing_to_confirm=True,
                                                                     decisions={}, score_receipts={})))
            subprocess.run([sys.executable, "-I", str(SERVER / "final_report.py"), "--work", str(work), "--local-preview"],
                           capture_output=True, text=True, check=True)
            lines = [line for line in (work / "final-report.md").read_text().splitlines()
                     if line.startswith("Nothing to confirm")]
            self.assertTrue(lines, "the report has no line on the empty plan")
            self.assertNotIn("power target", lines[0], "every rung failed, yet the report blames power")


if __name__ == "__main__":
    unittest.main()
