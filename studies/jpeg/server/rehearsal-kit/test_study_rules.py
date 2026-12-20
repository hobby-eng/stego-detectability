"""Regressions for the rules fixed after the AUD-017 and AUD-018 audits: the writer plan of sharded pods,
unique variant names, scene-aware assignment and its distance, main manifests and bracket rungs, the
positive control, the learning curve, one batch for the networks, training records, the merge of writer
logs, the final report, closed files and roster regeneration. Synthetic inputs."""
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server, screening_summary  # noqa: E402,F401
from test_decision_rules import *  # noqa: E402,F401,F403  the decision-rule regressions (AUD-021-ARC001)


LADDER_STATUSES = {(): ["pass"] * 5, (0.0141,): ["pass"] + ["fail"] * 4, (0.0316,): ["pass"] * 2 + ["fail"] * 3,
                   (0.0707,): ["pass"] * 3 + ["fail"] * 2, (0.141,): ["pass"] * 4 + ["fail"]}


def requesting(*add):
    """A development record's family whose own rung statuses on the ladder request `add` (admit.py's bracket)."""
    loads = (0.01, 0.02, 0.05, 0.1, 0.2)
    return dict(add_rungs=list(add), rungs=[dict(load=x, status=s) for x, s in zip(loads, LADDER_STATUSES[add])])


