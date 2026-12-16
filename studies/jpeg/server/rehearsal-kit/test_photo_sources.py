"""Regressions for photo retrieval: which failures are tried again, the reduced copies Flickr serves in
place of an original, and the Flickr originals held locally (flickr_originals.py). Synthetic JPEGs; no
network."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server  # noqa: E402,F401


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def jpeg(path, size, shade=128, camera=True, **options):
    """A JPEG of the given size; with `camera`, EXIF that names a make and a model, as an original has."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    if camera:
        exif = Image.Exif()
        exif[0x010F], exif[0x0110] = "Make", "Model"
        options["exif"] = exif
    Image.new("RGB", size, (shade, 90, 40)).save(path, format="JPEG", **options)
    return Path(path)


def undecodable(path, size):
    """A complete JPEG of the given size whose first component names a quantization table it lacks."""
    data = bytearray(jpeg(path, size).read_bytes())
    frame = data.index(b"\xff\xc0")
    data[frame + 12] = 3
    Path(path).write_bytes(data)
    return Path(path)


def flickr_row(name, width=64, height=48, **fields):
    return dict(dict(bytes=None, height=height, kind="http", license=4, make="Make", model="Model", owner="o@N00",
                     page=f"https://flickr.invalid/photos/o@N00/{name}/", path=f"flickr/Model/{name}.jpg",
                     set="flickr", train_ok=True, url=f"https://flickr.invalid/1/{name}_ab12_o.jpg",
                     width=width), **fields)


class CurlTests(unittest.TestCase):
    def answer(self, status, exit_code=22, final="https://flickr.invalid/1/a.jpg"):
        return subprocess.CompletedProcess([], exit_code, stdout=f"{status} {final}".strip(), stderr="curl: failed")

    def test_only_transient_failures_are_tried_again(self):
        from fetch_photos import Permanent, curl

        with patch("fetch_photos.subprocess.run", return_value=self.answer("404")) as run:
            with self.assertRaises(Permanent) as caught:
                curl("https://flickr.invalid/a.jpg", "out", [])
        command = run.call_args.args[0]
        self.assertNotIn("--retry-all-errors", command)
        self.assertIn("--retry", command)
        self.assertIn("%{http_code}", command[command.index("-w") + 1])
        self.assertEqual(caught.exception.reason, "gone")
        for status, reason in (("410", "gone"), ("403", "http-403"), ("400", "http-400")):
            with patch("fetch_photos.subprocess.run", return_value=self.answer(status)):
                with self.assertRaises(Permanent) as caught:
                    curl("https://flickr.invalid/a.jpg", "out", [])
                self.assertEqual(caught.exception.reason, reason)
        for status, exit_code in (("429", 22), ("503", 22), ("408", 22), ("000", 28), ("", 6)):
            with patch("fetch_photos.subprocess.run", return_value=self.answer(status, exit_code, final="")):
                with self.assertRaises(RuntimeError) as caught:
                    curl("https://flickr.invalid/a.jpg", "out", [])
                self.assertNotIsInstance(caught.exception, Permanent, status)
        unavailable = self.answer("200", 0, final="https://s.invalid/images/en-us/photo_unavailable.png")
        with patch("fetch_photos.subprocess.run", return_value=unavailable):
            with self.assertRaises(Permanent) as caught:
                curl("https://flickr.invalid/a.jpg", "out", [])
            self.assertEqual(caught.exception.reason, "gone")
        with patch("fetch_photos.subprocess.run", return_value=self.answer("200", 0)):
            curl("https://flickr.invalid/a.jpg", "out", [])

    def test_a_permanent_failure_is_not_retried_and_a_transient_one_is(self):
        from fetch_photos import Permanent, get

        row = flickr_row("1")
        with TemporaryDirectory() as directory:
            with patch("fetch_photos.fetch_http", side_effect=Permanent("gone", "HTTP 404")) as fetch, \
                    patch("fetch_photos.time") as clock:
                with self.assertRaises(Permanent):
                    get(row, directory, [])
            self.assertEqual((fetch.call_count, clock.sleep.call_count), (1, 0))
            with patch("fetch_photos.fetch_http", side_effect=RuntimeError("reset")) as fetch, \
                    patch("fetch_photos.time") as clock:
                with self.assertRaises(RuntimeError) as caught:
                    get(row, directory, [])
            self.assertNotIsInstance(caught.exception, Permanent)
            self.assertEqual((fetch.call_count, clock.sleep.call_count), (3, 3))


