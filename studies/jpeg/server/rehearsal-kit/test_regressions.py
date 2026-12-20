"""Regression tests for the current JPEG pipeline using synthetic inputs."""
import hashlib
import io
import os
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from census import exposed_paths
from confirmation import selection_rows
from logs import score_rows
from scenes import phash
from seal import build, development_inputs
from science_index import check_evidence, package_inputs, require_report_archive, sha256, unpack_archive
from source_roster import cuda_slots
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server  # noqa: F401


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
            (root / "pod-logs").mkdir()
            (root / "pod-logs/PACK-IDENTITY").write_text("a" * 64 + "\n")
            manifest = root / "MANIFEST-full.sha256"
            manifest.write_text(f"{sha256(decision)}  ./admit-dev.json\n"
                                f"{sha256(root / 'pod-logs/PACK-IDENTITY')}  ./pod-logs/PACK-IDENTITY\n")
            (root / "science-index.json").write_text(json.dumps(dict(
                scope="full", verified=True, complete=True, manifest_sha256=sha256(manifest),
                identity=dict(pack="a" * 64))))
            require_report_archive(root, {"full"}, "a" * 64)
            with self.assertRaisesRegex(ValueError, "independently recorded package"):
                require_report_archive(root, {"full"}, "b" * 64)
            with self.assertRaisesRegex(ValueError, "independently recorded package"):
                require_report_archive(root, {"full"}, "")
            decision.write_text('{"changed": true}')
            with self.assertRaises(ValueError):
                require_report_archive(root, {"full"}, "a" * 64)

    @staticmethod
    def result_archive(folder, role, files):
        """A result archive of `files` (name: bytes) with the role's own manifest, as pack_results.sh builds it."""
        lines = "".join(f"{hashlib.sha256(data).hexdigest()}  ./{name}\n" for name, data in files.items())
        archive = Path(folder) / f"results-{role}.tar"
        with tarfile.open(archive, "w") as stream:
            for name, data in {**files, f"MANIFEST-{role}.sha256": lines.encode()}.items():
                info = tarfile.TarInfo(f"./{name}")
                info.size = len(data)
                stream.addfile(info, io.BytesIO(data))
        return archive

    def test_an_archive_cannot_supply_its_own_verification_index(self):
        """AUD-020-SEC001: the verification index and other roles' manifests are names only the verifier
        writes; an archive that carries one is refused, and a check that stops leaves no verified index."""
        forged = json.dumps(dict(scope="confirm", complete=True, verified=True)).encode()
        for name in ("science-index.json", "MANIFEST-confirm.sha256", "runs/science-index.json"):
            for role in ("confirm-diagnostics", "full"):
                with self.subTest(name=name, role=role), TemporaryDirectory() as directory:
                    archive = self.result_archive(directory, role, {"admit-dev.json": b"{}", name: forged})
                    work = Path(directory) / "work"
                    work.mkdir()
                    with self.assertRaisesRegex(ValueError, "only the verifier writes"):
                        unpack_archive(archive, work, role)
                    self.assertEqual(list(work.iterdir()), [])
        with TemporaryDirectory() as directory:
            archive = self.result_archive(directory, "full", {"admit-dev.json": b"{}"})
            work = Path(directory) / "work"
            work.mkdir()
            (work / "science-index.json").write_text(json.dumps(dict(scope="full", complete=True, verified=True)))
            done = run_server("science_index.py", "--work", work, "--archive", "full", "--unpack", archive)
            self.assertEqual(done.returncode, 0, done.stderr)
            index = json.loads((work / "science-index.json").read_text())
            self.assertIs(index["verified"], False)
            with self.assertRaisesRegex(ValueError, "independently verified"):
                require_report_archive(work, {"full", "confirm"}, "a" * 64)
            # A scientific check that stops on an exception leaves the incomplete index, not an earlier one.
            (work / "science-index.json").write_text(json.dumps(dict(scope="full", complete=True, verified=True)))
            (work / "admit-dev.json").write_text(json.dumps({"families": {"x": {"rungs": [{}]}}}))
            done = run_server("science_index.py", "--work", work, "--archive", "full", "--no-verify")
            self.assertNotEqual(done.returncode, 0)
            self.assertIs(json.loads((work / "science-index.json").read_text())["verified"], False)
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "no science-index.json"):
                require_report_archive(directory, {"full"}, "a" * 64)

    def test_a_confirmation_report_needs_the_recorded_seal(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pod-logs").mkdir()
            (root / "pod-logs/PACK-IDENTITY").write_text("a" * 64 + "\n")
            (root / "dev-seal.json").write_text("{}\n")
            names = ("pod-logs/PACK-IDENTITY", "dev-seal.json")
            manifest = root / "MANIFEST-confirm.sha256"
            manifest.write_text("".join(f"{sha256(root / n)}  ./{n}\n" for n in names))
            seal = sha256(root / "dev-seal.json")
            (root / "science-index.json").write_text(json.dumps(dict(
                scope="confirm", verified=True, complete=True, manifest_sha256=sha256(manifest),
                identity=dict(pack="a" * 64), seal=seal)))
            require_report_archive(root, {"confirm"}, "a" * 64, seal)
            for wrong in ("", "c" * 64):
                with self.assertRaisesRegex(ValueError, "independently recorded development seal"):
                    require_report_archive(root, {"confirm"}, "a" * 64, wrong)

    def test_result_members_cannot_expand_past_the_archive(self):
        """AUD-020-SEC003: sparse members and members declaring more bytes than the archive are refused."""
        with TemporaryDirectory() as directory:
            payload = Path(directory) / "payload"
            (payload / "scores").mkdir(parents=True)
            member = payload / "scores/B1-x-0.05.jsonl"
            with open(member, "wb") as stream:
                stream.write(b'{"a": 1}\n')
                stream.truncate(8 << 20)
            (payload / "MANIFEST-full.sha256").write_text(f"{sha256(member)}  ./scores/B1-x-0.05.jsonl\n")
            archive = Path(directory) / "results-full.tar"
            subprocess.run(["tar", "--sparse", "-C", str(payload), "-cf", str(archive),
                            "./MANIFEST-full.sha256", "./scores/B1-x-0.05.jsonl"], check=True)
            self.assertLess(archive.stat().st_size, 1 << 20)
            work = Path(directory) / "work"
            work.mkdir()
            # Refused by the header walk (an old GNU sparse header) or by the member check (a pax sparse member).
            with self.assertRaisesRegex(ValueError, "invalid result archive member|a kind the packer never writes"):
                unpack_archive(archive, work, "full")
            self.assertEqual(list(work.iterdir()), [])
            # A plain member whose header declares more than the archive holds.
            big = Path(directory) / "big.tar"
            with tarfile.open(big, "w") as stream:
                info = tarfile.TarInfo("./MANIFEST-full.sha256")
                info.size = 1
                stream.addfile(info, io.BytesIO(b"x"))
            raw = bytearray(big.read_bytes())
            raw[124:136] = b"%011o\0" % (1 << 30)
            raw[148:156] = b" " * 8
            raw[148:156] = b"%06o\0 " % sum(raw[:512])
            big.write_bytes(bytes(raw))
            with self.assertRaisesRegex(ValueError, "larger than the archive"):
                unpack_archive(big, work, "full")

    def test_large_tar_extended_headers_are_refused_before_tarfile_reads_them(self):
        """AUD-020-SEC003: a pax header or GNU long name larger than 64 KiB is refused before tarfile reads it
        whole, also after an ordinary member; archives with long and non-ASCII names, as the system's tar and
        Python write them, still pass."""
        from science_index import EXTENDED_LIMIT, bounded_headers

        with TemporaryDirectory() as directory:
            root = Path(directory)
            big = root / "big.tar"
            with tarfile.open(big, "w", format=tarfile.PAX_FORMAT) as stream:
                first = tarfile.TarInfo("runs/\u00fc/log.txt")  # a non-ASCII name takes a pax header of its own
                first.size = 3
                stream.addfile(first, io.BytesIO(b"abc"))
                second = tarfile.TarInfo("runs/x/log.txt")
                second.pax_headers = {"comment": "x" * (2 * EXTENDED_LIMIT)}
                second.size = 1
                stream.addfile(second, io.BytesIO(b"x"))
            with self.assertRaisesRegex(ValueError, "extended header"):
                bounded_headers(big)
            (root / "work-big").mkdir()
            done = run_server("science_index.py", "--work", root / "work-big", "--archive", "full", "--unpack", big)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("extended header", done.stderr)
            source = root / "source"
            name = "runs/" + "a" * 120 + "/results.json"
            (source / name).parent.mkdir(parents=True)
            (source / name).write_text("{}")
            made = root / "made.tar"
            subprocess.run(["tar", "-C", str(source), "-cf", str(made), name], check=True)
            bounded_headers(made)
            small = root / "small.tar"
            with tarfile.open(small, "w", format=tarfile.PAX_FORMAT) as stream:
                stream.addfile(first, io.BytesIO(b"abc"))
                stream.addfile(tarfile.TarInfo("after.txt"), io.BytesIO(b""))
            bounded_headers(small)

            def block(name, kind, data=b""):
                """A ustar header of type `kind` with its data, padded to whole blocks."""
                header = bytearray(512)
                header[:len(name)] = name
                header[100:108], header[124:136], header[136:148] = b"0000644\0", b"%011o\0" % len(data), b"%011o\0" % 0
                header[156:157], header[257:265] = kind, b"ustar\x0000"
                header[148:156] = b" " * 8
                header[148:156] = b"%06o\0 " % sum(header)
                return bytes(header) + data + bytes(-len(data) % 512)

            def record(keyword, value):
                """One pax record, its length prefix counting the whole record."""
                body = b" " + keyword + b"=" + value + b"\n"
                n = len(body) + 1
                while len(str(n)) + len(body) != n:
                    n += 1
                return str(n).encode() + body

            end = bytes(1024)
            cases = {
                # The Solaris form of a pax header, which tarfile reads whole as well.
                "solaris": block(b"x", b"X", record(b"comment", b"x" * (2 * EXTENDED_LIMIT))) + end,
                # A size record would move the next header where tarfile does not look; a negative one moved the
                # walk backwards forever.
                "negative size": block(b"x", b"x", record(b"size", b"-1536")) + block(b"a.txt", b"0", b"abc") + end,
                "size": block(b"x", b"x", record(b"size", b"3")) + block(b"a.txt", b"0", b"abc") + end,
                # A newline inside a value is no record of its own: the large header after it is still seen.
                "newline": block(b"x", b"x", record(b"comment", b"a\n9 size=5\n")) + block(b"a.txt", b"0", b"abc")
                + block(b"x", b"x", record(b"comment", b"y" * (2 * EXTENDED_LIMIT))) + block(b"b.txt", b"0", b"") + end,
                "unparsable": block(b"x", b"x", b"9 comment\n") + block(b"a.txt", b"0", b"abc") + end,
                # A record in the padding of the header's last block, which tarfile reads and parses as well.
                "padding": (lambda raw: raw[:512 + 34] + record(b"size", b"1024") + raw[512 + 34 + 13:])(
                    block(b"x", b"x", record(b"comment", b"abcdefghijklmnopqrstuv")) + block(b"a.txt", b"0", b"abc") + end),
            }
            for case, raw in cases.items():
                path = root / f"{case.replace(' ', '-')}.tar"
                path.write_bytes(raw)
                with self.subTest(case=case), self.assertRaisesRegex(ValueError, "extended header|size record|does not parse"):
                    bounded_headers(path)

    def test_archive_text_reaches_the_terminal_without_control_characters(self):
        """AUD-021-SEC002: member names and manifest lines from an archive are printed as visible text only,
        and an archive whose names hold control characters is refused, even when it is otherwise well formed."""
        payload = "\x1b]0;TITLE\x07\x1b]52;c;ZWNobw==\x07\x1b[2J"
        log, named = b"log", f"runs/B1-x{payload}/log.txt"
        cases = ({f"../{payload}\nALERT|forged": b"x"},
                 {named: log, "MANIFEST-full.sha256": f"{hashlib.sha256(log).hexdigest()}  {named}\n".encode()})
        with TemporaryDirectory() as directory:
            for n, members in enumerate(cases):
                archive = Path(directory) / f"results-full-{n}.tar"
                with tarfile.open(archive, "w") as stream:
                    for name, data in members.items():
                        info = tarfile.TarInfo(name)
                        info.size = len(data)
                        stream.addfile(info, io.BytesIO(data))
                work = Path(directory) / f"work-{n}"
                work.mkdir()
                done = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parent.parent / "science_index.py"),
                                       "--work", str(work), "--archive", "full", "--unpack", str(archive)],
                                      capture_output=True)
                shown = done.stdout + done.stderr
                self.assertNotEqual(done.returncode, 0)
                self.assertNotIn(b"\x1b", shown)
                self.assertNotIn(b"\x07", shown)
                self.assertNotIn(b"\nALERT|", shown)

    def test_run_receipts_are_read_with_fixed_names_only(self):
        """AUD-020-SEC004: the fetch step follows no path an archive's receipt names (it ran sha256sum -c on
        them); the scientific check reads a run's files by fixed names, so a receipt that names absolute or
        parent paths is refused without reading them."""
        fetch = (Path(__file__).resolve().parent.parent / "fetch_results.sh").read_text()
        self.assertNotRegex(fetch, r"sha256sum(\s+--?[a-z-]+)*\s+(-c|--check)\b")
        with TemporaryDirectory() as directory:
            run = Path(directory) / "runs/control-efficientnet_b4-q75"
            run.mkdir(parents=True)
            for name in ("best.pt", "last.pt"):
                (run / name).write_bytes(name.encode())
            (run / "checkpoints.sha256").write_text(f"{'0' * 64}  /dev/zero\n{'0' * 64}  ../../etc/hostname\n")
            read = []

            def digest(path):
                read.append(str(path))
                return sha256(path)
            with patch("science_index.sha256", side_effect=digest):
                listed = [dict(path="runs/control-efficientnet_b4-q75/checkpoints.sha256", present=True)]
                problems = check_evidence(directory, "screen", listed)
            self.assertEqual(len(problems), 2)
            self.assertTrue(all(Path(p).parent == run for p in read), read)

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
            proc = run_server("import_share.py", "--stage", stage, "--work", work, "--shard", "0/1",
                              "--token", "fixture", "--variants", variants)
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