class StudyRuleTests(unittest.TestCase):
    def test_plan_check_reports_missing_and_foreign_writer_records(self):
        import csv
        import make_stego
        from make_stego import allowed_photos, check_plan, planned
        device = "csafe:iPhone14_3"  # a training-part device (AUD-017 fixture)
        rows = [dict(path=f"p{i}", split="train", device=device) for i in range(40)]
        variants = [dict(name="v", splits=["train", "test"], max_photos={"train": 30})]
        plan = planned(rows, variants, allowed_photos(rows, variants))
        self.assertEqual(len(plan), 30)
        with TemporaryDirectory() as directory:
            work = Path(directory)
            records = [dict(path=path, variant=name, status="error") for path, name in sorted(plan)]
            log = work / "stego.jsonl"
            log.write_text("".join(json.dumps(r) + "\n" for r in records))
            self.assertEqual(check_plan(work, rows, variants), ([], []))
            log.write_text("".join(json.dumps(r) + "\n" for r in records[1:]))
            self.assertEqual(check_plan(work, rows, variants), ([sorted(plan)[0]], []))
            outside = next(r["path"] for r in rows if (r["path"], "v") not in plan)
            foreign = [dict(path=outside, variant="v", status="error"),
                       dict(path=outside, variant="other", status="ok")]
            log.write_text("".join(json.dumps(r) + "\n" for r in records + foreign))
            self.assertEqual(check_plan(work, rows, variants), ([], [(outside, "v")]))
            # The stage script branches on the exit status: 7 writes the missing jobs, 8 needs a new folder.
            with open(work / "census.csv", "w", newline="") as stream:
                table = csv.DictWriter(stream, fieldnames=list(rows[0]))
                table.writeheader()
                table.writerows(rows)
            (work / "variants.json").write_text(json.dumps(variants))
            argv = ["make_stego.py", "--check-plan", "--census", str(work / "census.csv"),
                    "--variants", str(work / "variants.json"), "--work", str(work)]
            for logged, status in ((records, 0), (records[1:], 7), (records + foreign, 8), (records[1:] + foreign, 8)):
                log.write_text("".join(json.dumps(r) + "\n" for r in logged))
                with self.subTest(status=status), patch.object(sys, "argv", argv), \
                        patch("sys.stderr"), patch("sys.stdout"), self.assertRaises(SystemExit) as stop:
                    make_stego.main()
                self.assertEqual(stop.exception.code, status)

    def test_sharded_writers_dispatch_the_one_pod_plan(self):
        import csv
        import subprocess
        import make_stego
        device = "csafe:iPhone14_3"
        rows = [dict(path=f"p{i}", split="train", device=device, group="primary", train_ok="True")
                for i in range(12500)]
        variants = [dict(name=name, writer="stego-core", model="juniward", rule="full", bytes="rate:0.1",
                         splits=["train", "test"], max_photos={"train": cap})
                    for name, cap in (("capped", 10000), ("small", 2500), ("screen", None))]
        variants[2]["max_photos"] = {"screen": 2000}

        def dispatched(work, shard, order):
            seen = {}

            def capture(a, rows_, variants_, allowed, suffix, version):
                for v in variants_:
                    seen[v["name"]] = {r["path"] for r in rows_ if make_stego.in_plan(r, v, allowed)}
            manifest = work / f"variants-{order}.json"
            manifest.write_text(json.dumps(variants if order == "as-is" else variants[::-1]))
            # A variant list in another order must give the same plan.
            argv = ["make_stego.py", "--lab", sys.executable, "--work", str(work), "--photos", str(work),
                    "--census", str(work / "census.csv"), "--variants", str(manifest)]
            with patch.object(sys, "argv", argv + (["--shard", shard] if shard else [])), \
                    patch.object(subprocess, "check_output", return_value="stego-lab synthetic"), \
                    patch.object(make_stego, "write_photos", side_effect=capture):
                make_stego.main()
            return seen

        with TemporaryDirectory() as directory:
            work = Path(directory)
            with open(work / "census.csv", "w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            whole = dispatched(work, "", "as-is")
            self.assertEqual({k: len(v) for k, v in whole.items()}, dict(capped=10000, small=2500, screen=2000))
            for count in (2, 8):
                for order in ("as-is", "reversed"):
                    shares = [dispatched(work, f"{i}/{count}", order) for i in range(count)]
                    for name, paths in whole.items():
                        with self.subTest(count=count, order=order, variant=name):
                            self.assertEqual(set().union(*(s[name] for s in shares)), paths)
                            self.assertEqual(sum(len(s[name]) for s in shares), len(paths))

    def test_screening_and_expanded_training_lists_keep_scenes_apart(self):
        import base
        # The protocol's common training list. A changed constant must fail here, not skip the test.
        self.assertEqual(base.TRAIN_PHOTOS, 10000)
        device = "csafe:iPhone14_3"
        rows = [dict(path=f"p{i}", split="train", device=device) for i in range(13000)]
        ordered = base.training_list(rows)
        by_path = {r["path"]: r for r in rows}
        # Twins on one device across the cut between the common list and the screening's candidates.
        by_path[ordered[9999]]["scene"] = by_path[ordered[10000]]["scene"] = "s1"
        screening = base.screening_photos(rows)
        self.assertEqual(len(screening), base.SCREEN_PHOTOS)
        self.assertNotIn(ordered[10000], screening)
        self.assertEqual(base.common_training(rows, 10000), ordered[:10000])
        self.assertEqual(base.common_training(rows, 5000), ordered[:5000])
        # A screening photo's twin later in the list stays out of an expanded training list.
        by_path[screening[0]]["scene"] = by_path[ordered[-1]]["scene"] = "s2"
        expanded = base.common_training(rows, 12000)
        self.assertNotIn(ordered[-1], expanded)
        self.assertFalse(set(expanded) & set(base.screening_photos(rows)))
        # No cap means the whole training part without the screening and its scenes.
        whole = base.capped(rows, "train", 0)
        self.assertFalse(whole & set(base.screening_photos(rows)))
        self.assertNotIn(ordered[-1], whole)

    def test_census_quarantines_a_training_scene_on_two_devices(self):
        import csv
        exif = Image.Exif()
        exif[271], exif[272] = "Apple", "iPhone 14"
        with TemporaryDirectory() as directory:
            work = Path(directory)
            roster = []
            # Units 3 and 5 share a scene on two training-part devices; unit 6 holds a scene twice.
            for unit, seed, name in ((3, 1, "a"), (5, 1, "a"), (6, 2, "a"), (6, 2, "b"), (6, 3, "c")):
                rel = f"csafe-synthetic/set/iPhone14/iPhone14_{unit}/{name}.jpg"
                path = work / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                pixels = np.random.default_rng(seed).integers(0, 256, (520, 520, 3), dtype=np.uint8)
                Image.fromarray(pixels).save(path, quality=95, exif=exif)
                roster.append(dict(path=rel, set="synthetic", train_ok=True))
            (work / "list.jsonl").write_text("".join(json.dumps(r) + "\n" for r in roster))
            common = ("--list", work / "list.jsonl", "--photos", work)
            for script, extra in (("scenes.py", ("--jobs", "1", "--out", work / "scenes.json")),
                                  ("census.py", ("--scenes", work / "scenes.json", "--out", work / "census.csv"))):
                self.assertEqual(run_server(script, *common, *extra).returncode, 0)
            with open(work / "census.csv", newline="") as stream:
                rows = {"/".join(r["path"].split("/")[-2:]): r for r in csv.DictReader(stream)}
        twins = ("iPhone14_3/a.jpg", "iPhone14_5/a.jpg")
        self.assertEqual([rows[n]["reason"] for n in twins], ["scene-quarantine"] * 2)
        self.assertEqual(rows[twins[0]]["scene"], rows[twins[1]]["scene"])
        same = ("iPhone14_6/a.jpg", "iPhone14_6/b.jpg")
        self.assertEqual([rows[n]["split"] for n in same], ["train"] * 2)
        self.assertEqual(rows[same[0]]["scene"], rows[same[1]]["scene"])
        self.assertEqual(rows[same[0]]["scene"], min((f"csafe-synthetic/set/iPhone14/{n}" for n in same),
                                                     key=lambda p: hashlib.sha256(p.encode()).hexdigest()))
        self.assertEqual(rows["iPhone14_6/c.jpg"]["scene"], "")

    def test_scene_distance_is_bounded_and_the_census_takes_the_studys_only(self):
        import scenes

        self.assertEqual(scenes.groups_of(["a", "b"], [0, 0], 0), [["a", "b"]])
        with TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "list.jsonl").write_text("")
            common = ("--list", work / "list.jsonl", "--photos", work, "--jobs", "1")
            for distance, code in (("-1", 2), ("65", 2), ("0", 0), ("64", 0), (str(scenes.SCENE_DISTANCE), 0)):
                out = work / f"scenes{distance}.json"
                done = run_server("scenes.py", *common, "--out", out, "--distance", distance)
                self.assertEqual(done.returncode, code, (distance, done.stderr))
            inventory = json.loads((work / f"scenes{scenes.SCENE_DISTANCE}.json").read_text())
            (work / "scenesnone.json").write_text(json.dumps({k: v for k, v in inventory.items() if k != "distance"}))
            for distance, code in (("0", 2), ("64", 2), ("none", 2), (str(scenes.SCENE_DISTANCE), 0)):
                done = run_server("census.py", "--list", work / "list.jsonl", "--photos", work,
                                  "--scenes", work / f"scenes{distance}.json", "--out", work / "census.csv")
                self.assertEqual(done.returncode, code, (distance, done.stderr))

    def test_photo_paths_are_canonical_and_listed_once(self):
        from source_roster import check_paths

        check_paths(b'{"path": "a/p.jpg"}\n{"path": "a/q.jpg"}\n')
        for paths in (["p.jpg", "./p.jpg"], ["a/../p.jpg"], ["/abs/p.jpg"], ["a//p.jpg"], ["a\\p.jpg"],
                      ["p.jpg", "p.jpg"], [7]):
            payload = "".join(json.dumps(dict(path=p)) + "\n" for p in paths).encode()
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                check_paths(payload)

    def test_the_guard_stops_what_its_command_leaves_running(self):
        import os
        import subprocess

        with TemporaryDirectory() as directory:
            record = Path(directory, "child.pid")
            # A named CPU sensor at 40 C: the guard runs here whatever thermal zones the machine has.
            sensor = Path(directory, "cpu-temp")
            sensor.write_text("40000\n")
            hot = dict(os.environ, CPU_COOL="200", ACPI_COOL="200", CPU_HOT="250", ACPI_HOT="250", CPU_SENSOR=str(sensor))
            done = subprocess.run(["bash", str(Path(__file__).resolve().parent.parent / "guard.sh"), "bash", "-c",
                                   f"sleep 300 & echo $! > {record}; exit 3"], capture_output=True, text=True,
                                  timeout=30, env=hot)
            child = int(record.read_text())
            try:
                self.assertEqual(done.returncode, 3, done.stderr)
                with self.assertRaises(ProcessLookupError):
                    os.kill(child, 0)
            finally:
                try:
                    os.kill(child, 9)
                except ProcessLookupError:
                    pass

    def test_two_variants_with_one_name_stop_the_writer(self):
        from make_stego import allowed_photos, planned

        with TemporaryDirectory() as directory:
            work = Path(directory)
            rows = [dict(path=f"p{n}", split="test", device="camera") for n in range(3)]
            (work / "census.csv").write_text("path,split,device\n" + "".join(f"{r['path']},test,camera\n" for r in rows))

            def check(*manifests):
                files = []
                for n, variants in enumerate(manifests):
                    files.append(work / f"variants{n}.json")
                    files[-1].write_text(json.dumps(variants))
                every = [v for variants in manifests for v in variants]
                if len({v["name"] for v in every}) == len(every):
                    records = [dict(path=path, variant=name, status="error")
                               for path, name in sorted(planned(rows, every, allowed_photos(rows, every)))]
                    (work / "stego.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
                return run_server("make_stego.py", "--check-plan", "--census", work / "census.csv",
                                  "--variants", ",".join(map(str, files)), "--work", work)

            def variant(name, cap):
                return dict(name=name, splits=["test"], max_photos={"test": cap})

            self.assertEqual(check([variant("v", 1), variant("w", 2)]).returncode, 0)
            for manifests in ([[variant("v", 1), variant("v", 2)]], [[variant("v", 1)], [variant("v", 1)]]):
                done = check(*manifests)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("more than one variant", done.stderr)

    def test_a_regenerated_roster_keeps_the_vision_replacements_and_every_frozen_photo(self):
        import build_photo_list

        frozen = [json.loads(line) for line in build_photo_list.FROZEN.read_text().splitlines()]
        replacements = [r for r in frozen if r["set"] == "vision-nat-replacements-2026-11-15"]
        self.assertEqual(len(replacements), 46)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            relative = replacements[0]["path"]
            (root / relative).parent.mkdir(parents=True)
            (root / relative).write_bytes(b"JPEG fixture")
            for name in ("camera-originals-500", "jpeg-expanded-2000", "jpeg-extra-training-1000",
                         "progressive-published-100"):
                (root / name).mkdir()
                (root / name / "manifest.json").write_text("[]")
            for name in ("vision", "alaska"):
                (root / name).mkdir()
                (root / name / "urls.txt").write_text("")
            with patch.object(build_photo_list, "ROOT", directory):
                local = {rel for _top, rel in build_photo_list.local_photos()}
                sources = build_photo_list.url_sources()
            self.assertIn(relative, local)
            self.assertEqual(sources[relative], (replacements[0]["url"], None))
            listed = root / "photos.jsonl"
            listed.write_text(json.dumps(dict(path="kept.jpg")) + "\n" + json.dumps(dict(path="gone.jpg")) + "\n")
            out = root / "out.jsonl"
            with patch.object(build_photo_list, "FROZEN", listed), \
                    patch.object(build_photo_list, "local_photos", return_value=[("vision", "kept.jpg")]), \
                    patch.object(build_photo_list, "url_sources", return_value={"kept.jpg": ("https://h.invalid/k", None)}), \
                    patch.object(build_photo_list, "csafe", return_value=({}, {})), \
                    patch.object(build_photo_list, "sha256", return_value="0" * 64), \
                    patch.object(build_photo_list.os.path, "getsize", return_value=1), \
                    patch.object(sys, "argv", ["build_photo_list.py", str(out)]):
                with self.assertRaises(SystemExit) as caught:
                    build_photo_list.main()
            self.assertIn("1 photos of the frozen", str(caught.exception))
            self.assertFalse(out.exists())

    def test_main_manifests_require_one_cap_the_standard_finalist_and_registered_rungs(self):
        from bracket import unchanged
        from main_variants import SUBDIVISIONS, check_manifests, check_request_origin, load_requests, requested_rungs
        self.assertEqual(sorted(SUBDIVISIONS), [0.0141, 0.0316, 0.0707, 0.141])

        def generate(work, *extra):
            paths = ("--variants", work / "variants.json", "--families", work / "families.json")
            return run_server("main_variants.py", "--finalist", "juniward|grow1", *paths, *extra).returncode

        def load(work):
            return json.loads((work / "families.json").read_text()), json.loads((work / "variants.json").read_text())

        with TemporaryDirectory() as directory:
            work = Path(directory)
            self.assertEqual(generate(work), 0)
            families, variants = load(work)
            check_manifests(families, variants)
            for cap in (0, -1, 2500, 1.5, True, None):
                changed = [dict(v) for v in variants]
                changed[0] = dict(changed[0], max_photos={"train": cap})
                with self.subTest(cap=cap), self.assertRaises(ValueError):
                    check_manifests(families, changed)
            # The same bad cap on every variant: refused for its form, not only for differing.
            for caps in ({"train": 0}, {"train": -1}, {"train": 1.5}, {"train": None}, {"train": True}, {},
                         {"train": 10000, "B": 0}, None):
                with self.subTest(caps=caps), self.assertRaises(ValueError):
                    check_manifests(families, [dict(v, max_photos=caps) for v in variants])
            with self.assertRaises(ValueError):
                check_manifests([f for f in families if f["name"] != "m1ju-full"],
                                [v for v in variants if v["family"] != "m1ju-full"])
            for key in ("reference", "judges"):
                flagged = [dict(f, **{key: True}) if f["name"] == "m1ju-full" else f for f in families]
                with self.subTest(key=key), self.assertRaises(ValueError):
                    check_manifests(flagged, variants)
            # An intermediate rung needs a development record that requests it (its own bracket, overall
            # or in a band), and keeps that record's digest.
            dev = dict(families={"m1ju-full": requesting(0.0141), "m1ju-grow1": requesting(0.0316)},
                       band_results={"95-96": dict(families={"m1ju-full": requesting(0.0707)})})
            self.assertEqual(requested_rungs(dev, "m1ju-full"), {0.0141, 0.0707})
            self.assertEqual(requested_rungs(dev, "m1ju-grow1"), {0.0316})
            for malformed in ({"0.0141": 1}, ["0.0141"], [10 ** 400]):
                with self.subTest(add_rungs=malformed), self.assertRaises(ValueError):
                    requested_rungs(dict(families={"m1ju-full": dict(add_rungs=malformed)}), "m1ju-full")
            dev_path = work / "dev.json"
            dev_path.write_text(json.dumps(dev))
            digest = hashlib.sha256(dev_path.read_bytes()).hexdigest()
            for extra, code in ((("--extra", "m1ju-full=0.0141"), 2),
                                (("--extra", "m1ju-grow1=0.0141", "--dev", dev_path), 2),
                                (("--extra", "m1ju-full=0.0316", "--dev", dev_path), 2),
                                (("--extra-rungs", "0.011"), 2),
                                (("--extra", "m1ju-full=0.0141,0.0707", "--dev", dev_path), 0)):
                with self.subTest(extra=extra):
                    self.assertEqual(generate(work, *extra), code)
            families, variants = load(work)
            standard = next(f for f in families if f["name"] == "m1ju-full")
            self.assertEqual(standard["added_rungs"], [dict(load=0.0141, requested_by=digest),
                                                       dict(load=0.0707, requested_by=digest)])
            # The record is kept beside the declarations, named by its digest, and every check reads it.
            self.assertEqual((work / "requests" / f"{digest}.json").read_bytes(), dev_path.read_bytes())
            requests = load_requests(work)
            check_manifests(families, variants, requests)
            self.assertRaises(ValueError, check_manifests, families, variants)  # no records given
            self.assertRaises(ValueError, check_manifests, families, variants, {})
            # The check refuses an intermediate rung without its entry, with an entry of the wrong form, or
            # naming a record that is not kept or that does not request that load for that family.
            first, second = standard["added_rungs"]
            other = dict(families={"m1ju-full": requesting(0.0316)}, band_results={})
            other_digest = hashlib.sha256(json.dumps(other).encode()).hexdigest()
            for entries in ([first], [dict(e, requested_by="x") for e in standard["added_rungs"]],
                            [dict(e, load=str(e["load"])) for e in standard["added_rungs"]],
                            [dict(first, load=str(first["load"])), second],
                            [dict(first, requested_by="0" * 64), second],
                            [dict(first, requested_by=other_digest), second]):
                with self.subTest(entries=entries), self.assertRaises(ValueError):
                    check_manifests([dict(f, added_rungs=entries) if f is standard else f for f in families], variants,
                                    dict(requests, **{other_digest: other}))
            tampered = [dict(f, added_rungs=[dict(first, requested_by="0" * 64), second]) if f is standard else f
                        for f in families]
            (work / "families.json").write_text(json.dumps(tampered))
            checked = run_server("main_variants.py", "--check", "--variants", work / "variants.json",
                                 "--families", work / "families.json")
            self.assertEqual(checked.returncode, 2)
            self.assertIn("not among the kept requests", checked.stderr)
            (work / "requests" / "renamed.json").write_bytes(dev_path.read_bytes())
            self.assertRaises(ValueError, load_requests, work)
            (work / "requests" / "renamed.json").unlink()
            (work / "families.json").write_text(json.dumps(families))
            # A kept record must come from the run's work folder: its current development record, or one
            # an earlier round kept there. A record from elsewhere, real or made up, is refused.
            run = work / "run"
            run.mkdir()
            self.assertRaises(ValueError, check_request_origin, requests, run)
            (run / "admit-dev.json").write_bytes(dev_path.read_bytes())
            check_request_origin(requests, run)
            paths = ("--variants", work / "variants.json", "--families", work / "families.json")
            self.assertEqual(run_server("main_variants.py", "--check", *paths, "--work", run).returncode, 0)
            (run / "admit-dev.json").write_text("{}")  # the next round's analysis replaced it
            done = run_server("main_variants.py", "--check", *paths, "--work", run)
            self.assertEqual(done.returncode, 2)
            self.assertIn("come from no development analysis", done.stderr)
            (run / "requests").mkdir()
            (run / "requests" / f"{digest}.json").write_bytes(dev_path.read_bytes())
            check_request_origin(requests, run)
            # A record that analysed 0.0141 without passing it closes that interval: its bracket requests
            # nothing, yet an earlier record's request carries over through --families-in.
            (work / "families-in.json").write_text(json.dumps(families))
            later = work / "later.json"
            analysed = [dict(load=x, status=s) for x, s in zip(
                ("0.01", "0.0141", "0.02", "0.05", "0.0707", "0.1", "0.2"),
                ("pass", "fail", "pass", "fail", "fail", "fail", "fail"))]
            later.write_text(json.dumps(dict(families={"m1ju-full": dict(add_rungs=[], rungs=analysed)},
                                             band_results={})))
            self.assertEqual(generate(work, "--extra", "m1ju-full=0.0141,0.0316", "--dev", later,
                                      "--families-in", work / "families-in.json"), 2)
            self.assertEqual(generate(work, "--extra", "m1ju-full=0.0141,0.0707", "--dev", later), 2)
            self.assertEqual(generate(work, "--extra", "m1ju-full=0.0141,0.0707", "--dev", later,
                                      "--families-in", work / "families-in.json"), 0)
            check_manifests(*load(work), load_requests(work))
            # An earlier record carries over for its own family only.
            self.assertEqual(generate(work, "--extra", "m1ju-full=0.0141,0.0707", "--extra", "m1ju-grow1=0.0141",
                                      "--dev", later, "--families-in", work / "families-in.json"), 2)
            self.assertEqual(next(f for f in load(work)[0] if f["name"] == "m1ju-full")["added_rungs"],
                             standard["added_rungs"])
            # A bracket round may add rungs and their records, never drop one.
            shrunk = [dict(f, added_rungs=[first]) if f is standard else f for f in families]
            grown = [dict(f, added_rungs=[first, second, dict(load=0.141, requested_by=digest)])
                     if f is standard else f for f in families]
            self.assertEqual(unchanged(variants, families, variants, families), [])
            self.assertEqual(unchanged(variants, families, variants, grown), [])
            self.assertEqual(unchanged(variants, families, variants, shrunk), ["family m1ju-full"])
            rewritten = [dict(f, added_rungs=[dict(first, requested_by="0" * 64), second]) if f is standard else f
                         for f in families]
            self.assertEqual(unchanged(variants, families, variants, rewritten), ["family m1ju-full"])

    def test_main_manifests_hold_exactly_the_finalists_of_the_screening_they_name(self):
        from main_variants import check_manifests, screened_finalists

        mode2 = "grow1,coder=binary"
        summary = screening_summary(("grow1", "hfz8"), "grow1", mode2)
        finalists = ["juniward|grow1", "juniward|hfz8", "jmipod|grow1", f"juniward|{mode2}"]
        self.assertEqual(screened_finalists(summary), set(finalists) | {"juniward|full"})
        failed = dict(summary, null_test=[dict(profile=mode2, load=0.02, passes=True),
                                          dict(profile=mode2, load=0.05, passes=False)])
        self.assertEqual(screened_finalists(failed), set(finalists[:3]) | {"juniward|full"})
        with self.assertRaises(ValueError):  # no J-MiPOD finalist yet: not the final summary
            screened_finalists(dict(summary, mode1_third_finalist=None))
        # A summary whose finalists break the rule is not a final decision: two distinct Mode 1 finalists
        # other than keep2 and full (a σ variant of full competes), J-MiPOD on one of their base profiles,
        # a binary-coder Mode 2 finalist.
        broken = [{}, dict(summary, mode1_finalists="grow1"), dict(summary, mode1_third_finalist="uniward x")]
        broken += [dict(summary, mode1_finalists=f) for f in
                   ([], ["grow1"], ["grow1", "grow1"], ["grow1", "hfz8", "hfz6"], ["keep2", "grow1"],
                    ["keep2,loop=8", "grow1"], ["full", "grow1"], ["full,loop=8", "grow1"])]
        broken += [dict(summary, mode1_third_finalist="jmipod shrink1"), dict(summary, mode2_finalist="grow1")]
        for summary_case in broken:
            with self.subTest(summary=summary_case), self.assertRaises(ValueError):
                screened_finalists(summary_case)
        sigma = screening_summary(("full,sigma=-5", "grow1,loop=8,sigma=-7"), "grow1,loop=8", mode2)
        self.assertEqual(screened_finalists(sigma) - {"juniward|full", f"juniward|{mode2}"},
                         {"juniward|full,sigma=-5", "juniward|grow1,loop=8,sigma=-7", "jmipod|grow1,loop=8"})
        with TemporaryDirectory() as directory:
            work = Path(directory)
            path = work / "summary.json"
            path.write_text(json.dumps(summary))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            out = ("--variants", work / "variants.json", "--families", work / "families.json")

            def generate(*chosen, screening=path):
                spec = [x for f in chosen for x in ("--finalist", f)]
                return run_server("main_variants.py", *spec, *out, *(("--screening", screening) if screening else ()))

            for chosen in (finalists[:3],                              # a winner left out
                           finalists + ["juniward|keep2"],             # a profile the rule excludes
                           ["juniward|keep2", *finalists[1:]]):        # in place of a winner
                done = generate(*chosen)
                self.assertEqual(done.returncode, 1, chosen)
                self.assertIn("differ from the screening decision", done.stderr)
            self.assertEqual(generate(*finalists).returncode, 0)
            families, variants = (json.loads((work / n).read_text()) for n in ("families.json", "variants.json"))
            self.assertEqual({f["screening"] for f in families}, {digest})
            check_manifests(families, variants, {}, path.read_bytes())
            altered = json.dumps(summary, indent=1).encode()  # the same decision, other bytes
            self.assertRaises(ValueError, check_manifests, families, variants, {}, altered)
            for screening, code in ((path, 0), (None, 0)):
                done = run_server("main_variants.py", "--check", *out, *(("--screening", screening) if screening else ()))
                self.assertEqual(done.returncode, code, done.stderr)
            # A declaration made without the summary binds to none: a check against the summary refuses it.
            self.assertEqual(generate("juniward|keep2", screening=None).returncode, 0)
            done = run_server("main_variants.py", "--check", *out, "--screening", path)
            self.assertEqual(done.returncode, 2)
            self.assertIn("do not name the screening summary", done.stderr)
            # Mode 2 without a passing null test at both loads is left out, and declaring it is refused.
            path.write_text(json.dumps(failed))
            self.assertEqual(generate(*finalists).returncode, 1)
            self.assertEqual(generate(*finalists[:3]).returncode, 0)
            # Every family names the same summary.
            families = json.loads((work / "families.json").read_text())
            mixed = [dict(f, screening="0" * 64) if n == 0 else f for n, f in enumerate(families)]
            self.assertRaises(ValueError, check_manifests, mixed, json.loads((work / "variants.json").read_text()), {})

    def test_positive_control_and_curve_points_need_full_support_and_finished_runs(self):
        from admit import MIN_STEGO_DEVICES, STEGO_MIN_SHARE, control_judge, curve_run_problem
        rng = np.random.default_rng(1)
        rows = []
        for i in range(1000):
            device = f"d{i % 40}"
            rows.append(dict(path=f"p{i}", device=device, variant="original", max=0.1 + 0.0001 * (i % 7)))
            rows.append(dict(path=f"p{i}", device=device, variant="x-0.2", max=0.9))
        enough = int(STEGO_MIN_SHARE * 1000)
        cases = ((1, 1, False), (enough - 1, 40, False), (enough, MIN_STEGO_DEVICES - 1, False),
                 (enough, MIN_STEGO_DEVICES, True))
        for matched, devices, informative in cases:
            pick = dict(model="D-x", support=dict(eligible=1000, matched=matched), devices=devices)
            with self.subTest(matched=matched, devices=devices):
                result = control_judge(pick, rows, "x-0.2", "max", rng)
                self.assertEqual(result["informative"], informative)
                self.assertEqual(result["support"]["matched"], matched)
        self.assertIsNone(curve_run_problem("B1-x", dict(stopped="converged", plateau_reached=True)))
        for result in (dict(stopped="max epochs", plateau_reached=False), dict(stopped="time guard"),
                       dict(stopped="converged", plateau_reached=False), {}):
            with self.subTest(result=result):
                self.assertTrue(curve_run_problem("B1-x", result))

    def test_training_reports_the_photos_its_optimizer_used(self):
        import torch
        from argparse import ArgumentParser
        from train import add_training_args, fit, path_ids

        class Windows(torch.utils.data.Dataset):
            def __init__(self, rows):
                self.rows = rows

            def __len__(self):
                return len(self.rows)

            def __getitem__(self, i):
                rng = np.random.default_rng(i)
                cover = rng.integers(-3, 4, (64, 64, 8, 8)).astype(np.int16)
                stego = cover.copy()
                stego[0, 0, 0, 1] += 1
                return (torch.from_numpy(cover), torch.from_numpy(stego), torch.full((8, 8), 4, dtype=torch.int16),
                        torch.zeros(1), torch.zeros(1), i)

        # Two windows of one photo and one of another; clean negatives: two windows of one photo.
        train = [dict(path="t0.jpg"), dict(path="t0.jpg"), dict(path="t1.jpg")]
        val = [dict(path=f"v{i}.jpg") for i in range(2)]
        negatives = [dict(path="n0.jpg"), dict(path="n0.jpg")]
        options = ["--model", "efficientnet_b0", "--stem-stride", "2", "--epochs", "1", "--crop", "64",
                   "--workers", "0", "--threads", "1"]
        # A whole epoch in batches of two, the last one smaller; a time guard after the first pair.
        for limit, used in ((["--batch-pairs", "2"], 3), (["--batch-pairs", "1", "--max-minutes", "1e-9"], 1)):
            with TemporaryDirectory() as directory, self.subTest(limit=limit):
                ap = ArgumentParser()
                add_training_args(ap)
                a = ap.parse_args(["--work", directory, "--out", directory, *options, *limit])
                _, result, *_ = fit(a, train, val, negatives, dataset=Windows)
                self.assertEqual(result["processed_pairs"], used)
                self.assertEqual(result["pairs"]["trained"], used)
                self.assertEqual(result["photos"]["usable"], 2)
                self.assertEqual(result["photos"]["usable_ids"], path_ids({"t0.jpg", "t1.jpg"}))
                if used == 3:
                    self.assertEqual(result["photos"]["train"], 2)
                    self.assertEqual(result["photos"]["train_ids"], path_ids({"t0.jpg", "t1.jpg"}))
                else:
                    self.assertEqual(result["photos"]["train"], 1)
                    self.assertIn(result["photos"]["train_ids"], (path_ids({"t0.jpg"}), path_ids({"t1.jpg"})))
                # One negative window per step, a full batch each: one per pair batch actually used, all
                # of one photo.
                self.assertEqual(result["pairs"]["negatives_trained"], 2 if used == 3 else 1)
                self.assertEqual(result["photos"]["negatives"], 1)
                self.assertEqual(result["photos"]["negatives_ids"], path_ids({"n0.jpg"}))
                self.assertEqual(result["stopped"], "time guard" if used == 1 else "max epochs")
                self.assertFalse(result["plateau_reached"])

    def test_a_retired_writer_result_stays_out_of_the_shard_merge(self):
        from merge_shards import merge, writer_identity
        good = dict(path="a.jpg", variant="v", status="ok", jpeg_sha256="1" * 64, seconds=1)
        broken = dict(path="b.jpg", variant="v", status="ok", jpeg_sha256="2" * 64, seconds=2)
        with TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "stego.jsonl").write_text(json.dumps(good) + "\n")
            (work / "stego.jsonl.incomplete.jsonl").write_text(json.dumps(dict(broken, seconds=9)) + "\n")
            (work / "stego-shard-1.jsonl").write_text(json.dumps(good) + "\n" + json.dumps(broken) + "\n")
            with patch("sys.stdout"):
                merge(str(work), "stego", lambda r: (r["path"], r["variant"]), writer_identity)
            merged = [json.loads(line) for line in (work / "stego.jsonl").read_text().splitlines()]
            self.assertEqual([r["path"] for r in merged], ["a.jpg"])
            # The same result written again into the joint log, by the first pod's run, stays.
            (work / "stego.jsonl").write_text(json.dumps(good) + "\n" + json.dumps(dict(broken, seconds=3)) + "\n")
            with patch("sys.stdout"):
                merge(str(work), "stego", lambda r: (r["path"], r["variant"]), writer_identity)
            merged = [json.loads(line) for line in (work / "stego.jsonl").read_text().splitlines()]
            self.assertEqual(sorted(r["path"] for r in merged), ["a.jpg", "b.jpg"])

    def test_networks_of_one_run_share_one_batch(self):
        from types import SimpleNamespace
        from admit import held_back, network_batches
        loads = ("0.01", "0.02", "0.05", "0.1", "0.2")
        families = [dict(name=n, rungs=[f"{n}-{x}" for x in loads]) for n in ("m1ju-full", "m1ju-grow1")]
        families.append(dict(name="m2ju-grow1", rungs=[f"m2ju-grow1-{x}" for x in loads],
                             null_twin="nm2ju-grow1-0.02"))
        runs = {"B1-m1ju-full-0.1": 8, "C-m1ju-full-0.2": 8, "B2-m1ju-full-5000-0.05": 4,
                "B1-m1ju-grow1-2500-0.1": 2, "C-m1ju-full-stage1": 1, "B1-m2ju-grow1-null": 16}
        scores = SimpleNamespace(result=lambda run: dict(args=dict(batch_pairs=runs[run])) if run in runs else {})
        # The curve runs of the curve family and the mode-2 null network count; another family's
        # leftover curve runs and the stage runs do not.
        batches = network_batches(scores, families, "m1ju-full")
        self.assertEqual({b: sorted(r) for b, r in batches.items()},
                         {8: ["B1-m1ju-full-0.1", "C-m1ju-full-0.2"], 4: ["B2-m1ju-full-5000-0.05"],
                          16: ["B1-m2ju-grow1-null"]})
        # An otherwise passing rung is held back by each missing condition, and only by them.
        gate = dict(passes=True)
        one = {8: ["B1-m1ju-full-0.1"]}
        self.assertEqual(held_back(0.01, None, True, one, gate), [])
        self.assertEqual(held_back(0.01, None, True, {}, gate), [])
        for case in (dict(margin_value=None), dict(control=False), dict(batches=batches),
                     dict(gate=dict(passes=False, reason="no twin"))):
            arguments = dict(margin_value=0.01, margin_error="no curve", control=True, batches=one, gate=gate)
            arguments.update(case)
            with self.subTest(case=sorted(case)):
                self.assertEqual(len(held_back(**arguments)), 1)

    def test_development_holds_back_passing_rungs_overall_and_in_bands(self):
        from types import SimpleNamespace
        import admit
        loads = ("0.01", "0.02", "0.05", "0.1", "0.2")
        family = dict(name="m1ju-full", mode=1, rungs=[f"m1ju-full-{x}" for x in loads])
        passing = dict(status="pass", excess=0.0, upper=0.0, roc_excess=0.0, roc_upper=0.0, reasons=[], model="m",
                       fpr=0.01, support=dict(matched=1, eligible=1))

        def decide(runs, margin=0.0, control=True, gate=True, curve_error=False):
            scores = SimpleNamespace(result=lambda run: dict(args=dict(batch_pairs=runs[run])) if run in runs else {},
                                     rows=lambda *a, **k: [{}], eligible=None, work="")
            mg = dict(family="m1ju-full", margin=margin) if margin is not None else dict(error="no curve")
            with patch.object(admit, "separate_bands", return_value=["95-96"]), \
                    patch.object(admit, "choose_pool", return_value=("max", {})), \
                    patch.object(admit, "margin", return_value=mg), \
                    patch.object(admit, "registered_curve_family", return_value="m1ju-full",
                                 side_effect=ValueError("unreadable B1 record") if curve_error else None), \
                    patch.object(admit, "coverage_check", return_value=dict(factor=1.0, studies=0, cells=[])), \
                    patch.object(admit, "curve_family_choice", return_value={}), \
                    patch.object(admit, "judge_at", side_effect=lambda *a, **k: dict(passing)), \
                    patch.object(admit, "control_judge", return_value=dict(informative=control)), \
                    patch.object(admit, "null_gate", return_value=dict(required=True, passes=gate,
                                                                       reason="no twin")), \
                    patch.object(admit, "power", return_value=dict(load="0.2", worst_projected=None, test_devices=0,
                                                                   reached=False)):
                args = SimpleNamespace(work="", census="")
                out = admit.development(args, scores, [family], np.random.default_rng(1))
            whole = out["families"]["m1ju-full"]["rungs"]
            band = out["band_results"]["95-96"]["families"]["m1ju-full"]["rungs"]
            # Each held-back rung says why, overall and in the band, and the report prints it.
            self.assertEqual([bool(r["reasons"]) for r in whole], [r["status"] == "inconclusive" for r in whole])
            self.assertEqual([bool(r["reasons"]) for r in band], [r["status"] == "inconclusive" for r in band])
            report = admit.markdown(out)
            self.assertEqual("Held back although every judge passed" in report, whole[0]["status"] == "inconclusive")
            return [r["status"] for r in whole], [r["status"] for r in band], whole[0]["reasons"]

        one = {"B1-m1ju-full-0.1": 8, "B2-m1ju-full-0.2": 8, "C-m1ju-full-0.01": 8}
        self.assertEqual(decide(one), (["pass"] * 5, ["pass"] * 5, []))
        held = (["inconclusive"] * 5, ["inconclusive"] * 5)
        for name, runs in (("rung network", dict(one, **{"B2-m1ju-full-0.05": 4})),
                           ("curve run", dict(one, **{"B1-m1ju-full-2500-0.1": 4}))):
            with self.subTest(batches=name):
                statuses = decide(runs)
                self.assertEqual(statuses[:2], held)
                self.assertIn("different batches", statuses[2][0])
        for case in (dict(margin=None), dict(control=False), dict(gate=False), dict(margin=None, curve_error=True)):
            with self.subTest(case=sorted(case)):
                self.assertEqual(decide(one, **case)[:2], held)

    def test_learning_curve_refuses_a_run_stopped_before_its_plateau(self):
        from types import SimpleNamespace
        import admit
        family = dict(name="m1ju-full", rungs=[f"m1ju-full-{x}" for x in ("0.01", "0.02", "0.05", "0.1", "0.2")])
        with TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "curve.json").write_text(json.dumps(dict(family="m1ju-full")))
            (work / "scores").mkdir()
            (work / "scores" / "B1-m1ju-full-2500-0.05.jsonl").write_text("")
            stopped = dict(stopped="max epochs", plateau_reached=False, photos=dict(train=2500, train_ids="0" * 64),
                           args=dict(variants="m1ju-full-0.05", seed=1, train_photos=2500))
            scores = SimpleNamespace(work=str(work), rows=lambda *a: [dict(path="a", variant="original", max=0.1)],
                                     result=lambda run: stopped)
            with patch.object(admit, "registered_curve_family", return_value="m1ju-full"):
                out = admit.margin(scores, [family], {("m1ju-full", "B"): "max"})
        self.assertIn("without reaching its plateau", out.get("error", ""))

    def test_an_unreadable_validation_record_gives_no_margin(self):
        from types import SimpleNamespace
        import admit
        from main_variants import curve_family
        loads = ("0.01", "0.02", "0.05", "0.1", "0.2")
        family = dict(name="m1ju-full", mode=1, rungs=[f"m1ju-full-{x}" for x in loads])
        with TemporaryDirectory() as directory:
            work = Path(directory)
            for load in ("0.05", "0.1"):
                (work / "runs" / f"B1-m1ju-full-{load}").mkdir(parents=True)
                (work / "runs" / f"B1-m1ju-full-{load}" / "results.json").write_text('{"val_tpr1": 0.5}')
            self.assertEqual(curve_family(str(work), [family]), "m1ju-full")
            (work / "curve.json").write_text(json.dumps(dict(family="m1ju-full")))
            for record in ('{"val_tpr1": "x"}', "[]", "{}", "not json", '{"val_tpr1": true}'):
                (work / "runs" / "B1-m1ju-full-0.05" / "results.json").write_text(record)
                with self.subTest(record=record):
                    with self.assertRaises(ValueError):
                        curve_family(str(work), [family])
                    out = admit.margin(SimpleNamespace(work=str(work)), [family], {})
                    self.assertIn("cannot be read", out["error"])

    def test_bracket_rounds_keep_each_rung_with_the_record_that_requested_it(self):
        from main_variants import check_manifests, load_requests

        with TemporaryDirectory() as directory:
            work = Path(directory)
            summary = work / "summary.json"
            summary.write_text(json.dumps(screening_summary(("grow1", "hfz8"), "grow1", None)))
            self.assertEqual(run_server("main_variants.py", "--finalist", "juniward|grow1", "--finalist", "juniward|hfz8",
                                        "--finalist", "jmipod|grow1", "--screening", summary,
                                        "--variants", work / "v0.json", "--families", work / "f0.json").returncode, 0)
            rounds = ((dict(families={"m1ju-full": requesting(0.0141), "m1ju-grow1": requesting()}), "1"),
                      (dict(families={"m1ju-full": requesting(), "m1ju-grow1": requesting(0.0316)}), "2"))
            digests = {}
            for dev, n in rounds:
                (work / f"dev{n}.json").write_text(json.dumps(dict(dev, band_results={})))
                digests[n] = hashlib.sha256((work / f"dev{n}.json").read_bytes()).hexdigest()
                before = str(int(n) - 1)
                done = run_server("bracket.py", "--dev", work / f"dev{n}.json",
                                  "--variants-in", work / f"v{before}.json", "--families-in", work / f"f{before}.json",
                                  "--variants", work / f"v{n}.json", "--families", work / f"f{n}.json")
                self.assertEqual(done.returncode, 0, done.stderr)
            families = json.loads((work / "f2.json").read_text())
            added = {f["name"]: f.get("added_rungs") for f in families}
            # Both rounds' records are kept beside the declarations, and the screening binding stays.
            check_manifests(families, json.loads((work / "v2.json").read_text()), load_requests(work), summary.read_bytes())
            self.assertEqual(sorted(load_requests(work)), sorted(digests.values()))
        self.assertEqual(added, {"m1ju-full": [dict(load=0.0141, requested_by=digests["1"])],
                                 "m1ju-grow1": [dict(load=0.0316, requested_by=digests["2"])],
                                 "m1ju-hfz8": None, "m1jm-grow1": None})

    def test_training_records_the_use_at_the_chosen_epoch(self):
        import torch
        from argparse import ArgumentParser
        import train

        class Windows(torch.utils.data.Dataset):
            def __init__(self, rows):
                self.rows = rows

            def __len__(self):
                return len(self.rows)

            def __getitem__(self, i):
                cover = np.random.default_rng(i).integers(-3, 4, (64, 64, 8, 8)).astype(np.int16)
                qt = torch.full((8, 8), 4, dtype=torch.int16)
                return torch.from_numpy(cover), torch.from_numpy(cover.copy()), qt, torch.zeros(1), torch.zeros(1), i

        pairs = [dict(path=f"t{i}.jpg") for i in range(3)]
        negatives = [dict(path=f"n{i}.jpg") for i in range(4)]
        with TemporaryDirectory() as directory:
            ap = ArgumentParser()
            train.add_training_args(ap)
            a = ap.parse_args(["--work", directory, "--out", directory, "--model", "efficientnet_b0",
                               "--stem-stride", "2", "--batch-pairs", "2", "--epochs", "2", "--crop", "64",
                               "--workers", "0", "--threads", "1"])
            # The first epoch is the best: the second validates worse.
            with patch.object(train, "pe_auc", side_effect=[(0.1, 0.9), (0.4, 0.6)]):
                _, result, *_ = train.fit(a, pairs, pairs[:2], negatives, dataset=Windows)
        self.assertEqual((result["best_epoch"], result["epochs_run"]), (1, 2))
        # One negative window per step, two steps per epoch: two negatives at the chosen epoch, four by the end.
        self.assertEqual((result["pairs"]["negatives_trained"], result["photos"]["negatives"]), (2, 2))
        self.assertEqual(result["photos"]["train"], 3)

    def test_lines_split_at_newlines_only(self):
        from logs import read_lines
        with TemporaryDirectory() as directory:
            path = Path(directory) / "list.jsonl"
            path.write_text("a\x0cb\x1ec\nd\n")
            self.assertEqual(read_lines(path), ["a\x0cb\x1ec\n", "d\n"])

    def test_report_training_table_counts_assignment_and_use(self):
        from types import SimpleNamespace
        from final_report import training
        records = {
            "B1-m1ju-full-0.1": dict(photos=dict(train=2, usable=3, negatives=1), pairs=dict(train=5, trained=4)),
            "B2-m1ju-full-0.1": dict(photos=dict(train=2, usable=3), pairs=dict(train=5), assigned_photos=7)}
        assigned = {("m1ju-full-0.1", "train"): {"a", "b", "c"}}
        with TemporaryDirectory() as directory:
            run = SimpleNamespace(families={"m1ju-full": dict(rungs=["m1ju-full-0.1"])}, work=directory,
                                  result=records.get, assigned=assigned)
            rows, lines = training(run)
        b1 = {r["judge"]: r for r in rows}["B1"]
        by_judge = {r["judge"]: r for r in rows}
        self.assertEqual((b1["assigned"], b1["pairs_used"], b1["negatives"]), (3, 4, 1))
        self.assertEqual(by_judge["B2"]["assigned"], 7)
        self.assertIn("| m1ju-full | 0.1 | B1 | 2 | 3 | 3 | 4 of 5 | 1 | - |", lines)


if __name__ == "__main__":
    from suite import main
    main()