class FlickrOriginalTests(unittest.TestCase):
    def test_a_copy_that_is_not_the_original_is_refused_and_the_original_kept(self):
        from fetch_photos import Permanent, download_receipt_holds, get, jpeg_frame

        row = flickr_row("2")
        with TemporaryDirectory() as directory:
            target = Path(directory, row["path"])
            receipt = Path(f"{target}.download.json")
            served = {"size": (32, 24), "camera": False}

            def downloaded(row, filename, resolve, dest):
                return str(jpeg(filename + ".part", served["size"], camera=served["camera"], progressive=True))

            with patch("fetch_photos.fetch_http", side_effect=downloaded) as fetch, \
                    patch("fetch_photos.time") as clock:
                for size, camera, text in (((32, 24), False, "32x24"), ((32, 24), True, "32x24"),
                                           ((64, 48), False, "no EXIF camera")):
                    served.update(size=size, camera=camera)
                    with self.assertRaises(Permanent) as caught:
                        get(row, directory, [])
                    self.assertEqual(caught.exception.reason, "not-original")
                    self.assertIn(text, str(caught.exception))
                self.assertEqual((fetch.call_count, clock.sleep.call_count), (3, 0))
                self.assertFalse(target.exists() or receipt.exists() or Path(f"{target}.part").exists())
                served.update(size=(48, 64), camera=True)  # the original, stored in the other orientation
                self.assertEqual(get(row, directory, []), "new")
                self.assertEqual(jpeg_frame(target), (True, (48, 64)))
                self.assertTrue(download_receipt_holds(row, target))
                self.assertEqual(get(row, directory, []), "kept")
                self.assertEqual(fetch.call_count, 4)
                # A reduced copy left with a receipt of its own (an older fetcher) is moved aside and
                # loses its receipt before the photo is fetched again.
                stale = jpeg(target, (64, 48), camera=False).read_bytes()
                receipt.write_text(json.dumps(dict(url=row["url"], sha256=digest(target))))
                served.update(size=(64, 48), camera=False)
                with self.assertRaises(Permanent):
                    get(row, directory, [])
                self.assertFalse(target.exists() or receipt.exists())
                self.assertEqual(Path(f"{target}.not-original").read_bytes(), stale)
                served.update(camera=True)
                self.assertEqual(get(row, directory, []), "new")
                self.assertEqual(fetch.call_count, 6)

    def test_rows_without_a_size_are_not_checked_and_exif_is_read_in_both_orders(self):
        from fetch_photos import camera_tags, original_problem

        with TemporaryDirectory() as directory:
            path = jpeg(Path(directory, "a.jpg"), (32, 24), camera=False)
            self.assertIsNone(original_problem(dict(path="a.jpg"), path))
            self.assertIn("no EXIF camera", original_problem(flickr_row("3", width=24, height=32), path))
            self.assertIn("not the original", original_problem(flickr_row("3"), path))
            Path(directory, "b.jpg").write_bytes(b"\xff\xd8\xff\xd9")
            self.assertIn("no frame size", original_problem(flickr_row("3"), Path(directory, "b.jpg")))
        # Big-endian, a short make held in the entry itself and a model at an offset.
        model = b"EZX Camera\0"
        tiff = (b"MM\0*" + struct.pack(">I", 8) + struct.pack(">H", 2)
                + struct.pack(">HHI", 0x010F, 2, 4) + b"HTC\0"
                + struct.pack(">HHII", 0x0110, 2, len(model), 8 + 2 + 24 + 4) + struct.pack(">I", 0) + model)
        self.assertEqual(camera_tags(tiff), ("HTC", "EZX Camera"))
        self.assertEqual(camera_tags(tiff[:20]), ("", ""))
        self.assertEqual(camera_tags(b"not a TIFF"), ("", ""))


