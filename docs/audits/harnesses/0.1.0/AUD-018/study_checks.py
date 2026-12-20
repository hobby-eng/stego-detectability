"""AUD-018 synthetic reproductions for the reviewed JPEG study snapshot."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import tracemalloc
import unittest
from unittest import mock
import zlib

ROOT = Path(__file__).resolve().parents[5]
SERVER = ROOT / "studies/jpeg/server"
sys.path.insert(0, str(SERVER))

import fetch_photos
import flickr_originals
import main_variants


class PhotoSourceChecks(unittest.TestCase):
    def test_zip_inflation_is_bounded_by_the_declared_member_size(self):
        compressor = zlib.compressobj(level=9, wbits=-15)
        compressed = compressor.compress(b"0" * (8 * 1024 * 1024)) + compressor.flush()
        row = dict(url="https://invalid.test/member.zip", offset=0, csize=len(compressed),
                   method=8, bytes=64, crc=0)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "photo.jpg"

            def response(_row, _target, _resolve, _dest):
                Path(str(target) + ".zipraw").write_bytes(b"PK\x03\x04" + b"\0" * 26 + compressed)

            tracemalloc.start()
            with mock.patch.object(fetch_photos, "curl", side_effect=response):
                with self.assertRaises(RuntimeError):
                    fetch_photos.fetch_zip(row, str(target), [], directory)
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
        self.assertLess(peak, 1024 * 1024,
                        f"an 8 MiB member declared as 64 bytes caused {peak} bytes of Python allocations")

    def test_successful_hardlink_staging_matches_the_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.jpg"
            source.write_bytes(b"current source bytes")
            target = Path(directory) / "stage/photo.jpg"
            expected = "0" * 64
            # No file has this digest: staging must stop rather than succeed with other bytes.
            with self.assertRaises(SystemExit):
                flickr_originals.stage(source, target, expected)
            self.assertFalse(target.exists())

    def test_rerun_of_an_already_linked_original_removes_a_stale_part(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.jpg"
            source.write_bytes(b"original")
            target = Path(directory) / "stage/photo.jpg"
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            flickr_originals.stage(source, target, digest)
            part = target.with_name(target.name + ".part")
            part.write_bytes(b"interrupted earlier run")
            flickr_originals.stage(source, target, digest)
            self.assertFalse(part.exists())

    def test_concurrent_ca_bundle_creation_cannot_fail_a_download(self):
        barrier = threading.Barrier(2)
        original_replace = fetch_photos.os.replace

        def simultaneous(source, destination):
            barrier.wait(timeout=5)
            return original_replace(source, destination)

        with tempfile.TemporaryDirectory() as directory:
            errors = []

            def create():
                try:
                    fetch_photos.ca_bundle(directory, "harica-geant-tls-r1.pem")
                except Exception as error:  # recorded for the assertion
                    errors.append(error)

            with mock.patch.object(fetch_photos.os, "replace", side_effect=simultaneous):
                threads = [threading.Thread(target=create) for _ in range(2)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(timeout=10)
            self.assertEqual(errors, [])


class PinnedOriginalChecks(unittest.TestCase):
    def fixture(self, directory):
        sys.path.insert(0, str(SERVER / "rehearsal-kit"))
        import test_photo_sources

        case = test_photo_sources.OriginalsTests()
        server, rows = case.server(directory)
        disk = case.originals(directory)
        stage = Path(directory) / "stage"
        done = subprocess.run(
            [sys.executable, "-I", str(SERVER / "flickr_originals.py"),
             "--server", server, "--originals", disk, "--stage", stage],
            capture_output=True, text=True,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return server, disk, stage

    def test_an_existing_pin_cannot_be_rebound_to_other_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            server, disk, stage = self.fixture(directory)
            before = ((server / "photos-flickr.jsonl").read_bytes(),
                      (server / "source-roster.json").read_bytes())
            source = disk / "a/10.jpg"
            source.write_bytes((disk / "b/11.jpg").read_bytes())
            lines = before[0].splitlines()
            row = json.loads(lines[0])
            row["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
            row["bytes"] = source.stat().st_size
            lines[0] = json.dumps(row, sort_keys=True).encode()
            (server / "photos-flickr.jsonl").write_bytes(b"\n".join(lines) + b"\n")
            edited = ((server / "photos-flickr.jsonl").read_bytes(), before[1])
            done = subprocess.run(
                [sys.executable, "-I", str(SERVER / "flickr_originals.py"),
                 "--server", server, "--originals", disk, "--stage", stage],
                capture_output=True, text=True,
            )
            self.assertNotEqual(done.returncode, 0)
            # The tool writes nothing: the edited list stays as edited and the roster as approved.
            self.assertEqual(((server / "photos-flickr.jsonl").read_bytes(),
                              (server / "source-roster.json").read_bytes()), edited)

    def test_an_existing_pin_cannot_be_silently_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            server, disk, stage = self.fixture(directory)
            before = ((server / "photos-flickr.jsonl").read_bytes(),
                      (server / "source-roster.json").read_bytes())
            lines = before[0].splitlines()
            row = {key: value for key, value in json.loads(lines[0]).items() if key != "sha256"}
            row.update(kind="http", bytes=None)
            lines[0] = json.dumps(row, sort_keys=True).encode()
            (server / "photos-flickr.jsonl").write_bytes(b"\n".join(lines) + b"\n")
            edited = ((server / "photos-flickr.jsonl").read_bytes(), before[1])
            (disk / "a/10.jpg").unlink()
            done = subprocess.run(
                [sys.executable, "-I", str(SERVER / "flickr_originals.py"),
                 "--server", server, "--originals", disk, "--stage", stage],
                capture_output=True, text=True,
            )
            self.assertNotEqual(done.returncode, 0)
            self.assertEqual(((server / "photos-flickr.jsonl").read_bytes(),
                              (server / "source-roster.json").read_bytes()), edited)


class DeclarationChecks(unittest.TestCase):
    def run_main(self, *arguments):
        return subprocess.run(
            [sys.executable, "-I", str(SERVER / "main_variants.py"), *map(str, arguments)],
            capture_output=True, text=True,
        )

    def test_added_rung_record_digest_must_resolve_to_a_request(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            dev = work / "admit-dev.json"
            # The record's own rung statuses must request the rung (AUD-020-API003): it passes 0.01 and
            # fails 0.02, so its bracket asks for 0.0141.
            statuses = [dict(load=x, status=s) for x, s in zip((0.01, 0.02, 0.05, 0.1, 0.2), ("pass", "fail", "fail", "fail", "fail"))]
            dev.write_text(json.dumps(dict(
                families={"m1ju-full": {"add_rungs": [0.0141], "rungs": statuses}}, band_results={},
            )))
            variants, families = work / "variants.json", work / "families.json"
            generated = self.run_main(
                "--finalist", "juniward|full", "--extra", "m1ju-full=0.0141", "--dev", dev,
                "--variants", variants, "--families", families,
            )
            self.assertEqual(generated.returncode, 0, generated.stderr)
            declarations = json.loads(families.read_text())
            declarations[0]["added_rungs"][0]["requested_by"] = "0" * 64
            families.write_text(json.dumps(declarations))
            checked = self.run_main("--check", "--variants", variants, "--families", families)
            self.assertNotEqual(checked.returncode, 0,
                                "a registered midpoint was accepted with a digest belonging to no development record")

    def test_a_profile_excluded_from_screening_cannot_become_a_finalist(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            variants, families = work / "variants.json", work / "families.json"
            summary = work / "summary.json"
            summary.write_text(json.dumps(dict(
                mode1_finalists=["grow1", "hfz8"], mode1_third_finalist="jmipod grow1",
                mode2_finalist=None, null_test=[],
            )))
            generated = self.run_main(
                "--finalist", "juniward|keep2", "--variants", variants, "--families", families,
            )
            self.assertEqual(generated.returncode, 0, generated.stderr)
            # Name the summary in every family, so that only the finalists themselves can differ.
            digest = hashlib.sha256(summary.read_bytes()).hexdigest()
            families.write_text(json.dumps([dict(f, screening=digest) for f in json.loads(families.read_text())]))
            checked = self.run_main("--check", "--variants", variants, "--families", families,
                                    "--screening", summary)
            self.assertNotIn("unrecognized arguments", checked.stderr,
                             "the declaration check cannot compare the finalists with a screening summary")
            self.assertNotEqual(checked.returncode, 0,
                                "keep2 is excluded from finalist ranking but passed declaration validation")


class BoundaryChecks(unittest.TestCase):
    def test_jcrfw_probe_refuses_an_impossible_layout_without_panicking(self):
        import struct

        probe = ROOT / "studies/jpeg/tools/stego-next/target/debug/examples/jcrfw_probe"
        self.assertTrue(probe.is_file(), "build the documented jcrfw_probe first")
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "fixture.bin"
            fixture.write_bytes(struct.pack("<QQ", 1, 0x03FF_FFFF_FFFF_FFFF) + b"\x01\0" * 64)
            done = subprocess.run([probe, fixture, "auto", "0.1", "all"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertNotIn("capacity overflow", done.stderr)
        self.assertNotIn("panicked", done.stderr)

    def test_roster_regeneration_includes_every_frozen_vision_replacement(self):
        import build_photo_list

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            relative = "vision-nat-replacements-2026-11-15/VISION/dataset/D01/photo.jpg"
            photo = root / relative
            photo.parent.mkdir(parents=True)
            photo.write_bytes(b"JPEG fixture")
            for name in ("camera-originals-500", "jpeg-expanded-2000",
                         "jpeg-extra-training-1000", "progressive-published-100"):
                (root / name).mkdir()
                (root / name / "manifest.json").write_text("[]")
            for name in ("vision", "alaska"):
                (root / name).mkdir()
                (root / name / "urls.txt").write_text("")
            with mock.patch.object(build_photo_list, "ROOT", directory):
                local = {rel for _top, rel in build_photo_list.local_photos()}
                sources = build_photo_list.url_sources()
        self.assertEqual((relative in local, relative in sources), (True, True))

    def test_negative_scene_distance_is_refused(self):
        import scenes

        self.assertEqual(scenes.groups_of(["a", "b"], [0, 0], 0), [["a", "b"]])
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "list.jsonl").write_text("")
            done = subprocess.run(
                [sys.executable, "-I", str(SERVER / "scenes.py"), "--list", work / "list.jsonl",
                 "--photos", work, "--out", work / "scenes.json", "--jobs", "1", "--distance", "-1"],
                capture_output=True, text=True,
            )
        self.assertNotEqual(done.returncode, 0)

    def test_writer_plan_refuses_duplicate_variant_names(self):
        import make_stego

        def plan_check(work, names):
            rows = [dict(path=f"p{n}", split="test", device="camera") for n in range(3)]
            (work / "census.csv").write_text(
                "path,split,device\n" + "".join(f"{r['path']},test,{r['device']}\n" for r in rows)
            )
            variants = [dict(name=name, splits=["test"], max_photos={"test": cap})
                        for name, cap in zip(names, (1, 2))]
            (work / "variants.json").write_text(json.dumps(variants))
            allowed = make_stego.allowed_photos(rows, variants)
            records = [dict(path=path, variant=name, status="error")
                       for path, name in sorted(make_stego.planned(rows, variants, allowed))]
            (work / "stego.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
            return subprocess.run(
                [sys.executable, "-I", str(SERVER / "make_stego.py"), "--check-plan",
                 "--census", work / "census.csv", "--variants", work / "variants.json", "--work", work],
                capture_output=True, text=True,
            ), records

        with tempfile.TemporaryDirectory() as directory:
            control, _ = plan_check(Path(directory), ("v", "w"))
        self.assertEqual(control.returncode, 0,
                         f"the fixture with distinct names must complete its plan: {control.stdout!r} {control.stderr!r}")
        with tempfile.TemporaryDirectory() as directory:
            done, records = plan_check(Path(directory), ("v", "v"))
        self.assertNotEqual(done.returncode, 0,
                            f"stdout={done.stdout!r} stderr={done.stderr!r} records={records!r}")


class RegressionQualityChecks(unittest.TestCase):
    def test_sigma_variants_and_unrelated_candidates_get_equal_training_exposure(self):
        import collections
        import screen_cnn

        names = ["base", "sigma-a", "sigma-b", "unrelated"]
        profiles = {"base": "profile", "sigma-a": "profile", "sigma-b": "profile",
                    "unrelated": "other"}
        rows = [dict(path=f"p{index}", variant=name, kind="estimated", device="device", key=f"{name}-{index}")
                for name in names for index in range(12)]
        with mock.patch.object(screen_cnn, "load_rows", return_value=rows), \
                mock.patch.object(screen_cnn, "is_assessment", return_value=False):
            fitting = screen_cnn.fitting_rows("unused", names, profiles, False)
        counts = collections.Counter(row["variant"] for row in fitting)
        self.assertEqual(set(counts.values()), {12},
                         f"AUD-011-FUN002 exposure remains unequal: {dict(counts)}")

    def test_scene_isolation_regression_fails_when_the_production_default_changes(self):
        import base
        sys.path.insert(0, str(SERVER / "rehearsal-kit"))
        import test_study_rules

        suite = unittest.TestSuite([
            test_study_rules.StudyRuleTests("test_screening_and_expanded_training_lists_keep_scenes_apart"),
        ])
        with mock.patch.object(base, "TRAIN_PHOTOS", 5000):
            result = unittest.TestResult()
            suite.run(result)
        self.assertFalse(result.skipped, "the central scene-isolation test skipped instead of failing")


class DocumentationChecks(unittest.TestCase):
    def test_manual_run_and_design_include_the_pinned_originals_path(self):
        run = (ROOT / "studies/jpeg/RUN.md").read_text()
        design = (SERVER / "DESIGN.md").read_text()
        self.assertIn("flickr_originals.py", run,
                      "the manual run omits the pinned-originals procedure")
        self.assertNotIn("IMAGINE and Flickr use first-download receipts", design,
                         "the pipeline reference ignores pinned Flickr originals")


if __name__ == "__main__":
    unittest.main(verbosity=2)
