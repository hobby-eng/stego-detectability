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
            (work / "census-partition.json").write_text("{}")  # the CPU stage records it with the census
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
            (work / "census-partition.json").write_text("{}")  # the CPU stage records it with the census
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
        # AUD-022-FUN005: a test-only device whose only photo was then excluded as small has no photo left in
        # the test; its exclusion still counts under the test. A photo that cannot train but was excluded
        # before the split (an unreadable file) does not make its device test-only.
        from census import held_out

        device = next(f"model:camera {k}" for k in range(100) if not held_out(f"model:camera {k}"))
        alone = [dict(row("pb.jpg", "excluded", "small", device=device, set_="camera-originals-500"), train_ok="False")]
        self.assertEqual(eligibility(alone)["exclusions"]["small"]["parts"], {"test": 1})
        before = [dict(row("pu.jpg", "excluded", "unreadable", device=device, set_="camera-originals-500"),
                       train_ok="False")]
        self.assertEqual(eligibility(before)["exclusions"]["unreadable"]["parts"], {"train": 1})

    def test_the_figures_take_the_tolerance_of_the_record(self):
        """AUD-022-API002: the registered 0.02 for an unrelaxed record and the rehearsal's for a relaxed one,
        whatever the reporting machine's rehearsal switch."""
        from types import SimpleNamespace

        import figures

        self.assertEqual(figures.tolerance_of(SimpleNamespace(dev=dict(rehearsal_relaxed=False))), 0.02)
        self.assertEqual(figures.tolerance_of(SimpleNamespace(dev=None)), 0.02)
        self.assertEqual(figures.tolerance_of(SimpleNamespace(dev=dict(rehearsal_relaxed=True))), 2.0)

    def test_published_decisions_say_why_nothing_was_admitted(self):
        """AUD-020-FUN016 and AUD-021-DOC002: a coded reason per decision; a top-rung admission says its
        upper endpoint is open."""
        from admit import open_endpoint
        from final_report import decision_reason

        self.assertEqual(decision_reason(dict(winner="m1ju-a", admitted="0.05")), "admitted")
        self.assertEqual(decision_reason(dict(winner=None, admitted=None)), "no-proposal")
        # AUD-020-FUN016: a null-test failure and a power shortfall each publish their own reason.
        self.assertEqual(decision_reason(dict(winner="m2-b", admitted=None, null_test=dict(passes=False, reason="x"),
                                              note="null test: x; mode 2 is not confirmed")), "null-test-fails")
        self.assertEqual(decision_reason(dict(winner="m1ju-a", admitted=None, power=dict(reached=False),
                                              note="power target not reached on development: inconclusive")),
                         "power-not-reached")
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
        # Twenty scenes of the forty have a twin outside the cohort (one photo per scene); a twin refused for
        # capacity is no photo of the cohort's base (AUD-020-DOC005).
        run.cohort = {"A": {p: {} for p in paths}}
        run.stego = [dict(path="A/p00-twin.jpg", variant="m1ju-b-0.05", status="refused-capacity")]

        def scores(run_, model, variant, pool, part, band=None, photos=None):
            # At 0.05 every photo has both scores, at 0.1 only ten; family a's model catches every photo, b's half.
            shown = paths if variant.endswith("0.05") else paths[:10]
            stego = [(1.0 if model.endswith("-a") else float(i % 2), f"d{i % 20}", p) for i, p in enumerate(shown)]
            return [(0.0, d, p) for _, d, p in stego], stego

        with patch("final_report.b_threshold", return_value=0.5), patch("final_report.judge_scores", side_effect=scores):
            out, lines = final_report.comparisons(run)
        text = "\n".join(lines)
        rows = [r for r in out if "difference" in r]
        omitted = next(r["omitted"] for r in out if "omitted" in r)
        self.assertIn("practical threshold 2 pp", text)
        self.assertEqual(len(rows) + len(omitted), 2 * 4)  # one pair of finalists, two rungs, four judges
        self.assertEqual([(r["load"], r["judge"], r["difference"]) for r in rows], [("0.05", "B", 0.5)])
        self.assertIn("| +50.00 pp |", text)
        self.assertIn("| 40; 40 | 40; 40 | 0; 0 |", text)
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