class UploadTests(unittest.TestCase):
    def test_an_uploaded_original_is_checked_and_never_downloaded(self):
        from fetch_photos import Permanent, get
        from source_roster import checked_photo

        with TemporaryDirectory() as directory:
            original = jpeg(Path(directory, "flickr/Model/4.jpg"), (64, 48))
            row = flickr_row("4", kind="upload", sha256=digest(original), bytes=original.stat().st_size)
            with patch("fetch_photos.fetch_http") as fetch, patch("fetch_photos.time") as clock:
                self.assertEqual(get(row, directory, []), "kept")
                self.assertEqual(checked_photo(row, original, {"flickr"}), row["sha256"])
                jpeg(original, (64, 48), shade=10)
                with self.assertRaises(Permanent) as caught:
                    get(row, directory, [])
                self.assertEqual(caught.exception.reason, "not-uploaded")
                self.assertTrue(original.exists())
                original.unlink()
                with self.assertRaises(Permanent):
                    get(row, directory, [])
            self.assertEqual((fetch.call_count, clock.sleep.call_count), (0, 0))

    def test_the_report_names_the_reason_of_each_failure(self):
        with TemporaryDirectory() as directory:
            photos = Path(directory, "photos")
            present = jpeg(photos / "flickr/Model/5.jpg", (64, 48))
            rows = [flickr_row("5", kind="upload", sha256=digest(present), bytes=present.stat().st_size),
                    flickr_row("6", kind="upload", sha256="0" * 64, bytes=10)]
            roster = Path(directory, "list.jsonl")
            roster.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
            done = run_server("fetch_photos.py", roster, "--dest", photos)
            self.assertEqual(done.returncode, 1)
            report = json.loads((photos / "fetch-report.json").read_text())
            self.assertEqual(report["status"], {"kept": 1, "failed": 1})
            self.assertEqual(report["failure_reasons"], {"not-uploaded": 1})
            self.assertEqual([f["path"] for f in report["failures"]], [rows[1]["path"]])


