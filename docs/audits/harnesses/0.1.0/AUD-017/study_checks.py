"""Exercise the JPEG study's assignment and inference rules on synthetic inputs."""
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

SERVER = Path(__file__).resolve().parents[5] / "studies/jpeg/server"
sys.path.insert(0, str(SERVER))

import admit
import base
import census
import confirmation
import main_variants
import make_stego
import score_grid
import screen
import screen_cnn
import seal
import source_roster
import windows


FAMILY = "m1ju-full"
FIT = "csafe:iPhone14_3"
LOADS = ("0.01", "0.02", "0.05", "0.1", "0.2")
RUNGS = [f"{FAMILY}-{load}" for load in LOADS]


def write_csv(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def json_lines(path, rows):
    with path.open("w") as stream:
        for row in rows:
            print(json.dumps(row), file=stream)


def run(script, *args):
    return subprocess.run(
        [sys.executable, "-IB", SERVER / script, *args],
        check=True, text=True, stdout=subprocess.PIPE,
    ).stdout


def manifests(work, *options):
    variants, families = work / "variants.json", work / "families.json"
    paths = ("--variants", variants, "--families", families)
    run("main_variants.py", "--finalist", "juniward|grow1", *paths, *options)
    run("main_variants.py", "--check", *paths)
    return json.loads(families.read_text()), json.loads(variants.read_text())


def assignment(work, manifest, variant, shard=None):
    """Observe the planner at dispatch, stopping before any JPEG or writer job."""
    class Dispatched(Exception):
        pass

    selected = set()

    def capture(frame, event, arg):
        if event == "call" and frame.f_code is make_stego.write_photos.__code__:
            state = frame.f_locals
            allowed = state["allowed"][variant, "train"]
            selected.update(r["path"] for r in state["rows"] if r["path"] in allowed)
            raise Dispatched

    argv = ["make_stego.py", "--lab", sys.executable, "--work", str(work),
            "--photos", str(work), "--census", str(work / "census.csv"),
            "--variants", str(manifest), "--only", variant]
    if shard:
        argv.extend(["--shard", shard])
    previous = sys.getprofile()
    with patch.object(sys, "argv", argv), patch.object(
        subprocess, "check_output", return_value="stego-lab synthetic"
    ) as version:
        try:
            sys.setprofile(capture)
            make_stego.main()
        except Dispatched:
            version.assert_called_once_with([sys.executable, "--version"], text=True)
            return selected
        finally:
            sys.setprofile(previous)
    raise AssertionError("planner never dispatched")


def training_rows():
    return [dict(path=f"p{i}", split="train", device=FIT) for i in range(12000)]


def cohort(work, size, *, test_devices=0, test_size=None):
    rows = []
    parts = {}
    for part in ("A", "B"):
        keys = [f"model:synthetic {i}" for i in range(2000)
                if base.part_of("train", f"model:synthetic {i}") == part
                and not census.held_out(f"model:synthetic {i}")][:40]
        if len(keys) != 40:
            raise AssertionError("fixture lacks the required device groups")
        parts[part] = [dict(path=f"{part}{i}", device=keys[i % 40],
                            split="train", band="95-96") for i in range(size)]
        rows.extend(parts[part])
    held = [f"model:synthetic {i}" for i in range(2000)
            if census.held_out(f"model:synthetic {i}")][:test_devices]
    if len(held) != test_devices:
        raise AssertionError("not enough held-out devices")
    if test_size is None:
        test_size = test_devices
    test = [dict(path=f"T{i}", device=held[i % test_devices], split="test", band="95-96")
            for i in range(test_size)]
    rows.extend(test)
    if test:
        parts["test"] = test
    write_csv(work / "census.csv", rows)
    (work / "scenes.json").write_text('{"groups":[]}')
    (work / "scores").mkdir()
    return parts


def score(row, part, variant, value):
    return dict(row, part=part, variant=variant, max=value, mean=value, top5=value)


def write_curve(work, data, *, limited=False):
    """Generate the twelve model records read by the development calculation."""
    (work / "curve.json").write_text(json.dumps(dict(family=FAMILY)))
    for size in (2500, 5000, 10000):
        for seed in (1, 2):
            for load in ("0.05", "0.1"):
                suffix = "" if size == 10000 else f"-{size}"
                model = f"B{seed}-{FAMILY}{suffix}-{load}"
                folder = work / "runs" / model
                folder.mkdir(parents=True)
                variant = f"{FAMILY}-{load}"
                converged = not limited or size != 5000
                result = dict(
                    args=dict(seed=seed, variants=variant, train_photos=size if suffix else 0),
                    photos=dict(train=size, train_ids=hashlib.sha256(str(size).encode()).hexdigest()),
                    val_tpr1=1.0, stopped="converged" if converged else "max epochs",
                    plateau_reached=converged,
                )
                (folder / "results.json").write_text(json.dumps(result))
                rows = [score(r, "A", "original", 0.1) for r in data["A"]]
                rows.extend(score(r, "A", variant, 0.9) for r in data["A"])
                json_lines(work / "scores" / f"{model}.jsonl", rows)


def control_case(work):
    """Supply decision inputs, not trained checkpoints or a confirmation seal."""
    data = cohort(work, 1000, test_devices=100)
    write_curve(work, data)
    # Include the geometric midpoint so that the bracket needs no further scores.
    loads = ("0.01", "0.0141", *LOADS[1:])
    family = dict(name=FAMILY, mode=1, rungs=[f"{FAMILY}-{load}" for load in loads])
    originals = [score(r, part, "original", 0.9 if i % 100 == 0 else 0.1)
                 for part in ("A", "B") for i, r in enumerate(data[part])]
    for load in loads:
        variant = f"{FAMILY}-{load}"
        kept = data["A"][1:2] if load == "0.2" else data["A"]
        scores = [score(r, "A", variant, 0.9 if load != "0.01" or i % 100 == 0 else 0.1)
                  for i, r in enumerate(kept)]
        for head in ("B1", "B2", "C", "D", "E"):
            model = f"{head}-{variant}"
            folder = work / "runs" / model
            if head in ("B1", "B2", "C") and not folder.exists():
                folder.mkdir()
                (folder / "results.json").write_text('{"stopped":"converged"}')
            json_lines(work / "scores" / f"{model}.jsonl", originals + scores)
    args = SimpleNamespace(work=work, census=work / "census.csv")
    result = admit.development(args, admit.Scores(work), [family], np.random.default_rng(17))
    return result, seal.plan(result, [family])


def frozen_proposal(work):
    """Exercise the decision and receipt readers, not deployment or seal creation."""
    family = dict(name=FAMILY, mode=1, rungs=RUNGS)
    heads = {"B": "B1", "C": "C", "D": "D", "E": "E"}
    chosen = {load: {j: f"{head}-{FAMILY}-{load}" for j, head in heads.items()}
              for load in LOADS}
    plan = dict(loads=LOADS, proposed="0.05", chosen_models=chosen,
                power=dict(reached=True), null_test=dict(required=False, passes=True))
    band = "95-96"
    dev = dict(margin=dict(family=FAMILY, margin=0), coverage=dict(factor=1),
               winners={"1": FAMILY}, families={FAMILY: plan}, bands=[band],
               band_results={band: dict(winners={"1": None}, families={})},
               pooling={f"{FAMILY}|{j}": dict(pool="max") for j in heads})
    (work / "families.json").write_text(json.dumps([family]))
    (work / "admit-dev.json").write_text(json.dumps(dev))
    (work / "dev-seal.json").write_text(json.dumps(dict(plan=seal.plan(dev, [family]))))
    return family, dev


def null_sets(work, twins):
    """Use source numbers as feature markers to see where each scene goes."""
    devices = [f"model:fixture {i}" for i in range(500)]
    extra = [d for d in devices if not census.held_out(d)
             and base.part_of("train", d) == "train"][:80]
    names = ("coin", "hidden")
    photos, features, receipts = {}, {}, []
    directions = np.full((2, 63, screen.CLASSES), 10, dtype=np.int32)
    rows = twins + [dict(device=d, path=d) for d in extra]
    for i, row in enumerate(rows):
        path = row["path"]
        photos[path] = dict(device=row["device"], index={"coin": 0, "hidden": 1},
                            map_at=[[0, 0], [0, 0]], dir_all=directions, dir_up=directions // 2)
        marker = [0 if i < len(twins) else i]
        features[path] = dict(map_stego={name: marker for name in names})
        for pos, name in enumerate(names):
            receipts.append(dict(path=path, variant=name, recovered=True,
                                 stats=dict(secret_bytes=pos), luma_sites_sha256="0" * 64))
    json_lines(work / "stego.jsonl", receipts)
    args = SimpleNamespace(work=work, min_photos=20)
    _, tasks = screen.null_test(args, photos, names, work, features, set(photos))
    intersections = []
    for name, _, path, _ in tasks:
        with np.load(path) as arrays:
            if set(arrays["train_c"].flat) & set(arrays["map_c"].flat):
                intersections.append(name)
    print("null sets", len(rows), "pairs; folds with the same scene on both sides", intersections)
    return len(tasks), intersections


class StudyChecks(unittest.TestCase):
    def setUp(self):
        self.assertFalse(base.partition_settings())
        self.assertFalse(admit.RELAXED)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)

    def test_roster_identifiers_and_exposure_paths(self):
        signature, payload = source_roster.verified_manifest()
        rows = [json.loads(line) for line in payload.splitlines()]
        self.assertEqual(len(rows), 29271)
        paths = {r["path"] for r in rows}
        self.assertEqual(len(paths), len(rows))
        self.assertEqual(len({(r["url"], r.get("offset")) for r in rows}), len(rows))
        exposed = json.loads((SERVER / "exposed.json").read_bytes())["photos"]
        self.assertEqual(len(exposed), 510)
        self.assertEqual(len(paths & {r["path"] for r in exposed}), len(exposed))
        print("roster", signature, "rows", len(rows), "exposure paths", len(exposed))
        for field in ("sha256", "sha1", "crc"):
            known = [r[field] for r in rows if field in r]
            print(field, len(known), "distinct", len(set(known)))
            self.assertEqual(len(known), len(set(known)))
        print("without a file digest or CRC",
              sum(not {"sha256", "sha1", "crc"}.intersection(r) for r in rows))

    def test_representatives_are_chosen_before_scores_and_exposure_follows_bytes(self):
        data = cohort(self.work, 10)
        paths = [r["path"] for r in data["A"][:2]]
        (self.work / "scenes.json").write_text(json.dumps(dict(groups=[paths])))
        selected, other = sorted(paths, key=lambda p: hashlib.sha256(p.encode()).digest())
        row = next(r for r in data["A"] if r["path"] == other)
        json_lines(self.work / "scores" / "model.jsonl", [score(row, "A", "original", 0.5)])
        scores = admit.Scores(self.work)
        self.assertEqual(len(scores.eligible_photos("A")), 9)
        self.assertIn(selected, scores.eligible_photos("A"))
        self.assertEqual(scores.rows("model", "A"), [])
        digest = hashlib.sha256(b"synthetic").hexdigest()
        self.assertEqual(census.exposed_paths(data["A"], [{"path": selected}],
                                             dict.fromkeys(paths, digest)), set(paths))

    def test_score_grid_and_false_alarm_edges(self):
        for size in (64, 65, 127, 128, 129, 255):
            starts = score_grid.grid(size)
            covered = {block for start in starts for block in range(start, start + 64)}
            self.assertEqual(covered, set(range(size)))
            self.assertEqual(len(starts), len(set(starts)))
        self.assertEqual(score_grid.pooled([9, 1, 2, 5, 3, 4]),
                         {"max": 9, "mean": 4, "top5": 4.6})
        for count, threshold in ((99, 98), (100, 98), (101, 99), (200, 197)):
            self.assertEqual(base.threshold_at(list(range(count)), 0.01), threshold)
        values = [(0.5, i % 40) for i in range(1000)]
        result = admit.excess(values, values, values, 0.05, np.random.default_rng(5), rounds=50)
        self.assertEqual(result["fpr"], 0)
        self.assertAlmostEqual(result["roc_fpr"], 0.01)
        self.assertAlmostEqual(result["roc_tpr"], 0.01)
        self.assertGreater(result["upper_exact"], 0)
        self.assertAlmostEqual(admit.average_bound(1, 100, 0.025, upper=False), 0.00025)
        self.assertAlmostEqual(admit.average_bound(99, 100, 0.025), 0.99975)

    def test_shards_partition_the_single_worker_assignment(self):
        write_csv(self.work / "census.csv", training_rows())
        manifests(self.work)
        for manifest, variant in ((SERVER / "screen-variants.json", "s1-keep2-0.02"),
                                  (self.work / "variants.json", RUNGS[0])):
            with self.subTest(variant=variant):
                full = assignment(self.work, manifest, variant)
                actual = [assignment(self.work, manifest, variant, f"{i}/2") for i in range(2)]
                expected = [{p for p in full if int(hashlib.sha256(p.encode()).hexdigest(), 16) % 2 == i}
                            for i in range(2)]
                print("assignment", variant, "single", len(full), "expected",
                      list(map(len, expected)), "observed", list(map(len, actual)))
                self.assertEqual([len(a ^ e) for a, e in zip(actual, expected)], [0, 0])

    def test_main_caps_cannot_reuse_the_screening_paths(self):
        rows = training_rows()
        reserved = set(base.screening_photos(rows))
        self.assertEqual(len(reserved), 2000)
        families, variants = manifests(self.work)
        self.assertFalse(base.capped(rows, "train", 10000) & reserved)
        self.assertFalse(base.capped(rows, "train", 20000) & reserved)
        with self.subTest(case="different positive caps"), self.assertRaises(ValueError):
            variants[0]["max_photos"]["train"] = 2500
            main_variants.check_manifests(families, variants)
        variants[0]["max_photos"]["train"] = 0
        try:
            main_variants.check_manifests(families, variants)
        except ValueError:
            return
        selected = base.capped(rows, "train", variants[0]["max_photos"]["train"])
        self.assertEqual(len(reserved & selected), 0, "reserved paths in a validated main assignment")

    def test_standard_family_cannot_disappear_from_the_competition(self):
        families, variants = manifests(self.work)
        without = [f for f in families if f["name"] != FAMILY]
        remaining = [v for v in variants if v["family"] != FAMILY]
        with self.subTest(case="omitted"), self.assertRaises(ValueError):
            main_variants.check_manifests(without, remaining)
        next(f for f in families if f["name"] == FAMILY)["reference"] = True
        with self.subTest(case="reference only"), self.assertRaises(ValueError):
            main_variants.check_manifests(families, variants)

    def test_only_registered_subdivisions_can_close_the_bracket(self):
        valid = admit.bracket(list(LOADS), ["pass", "fail", "fail", "fail", "fail"])[1]
        self.assertEqual(valid, [0.0141])
        for outside in ("0.001", "0.3"):
            with self.assertRaises(ValueError):
                main_variants.parse_load(outside)
        try:
            families, _ = manifests(self.work, "--extra-rungs", "0.011,0.012,0.013")
        except subprocess.CalledProcessError as error:
            self.assertEqual(error.returncode, 2)
            return
        loads = [admit.load_of(v) for v in families[0]["rungs"]]
        self.fail(f"generated and checked {loads}; proposed additions for this interval: {valid}")

    def test_screening_splits_exclude_recognized_fit_scenes(self):
        roster = []
        exif = Image.Exif()
        exif[271], exif[272] = "Apple", "iPhone 14"
        for unit, seed in ((3, 1), (5, 1), (6, 2), (9, 2), (7, 3), (2, 3), (8, 4), (1, 4)):
            name = f"csafe-synthetic/set/iPhone14/iPhone14_{unit}/{unit}.jpg"
            path = self.work / name
            path.parent.mkdir(parents=True)
            pixels = np.random.default_rng(seed).integers(0, 256, (520, 520, 3), dtype=np.uint8)
            Image.fromarray(pixels).save(path, quality=95, exif=exif)
            roster.append(dict(path=name, set="synthetic", train_ok=True))
        source = self.work / "source.jsonl"
        scenes = self.work / "scenes.json"
        table = self.work / "census.csv"
        json_lines(source, roster)
        inputs = ("--list", source, "--photos", self.work)
        run("scenes.py", *inputs, "--jobs", "1", "--out", scenes)
        run("census.py", *inputs, "--scenes", scenes, "--out", table)
        with table.open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r["reason"] for r in rows[2:]], ["scene-quarantine"] * 6)
        paths = {r["path"] for r in rows[:2]}
        self.assertIn(sorted(paths), json.loads(scenes.read_text())["groups"])
        self.assertEqual(len({(self.work / p).read_bytes() for p in paths}), 1)
        if all(r["split"] == "excluded" for r in rows[:2]):
            return
        # Fill the prefix with distinct earlier path hashes without creating 10,000 JPEGs.
        cutoff = min(map(base.hash_order, paths))
        earlier = [r for r in training_rows() if base.hash_order(r["path"]) < cutoff]
        i = 12000
        while len(earlier) < 10000 and i < 1000000:
            if base.hash_order(f"p{i}") < cutoff:
                earlier.append(dict(path=f"p{i}", device=FIT, split="train"))
            i += 1
        self.assertEqual(len(earlier[:10000]), 10000)
        self.assertEqual(set(base.screening_photos(earlier[:10000] + rows)), paths)
        with self.subTest(case="main versus screening"):
            boundary = earlier[:9999] + rows
            main = paths.intersection(base.common_training(boundary, 10000))
            screening = paths.intersection(base.screening_photos(boundary))
            print("same scene across lists", len(main), len(screening))
            self.assertFalse(main and screening, "the path boundary divides one known scene")
        folder = self.work / "windows"
        folder.mkdir()
        index = [dict(path=r["path"], device=r["device"], split=r["split"],
                      kind="estimated", changes=1, key=str(i)) for i, r in enumerate(rows[:2])]
        write_csv(folder / "v.csv", index)
        fitting = screen_cnn.fitting_rows(self.work, ["v"], {"v": "full"}, True)
        held = screen_cnn.validation_devices(r["device"] for r in fitting)
        print("screening devices", sorted(r["device"] for r in fitting), "held", sorted(held))
        with self.subTest(case="epoch choice"):
            self.assertFalse(any(r["device"] in held for r in fitting)
                             and any(r["device"] not in held for r in fitting),
                             "one recognized scene supplies both fit and epoch selection")
        with self.subTest(case="classical null"):
            count, shared = null_sets(self.work, rows[:2])
            self.assertEqual(count, 4)
            self.assertEqual(shared, [])

    def test_one_pair_cannot_establish_a_family_positive_control(self):
        result, plan = control_case(self.work)
        out = result["families"][FAMILY]
        top = out["rungs"][-1]["judges"]["D"]
        print("control", out["informative"]["D"], top["support"], top["reasons"])
        print("control gate", out["positive_control"], "power", out["power"]["reached"],
              "open rungs", seal.open_rungs(result), "plan", plan)
        self.assertEqual(top["support"]["matched"], 1)
        self.assertTrue(all(j["support"]["matched"] == 1000
                            for j in out["rungs"][0]["judges"].values()))
        # Hold the paired cover fixed; the only positive now ties it.
        rows = admit.Scores(self.work).rows(top["model"], "A")
        cov, st = admit.paired(rows, RUNGS[-1])
        self.assertEqual(len(cov), 1)
        tied = dict(st[0], max=cov[0]["max"])
        result = admit.informative(cov + [tied], RUNGS[-1], "max", np.random.default_rng(17))
        self.assertFalse(result["informative"])
        print("tied control", result)
        self.assertFalse(out["positive_control"] or plan, "single-pair control enabled a plan")

    def test_confirmation_stops_at_the_first_nonpass_and_respects_power(self):
        data = cohort(self.work, 2000, test_devices=40, test_size=2000)
        write_curve(self.work, data)
        family, dev = frozen_proposal(self.work)
        plan = dev["families"][FAMILY]
        for load, variant in zip(LOADS[:2], RUNGS[:2]):
            for judge, model in plan["chosen_models"][load].items():
                rows = []
                for part, members in data.items():
                    for i, row in enumerate(members):
                        value = 0.9 if i % 100 == 0 else 0.1
                        rows.append(score(row, part, "original", value))
                        if part != "B":
                            reject = load == "0.02" and judge == "D" and part == "test"
                            rows.append(score(row, part, variant, 0.9 if reject else value))
                json_lines(self.work / "scores" / f"{model}.jsonl", rows)

        def decisions():
            args = SimpleNamespace(work=self.work)
            return admit.confirmation(args, admit.Scores(self.work), [family], dev,
                                      np.random.default_rng(71))["decisions"]

        result = decisions()
        overall = result["1|all bands"]
        self.assertEqual(overall["alpha"], 0.025)
        self.assertIsNone(result["1|95-96"]["admitted"])
        self.assertEqual(overall["admitted"], "0.01")
        self.assertEqual([(r["load"], r["status"]) for r in overall["steps"]],
                         [("0.01", "pass"), ("0.02", "fail")])
        self.assertEqual(overall["steps"][1]["judges"]["D"]["status"], "fail")
        # The first rung now lacks one judge; the second must not be evaluated.
        (self.work / "scores" / f"D-{RUNGS[0]}.jsonl").unlink()
        missing = decisions()["1|all bands"]
        self.assertIsNone(missing["admitted"])
        self.assertEqual([r["status"] for r in missing["steps"]], ["inconclusive"])
        plan["power"]["reached"] = False
        self.assertEqual(seal.plan(dev, [family]), [])
        unpowered = decisions()["1|all bands"]
        self.assertIsNone(unpowered["admitted"])
        self.assertNotIn("steps", unpowered)

    def test_confirmation_receipts_bind_test_rows_to_the_input_and_cohort(self):
        data = cohort(self.work, 40, test_devices=1)
        frozen_proposal(self.work)
        photo = data["test"][0]
        variant = RUNGS[0]
        model = f"B1-{variant}"
        cover, jpeg = (hashlib.sha256(b).hexdigest() for b in (b"cover", b"jpeg"))
        (self.work / "photo-digests.json").write_text(json.dumps({photo["path"]: cover}))
        json_lines(self.work / "stego.jsonl", [
            dict(path=photo["path"], variant=variant, status="ok", recovered=True,
                 cover_sha256=cover, jpeg_sha256=jpeg)
        ])
        reader = confirmation.Confirmation(self.work)
        clean = dict(score(photo, "test", "original", 0.1), input_sha256=cover)
        stego = dict(score(photo, "test", variant, 0.2), input_sha256=jpeg)
        path = self.work / "scores" / f"{model}.jsonl"
        json_lines(path, [clean, stego, stego])
        _, receipt = reader.receipt("gpu", model, variant)
        self.assertEqual(len(receipt["score_rows"][model]), 2)
        for case, rows in (
            ("missing", [clean]),
            ("other input", [clean, dict(stego, input_sha256=cover)]),
            ("other group", [clean, dict(stego, device=data["A"][0]["device"])]),
            ("other band", [clean, dict(stego, band="97-98")]),
            ("conflict", [clean, stego, dict(stego, max=0.4)]),
        ):
            with self.subTest(case=case), self.assertRaises(ValueError):
                json_lines(path, rows)
                reader.receipt("gpu", model, variant)

    def test_excess_can_reject_but_poor_support_cannot_admit(self):
        data = cohort(self.work, 1000)
        rows = [score(r, part, "original", 0.9 if i % 100 == 0 else 0.1)
                for part in data for i, r in enumerate(data[part])]
        rows.extend(score(r, "A", RUNGS[0], 0.9) for r in data["A"][:100])
        json_lines(self.work / "scores" / f"D-{FAMILY}-0.01.jsonl", rows)
        result = admit.judge_at(admit.Scores(self.work), "D", FAMILY, LOADS, RUNGS, 0,
                                "max", "A", 0.05, np.random.default_rng(17))
        self.assertEqual(result["support"]["matched"], 100)
        self.assertEqual(result["fpr"], 0.01)
        self.assertEqual(result["devices"], 40)
        admit.decide({"D": result}, 0)
        print("under-supported D:", result["reasons"], "status", result["status"])
        self.assertTrue(result["reasons"])
        self.assertEqual(result["status"], "fail")
        small = dict(excess=0, upper=0.01, roc_excess=0, roc_upper=0.01,
                     reasons=result["reasons"])
        self.assertEqual(admit.decide({"D": small}, 0), "inconclusive")

    def test_curve_requires_completed_fine_tunes(self):
        data = cohort(self.work, 100)
        write_curve(self.work, data, limited=True)
        family = dict(name=FAMILY, mode=1, rungs=RUNGS)
        result = admit.margin(admit.Scores(self.work), [family], {(FAMILY, "B"): "max"})
        print("curve", result.get("caught"), "margin", result.get("margin"))
        self.assertTrue("error" in result, "four epoch-limited fine-tunes supplied a margin")

    def test_partial_b_calibration_is_distinct_from_matched_a_support(self):
        data = cohort(self.work, 2000)
        rows = []
        for part, members in data.items():
            for i, row in enumerate(members):
                value = 0.9 if i % 100 == 0 else 0.1
                if part == "B" and i >= 1000:
                    rows.append(dict(row, part=part, variant="original", status="selection-unavailable"))
                else:
                    rows.append(score(row, part, "original", value))
                if part == "A":
                    rows.append(score(row, part, RUNGS[0], value))
        json_lines(self.work / "scores" / f"E-{FAMILY}-0.01.jsonl", rows)
        result = admit.judge_at(admit.Scores(self.work), "E", FAMILY, LOADS, RUNGS, 0,
                                "max", "A", 0.05, np.random.default_rng(17))
        self.assertEqual(result["support"]["matched"], 2000)
        self.assertEqual(result["b_photos"], 1000)
        self.assertEqual(result["b_devices"], 40)
        self.assertFalse(result["reasons"])
        print("E: B available", result["b_photos"], "of", len(data["B"]),
              "A FPR", result["fpr"], "reasons", result["reasons"],
              "E only, zero margin", admit.decide({"E": result}, 0.0))
        # Drop a high score so the 1% threshold stays fixed when the allowable count falls.
        rows = [r for r in rows if r["path"] != "B0"]
        json_lines(self.work / "scores" / f"E-{FAMILY}-0.01.jsonl", rows)
        short = admit.judge_at(admit.Scores(self.work), "E", FAMILY, LOADS, RUNGS, 0,
                               "max", "A", 0.05, np.random.default_rng(17))
        self.assertEqual(short["b_photos"], 999)
        self.assertEqual(short["threshold"], result["threshold"])
        self.assertEqual(short["fpr"], result["fpr"])
        self.assertEqual(admit.decide({"E": short}, 0), "inconclusive")

    def test_a_separate_quality_band_uses_global_b_calibration(self):
        data = cohort(self.work, 1000, test_devices=40, test_size=2000)
        for row in data["B"]:
            row["band"] = "97-98"
        write_csv(self.work / "census.csv", [r for part in data.values() for r in part])
        rows = []
        for part, members in data.items():
            for i, row in enumerate(members):
                value = 0.9 if i % 100 == 0 else 0.1
                rows.append(score(row, part, "original", value))
                if part != "B":
                    rows.append(score(row, part, RUNGS[0], value))
        model = f"D-{RUNGS[0]}"
        json_lines(self.work / "scores" / f"{model}.jsonl", rows)
        sc = admit.Scores(self.work)
        self.assertEqual(admit.separate_bands(sc), ["95-96"])
        self.assertFalse(sc.eligible_photos("B", "95-96"))
        result = admit.judge_at(sc, "D", FAMILY, LOADS, RUNGS, 0, "max", "test", 0.025,
                                np.random.default_rng(71), chosen=model, band="95-96")
        self.assertEqual(result["b_photos"], 1000)
        self.assertEqual(result["b_devices"], 40)
        self.assertEqual(result["support"]["matched"], 2000)
        self.assertEqual(result["threshold"], 0.1)
        self.assertEqual(result["fpr"], 0.01)
        self.assertEqual(admit.decide({"D": result}, 0), "pass")
        print("95-96: no B photos in band; global B", result["b_photos"], "D", result["status"])

    def test_cpu_fit_uses_training_pairs_and_only_a_for_epoch_selection(self):
        variant = RUNGS[0]
        folder = self.work / "windows"
        tiles, codes = folder / "tiles", folder / "codes" / variant
        tiles.mkdir(parents=True)
        codes.mkdir(parents=True)
        rows = []
        devices = (FIT, "csafe:iPhone14_5", "csafe:iPhone14_2", "csafe:iPhone12_5",
                   "csafe:iPhone14_9", "csafe:iPhone14_6")
        for i, device in enumerate(devices):
            key = f"w{i}"
            rng = np.random.default_rng(i)
            tile = rng.integers(-4, 5, (64, 64, 8, 8), dtype=np.int16)
            qt = np.full((8, 8), 4, dtype=np.int16)
            np.save(tiles / f"{key}.npy", tile)
            np.save(tiles / f"{key}.qt.npy", qt)
            # Synthetic paired tensors only; no product writer or payload.
            np.save(codes / f"{key}.npy", np.arange(3, 2 * tile.size, 128, dtype=np.int32))
            for stem in (tiles, codes):
                np.save(stem / f"{key}.cqt.npy", np.stack([qt, qt]))
                for component in ("cb", "cr"):
                    np.save(stem / f"{key}.{component}.npy", tile[:32, :32])
            rows.append(dict(path=f"{i}.jpg", device=device, kind="estimated", key=key,
                             split="test" if census.held_out(device) else "train",
                             changes=4096, arrays_sha256=windows.window_hash(self.work, variant, key)))
        write_csv(folder / f"{variant}.csv", rows)
        out = self.work / "fit"
        run("train.py", "--work", self.work, "--out", out, "--variants", variant, "--color",
            "--model", "efficientnet_b0", "--stem-stride", "2", "--batch-pairs", "2",
            "--threads", "1", "--workers", "0", "--epochs", "1", "--crop", "64")
        seal.training_receipt(out)
        with gzip.open(out / "inputs.json.gz") as source:
            inputs = json.load(source)
        result = json.loads((out / "results.json").read_text())
        print("B0", result["pairs"], "steps", result["optimizer_steps"], result["stopped"],
              "processed", result["processed_pairs"], "reported photos", result["photos"]["train"])
        self.assertEqual([r.split("|")[-1] for r in inputs["train"]], ["0.jpg", "1.jpg", "5.jpg"])
        self.assertEqual([r.split("|")[-1] for r in inputs["validation"]], ["2.jpg"])
        self.assertGreater(result["optimizer_steps"], 0)
        self.assertFalse(result["plateau_reached"])
        self.assertTrue(np.isfinite(result["history"][0]["loss"]))
        with self.subTest(case="reported training support"):
            self.assertLessEqual(result["photos"]["train"], result["processed_pairs"])


if __name__ == "__main__":
    if os.environ.get("CUDA_VISIBLE_DEVICES") != "":
        sys.exit("Set CUDA_VISIBLE_DEVICES='' for this CPU-only audit.")
    if any(key.startswith("REHEARSAL_") for key in os.environ):
        sys.exit("Unset rehearsal overrides before running the audit.")
    unittest.main(verbosity=2)
