"""Regression tests for the current JPEG pipeline using synthetic inputs."""
import hashlib
import os
import json
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from census import exposed_paths
from confirmation import selection_rows
from logs import score_rows
from scenes import phash
from seal import build, development_inputs
from science_index import package_inputs, require_report_archive, sha256, unpack_archive
from source_roster import cuda_slots


class RegressionTests(unittest.TestCase):
    def test_exif_rotation(self):
        rng = np.random.default_rng(31)
        image = Image.fromarray(rng.integers(0, 256, (384, 512), dtype=np.uint8))
        with TemporaryDirectory() as directory:
            straight, rotated = (Path(directory) / n for n in ("straight.jpg", "rotated.jpg"))
            image.save(straight, quality=98)
            exif = Image.Exif()
            exif[274] = 6
            image.transpose(Image.Transpose.ROTATE_90).save(rotated, quality=98, exif=exif)
            self.assertLessEqual((phash(straight) ^ phash(rotated)).bit_count(), 8)

    def test_exact_exposure_alias(self):
        digest = hashlib.sha256(b"fixture").hexdigest()
        roster = [{"path": "current.jpg"}]
        register = [{"path": "retired.jpg", "sha256": digest}]
        self.assertEqual(exposed_paths(roster, register, {"current.jpg": digest}), {"retired.jpg", "current.jpg"})

    def test_report_requires_unchanged_evidence(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            decision = root / "admit-dev.json"
            decision.write_text("{}")
            manifest = root / "MANIFEST-full.sha256"
            manifest.write_text(f"{sha256(decision)}  ./admit-dev.json\n")
            (root / "science-index.json").write_text(json.dumps(dict(
                scope="full", verified=True, complete=True, manifest_sha256=sha256(manifest))))
            require_report_archive(root, {"full"})
            decision.write_text('{"changed": true}')
            with self.assertRaises(ValueError):
                require_report_archive(root, {"full"})

    def test_visible_cuda_slots_use_the_parent_identifiers(self):
        cuda = Mock()
        cuda.device_count.return_value = 2
        self.assertEqual(cuda_slots(cuda, "2,5"), ["2", "5"])
        self.assertEqual(cuda_slots(cuda, "GPU-one,GPU-two"), ["GPU-one", "GPU-two"])
        self.assertEqual(cuda_slots(cuda, None), ["0", "1"])
        self.assertRaises(ValueError, cuda_slots, cuda, "2")
        cuda.device_count.return_value = 0
        self.assertRaises(ValueError, cuda_slots, cuda, "")
        self.assertEqual(cuda_slots(cuda, "", allow_cpu=True), ["cpu"])

    def test_archive_cannot_drop_or_rewrite_its_required_families(self):
        with TemporaryDirectory() as directory:
            p = Path(directory) / "PACK-FILES.sha256"
            inputs = {"families.json": "a", "variants.json": "b", "screen-variants.json": "c",
                      "screen-jmipod.json": "d", "stego-core/COMMIT": "e", "PROTOCOL.md": "f"}
            p.write_text("".join(f"{value * 64}  ./{name}\n" for name, value in inputs.items()))
            archive = {"families.json": "a" * 64, "variants.json": "b" * 64,
                       "screening/declared/screen-variants.json": "c" * 64,
                       "screening/declared/screen-jmipod.json": "d" * 64,
                       "pod-logs/stego-core-COMMIT": "e" * 64, "pod-logs/PROTOCOL.md": "f" * 64}
            self.assertEqual(package_inputs("full", p, sha256(p), archive), [])
            archive["families.json"] = "1" * 64
            self.assertEqual(package_inputs("full", p, sha256(p), archive),
                             ["families.json does not match the packaged families.json"])
            del archive["families.json"]
            self.assertEqual(len(package_inputs("full", p, sha256(p), archive)), 1)
            self.assertRaises(ValueError, package_inputs, "full", p, "1" * 64, archive)

    def test_result_unpacking_refuses_links(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            tar = root / "results.tar"
            link = tarfile.TarInfo("model.pt")
            link.type = tarfile.SYMTYPE
            link.linkname = "other.pt"
            with tarfile.open(tar, "w") as stream:
                stream.addfile(link)
            destination = root / "output"
            destination.mkdir()
            self.assertRaises(ValueError, unpack_archive, tar, destination, "full")
            self.assertEqual(list(destination.iterdir()), [])

    def test_development_seal_rejects_changed_calibration_rows(self):
        with TemporaryDirectory() as directory:
            work = Path(directory)
            for name in ("census.csv", "scenes.json", "variants.json", "families.json", "stego.jsonl"):
                (work / name).write_text("[]" if name.endswith(".json") else "")
            (work / "scores").mkdir()
            scores = work / "scores/model.jsonl"
            scores.write_text('{"part":"B","max":0}\n')
            dev = dict(winners={}, families={}, analysis_seed=1, analysis_inputs=development_inputs(work))
            (work / "admit-dev.json").write_text(json.dumps(dev))
            self.assertEqual(build(work)["plan"], [])
            scores.write_text('{"part":"B","max":1}\n')
            with self.assertRaisesRegex(ValueError, "development inputs differ"):
                build(work)

    def test_seal_rejects_ensemble_from_a_different_training_generation(self):
        with TemporaryDirectory() as directory:
            work = Path(directory)
            family, load = "m1ju-full", "0.1"
            (work / "families.json").write_text(json.dumps([dict(name=family, rungs=[family + "-" + load])]))
            models = work / "dctr" / family
            models.mkdir(parents=True)
            (work / "scores").mkdir()
            for judge in ("D", "E"):
                stem = models / f"{judge}-{load}"
                ensemble = Path(str(stem) + ".pkl")
                ensemble.write_bytes(b"synthetic model bytes")
                digest = sha256(ensemble)
                Path(str(stem) + ".json").write_text(json.dumps(dict(
                    checkpoint_sha256=digest if judge == "D" else "0" * 64)))
                (work / "scores" / f"{judge}-{family}-{load}.jsonl.model").write_text(digest + "\n")
            dev = dict(winners={"1": family}, families={
                family: dict(power={"reached": True}, loads=[load], proposed=load, chosen_models={})},
                analysis_seed=1, analysis_inputs=development_inputs(work))
            (work / "admit-dev.json").write_text(json.dumps(dev))
            with self.assertRaisesRegex(ValueError, "E-.*ensemble differs from its training receipt"):
                build(work)

    def test_development_rejects_test_rows_until_the_authorized_read(self):
        from seal import development_rows

        with TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "scores").mkdir()
            scores = work / "scores" / "model.jsonl"
            scores.write_text('{"part":"B"}\n')
            before = development_inputs(work)
            with scores.open("a") as out:
                out.write('{"part":"test"}\n')
            with self.assertRaisesRegex(ValueError, "held-out score"):
                development_inputs(work)
            self.assertEqual(before, development_inputs(work, allow_test=True))
            self.assertEqual(development_rows(scores, allow_test=True)[0], 1)

    def test_development_seal_rejects_a_regenerated_training_receipt(self):
        from seal import TRAINING_FILES

        with TemporaryDirectory() as directory:
            work = Path(directory)
            for name in ("census.csv", "stego.jsonl"):
                (work / name).write_text("")
            for name in ("scenes.json", "families.json", "variants.json"):
                (work / name).write_text("[]")
            run = work / "runs" / "B1-demo"
            run.mkdir(parents=True)
            for name in TRAINING_FILES:
                (run / name).write_text("{}")
            receipt = run / "checkpoints.sha256"

            def write_receipt():
                receipt.write_text("".join(f"{sha256(run / name)}  {name}\n" for name in TRAINING_FILES))

            write_receipt()
            dev = dict(winners={}, families={}, analysis_seed=1, analysis_inputs=development_inputs(work))
            (work / "admit-dev.json").write_text(json.dumps(dev))
            self.assertIn("runs/B1-demo/checkpoints.sha256", build(work)["files"])
            (run / "inputs.json.gz").write_text("another input list")
            with self.assertRaisesRegex(ValueError, "training receipt"):
                build(work)
            write_receipt()
            with self.assertRaisesRegex(ValueError, "development inputs differ"):
                build(work)

    def test_prepared_control_rejects_same_shape_substitution(self):
        from control import array_names, load_index, prepared_identity, production_cohort

        with TemporaryDirectory() as directory:
            arrays = Path(directory) / "arrays"
            arrays.mkdir()
            for name in array_names():
                np.save(arrays / name, np.zeros((2, 1, 1), dtype=np.int16))
            index = dict(arrays={name: sha256(arrays / name) for name in array_names()},
                         qts={"75": [[1]], "95": [[1]]}, rehearsal=True, boss_split=[1, 0, 1])
            manifest = arrays / "index.json"
            manifest.write_text(json.dumps(index))
            before = load_index(directory)
            self.assertFalse(production_cohort(before))
            changed = arrays / array_names()[0]
            np.save(changed, np.ones((2, 1, 1), dtype=np.int16))
            with self.assertRaisesRegex(ValueError, "differ from their receipt"):
                load_index(directory)
            index["arrays"][changed.name] = sha256(changed)
            manifest.write_text(json.dumps(index))
            self.assertNotEqual(prepared_identity(before), prepared_identity(load_index(directory)))

    def test_control_cannot_substitute_q75_results_at_q95(self):
        from argparse import Namespace
        from control import evaluate

        with TemporaryDirectory() as directory:
            run = Path(directory) / "control-efficientnet_b4-q95"
            run.mkdir()
            record = dict(qf=75, args=dict(model="efficientnet_b4", pretrained=True, color=True, init=None))
            (run / "results.json").write_text(json.dumps(record))
            index = dict(order=["boss:sample"], parts=["test"], rehearsal=True, boss_split=[1, 1, 1])
            a = Namespace(data=directory, runs=directory)
            with (patch("control.load_index", return_value=index), patch("control.receipt_holds", return_value=True),
                  patch("control.implementation", return_value={"lock": "", "source": {}, "packages": {}})):
                with self.assertRaises(SystemExit) as failed:
                    evaluate(a)
            self.assertEqual(failed.exception.code, 2)
            result = json.loads((Path(directory) / "control.json").read_text())
            self.assertFalse(result["complete"])
            self.assertEqual(result["qualities"]["95"]["networks"], {})

    def test_denominators_include_coding_and_both_readback_failures(self):
        from final_report import denominators

        paths = {str(i) for i in range(6)}
        outcomes = [("refused-coding", False), ("readback-failed", False),
                    ("readback-failed", True), ("error", False), ("ok", True)]
        run = Mock(assigned={("method", "A"): paths}, census={p: {"part": "A"} for p in paths},
                   stego=[dict(variant="method", path=str(i), status=status, output_written=written)
                          for i, (status, written) in enumerate(outcomes)], dev={}, cohort={})
        run.stream.return_value = []
        table, _ = denominators(run)
        report = table["method|A"]
        self.assertEqual([report[k] for k in ("assigned", "written", "passed", "missing", "refused_coding",
                                             "pre_save_readback_failed", "errors")], [6, 2, 1, 1, 1, 1, 1])

    def test_production_control_split_is_exact(self):
        from control import production_cohort, split_of

        order = sorted([f"{prefix}:{n}" for prefix in ("boss", "bows") for n in range(10000)])
        index = dict(rehearsal=False, boss_split=[4000, 1000, 5000],
                     order=order)
        splits = split_of(order)
        index["parts"] = [splits[k] for k in order]
        self.assertTrue(production_cohort(index))
        index["parts"][0] = "test" if index["parts"][0] == "train" else "train"
        self.assertFalse(production_cohort(index))

    def test_first_download_cannot_certify_a_preexisting_file(self):
        from fetch_photos import download_receipt_holds, get
        from source_roster import checked_photo

        with TemporaryDirectory() as directory:
            target = Path(directory) / "sample.jpg"
            row = dict(path=target.name, set="flickr", kind="http", url="https://example.test/sample.jpg")
            Image.new("RGB", (40, 40), "white").save(target)
            with self.assertRaisesRegex(ValueError, "first-download provenance"):
                checked_photo(row, target, {"flickr"}, decode=False)

            def downloaded(row, filename, resolve, dest):
                partial = filename + ".part"
                Image.new("RGB", (40, 40), "black").save(partial, format="JPEG")
                return partial

            with patch("fetch_photos.fetch_http", side_effect=downloaded) as fetch:
                self.assertEqual(get(row, directory, ""), "new")
                self.assertEqual(get(row, directory, ""), "kept")
                fetch.assert_called_once()
            self.assertTrue(download_receipt_holds(row, target))
            self.assertEqual(checked_photo(row, target, {"flickr"}), sha256(target))
            Image.new("RGB", (40, 40), "white").save(target)
            with self.assertRaisesRegex(ValueError, "first-download provenance"):
                checked_photo(row, target, {"flickr"}, decode=False)

    def test_numeric_boundaries_hold_without_a_winner_override(self):
        from admit import null_gate
        from main_variants import parse_load
        from report import calibration
        from seal import open_rungs

        self.assertFalse(null_gate(".", {"mode": 2})["passes"])
        self.assertEqual(parse_load("0.07"), 0.07)
        for invalid in ("0.001", "0.3", "nan"):
            self.assertRaises(ValueError, parse_load, invalid)
        nonwinner = dict(add_rungs=["0.07"], rungs=[])
        self.assertEqual(open_rungs({"winners": {"1": "another-family"}, "families": {"open": nonwinner}}),
                         {"open": ["0.07"]})
        for photos, devices, enough in ((999, 30, False), (1000, 29, False), (1000, 30, True)):
            rows = [dict(part="B", variant="original", device=i % devices, k=i) for i in range(photos)]
            result = calibration(rows, "k")
            self.assertEqual(result["primary_false_alarm"], 0.01)
            self.assertEqual(0.01 in result["thresholds"], enough)
            self.assertIn(0.05, result["thresholds"])

    def test_simultaneous_variant_claims_have_one_authoritative_definition(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from make_stego import claim_identities

        with TemporaryDirectory() as folder:
            link, barrier = os.link, Barrier(2)
            def simultaneous(source, destination):
                barrier.wait(timeout=5)
                return link(source, destination)
            definitions = [[dict(name="candidate", rule=rule)] for rule in ("full", "grow1")]
            with patch("make_stego.os.link", side_effect=simultaneous), ThreadPoolExecutor(2) as pool:
                claims = list(pool.map(lambda v: claim_identities(folder, v, "writer"), definitions))
            self.assertCountEqual(claims, [[], ["candidate"]])
            self.assertEqual([name.name for name in Path(folder).iterdir()], ["candidate"])

    def test_only_wall_times_are_ignored_when_merging_writer_records(self):
        from merge_shards import writer_identity

        original = dict(seconds=1, stats=dict(seconds=2, secret_bytes=17, read_back=True))
        self.assertEqual(writer_identity(original), writer_identity(dict(original, seconds=4,
                         stats=dict(original["stats"], seconds=7))))
        self.assertNotEqual(writer_identity(original), writer_identity(dict(original,
                            stats=dict(original["stats"], secret_bytes=18))))

    def test_asymmetric_chroma_training_matches_scoring(self):
        from score_grid import chroma_window
        from train import chroma_pixels
        from windows import chroma_blocks, chroma_steps

        rng = np.random.default_rng(12)
        for modes in (((1, 1), (2, 1)), ((1, 2), (2, 1)), ((2, 2), (1, 1))):
            jpeg = Mock(height=544, width=544)
            jpeg.Cb, jpeg.Cr = [rng.integers(-10, 11, (68 // y, 68 // x, 8, 8)) for y, x in modes]
            jpeg.samp_factor = [(2, 2), *((2 // y, 2 // x) for y, x in modes)]
            steps = chroma_steps(jpeg)
            self.assertEqual(steps, modes)
            tables = np.ones((2, 8, 8))
            cb, cr = chroma_blocks(jpeg, 4, 4, steps)
            train = chroma_pixels(cb, cr, tables)
            self.assertTrue(np.array_equal(train, chroma_window(jpeg.Cb, jpeg.Cr, tables, 4, 4, steps)))
            off_grid = chroma_window(jpeg.Cb, jpeg.Cr, tables, 3, 3, steps)
            self.assertTrue(np.array_equal(train[:, :-8, :-8], off_grid[:, 8:, 8:]))

    def test_identical_null_windows_exclude_equal_payloads_and_keep_chroma_changes(self):
        import csv
        from train import load_rows
        from windows import window_hash

        with TemporaryDirectory() as directory:
            work = Path(directory)
            tile = work / "windows" / "tiles"
            tile.mkdir(parents=True)
            for suffix in ("", ".qt", ".cb", ".cr", ".cqt"):
                np.save(tile / f"key{suffix}.npy", [0])
            for name in ("hidden", "coin"):
                folder = work / "windows" / "codes" / name
                folder.mkdir(parents=True)
                np.save(folder / "key.npy", [3, 7] if name == "hidden" else [7, 3])
                for suffix in (".cb", ".cr", ".cqt"):
                    np.save(folder / f"key{suffix}.npy", [0])
            def write_window(name):
                row = dict(key="key", path="x.jpg", row=0, col=0, device="camera", split="train",
                           kind="estimated", band="test-fixture", changes=2,
                           arrays_sha256=window_hash(work, name, "key"))
                with (work / "windows" / f"{name}.csv").open("w", newline="") as stream:
                    out = csv.DictWriter(stream, row)
                    out.writeheader()
                    out.writerow(row)
            write_window("hidden")
            write_window("coin")
            self.assertFalse(load_rows(work, ["hidden"], {"estimated"}, set(), base="coin"))
            np.save(work / "windows" / "codes" / "hidden" / "key.cr.npy", [1])
            with self.assertRaisesRegex(ValueError, "generation receipt"):
                load_rows(work, ["hidden"], {"estimated"}, set(), base="coin")
            write_window("hidden")
            self.assertEqual(len(load_rows(work, ["hidden"], {"estimated"}, set(), base="coin")), 1)

    def test_writer_receipt_refuses_a_replaced_selection_map(self):
        from make_stego import verify_writer_files

        with TemporaryDirectory() as directory:
            work = Path(directory)
            jpeg = "stego/v/cover.jpg"
            files = [jpeg, "changes/v/cover.jpg.npz", "changes/v/cover.jpg.pmap.npy"]
            for relative in files:
                path = work / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(relative)
            digests = {relative: sha256(work / relative) for relative in files}
            receipt = dict(files=files, files_sha256=digests, jpeg_sha256=digests[jpeg], path="cover.jpg", variant="v")
            verify_writer_files(work, receipt)
            (work / files[2]).write_text("different map")
            with self.assertRaisesRegex(ValueError, "differs from the writer receipt"):
                verify_writer_files(work, receipt)

    def test_screening_rejects_a_retained_cnn_ranking_edit(self):
        from base import is_assessment, pair_metrics
        from screen import verified_ranking

        with TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "scores").mkdir()
            device = next(d for i in range(100) if is_assessment(d := f"device-{i}"))
            census = work / "census.csv"
            census.write_text(f"path,device\nx.jpg,{device}\n")
            summary = dict(common_paths={"juniward 0.05": ["x.jpg"]},
                           rows=[dict(name="v", mode=1, model="juniward", load=0.05)])
            report = work / "cnn_ranking.json"
            values = pair_metrics([.1], [.9], [device], 0.05)
            np.savez(work / "scores" / "v.npz", cover=[.1], stego=[.9], path=["x.jpg"], device=[device])
            report.write_text(json.dumps(dict(ranking={"v": values})))
            self.assertEqual(verified_ranking(summary, report, census), {"v": values})
            values["caught5"] = 0.25
            report.write_text(json.dumps(dict(ranking={"v": values})))
            with self.assertRaisesRegex(ValueError, "differs from its retained scores"):
                verified_ranking(summary, report, census)

    def test_import_refuses_a_torn_helper_log_before_writing_a_shard(self):
        import subprocess
        from make_stego import variants_digest

        with TemporaryDirectory() as directory:
            root = Path(directory)
            stage, work = root / "helper", root / "work"
            stage.mkdir()
            work.mkdir()
            variants = root / "variants.json"
            variants.write_text("[]")
            receipt = dict(token="fixture", shard="0/1", variants=variants_digest(str(variants)))
            (stage / "owner.json").write_text(json.dumps(receipt))
            (stage / "capacity-shard-0.jsonl").write_text('{"path":"photo.jpg"}\n')
            (stage / "stego-shard-0.jsonl").write_text('{"path":"photo.jpg","variant":')
            script = Path(__file__).resolve().parent.parent / "import_share.py"
            proc = subprocess.run([sys.executable, "-I", script, "--stage", stage, "--work", work,
                                   "--shard", "0/1", "--token", "fixture", "--variants", variants],
                                  capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("incomplete final record", proc.stderr)
            self.assertFalse(list(work.iterdir()))

    def test_windows_resume_distinguishes_fresh_and_missing_completed_csvs(self):
        from windows import verify_completed_windows, window_rows_digest

        with TemporaryDirectory() as directory:
            work = Path(directory)
            root = work / "windows"
            root.mkdir()
            opts = Mock(work=work, oracle=0, estimated=1, random=0, sca_maps=False)
            done = root / "done.jsonl"
            self.assertEqual(verify_completed_windows(opts, {"demo"}, done), {})
            receipt = dict(path="photo.jpg", variant="demo", rows_sha256=window_rows_digest([{"key": "generated"}]))
            done.write_text(json.dumps(receipt) + "\n")
            with self.assertRaisesRegex(ValueError, "completed window index changed or is incomplete"):
                verify_completed_windows(opts, {"demo"}, done)

    def test_archive_refuses_fine_tuning_without_its_named_parent(self):
        from science_index import pinned_states

        with TemporaryDirectory() as directory:
            work = Path(directory)
            run = work / "runs" / "B1-finalist"
            run.mkdir(parents=True)
            results = run / "results.json"
            results.write_text(json.dumps(dict(args=dict(init="runs/B1-parent/best.pt"), init_chain=[], start=None)))
            listed = [dict(present=True, path=results.relative_to(work).as_posix())]
            with self.assertRaisesRegex(ValueError, "fine-tuning lineage"):
                pinned_states(work, listed)

    def test_external_control_requires_the_recorded_photo_order(self):
        from control import ordered_control_scores

        with TemporaryDirectory() as directory:
            scores = Path(directory) / "scores.npz"
            np.savez(scores, cover=[.1, .2], stego=[.3, .4], order=[0, 1], photos=["a", "b"])
            self.assertEqual(ordered_control_scores(scores, ["a", "b"])[0].tolist(), [.1, .2])
            with self.assertRaisesRegex(ValueError, "control score order"):
                ordered_control_scores(scores, ["b", "a"])

    def test_production_cannot_relax_curve_support(self):
        with TemporaryDirectory() as directory:
            flags = {"REHEARSAL_CURVE_MIN_SHARE": "0.1", "REHEARSAL_ADMIT_RELAXED": "0"}
            with patch.dict(os.environ, flags):
                with self.assertRaisesRegex(ValueError, "marked rehearsal"):
                    development_inputs(directory)

    def test_selection_refusal_is_an_outcome_without_a_score(self):
        missing = dict(path="cover.jpg", variant="original", status="selection-unavailable")
        with TemporaryDirectory() as directory:
            data = Path(directory) / "E-example.jsonl"
            data.write_text(json.dumps(missing) + "\n")
            self.assertEqual(list(score_rows(data)), [])
            self.assertEqual(list(score_rows(data, include_unavailable=True)), [missing])
            self.assertEqual(list(selection_rows([missing], "S-example")), [missing])


if __name__ == "__main__":
    unittest.main()