ESCAPES = "\x1b]0;TITLE\x07\x1b]52;c;ZWNobw==\x07\x1b[2J"


class LaptopToolTests(unittest.TestCase):
    """The laptop's tools read what a pod sends: bounded, and shown as visible text only."""

    @staticmethod
    def stub(folder, name, body):
        """An executable `name` on a private PATH that runs the Python `body`."""
        path = Path(folder) / "bin" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!{sys.executable} -I\n{body}")
        path.chmod(0o755)
        return path

    def environment(self, folder, **extra):
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "ALERT_CMD")}
        env.update(PATH=f"{Path(folder) / 'bin'}:{os.environ['PATH']}", **extra)
        return env

    def test_watch_pods_shows_remote_text_without_escapes_and_polls_every_pod(self):
        """AUD-020-SEC008 and FUN019: escape sequences and newlines arrive as visible text, and an alert
        command that reads its standard input reads nothing of the pods list."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            status = dict(stage="gpu", state="failed", reason=f"{ESCAPES}boom\nALERT|forged", updated=1, attempt=1, tries=3)
            # The first pod cannot be reached (an alert raised in the poll itself); the second reports a failure.
            self.stub(folder, "ssh", f"""import json, sys
sys.stdin.read()
with open({str(folder / 'ssh.log')!r}, "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
if "root@10.0.0.1" in sys.argv:
    sys.exit(255)
print(1000)
print("STATUS " + json.dumps({status!r}))
""")
            self.stub(folder, "alert", f"""import sys
with open({str(folder / 'alert.log')!r}, "a") as log:
    log.write(repr(sys.stdin.read()) + "\\n")
""")
            pods = folder / "pods"
            pods.write_text("first 10.0.0.1 22\nsecond 10.0.0.2 22\n")
            done = subprocess.run(["bash", str(server / "watch_pods.sh"), str(pods)], capture_output=True, timeout=120,
                                  env=self.environment(folder, ONCE="1", ALERT_CMD=str(folder / "bin/alert"),
                                                       ALERT_LOG=str(folder / "alerts.log"), KEY=str(folder / "key"),
                                                       UNREACHABLE_MINUTES="0"))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(len((folder / "ssh.log").read_text().splitlines()), 2, "every pod is polled")
            alerts = (folder / "alert.log").read_text().splitlines()
            self.assertGreaterEqual(len(alerts), 2)
            self.assertEqual(set(alerts), {"''"}, "the alert command read nothing on its standard input")
            for shown in (done.stdout, (folder / "alerts.log").read_bytes()):
                self.assertNotIn(b"\x1b", shown)
                self.assertNotIn(b"\x07\x1b", shown)
                self.assertNotIn(b"\nALERT|forged", shown)
            self.assertIn(b"\\x1b", (folder / "alerts.log").read_bytes())

    def test_watch_pods_refuses_an_oversized_snapshot(self):
        """AUD-021-SEC003: a snapshot past the limit is refused with an alert, not held whole."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.stub(folder, "ssh", """import sys
sys.stdin.read()
sys.stdout.write("1000\\n" + "#" * (3 << 20))
""")
            pods = folder / "pods"
            pods.write_text("first 10.0.0.1 22\n")
            done = subprocess.run(["bash", str(server / "watch_pods.sh"), str(pods)], capture_output=True, timeout=120,
                                  env=self.environment(folder, ONCE="1", ALERT_LOG=str(folder / "alerts.log"),
                                                       KEY=str(folder / "key")))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn(b"larger than 1048576 bytes", (folder / "alerts.log").read_bytes())

    def test_fetch_loop_shows_only_known_stage_states(self):
        """AUD-021-SEC002 and SEC003: an unknown or oversized state from the pod is not printed."""
        server = Path(__file__).resolve().parent.parent
        for reply, word in ((json.dumps(dict(state=ESCAPES + "\nexit")) + "\n\n\n\n\n", "unknown"),
                            ("x" * (300 << 10), "oversized")):
            with self.subTest(word), TemporaryDirectory() as directory:
                folder = Path(directory)
                self.stub(folder, "ssh", f"import sys\nsys.stdout.write({reply!r})\n")
                done = subprocess.run(["timeout", "-k", "1", "4", "bash", str(server / "fetch_loop.sh"), "gpu", "full",
                                       "10.0.0.1", "22"], capture_output=True,
                                      env=self.environment(folder, RETRY_MINUTES="0", KEY=str(folder / "key")))
                self.assertIn(f"stage state: {word}".encode(), done.stdout)
                self.assertNotIn(b"\x1b", done.stdout + done.stderr)

    def test_fetch_results_refuses_a_long_pod_reply(self):
        """AUD-021-SEC003: the archive receipt read from the pod is at most 256 bytes."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.stub(folder, "ssh", "import sys\nsys.stdout.write('a' * 4096)\n")
            done = subprocess.run(["bash", str(server / "fetch_results.sh"), "10.0.0.1", "22", "confirm-diagnostics"],
                                  capture_output=True, text=True, timeout=60,
                                  env=self.environment(folder, RESULTS=str(folder / "results"), KEY=str(folder / "key")))
            self.assertEqual(done.returncode, 1)
            self.assertIn("longer than 256 bytes", done.stderr)

    def test_fetch_results_shows_the_pods_errors_as_printable_text(self):
        """AUD-021-SEC002: what the pod writes to standard error reaches the terminal without escape sequences."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.stub(folder, "ssh", "import sys\nsys.stderr.write('cat: \\x1b]0;PWNED\\x07\\x1b[2Jgone\\n')\nsys.exit(1)\n")
            done = subprocess.run(["bash", str(server / "fetch_results.sh"), "10.0.0.1", "22", "confirm-diagnostics"],
                                  capture_output=True, timeout=60,
                                  env=self.environment(folder, RESULTS=str(folder / "results"), KEY=str(folder / "key")))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(b"cat: ]0;PWNED[2Jgone", done.stderr)
        self.assertNotIn(b"\x1b", done.stderr + done.stdout)
        self.assertNotIn(b"\x07", done.stderr + done.stdout)


class ProviderTests(unittest.TestCase):
    def test_the_vast_stop_sends_its_key_on_standard_input_and_installs_nothing(self):
        """AUD-021-BLD002: the stop is one curl request; the instance key reaches curl on its standard input,
        never on a command line nor in a file; nothing is installed; only "success": true counts."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            bin_dir, log = root / "bin", root / "calls.log"
            bin_dir.mkdir()
            for tool in ("pip", "pip3", "pipx", "vastai", "uv"):
                (bin_dir / tool).write_text(f"#!/bin/sh\necho {tool} >> '{log}'\nexit 1\n")
                (bin_dir / tool).chmod(0o755)
            # The stand-in curl records its arguments and the headers it reads from its standard input,
            # and answers as the provider would.
            (bin_dir / "curl").write_text(
                "#!/bin/sh\n"
                f"printf 'argv %s\\n' \"$*\" >> '{log}'\n"
                f"case \" $* \" in *' @- '*) sed 's/^/stdin /' >> '{log}';; esac\n"
                "printf '%s' \"$ANSWER\"\n")
            (bin_dir / "curl").chmod(0o755)
            stop = 'source ./provider.sh && stop_machine; echo "status $?"'
            base = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", PROVIDER="vast", CONTAINER_ID="4242",
                        CONTAINER_API_KEY="secret-instance-key", TMPDIR=str(root / "tmp"))
            (root / "tmp").mkdir()
            accepted = subprocess.run(["bash", "-c", stop], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
                                      env=dict(base, ANSWER='{"success": true}'), timeout=60)
            refused = subprocess.run(["bash", "-c", stop], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
                                     env=dict(base, ANSWER='{"success": false, "msg": "no"}'), timeout=60)
            calls = log.read_text().splitlines()
            left = list((root / "tmp").iterdir())
        self.assertIn("status 0", accepted.stdout)
        self.assertIn("status 1", refused.stdout)
        self.assertFalse({"pip", "pip3", "pipx", "vastai", "uv"} & set(calls))
        arguments = [line for line in calls if line.startswith("argv ")]
        self.assertEqual(len(arguments), 2)
        self.assertTrue(all("secret-instance-key" not in line and "/api/v0/instances/4242/" in line for line in arguments))
        self.assertEqual(calls.count("stdin Authorization: Bearer secret-instance-key"), 2)
        self.assertEqual(left, [])


