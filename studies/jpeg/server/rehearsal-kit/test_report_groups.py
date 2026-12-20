"""The report groups fixed in advance (protocol section 5.3; AUD-021-FUN011): the processed and diagnostic test
photos are scored with the confirmation beside the cohort, as rows that no decision reads, and the report gives
every registered group for every judge at each confirmed rung. Synthetic inputs only: census rows, score rows,
receipts and records, without photos, network or GPU."""
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from base import part_of  # noqa: E402
from seal import TRAINING_FILES  # noqa: E402
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server  # noqa: E402,F401

WINNER = "m1ju-full"  # the standard finalist wins mode 1
LOADS = ("0.01", "0.02", "0.05", "0.1", "0.2")  # the registered ladder as the rung names spell it
CONFIRMED = LOADS[:2]  # L*: the first rung passes on the test, the second fails
VARIANTS = tuple(f"{WINNER}-{load}" for load in CONFIRMED)
B_RUN, C_RUN = f"B1-{WINNER}-0.01", f"C-{WINNER}-0.01"  # one network of each head judges both rungs
MODELS = {B_RUN: VARIANTS, C_RUN: VARIANTS, **{f"{j}-{WINNER}-{load}": (f"{WINNER}-{load}",)
                                               for j in "DE" for load in CONFIRMED}}
TEST_PHOTOS = 1200
# The test devices: two CSAFE units of a model with a unit in training, a CSAFE unit of a model without one, 19
# VISION units and 18 camera model keys. The cameras of the units D03 to D11 are seen in training, the others not.
TEST_DEVICES = ("csafe:iPhone14_9", "csafe:iPhone14_10", "csafe:note10_9", *(f"vision:D{k:02d}" for k in range(3, 22)),
                *(f"model:camera model {k}" for k in range(22, 40)))
EDITED = ("test/edited-a.jpg", "test/edited-b.jpg", "test/edited-c.jpg")  # b and c are one scene
DIAGNOSTIC = ("alaska/00001.jpg", "unsplash/a.jpg")
# The reported photos: one per scene within each group, the first in hash order (edited-c before edited-b).
REPORTED = ("test/edited-a.jpg", "test/edited-c.jpg", "alaska/00001.jpg", "unsplash/a.jpg")


def devices(prefix, count, part):
    """The first `count` device keys PREFIX0, PREFIX1, ... whose training photos fall into `part` (base.part_of)."""
    out, k = [], 0
    while len(out) < count:
        if part_of("train", f"{prefix}{k}") == part:
            out.append(f"{prefix}{k}")
        k += 1
    return out


def training_unit():
    """A unit of the CSAFE model iPhone14 that base.part_of puts into the training part."""
    return next(f"csafe:iPhone14_{u}" for u in range(1, 9) if part_of("train", f"csafe:iPhone14_{u}") == "train")


def census_row(path, split, device, camera=("Maker", "Phone"), band="95-96", group="primary", progressive=False,
               set_="synthetic"):
    return dict(path=path, set=set_, make=camera[0], model=camera[1], device=device, quality=96, progressive=progressive,
                megapixels=12.0, band=band, split=split, train_ok=True, group=group, reason="", scene="")