class OriginalsTests(unittest.TestCase):
    """flickr_originals.py on a synthetic server folder: four small lists and their roster."""

    def server(self, directory):
        from source_roster import MANIFESTS

        server = Path(directory, "server")
        server.mkdir()
        rows = [flickr_row(str(n)) for n in range(10, 18)]
        data = {name: f'{{"path": "{name}"}}\n'.encode() for name in MANIFESTS}
        data["photos-flickr.jsonl"] = b"".join(json.dumps(r, sort_keys=True).encode() + b"\n" for r in rows)
        for name, content in data.items():
            (server / name).write_bytes(content)
        policy = dict(combined_sha256=hashlib.sha256(b"".join(data[n] for n in MANIFESTS)).hexdigest(),
                      files={n: hashlib.sha256(data[n]).hexdigest() for n in MANIFESTS},
                      first_download_sets=["flickr"], note="Earlier note.")
        (server / "source-roster.json").write_text(json.dumps(policy, indent=1, sort_keys=True) + "\n")
        return server, rows

    def originals(self, directory):
        disk = Path(directory, "disk")
        jpeg(disk / "a/10.jpg", (64, 48))                # the original
        jpeg(disk / "b/11.jpg", (48, 64))                # the original, stored rotated
        jpeg(disk / "a/12.jpg", (32, 24))                # a reduced copy
        jpeg(disk / "a/13.jpg", (64, 48), shade=1)       # two different files for one ID
        jpeg(disk / "b/13.jpg", (64, 48), shade=200)
        jpeg(disk / "a/14.jpg", (64, 48))                # the same file twice
        jpeg(disk / "b/14.jpg", (64, 48))
        undecodable(disk / "a/16.jpg", (64, 48))         # complete, of the listed size, but undecodable
        jpeg(disk / "a/17.jpg", (64, 48), camera=False)  # the listed size without EXIF
        return disk                                      # 15: not on the disk

    def run_tool(self, server, disk, stage, *extra):
        return run_server("flickr_originals.py", "--server", server, "--originals", disk, "--stage", stage, *extra)

    def lists(self, server):
        return (server / "photos-flickr.jsonl").read_bytes(), (server / "source-roster.json").read_bytes()

    def test_full_size_originals_are_pinned_staged_and_rostered(self):
        from fetch_photos import get

        with TemporaryDirectory() as directory:
            server, rows = self.server(directory)
            disk, stage = self.originals(directory), Path(directory, "stage")
            before = (server / "photos-flickr.jsonl").read_bytes().splitlines(keepends=True)
            frozen = self.lists(server)
            self.assertEqual(self.run_tool(server, disk, stage, "--check").returncode, 0)
            self.assertEqual(self.lists(server), frozen)
            self.assertFalse(stage.exists())
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            after = (server / "photos-flickr.jsonl").read_bytes().splitlines(keepends=True)
            self.assertEqual([after[n] == before[n] for n in range(8)], [False, False, True, True, False, True, True, True])
            for n, source in ((0, disk / "a/10.jpg"), (1, disk / "b/11.jpg"), (4, disk / "a/14.jpg")):
                row = json.loads(after[n])
                self.assertEqual(row, dict(rows[n], kind="upload", sha256=digest(source), bytes=source.stat().st_size))
                self.assertEqual(digest(stage / row["path"]), row["sha256"])
                self.assertEqual(get(row, stage, []), "kept")
            report = json.loads((stage / "flickr-originals-report.json").read_text())
            self.assertEqual(report["counts"], {"pinned now": 3, "not-the-original": 2, "undecodable": 1,
                                                "different-files-for-one-id": 1, "not-found": 1})
            self.assertEqual(sorted((x["path"], x["reason"]) for x in report["left_out"]),
                             [(rows[n]["path"], reason) for n, reason in ((2, "not-the-original"),
                              (3, "different-files-for-one-id"), (6, "undecodable"), (7, "not-the-original"))])
            self.check_roster(server, frozen[0])
            pinned = self.lists(server)
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)
            self.assertEqual(sorted(str(p.relative_to(stage)) for p in stage.rglob("*") if p.is_file()),
                             ["flickr-originals-report.json"] + [f"flickr/Model/{n}.jpg" for n in (10, 11, 14)])
            policy = json.loads(pinned[1])  # a roster whose combined digest no longer matches
            (server / "source-roster.json").write_text(
                json.dumps(dict(policy, combined_sha256="0" * 64), indent=1, sort_keys=True) + "\n")
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)
            jpeg(disk / "a/10.jpg", (64, 48), shade=60)  # a pinned original that changed
            self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)

    def check_roster(self, server, frozen):
        from flickr_originals import NOTE, UNPINNED
        from source_roster import MANIFESTS, verified_manifest

        verified_manifest(server)
        policy = json.loads((server / "source-roster.json").read_text())
        self.assertEqual(policy["note"], "Earlier note. " + NOTE)
        self.assertEqual(policy[UNPINNED], hashlib.sha256(frozen).hexdigest())
        self.assertEqual(policy["first_download_sets"], ["flickr"])
        self.assertEqual(set(policy["files"]), set(MANIFESTS))

    def test_lists_that_differ_from_the_roster_are_refused_and_an_unchanged_list_is_not_written(self):
        with TemporaryDirectory() as directory:
            server, rows = self.server(directory)
            disk, stage = self.originals(directory), Path(directory, "stage")
            frozen = self.lists(server)
            empty = Path(directory, "empty")
            empty.mkdir()
            self.assertEqual(self.run_tool(server, empty, stage).returncode, 0)
            self.assertEqual(self.lists(server), frozen)  # nothing pinned: no note, no new digest
            edited = frozen[0].replace(b'"train_ok": true', b'"train_ok": false', 1)
            (server / "photos-flickr.jsonl").write_bytes(edited)
            self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), (edited, frozen[1]))
            (server / "photos-flickr.jsonl").write_bytes(frozen[0])
            (server / "photos.jsonl").write_bytes(b'{"path": "other"}\n')
            self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), frozen)

    def test_only_pins_may_change_a_row(self):
        import flickr_originals

        with TemporaryDirectory() as directory:
            server, rows = self.server(directory)
            frozen = self.lists(server)
            lines = frozen[0].splitlines(keepends=True)
            out = list(lines)
            out[0] = json.dumps(flickr_originals.pinned(dict(rows[0], license=9), "a" * 64, 10), sort_keys=True).encode() + b"\n"
            with self.assertRaises(SystemExit):
                flickr_originals.write_lists(server, lines, out)
            self.assertEqual(self.lists(server), frozen)
            out[0] = json.dumps(flickr_originals.pinned(rows[0], "a" * 64, 10), sort_keys=True).encode() + b"\n"
            self.assertTrue(flickr_originals.write_lists(server, lines, out))
            self.assertEqual(json.loads(self.lists(server)[0].splitlines()[0])["sha256"], "a" * 64)

    def test_a_run_stopped_between_the_list_and_the_roster_can_be_repeated(self):
        import flickr_originals
        from source_roster import verified_manifest

        with TemporaryDirectory() as directory:
            server, rows = self.server(directory)
            disk, stage = self.originals(directory), Path(directory, "stage")
            frozen = self.lists(server)
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            pinned = self.lists(server)
            for name, content in zip(("photos-flickr.jsonl", "source-roster.json"), frozen):
                (server / name).write_bytes(content)
            writes = []

            def stop_after_the_list(path, data):
                writes.append(path.name)
                if path.name == "source-roster.json" and writes.count(path.name) == 2:
                    raise SystemExit("stopped")
                Path(f"{path}.part").write_bytes(data)
                os.replace(f"{path}.part", path)

            lines = (server / "photos-flickr.jsonl").read_bytes().splitlines(keepends=True)
            out = flickr_originals.survey(lines, disk, 2)[0]
            with patch("flickr_originals.write_atomic", side_effect=stop_after_the_list):
                with self.assertRaises(SystemExit):
                    flickr_originals.write_lists(server, lines, out)
            self.assertEqual(writes, ["source-roster.json", "photos-flickr.jsonl", "source-roster.json"])
            self.assertEqual((server / "photos-flickr.jsonl").read_bytes(), pinned[0])
            self.assertRaises(ValueError, verified_manifest, server)
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)
            verified_manifest(server)

    def test_a_copy_on_another_file_system_must_match(self):
        from flickr_originals import stage

        with TemporaryDirectory() as directory:
            source = jpeg(Path(directory, "1.jpg"), (64, 48))
            target = Path(directory, "stage/flickr/1.jpg")
            with patch("flickr_originals.os.link", side_effect=OSError("cross-device link")):
                stage(source, target, digest(source))
                self.assertEqual(digest(target), digest(source))
                self.assertFalse(os.path.samefile(source, target))
                with self.assertRaises(SystemExit):
                    stage(source, Path(directory, "stage/flickr/2.jpg"), "0" * 64)
            self.assertFalse(Path(directory, "stage/flickr/2.jpg").exists())
            self.assertFalse(Path(directory, "stage/flickr/2.jpg.part").exists())


if __name__ == "__main__":
    from suite import main
    main()