class ControlSourceTests(unittest.TestCase):
    def test_a_first_download_takes_every_byte_from_the_source(self):
        """AUD-020-SEC009: a partial file found before the first download is set aside, not resumed."""
        import control

        with TemporaryDirectory() as directory:
            raw = Path(directory) / "raw"
            raw.mkdir()
            (raw / "bows2.tar").write_bytes(b"plant")
            calls = []

            def curl(command, check):
                calls.append(os.path.exists(command[command.index("-o") + 1]))
                Path(command[command.index("-o") + 1]).write_bytes(b"0123456789")
                return Mock(returncode=0)
            with patch.object(control, "SOURCES", {"bows2.tar": ("https://example.test/bows2.tar", 10)}), \
                    patch("control.subprocess.run", side_effect=curl), patch("workdone.tick"), \
                    self.assertRaises(FileNotFoundError):
                control.fetch(Mock(data=directory))
            self.assertEqual(calls, [False])
            self.assertEqual((raw / "bows2.tar.unverified").read_bytes(), b"plant")
            record = json.loads((Path(directory) / "sources.json").read_text())
            self.assertEqual(record["bows2.tar"]["sha256"], hashlib.sha256(b"0123456789").hexdigest())

    def test_an_oversized_source_image_is_refused_before_it_is_read(self):
        """AUD-020-SEC009: a member declaring more than a 512 x 512 PGM is never read."""
        import zipfile
        import control

        with TemporaryDirectory() as directory:
            raw = Path(directory) / "raw"
            raw.mkdir()
            with zipfile.ZipFile(raw / "BOSSbase_1.01.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("BOSSbase_1.01/1.pgm", b"P5\n512 512\n255\n" + bytes(512 * 512))
                z.writestr("BOSSbase_1.01/2.pgm", bytes(control.PGM_LIMIT + 1))
            images = {"boss": ["BOSSbase_1.01/1.pgm", "BOSSbase_1.01/2.pgm"], "bows": []}
            stream = control.source_images(directory, images, set())
            key, data = next(stream)
            self.assertEqual(len(data), 512 * 512 + 15)
            with self.assertRaisesRegex(ValueError, "more than a 512 x 512 PGM"):
                next(stream)
            stream.close()



    def test_the_control_states_and_applies_its_high_load_criterion(self):
        """AUD-021-DOC002: "both reliably catch the high-load case" is a test P_E of at most 0.20 at quality
        75 and 0.35 at quality 95 for each network (provisional); the report states it and the success line
        follows it."""
        from argparse import Namespace
        import control

        n = 100
        expected = [f"boss:{k}" for k in range(n)]
        index = dict(order=expected, parts=["test"] * n, rehearsal=True, boss_split=[0, 0, n])
        pe_of = {("efficientnet_b4", 75): 0.15, ("srnet-jin", 75): 0.10,
                 ("efficientnet_b4", 95): 0.30, ("srnet-jin", 95): 0.40}

        def scores(path, photos):
            model, qf = next(key for key in pe_of if f"control-{key[0]}-q{key[1]}" in str(path))
            hidden = round(2 * pe_of[(model, qf)] * n)  # stego scored as covers: P_E = hidden / (2 n)
            return np.zeros(n), np.r_[np.zeros(hidden), np.ones(n - hidden)]

        with TemporaryDirectory() as directory:
            # A fresh record per call, as implementation() gives: feature_recipe() deletes its "lock".
            def trainer(*packages):
                return {"lock": "", "source": {}, "packages": {}}
            for (model, qf) in pe_of:
                run = Path(directory) / f"control-{model}-q{qf}"
                run.mkdir()
                record = dict(qf=qf, args=dict(model=model, pretrained=True, color=model == "efficientnet_b4", init=None),
                              start_sha256="start", prepared_identity="prepared", cohort_counts={"test": n},
                              rehearsal=False, trainer=trainer(), history=[dict(val_pe=0.3)], val_pe=0.3,
                              epochs_run=5, stopped="converged")
                (run / "results.json").write_text(json.dumps(record))
            a = Namespace(data=directory, runs=directory)
            with (patch("control.load_index", return_value=index), patch("control.receipt_holds", return_value=True),
                  patch("control.implementation", side_effect=trainer), patch("control.control_start", return_value="start"),
                  patch("control.prepared_identity", return_value="prepared"),
                  patch("control.ordered_control_scores", side_effect=scores)):
                with self.assertRaises(SystemExit):
                    control.evaluate(a)
            result = json.loads((Path(directory) / "control.json").read_text())
            report = (Path(directory) / "control.md").read_text()
        self.assertEqual(result["reliable_pe"], {"75": 0.2, "95": 0.35})
        self.assertTrue(result["qualities"]["75"]["both_reliable"])
        self.assertFalse(result["qualities"]["95"]["both_reliable"])
        self.assertFalse(result["success"])
        self.assertIn("test P_E at most 0.2, provisional", report)
        self.assertIn("Success criterion (both learn, both reliable at the high load, every quality): NOT MET", report)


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

    def test_training_refuses_partition_settings_other_than_the_census(self):
        """AUD-020-FUN008: a run whose partition settings differ from the census's stops before training."""
        with TemporaryDirectory() as work:
            (Path(work) / "census-partition.json").write_text(json.dumps({"REHEARSAL_VAL_DEVICES": "d1"}))
            done = run_server("train.py", "--work", work, "--variants", "v", "--out", Path(work) / "run")
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("partition settings", done.stderr)



class ReportTests(unittest.TestCase):
    def test_the_census_exclusions_are_published(self):
        """AUD-021-DOC001: exclusions by reason with their devices and parts, quarantine groups, eligible photos."""
        from parts import eligibility

        def row(path, split, reason="", device="csafe:iPhone14_3", scene="", band="90-94", group="primary", set_="csafe"):
            return dict(path=path, split=split, reason=reason, device=device, scene=scene, band=band, group=group, set=set_)
        rows = [row("q1.jpg", "excluded", "scene-quarantine", scene="q1.jpg"),
                row("q2.jpg", "excluded", "scene-quarantine", device="csafe:iPhone14_9", scene="q1.jpg"),
                row("s.jpg", "excluded", "small"), row("e.jpg", "excluded", "editor", device="model:canon eos r5", set_="wikimedia"),
                row("x.jpg", "excluded", "detector-contact", device="csafe:iPhone14_10"),
                row("t.jpg", "test", device="csafe:iPhone14_10"), row("w.jpg", "train", device="model:canon eos r5", set_="wikimedia"),
                # A device the census holds out for the test because one of its photos may only be tested
                # (Photography Blog): its excluded photo belongs to the test too.
                row("p.jpg", "excluded", "exposure", device="model:nikon d850", set_="photographyblog"),
                row("pt.jpg", "test", device="model:nikon d850", set_="photographyblog")]
        table = eligibility(rows)
        self.assertEqual({k: v["photos"] for k, v in table["exclusions"].items()},
                         {"detector-contact": 1, "editor": 1, "exposure": 1, "scene-quarantine": 2, "small": 1})
        self.assertEqual([(g["photos"], g["devices"]) for g in table["quarantine_groups"]], [(2, 2)])
        self.assertEqual(table["exclusions"]["detector-contact"]["parts"], {"test": 1})
        self.assertEqual(table["exclusions"]["exposure"]["parts"], {"test": 1})
        kinds = {(c["part"], c["physical_units"], c["model_keys"]) for c in table["eligible"]}
        self.assertEqual(kinds, {("test", 1, 1), ("train", 0, 1)})

    def test_published_decisions_say_why_nothing_was_admitted(self):
        """AUD-020-FUN016 and AUD-021-DOC002: a coded reason per decision; a top-rung admission says its
        upper endpoint is open."""
        from admit import open_endpoint
        from final_report import decision_reason

        self.assertEqual(decision_reason(dict(winner="m1ju-a", admitted="0.05")), "admitted")
        self.assertEqual(decision_reason(dict(winner=None, admitted=None)), "no-proposal")
        self.assertEqual(decision_reason(dict(winner="m1ju-a", admitted=None, steps=[dict(status="fail")])), "first-rung-fails")
        self.assertEqual(decision_reason(dict(winner="m1ju-a", admitted=None, steps=[dict(status="inconclusive")])),
                         "first-rung-inconclusive")
        self.assertTrue(open_endpoint(dict(admitted="0.2")))
        self.assertFalse(open_endpoint(dict(admitted="0.1")) or open_endpoint(dict(admitted=None)))

    def test_the_bracket_checker_names_what_a_second_start_changed(self):
        """AUD-020-ARC005: bracket_check.py's snapshot and second-start check run on a synthetic folder."""
        with TemporaryDirectory() as directory:
            work, before = Path(directory) / "work", Path(directory) / "before.json"
            (work / "scores").mkdir(parents=True)
            (work / "admit-dev.json").write_text("{}\n")
            (work / "scores/B1-x-0.05.jsonl").write_text('{"path": "a.jpg"}\n')
            self.assertEqual(run_server("rehearsal-kit/bracket_check.py", "snapshot", work, before).returncode, 0)
            self.assertEqual(run_server("rehearsal-kit/bracket_check.py", "rerun", work, before).returncode, 0)
            (work / "admit-dev.json").write_text('{"changed": true}\n')
            self.assertEqual(run_server("rehearsal-kit/bracket_check.py", "rerun", work, before).returncode, 1)


    def test_the_finalist_comparison_shows_every_cell_in_one_unit(self):
        """AUD-020-DOC005 and AUD-021-DOC004: every cell of the comparison is a row with its coverage or is
        listed with its reason, and the header and the rows give differences in percentage points."""
        import final_report

        paths = [f"A/p{i:02d}.jpg" for i in range(40)]
        dev = {"families": {
            "m1ju-a": {"mode": 1, "loads": ["0.05", "0.1"],
                       "chosen_models": {"0.05": {"B": "B1-a", "C": "C-a"}, "0.1": {"B": "B1-a"}}},
            "m1ju-b": {"mode": 1, "loads": ["0.05", "0.1"],
                       "chosen_models": {"0.05": {"B": "B1-b"}, "0.1": {"B": "B1-b"}}}}}
        run = Mock(dev=dev, families={f: {"rungs": [f"{f}-0.05", f"{f}-0.1"]} for f in dev["families"]},
                   assigned={(f"{f}-{x}", "A"): set(paths) for f in dev["families"] for x in ("0.05", "0.1")})
        run.pool.return_value = "max"

        def scores(run_, model, variant, pool, part, band=None, photos=None):
            # At 0.05 every photo has both scores, at 0.1 only ten; family a's model catches every photo, b's half.
            shown = paths if variant.endswith("0.05") else paths[:10]
            stego = [(1.0 if model.endswith("-a") else float(i % 2), f"d{i % 20}", p) for i, p in enumerate(shown)]
            return [(0.0, d, p) for _, d, p in stego], stego

        with (patch("final_report.b_threshold", return_value=0.5), patch("final_report.judge_scores", side_effect=scores),
              patch("final_report.refusals", return_value=0.0)):
            out, lines = final_report.comparisons(run)
        text = "\n".join(lines)
        rows = [r for r in out if "difference" in r]
        omitted = next(r["omitted"] for r in out if "omitted" in r)
        self.assertIn("practical threshold 2 pp", text)
        self.assertEqual(len(rows) + len(omitted), 2 * 4)  # one pair of finalists, two rungs, four judges
        self.assertEqual([(r["load"], r["judge"], r["difference"]) for r in rows], [("0.05", "B", 0.5)])
        self.assertIn("| +50.00 pp |", text)
        self.assertNotRegex(text, r"\| [+-]0\.\d{4} \|")
        self.assertTrue(any("rung 0.05, judge C" in o and "missing" in o for o in omitted))
        self.assertTrue(any("rung 0.1, judge B" in o and "10 common photos" in o for o in omitted))

    def test_the_descriptive_table_gives_each_thresholds_support_per_size_band(self):
        """AUD-020-DOC006: each threshold's half-B clean photos are counted per size band."""
        import final_report

        census = {f"B/b{i}.jpg": dict(part="B", megapixels="4" if i < 3 else "12", set="flickr") for i in range(5)}
        census.update({f"T/t{i}.jpg": dict(part="test", megapixels="20", set="imagine") for i in range(4)})
        conf = {"decisions": {"1|all bands": {"winner": "m1ju-a", "steps": [
            {"load": "0.05", "judges": {"B": {"model": "B1-a"}}}]}}}
        run = Mock(conf=conf, census=census, families={"m1ju-a": {"rungs": ["m1ju-a-0.05"]}})
        run.pool.return_value = "max"
        tests = sorted(p for p in census if p.startswith("T/"))

        def scores(run_, model, variant, pool, part, band=None, photos=None):
            return [(0.0, "d0", p) for p in tests], [(1.0, "d1", p) for p in tests]

        with (patch("final_report.judge_scores", side_effect=scores), patch("final_report.b_threshold", return_value=0.5),
              patch("final_report.b_clean_photos", return_value=sorted(p for p in census if p.startswith("B/")))):
            out, lines = final_report.descriptive(run)
        self.assertEqual(out[0]["b_photos_by_size"], {"<8 MP": 3, "8-16 MP": 2})
        self.assertIn("| 8-16 MP 2; <8 MP 3 |", "\n".join(lines))

    def test_the_volume_table_counts_scenes_and_names_the_published_sets(self):
        """AUD-021-DOC002: near-identical photos count as one scene, and the published sets the protocol
        cites are named beside the table."""
        import final_report

        with TemporaryDirectory() as directory:
            (Path(directory) / "scenes.json").write_text(json.dumps({"groups": [["train/t0.jpg", "train/t1.jpg"]]}))
            census = {f"train/t{i}.jpg": dict(part="train", device=f"d{i % 2}", megapixels="12", width="4000",
                                              height="3000", group="primary") for i in range(4)}
            run = Mock(work=directory, census=census, cohort={}, stego=[dict(path=p, status="ok") for p in census])
            parts, lines = final_report.volume(run)
        text = "\n".join(lines)
        self.assertEqual((parts["train"]["photos"], parts["train"]["devices"], parts["train"]["scenes"]), (4, 2, 3))
        self.assertIn("| train | 4 | 2 | 3 |", text)
        for name in ("BOSSbase 1.01 and BOWS2", "ALASKA2", "ImageNet", "LSSD"):
            self.assertIn(name, text)


if __name__ == "__main__":
    from suite import main
    main()