def write_census(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def camera_of(index):
    """The camera of test device TEST_DEVICES[index]."""
    if index < 2:
        return "Apple", "iPhone 14"
    if index == 2:
        return "samsung", "SM-N970F"
    return ("Maker", f"Phone {index}") if index < 22 else ("Camera", f"Model {index}")


class SyntheticStudy:
    """A work folder sealed for a confirmation, as the stages leave it: the finalist declarations of a screening
    summary, a census and its scenes, writer receipts, training and ensemble records, development scores and the
    development record of WINNER, whose rungs CONFIRMED the test confirms. With `reported` the census holds the
    processed and diagnostic test photos EDITED and DIAGNOSTIC; without, it is the same study without them."""

    def __init__(self, root, reported):
        from suite import screening_summary

        self.work, self.reported = Path(root) / ("with" if reported else "without"), reported
        (self.work / "scores").mkdir(parents=True)
        summary = self.work / "screening" / "screen" / "summary.json"
        summary.parent.mkdir(parents=True)
        summary.write_text(json.dumps(screening_summary(mode2=None)))
        done = run_server("main_variants.py", "--finalist", "juniward|grow1", "--finalist", "juniward|hfz8", "--finalist",
                          "jmipod|grow1", "--variants", self.work / "variants.json", "--families",
                          self.work / "families.json", "--screening", summary)
        assert done.returncode == 0, done.stderr
        self.rows = self.census()
        write_census(self.work / "census.csv", self.rows)
        # The CPU stage records the partition the census was cut with beside it; the seal compares it.
        (self.work / "census-partition.json").write_text("{}")
        # A scene of two processed photos and a primary one: the cohort keeps the primary photo, the processed
        # group one of the other two.
        scenes = [["test/edited-b.jpg", "test/edited-c.jpg", "test/p0007.jpg"]] if reported else []
        (self.work / "scenes.json").write_text(json.dumps(dict(groups=scenes)))
        (self.work / "photo-digests.json").write_text(json.dumps({r["path"]: digest(r["path"]) for r in self.rows}))
        with (self.work / "stego.jsonl").open("w") as stream:
            for r in self.rows:
                for variant in VARIANTS if r["split"] == "test" else ():
                    stream.write(json.dumps(dict(path=r["path"], variant=variant, status="ok", recovered=True,
                                                 cover_sha256=digest(r["path"]),
                                                 jpeg_sha256=self.input(r["path"], variant))) + "\n")
        self.models()
        self.development = {model: "".join(self.line(r, part_of(r["split"], r["device"]), v, model)
                                           for r in self.rows for v in self.dev_variants(r, wanted))
                            for model, wanted in {**MODELS, f"S-{WINNER}": VARIANTS}.items()}
        for model, text in self.development.items():
            (self.work / "scores" / f"{model}.jsonl").write_text(text)
        (self.work / "targeted").mkdir()
        (self.work / "targeted" / "scores.jsonl").write_text("".join(
            json.dumps(dict(path=r["path"], variant="original", part="B", input_sha256=digest(r["path"]),
                            device=r["device"], band=r["band"], group="primary", chi2=0.0)) + "\n"
            for r in self.rows if part_of(r["split"], r["device"]) == "B"))
        self.record()

    def census(self):
        """Training photos of the cameras seen in training (a CSAFE iPhone14 unit among them), 200 half-A photos on
        10 devices, 1,000 half-B photos on 40, TEST_PHOTOS test photos on TEST_DEVICES (every eleventh of quality
        99-100, every seventh progressive) and, with `reported`, the processed and diagnostic test photos."""
        rows, self.clean = [], {}

        def add(path, split, device, clean=None, **options):
            rows.append(census_row(path, split, device, **options))
            self.clean[path] = clean
        add("train/csafe.jpg", "train", training_unit(), camera=("Apple", "iPhone 14"))
        for k, device in enumerate(devices("floreview:T", 9, "train"), 3):
            add(f"train/seen{k}.jpg", "train", device, camera=("Maker", f"Phone {k}"))
        for i, device in enumerate(d for d in devices("vision:A", 10, "A") for _ in range(20)):
            add(f"A/{i:04d}.jpg", "train", device, clean=(i + 0.5) / 200)
        for i, device in enumerate(d for d in devices("vision:B", 40, "B") for _ in range(25)):
            add(f"B/{i:04d}.jpg", "train", device, clean=(i + 0.5) / 1000)
        for j in range(TEST_PHOTOS):
            add(f"test/p{j:04d}.jpg", "test", TEST_DEVICES[j % 40], clean=(j + 0.5) / TEST_PHOTOS,
                camera=camera_of(j % 40), band="99-100" if j % 11 == 0 else "95-96", progressive=j % 7 == 3)
        if self.reported:
            add(EDITED[0], "test", "vision:D05", camera=("Maker", "Phone 5"), group="edited")
            for path in EDITED[1:]:
                add(path, "test", "model:camera model 30", camera=("Camera", "Model 30"), group="edited")
            add(DIAGNOSTIC[0], "test", "diagnostic:model:canon eos 5d", camera=("Canon", "Canon EOS 5D"),
                group="diagnostic", set_="alaska")
            add(DIAGNOSTIC[1], "test", "diagnostic:unknown:unsplash", camera=("", ""), group="diagnostic",
                progressive=True, set_="unsplash")
        return rows

    def models(self):
        """The learning-curve records of every Mode 1 finalist (WINNER the least caught: the registered curve family),
        the two networks and the D and E ensembles of WINNER, with their receipts and score identities."""
        for family in json.loads((self.work / "families.json").read_text()):
            for load in ("0.05", "0.1"):
                self.run(f"B1-{family['name']}-{load}", dict(val_tpr1=0.1 if family["name"] == WINNER else 0.5,
                                                             stopped="converged", plateau_reached=True))
        for model in MODELS:
            if model in (B_RUN, C_RUN):
                self.run(model, dict(stopped="converged", plateau_reached=True))
                identity = hashlib.sha256((self.work / "runs" / model / "best.pt").read_bytes()).hexdigest()
            else:
                ensemble = self.work / "dctr" / WINNER / (model.replace(f"-{WINNER}", "") + ".pkl")
                ensemble.parent.mkdir(parents=True, exist_ok=True)
                ensemble.write_bytes(model.encode())
                identity = hashlib.sha256(ensemble.read_bytes()).hexdigest()
                ensemble.with_suffix(".json").write_text(json.dumps(dict(checkpoint_sha256=identity)))
            (self.work / "scores" / f"{model}.jsonl.model").write_text(identity + "\n")
        for model in [*MODELS, f"S-{WINNER}"]:
            (self.work / "scores" / f"{model}.jsonl.recipe").write_text("synthetic recipe\n")

    def run(self, name, result):
        folder = self.work / "runs" / name
        folder.mkdir(parents=True)
        for file in TRAINING_FILES:
            (folder / file).write_text(json.dumps(result) if file == "results.json" else f"{name} {file}")
        (folder / "checkpoints.sha256").write_text("".join(
            f"{hashlib.sha256((folder / file).read_bytes()).hexdigest()}  {file}\n" for file in TRAINING_FILES))

    def record(self):
        """admit-dev.json: WINNER proposes the second rung with every judge's model frozen and its power reached."""
        from seal import development_inputs

        chosen = {load: dict(B=B_RUN, C=C_RUN, D=f"D-{WINNER}-{load}", E=f"E-{WINNER}-{load}") for load in CONFIRMED}
        family = dict(mode=1, loads=list(LOADS), proposed=CONFIRMED[-1], last_passing=CONFIRMED[-1], add_rungs=[],
                      rungs=[dict(load=load, variant=f"{WINNER}-{load}", status="pass", judges={}, reasons=[])
                             for load in LOADS],
                      monotonicity_violations={}, chosen_models=chosen, null_test=dict(required=False, passes=True),
                      positive_control=True, power=dict(load=CONFIRMED[-1], reached=True, worst_projected=0.005,
                                                        target=0.01, test_devices=40, judges={}))
        dev = dict(stage="dev", rehearsal_relaxed=False, margin=dict(family=WINNER, margin=0.0, gain=0.0),
                   coverage=dict(factor=1.0, cells=[], studies=200, rounds=2000), bands=[], band_results={},
                   pooling={f"{WINNER}|{j}": dict(pool="max") for j in "BCDE"}, families={WINNER: family},
                   winners={"1": WINNER}, analysis_seed=20261112, analysis_inputs=development_inputs(self.work))
        (self.work / "admit-dev.json").write_text(json.dumps(dev))

    def input(self, path, variant):
        return digest(path) if variant == "original" else digest(path + "|" + variant)

    def pooled(self, path, variant):
        """A photo's pooled score: its clean value, for the first rung's stego as well (nothing to find there), and
        half a unit more for the second rung's. A processed photo's stego is always caught and its original never
        flagged; a diagnostic photo is flagged either way."""
        if path in EDITED:
            return 0.1 if variant == "original" else 0.999
        if path in DIAGNOSTIC:
            return 0.999
        return min(0.999, self.clean[path] + 0.5) if variant == VARIANTS[1] else self.clean[path]

    def line(self, row, part, variant, model):
        common = dict(path=row["path"], variant=variant, part=part, input_sha256=self.input(row["path"], variant),
                      device=row["device"], band=row["band"])
        if model.startswith("S-"):  # the selection maps of the secondary mode (dctr_judge.score_job)
            return json.dumps(dict(common, load="0.05", grid=[[0, 0]], sums=[1.0])) + "\n"
        value = self.pooled(row["path"], variant)
        return json.dumps(dict(common, group=row["group"], max=value, mean=value, top5=value)) + "\n"

    @staticmethod
    def dev_variants(row, wanted):
        part = part_of(row["split"], row["device"])
        return ("original", *wanted) if part == "A" else ("original",) if part == "B" else ()

    def seal(self):
        """seal.py write, the seal's SHA-256 recorded (RECORDED-dev) and the test opened under it."""
        done = run_server("seal.py", "write", "--work", self.work)
        assert done.returncode == 0, done.stderr
        sealed = hashlib.sha256((self.work / "dev-seal.json").read_bytes()).hexdigest()
        for name in ("RECORDED-dev", "test-opened"):
            (self.work / name).write_text(sealed + "\n")

    def score_test(self, omit=(), override=None):
        """Every job's score file: its development rows as sealed, then the test rows of the cohort and the reported
        photos, as the scorers write them (base.scored_photos). The rows `omit` names by (model, photo, variant) are
        left out; `override` maps such a key to fields its row takes instead."""
        reported = REPORTED if self.reported else ()
        photos = [r for r in self.rows if r["path"].startswith("test/p") or r["path"] in reported]
        for model, wanted in {**MODELS, f"S-{WINNER}": VARIANTS}.items():
            lines = []
            for r in photos:
                for variant in ("original", *wanted):
                    key = (model, r["path"], variant)
                    if key not in omit:
                        row = dict(json.loads(self.line(r, "test", variant, model)), **(override or {}).get(key, {}))
                        lines.append(json.dumps(row) + "\n")
            (self.work / "scores" / f"{model}.jsonl").write_text(self.development[model] + "".join(lines))

    def receipts(self):
        """confirmation.py --write for every job of the sealed plan, as the stages run it after scoring."""
        plan = json.loads((self.work / "dev-seal.json").read_text())["plan"]
        return [run_server("confirmation.py", "--work", self.work, "--write", *line.split("|")) for line in plan]

    def confirm(self):
        with patch.dict(os.environ, VOLUME=str(self.work)):
            done = run_server("admit.py", "--work", self.work, "--stage", "confirm", "--open-test")
        assert done.returncode == 0, done.stderr
        return json.loads((self.work / "admit-confirm.json").read_text())

    def report(self):
        done = run_server("final_report.py", "--work", self.work, "--local-preview")
        assert done.returncode == 0, done.stderr
        return json.loads((self.work / "final-report.json").read_text()), (self.work / "final-report.md").read_text()


class SyntheticConfirmationTests(unittest.TestCase):
    def test_a_confirmation_reports_every_group_and_admits_as_without_the_reported_photos(self):
        """The required verification of AUD-021-FUN011: a confirmation whose census holds processed and diagnostic
        test photos scores them in every job, reports both groups beside the registered groups of the primary
        cohort for every judge at each rung, and decides exactly as the same study without them."""
        outcomes, receipted = {}, {}
        with TemporaryDirectory() as root:
            for reported in (True, False):
                study = SyntheticStudy(root, reported)
                study.seal()
                study.score_test()
                for done in study.receipts():
                    self.assertEqual(done.returncode, 0, done.stderr)
                marker = json.loads((study.work / "dctr" / WINNER / "test.done").read_text())
                receipted[reported] = {photo for rows in marker["score_rows"].values() for photo, _, _ in rows}
                outcomes[reported] = (study.confirm(), *study.report())
        from report import ANOTHER_UNIT, COHORT, PROCESSED, PROGRESSIVE, REPORT_GROUPS, TOP_QUALITY, UNSEEN_MODEL
        from report import DIAGNOSTIC as DIAGNOSTIC_GROUP

        (decision, report, markdown), (alone, alone_report, _) = outcomes[True], outcomes[False]
        # Every job's receipt binds the reported photos' rows beside the cohort's; the admission is the same: every
        # judge's E, bounds, support and status at every rung, and the admitted rung.
        self.assertEqual(receipted[True] - receipted[False], set(REPORTED))
        self.assertEqual(decision["decisions"], alone["decisions"])
        result = decision["decisions"]["1|all bands"]
        self.assertEqual((result["admitted"], [s["status"] for s in result["steps"]]), ("0.01", ["pass", "fail"]))
        table = {(c["load"], c["judge"], c["group"]): c for c in report["report_groups"]}
        for step in result["steps"]:
            for judge, j in step["judges"].items():
                with self.subTest(load=step["load"], judge=judge):
                    self.assertEqual({g for load, name, g in table if (load, name) == (step["load"], judge)},
                                     {COHORT, *REPORT_GROUPS})
                    self.assertEqual(table[step["load"], judge, COHORT]["excess"], j["excess"])
        fields = ("photos", "assigned", "physical_devices", "model_keys", "indicative", "excess", "tpr", "fpr")
        first = {g: tuple(table["0.01", "B", g][k] for k in fields) for g in (COHORT, *REPORT_GROUPS)}
        false_alarms = 13 / TEST_PHOTOS  # the clean test values above B's threshold 0.9895
        self.assertEqual(first, {
            COHORT: (1200, 1200, 22, 18, False, 0.0, false_alarms, false_alarms),
            ANOTHER_UNIT: (60, 60, 2, 0, True, 0.0, 0.0, 0.0),
            UNSEEN_MODEL: (870, 870, 11, 18, False, 0.0, 13 / 870, 13 / 870),
            TOP_QUALITY: (110, 110, 22, 18, False, 0.0, 2 / 110, 2 / 110),
            PROGRESSIVE: (171, 171, 22, 18, False, 0.0, 1 / 171, 1 / 171),
            PROCESSED: (2, 2, 1, 1, True, 1.0, 1.0, 0.0),
            DIAGNOSTIC_GROUP: (2, 2, 0, 2, True, 0.0, 1.0, 1.0)})
        self.assertIn("| 1 | all bands | 0.01 | B | processed | 1.0000 | 1.0000 | 0.0000 | 2 / 2 | 1 | 1 | indicative |",
                      markdown)
        # Without the reported photos the report has the registered groups of the cohort alone, the same numbers.
        self.assertEqual(alone_report["report_groups"],
                         [c for c in report["report_groups"] if c["group"] not in (PROCESSED, DIAGNOSTIC_GROUP)])

    def test_a_missing_or_changed_reported_row_is_refused_like_a_cohort_row(self):
        """The receipts of a confirmation job expect the reported rows: a job without one, or with one of another
        input, gets no receipt; complete, it gets one."""
        with TemporaryDirectory() as root:
            study = SyntheticStudy(root, True)
            study.seal()
            for kind, name, jobs, model, photo in (("gpu", B_RUN, ",".join(VARIANTS), B_RUN, EDITED[0]),
                                                   ("cpu", WINNER, ",".join(CONFIRMED), f"E-{WINNER}-0.02", DIAGNOSTIC[1])):
                key = (model, photo, "original")
                for case, refusal in ((dict(omit={key}), "1 test rows missing"),
                                      (dict(override={key: dict(input_sha256="0" * 64)}), "score input or cohort mismatch")):
                    study.score_test(**case)
                    done = run_server("confirmation.py", "--work", study.work, "--write", kind, name, jobs)
                    with self.subTest(job=name, refusal=refusal):
                        self.assertNotEqual(done.returncode, 0)
                        self.assertIn(refusal, done.stderr)
                study.score_test()
                done = run_server("confirmation.py", "--work", study.work, "--write", kind, name, jobs)
                self.assertEqual(done.returncode, 0, done.stderr)


class GroupDefinitionTests(unittest.TestCase):
    def test_the_reported_photos_are_the_processed_and_diagnostic_test_photos_one_per_scene_and_group(self):
        """base.reported_photos and base.scored_photos; the cohort (base.representatives) stays the primary group's."""
        from base import representatives, reported_photos, scored_photos

        (trained,), (a_device,) = devices("vision:T", 1, "train"), devices("vision:A", 1, "A")
        rows = [census_row("train/t1.jpg", "train", trained), census_row("A/a1.jpg", "train", a_device),
                census_row("test/p1.jpg", "test", "vision:D01"), census_row("test/p2.jpg", "test", "vision:D01"),
                census_row("test/p3.jpg", "test", "vision:D02"),
                census_row("test/e1.jpg", "test", "vision:D01", group="edited"),
                census_row("test/e2.jpg", "test", "vision:D01", group="edited"),
                census_row("test/e3.jpg", "test", "vision:D02", group="edited"),
                census_row("alaska/d1.jpg", "test", "diagnostic:model:canon eos 5d", group="diagnostic"),
                census_row("unsplash/d2.jpg", "test", "diagnostic:unknown:unsplash", group="diagnostic"),
                census_row("train/x.jpg", "excluded", trained, group="edited")]
        scenes = [["test/p1.jpg", "test/p2.jpg"], ["test/e1.jpg", "test/e2.jpg"], ["test/p3.jpg", "test/e3.jpg"]]
        with TemporaryDirectory() as directory:
            census, scene_file = Path(directory) / "census.csv", Path(directory) / "scenes.json"
            write_census(census, rows)
            scene_file.write_text(json.dumps(dict(groups=scenes)))
            cohort, reported = representatives(census, scene_file), reported_photos(census, scene_file)
            scored = scored_photos(census, scene_file)
        self.assertEqual({part: sorted(photos) for part, photos in cohort.items()},
                         {"train": ["train/t1.jpg"], "A": ["A/a1.jpg"], "test": ["test/p1.jpg", "test/p3.jpg"]})
        self.assertEqual(sorted(reported), ["alaska/d1.jpg", "test/e1.jpg", "test/e3.jpg", "unsplash/d2.jpg"])
        self.assertEqual({part: sorted(photos) for part, photos in scored.items()},
                         {"train": ["train/t1.jpg"], "A": ["A/a1.jpg"],
                          "test": ["alaska/d1.jpg", "test/e1.jpg", "test/e3.jpg", "test/p1.jpg", "test/p3.jpg",
                                   "unsplash/d2.jpg"]})

    def test_each_test_photo_is_in_the_registered_groups_its_census_row_names(self):
        from report import ANOTHER_UNIT, DIAGNOSTIC, PROCESSED, PROGRESSIVE, TOP_QUALITY, UNSEEN_MODEL, group_members

        (trained,), (a_device,) = devices("vision:T", 1, "train"), devices("vision:A", 1, "A")
        rows = [census_row("train/unit.jpg", "train", training_unit(), camera=("Apple", "iPhone 14")),
                census_row("train/seen.jpg", "train", trained, camera=("Maker", "Phone 3")),
                census_row("A/a.jpg", "train", a_device, camera=("Other", "Camera")),
                census_row("t/unit9.jpg", "test", "csafe:iPhone14_9", camera=("Apple", "iPhone 14")),
                census_row("t/note.jpg", "test", "csafe:note10_9", camera=("samsung", "SM-N970F")),
                census_row("t/q99.jpg", "test", "vision:D03", camera=("Maker", "Phone 3"), band="99-100"),
                census_row("t/progressive.jpg", "test", "model:camera x", camera=("Camera", "X"), progressive="True"),
                census_row("t/half-a-camera.jpg", "test", "model:other camera", camera=("Other", "Camera")),
                census_row("t/seen.jpg", "test", "vision:D04", camera=("Maker", "Phone 3"), progressive="False"),
                census_row("t/edited.jpg", "test", "vision:D04", group="edited", band="99-100"),
                census_row("t/diagnostic.jpg", "test", "diagnostic:model:canon eos 5d", group="diagnostic"),
                census_row("t/excluded.jpg", "excluded", "vision:D04", camera=("New", "Camera"))]
        self.assertEqual(group_members(rows), {
            "t/unit9.jpg": (ANOTHER_UNIT,), "t/note.jpg": (UNSEEN_MODEL,), "t/q99.jpg": (TOP_QUALITY,),
            "t/progressive.jpg": (UNSEEN_MODEL, PROGRESSIVE), "t/half-a-camera.jpg": (UNSEEN_MODEL,), "t/seen.jpg": (),
            "t/edited.jpg": (PROCESSED,), "t/diagnostic.jpg": (DIAGNOSTIC,)})

    def test_a_group_table_flags_scores_above_the_threshold_and_marks_small_groups_indicative(self):
        from report import COHORT, INDICATIVE_DEVICES, INDICATIVE_PHOTOS, PROCESSED, UNSEEN_MODEL, group_cells

        members = {"p1": (COHORT, UNSEEN_MODEL), "p2": (COHORT,), "p3": (COHORT, UNSEEN_MODEL), "r1": (PROCESSED,),
                   "r2": (PROCESSED,)}
        pairs = {"p1": (0.2, 0.9, "vision:D01"), "p2": (0.6, 0.5, "model:x"), "p3": (0.5, 0.2, "vision:D02"),
                 "r1": (0.7, 0.8, "vision:D01")}  # r2 has no pair of scores; 0.5 is not above the threshold 0.5
        self.assertEqual(group_cells(members, pairs, 0.5), [
            dict(group=COHORT, assigned=3, photos=3, physical_devices=2, model_keys=1, indicative=True,
                 excess=0.0, tpr=1 / 3, fpr=1 / 3),
            dict(group=UNSEEN_MODEL, assigned=2, photos=2, physical_devices=2, model_keys=0, indicative=True,
                 excess=0.5, tpr=0.5, fpr=0.0),
            dict(group=PROCESSED, assigned=2, photos=1, physical_devices=1, model_keys=0, indicative=True,
                 excess=0.0, tpr=1.0, fpr=1.0)])
        self.assertEqual(group_cells({"r2": (PROCESSED,)}, {}, 0.5),
                         [dict(group=PROCESSED, assigned=1, photos=0, physical_devices=0, model_keys=0, indicative=True)])
        self.assertEqual((INDICATIVE_DEVICES, INDICATIVE_PHOTOS), (10, 100))
        for photos, units, keys, indicative in ((100, 10, 0, False), (99, 10, 0, True), (100, 9, 1, True)):
            devices_ = [f"vision:D{k}" for k in range(units)] + [f"model:m{k}" for k in range(keys)]
            pairs = {f"p{i}": (0.0, 1.0, devices_[i % len(devices_)]) for i in range(photos)}
            (cell,) = group_cells({p: (COHORT,) for p in pairs}, pairs, 0.5)
            with self.subTest(photos=photos, units=units):
                self.assertEqual((cell["physical_devices"], cell["model_keys"], cell["indicative"]),
                                 (units, keys, indicative))

    def test_the_training_free_tests_show_the_reported_photos_in_their_group_breakdown_alone(self):
        """report.summarize: the overall, matched, band, size and seen-model results and the clean false alarms are
        the primary cohort's, with or without the processed and diagnostic rows beside it."""
        from report import summarize

        def row(path, variant, part, value, device, group="primary", band="95-96", seen=True):
            return dict(path=path, variant=variant, part=part, group=group, band=band, megapixels=12.0,
                        device=f"vision:D{device % 7}", set="synthetic", seen_model=seen, chi2=value)
        primary = [row(f"B/{i}", "original", "B", i / 60, i) for i in range(60)]
        for i in range(40):
            band, seen = ("99-100" if i % 4 == 0 else "95-96"), i % 3 != 0
            primary += [row(f"p{i}", "original", "test", i / 40, i, band=band, seen=seen),
                        row(f"p{i}", "v", "test", i / 40 + 0.3, i, band=band, seen=seen)]
        others = [row(f"{group}{i}", variant, "test", 0.99, i, group=group, band="99-100", seen=False)
                  for group in ("edited", "diagnostic") for i in range(3) for variant in ("original", "v")]
        both, alone = summarize(primary + others, ["chi2"])["chi2"], summarize(primary, ["chi2"])["chi2"]
        self.assertEqual(both["clean_false_alarms"], alone["clean_false_alarms"])
        result, cohort = both["variants"]["v"], alone["variants"]["v"]
        self.assertEqual(sorted(result["by_group"]), ["diagnostic", "edited", "primary"])
        self.assertEqual(result["by_group"]["primary"], cohort["by_group"]["primary"])
        self.assertEqual(result["by_group"]["edited"]["stego_photos"], 3)
        self.assertEqual({k: v for k, v in result.items() if k != "by_group"},
                         {k: v for k, v in cohort.items() if k != "by_group"})


if __name__ == "__main__":
    from suite import main
    main()
