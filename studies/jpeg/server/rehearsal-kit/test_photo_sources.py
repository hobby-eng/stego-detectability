"""Regressions for photo retrieval: which failures are tried again, the bounds on what a source can
make the fetcher read, the reduced copies Flickr serves in place of an original, and the Flickr
originals held locally (flickr_originals.py). Synthetic JPEGs; no network."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import tracemalloc
import unittest
from unittest.mock import Mock, patch
import zlib

import numpy as np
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

        with patch("fetch_photos.transfer", return_value=self.answer("404")) as run:
            with self.assertRaises(Permanent) as caught:
                curl("https://flickr.invalid/a.jpg", "out", [])
        command = run.call_args.args[0]
        self.assertNotIn("--retry-all-errors", command)
        self.assertIn("--retry", command)
        self.assertIn("%{http_code}", command[command.index("-w") + 1])
        self.assertEqual(caught.exception.reason, "gone")
        for status, reason in (("410", "gone"), ("403", "http-403"), ("400", "http-400")):
            with patch("fetch_photos.transfer", return_value=self.answer(status)):
                with self.assertRaises(Permanent) as caught:
                    curl("https://flickr.invalid/a.jpg", "out", [])
                self.assertEqual(caught.exception.reason, reason)
        for status, exit_code in (("429", 22), ("503", 22), ("408", 22), ("000", 28), ("", 6)):
            with patch("fetch_photos.transfer", return_value=self.answer(status, exit_code, final="")):
                with self.assertRaises(RuntimeError) as caught:
                    curl("https://flickr.invalid/a.jpg", "out", [])
                self.assertNotIsInstance(caught.exception, Permanent, status)
        unavailable = self.answer("200", 0, final="https://s.invalid/images/en-us/photo_unavailable.png")
        with patch("fetch_photos.transfer", return_value=unavailable):
            with self.assertRaises(Permanent) as caught:
                curl("https://flickr.invalid/a.jpg", "out", [])
            self.assertEqual(caught.exception.reason, "gone")
        with patch("fetch_photos.transfer", return_value=self.answer("200", 0)):
            curl("https://flickr.invalid/a.jpg", "out", [])

    def test_no_response_is_taken_past_its_limit(self):
        from fetch_photos import MAX_PHOTO_BYTES, Permanent, curl

        def limit(**options):
            with patch("fetch_photos.transfer", return_value=self.answer("200", 0)) as run:
                curl("https://flickr.invalid/a.jpg", "absent", [], **options)
            command = run.call_args.args[0]
            return int(command[command.index("--max-filesize") + 1])

        self.assertEqual(limit(), MAX_PHOTO_BYTES)
        self.assertEqual(limit(max_bytes=500), 500)
        self.assertEqual(limit(byte_range=(100, 1153)), 1054)
        with patch("fetch_photos.transfer", return_value=self.answer("200", 63)):
            with self.assertRaises(Permanent) as caught:
                curl("https://flickr.invalid/a.jpg", "absent", [], max_bytes=10)
        self.assertEqual(caught.exception.reason, "too-large")
        with TemporaryDirectory() as directory:  # a curl that could not stop a response without a length
            out = Path(directory, "a.jpg.part")

            def oversized(cmd, path, limit):
                Path(path).write_bytes(b"x" * 11)
                return self.answer("200", 0)

            with patch("fetch_photos.transfer", side_effect=oversized):
                with self.assertRaises(Permanent) as caught:
                    curl("https://flickr.invalid/a.jpg", str(out), [], max_bytes=10)
            self.assertEqual(caught.exception.reason, "too-large")
            self.assertFalse(out.exists())
            out.write_bytes(b"x" * 11)  # left by a stopped run: removed before the transfer starts

            def fresh(cmd, path, limit):
                self.assertFalse(os.path.exists(path))
                Path(path).write_bytes(b"x" * 10)
                return self.answer("200", 0)

            with patch("fetch_photos.transfer", side_effect=fresh):
                curl("https://flickr.invalid/a.jpg", str(out), [], max_bytes=10)
            self.assertEqual(out.stat().st_size, 10)
            big = jpeg(Path(directory, "big.jpg"), (64, 48))
            from fetch_photos import jpeg_header
            self.assertTrue(jpeg_header(big)[0])
            with patch("fetch_photos.MAX_PHOTO_BYTES", big.stat().st_size - 1), \
                    patch("builtins.open", side_effect=AssertionError("read")):
                self.assertEqual(jpeg_header(big), (False, None, b""))

    def test_a_transfer_is_stopped_once_its_file_passes_the_limit(self):
        from fetch_photos import transfer

        with TemporaryDirectory() as directory:
            out = Path(directory, "a.jpg.part")
            endless = ("import sys, time\nwith open(sys.argv[1], 'wb') as f:\n"
                       "    while True:\n        f.write(b'x' * 4096); f.flush(); time.sleep(0.01)\n")
            done = transfer([sys.executable, "-c", endless, str(out)], str(out), 10_000)
            self.assertEqual(done.returncode, 63)
            self.assertIn("size limit", done.stderr)
            small = transfer([sys.executable, "-c", "import sys; open(sys.argv[1], 'wb').write(b'x' * 10)", str(out)],
                             str(out), 10_000)
            self.assertEqual((small.returncode, out.stat().st_size), (0, 10))

    def test_a_zip_member_is_inflated_no_further_than_its_listed_size(self):
        from fetch_photos import Permanent, fetch_zip

        def member(payload, declared=None, cut=0, method=8, extra=b""):
            if method == 8:
                packer = zlib.compressobj(level=9, wbits=-15)
                stored = packer.compress(payload) + packer.flush()
            else:
                stored = payload
            stored = stored[:len(stored) - cut] if cut else stored
            row = dict(url="https://zip.invalid/a.zip", offset=0, csize=len(stored), method=method,
                       bytes=len(payload) if declared is None else declared, crc=zlib.crc32(payload))
            return row, b"PK\x03\x04" + b"\0" * 26 + stored + extra

        def fetch(row, raw):
            with TemporaryDirectory() as directory:
                target = os.path.join(directory, "photo.jpg")

                def answer(url, out, resolve, byte_range):
                    self.assertEqual(byte_range, (0, 30 + 1024 + row["csize"] - 1))
                    Path(out).write_bytes(raw)
                with patch("fetch_photos.curl", side_effect=answer):
                    return Path(fetch_zip(row, target, [], directory)).read_bytes()

        payload = bytes(range(256)) * 40
        for method in (8, 0):
            self.assertEqual(fetch(*member(payload, method=method)), payload)
            with self.assertRaises(RuntimeError):  # one byte more than listed
                fetch(*member(payload + b"!", declared=len(payload), method=method))
        with self.assertRaises(RuntimeError) as caught:
            fetch(*member(payload, cut=40))
        self.assertIn("truncated", str(caught.exception))
        with self.assertRaises(Permanent) as caught:  # a server that sends more than the range
            fetch(*member(payload, extra=b"\0" * 1025))
        self.assertEqual(caught.exception.reason, "too-large")
        bomb = member(b"0" * (8 << 20), declared=64)  # 8 MiB that claims to be 64 bytes
        tracemalloc.start()
        with self.assertRaises(RuntimeError):
            fetch(*bomb)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertLess(peak, 1 << 20)

    def test_workers_that_create_the_ca_bundle_together_all_get_it(self):
        import fetch_photos

        barrier, real = threading.Barrier(2), os.replace

        def together(source, destination):
            barrier.wait(timeout=5)
            return real(source, destination)

        with TemporaryDirectory() as directory:
            results, errors = [], []

            def create():
                try:
                    results.append(fetch_photos.ca_bundle(directory, "harica-geant-tls-r1.pem"))
                except Exception as error:  # noqa: BLE001 - recorded for the assertion
                    errors.append(error)

            with patch("fetch_photos.os.replace", side_effect=together):
                threads = [threading.Thread(target=create) for _ in range(2)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(timeout=10)
            self.assertEqual(errors, [])
            self.assertEqual(len(set(results)), 1)
            self.assertIn(b"BEGIN CERTIFICATE", Path(results[0]).read_bytes())
            self.assertEqual(os.listdir(os.path.dirname(results[0])), [os.path.basename(results[0])])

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

    def test_a_file_of_another_size_is_refused_before_the_full_decode(self):
        from fetch_photos import Permanent, get

        with TemporaryDirectory() as directory:
            def downloaded(row, target, resolve, dest):
                return str(jpeg(target + ".part", (64, 48)))

            with patch("fetch_photos.fetch_http", side_effect=downloaded), \
                    patch("fetch_photos.decodes", side_effect=AssertionError("full decode reached")), \
                    patch("fetch_photos.time"):
                with self.assertRaises(Permanent) as caught:
                    get(flickr_row("1", width=32, height=24), directory, [])
            self.assertEqual(caught.exception.reason, "not-original")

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
            broken = (json.dumps(dict(policy, combined_sha256="0" * 64), indent=1, sort_keys=True) + "\n").encode()
            (server / "source-roster.json").write_bytes(broken)
            self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), (pinned[0], broken))
            (server / "source-roster.json").write_bytes(pinned[1])
            jpeg(disk / "a/10.jpg", (64, 48), shade=60)  # a pinned original that changed
            self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)

    def check_roster(self, server, frozen):
        from flickr_originals import NOTE, PENDING, UNPINNED
        from source_roster import MANIFESTS, verified_manifest

        verified_manifest(server)
        policy = json.loads((server / "source-roster.json").read_text())
        self.assertNotIn(PENDING, policy)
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

    def test_a_pin_cannot_be_changed_or_removed(self):
        with TemporaryDirectory() as directory:
            server, rows = self.server(directory)
            disk, stage = self.originals(directory), Path(directory, "stage")
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            pinned = self.lists(server)
            lines = pinned[0].splitlines(keepends=True)
            first = json.loads(lines[0])
            other = disk / "b/11.jpg"

            def edited(**fields):
                row = {k: v for k, v in dict(first, **fields).items() if v is not ...}
                return b"".join([json.dumps(row, sort_keys=True).encode() + b"\n"] + lines[1:])

            for name, data in (
                    ("rebound to another photo", edited(sha256=digest(other), bytes=other.stat().st_size)),
                    ("another size", edited(bytes=first["bytes"] + 1)),
                    ("removed", edited(kind="http", sha256=..., bytes=None))):
                with self.subTest(name):
                    (server / "photos-flickr.jsonl").write_bytes(data)
                    self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
                    self.assertEqual(self.lists(server), (data, pinned[1]))
            (server / "photos-flickr.jsonl").write_bytes(pinned[0])
            original = disk / "a/10.jpg"
            kept = original.read_bytes()
            original.unlink()  # a pinned original missing from the disk
            self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)
            original.write_bytes(other.read_bytes())  # or replaced by another photo
            self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)
            original.write_bytes(kept)
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)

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
            stopped = self.lists(server)
            self.assertEqual(json.loads(stopped[1])[flickr_originals.PENDING], digest(server / "photos-flickr.jsonl"))
            # Only the announced list passes: here the stopped run's list with one pin taken back.
            lines = stopped[0].splitlines(keepends=True)
            row = {k: v for k, v in json.loads(lines[0]).items() if k != "sha256"}
            edited = b"".join([json.dumps(dict(row, kind="http", bytes=None), sort_keys=True).encode() + b"\n"]
                              + lines[1:])
            (server / "photos-flickr.jsonl").write_bytes(edited)
            self.assertNotEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), (edited, stopped[1]))
            (server / "photos-flickr.jsonl").write_bytes(stopped[0])
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)
            verified_manifest(server)
            # Stopped after announcing the list and before writing it: the roster still verifies.
            for name, content in zip(("photos-flickr.jsonl", "source-roster.json"), frozen):
                (server / name).write_bytes(content)
            writes.clear()

            def stop_before_the_list(path, data):
                writes.append(path.name)
                if path.name == "photos-flickr.jsonl":
                    raise SystemExit("stopped")
                Path(f"{path}.part").write_bytes(data)
                os.replace(f"{path}.part", path)

            with patch("flickr_originals.write_atomic", side_effect=stop_before_the_list):
                with self.assertRaises(SystemExit):
                    flickr_originals.write_lists(server, frozen[0].splitlines(keepends=True), out)
            self.assertEqual((server / "photos-flickr.jsonl").read_bytes(), frozen[0])
            verified_manifest(server)
            self.assertEqual(self.run_tool(server, disk, stage).returncode, 0)
            self.assertEqual(self.lists(server), pinned)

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

    def test_a_link_must_match_and_a_rerun_cleans_up(self):
        from flickr_originals import stage

        with TemporaryDirectory() as directory:
            source = jpeg(Path(directory, "1.jpg"), (64, 48))
            target = Path(directory, "stage/flickr/1.jpg")
            part = Path(f"{target}.part")
            with self.assertRaises(SystemExit):  # the original changed after the survey
                stage(source, target, "0" * 64)
            self.assertEqual((target.exists(), part.exists()), (False, False))
            stage(source, target, digest(source))
            self.assertTrue(os.path.samefile(source, target))
            part.write_bytes(b"left by a stopped run")
            stage(source, target, digest(source))
            self.assertEqual((os.path.samefile(source, target), part.exists()), (True, False))
            pinned = digest(source)
            jpeg(Path(directory, "other.jpg"), (64, 48), shade=9)
            with open(source, "r+b") as stream:  # changed in place: the staged link changes with it
                stream.write(Path(directory, "other.jpg").read_bytes())
            with self.assertRaises(SystemExit):
                stage(source, target, pinned)



def segment(marker, body):
    return b"\xff" + bytes([marker]) + struct.pack(">H", len(body) + 2) + body


def declared(path, width, height, frame=0xC0, extra=b""):
    """A small, complete JPEG whose one-component frame header declares width x height pixels and whose
    entropy-coded data is all zeros: a decoder would allocate for the declared frame."""
    code = bytes([1] + [0] * 15) + b"\x00"
    data = (b"\xff\xd8" + extra + segment(0xDB, b"\x00" + bytes([1] * 64))
            + segment(frame, b"\x08" + struct.pack(">HH", height, width) + b"\x01\x01\x11\x00")
            + segment(0xC4, b"\x00" + code) + segment(0xC4, b"\x10" + code)
            + segment(0xDA, b"\x01\x01\x00\x00\x3f\x00") + bytes(4096) + b"\xff\xd9")
    Path(path).write_bytes(data)
    return Path(path)


class FrameAndDecoderTests(unittest.TestCase):
    def test_a_declared_frame_past_the_limit_is_refused_before_any_decode(self):
        """AUD-020-SEC002: a small digest-less download declaring more than MAX_PHOTO_PIXELS never reaches a
        decoder, the scene hash refuses it too, and a 200 MP header still passes."""
        import fetch_photos
        from scenes import phash

        row = dict(set="imagine", path="imagine/1.jpg", kind="http", url="https://imagine.invalid/1.jpg",
                   bytes=None, train_ok=True)
        with TemporaryDirectory() as directory:
            def download(row_, target, resolve, dest):
                declared(target + ".part", 16384, 16384)
                return target + ".part"
            with patch.object(fetch_photos, "fetch_http", side_effect=download), \
                    patch.object(fetch_photos, "decode_check") as decoder, patch.object(fetch_photos, "time"):
                with self.assertRaisesRegex(fetch_photos.Permanent, "more than 220,000,000"):
                    fetch_photos.get(row, directory, [])
            decoder.assert_not_called()
            bomb = declared(Path(directory) / "bomb.jpg", 16384, 16384)
            with self.assertRaisesRegex(ValueError, "more than 220,000,000"):
                phash(bomb)
            self.assertIsNone(fetch_photos.frame_problem(declared(Path(directory) / "200mp.jpg", 16320, 12240)))

    def test_only_baseline_extended_and_progressive_frames_are_read(self):
        """AUD-021-SEC001: lossless, hierarchical and arithmetic-coded frames, and a second frame header,
        are refused from the header alone."""
        from fetch_photos import frame_problem

        with TemporaryDirectory() as directory:
            for frame in (0xC0, 0xC1, 0xC2):
                self.assertIsNone(frame_problem(declared(Path(directory) / f"{frame:x}.jpg", 64, 48, frame)))
            for frame in (0xC3, 0xC5, 0xC7, 0xC9, 0xCA, 0xCB, 0xCF):
                with self.subTest(frame=hex(frame)):
                    self.assertRegex(frame_problem(declared(Path(directory) / f"{frame:x}.jpg", 64, 48, frame)),
                                     "lossless, hierarchical or arithmetic")
            arithmetic = declared(Path(directory) / "dac.jpg", 64, 48, extra=segment(0xCC, b"\x00\x10"))
            self.assertRegex(frame_problem(arithmetic), "arithmetic")
            twice = declared(Path(directory) / "twice.jpg", 64, 48,
                             extra=segment(0xC0, b"\x08" + struct.pack(">HH", 8, 8) + b"\x01\x01\x11\x00"))
            self.assertRegex(frame_problem(twice), "2 frame headers")

    def test_one_decoder_decides_alike_with_and_without_djpeg(self):
        """AUD-020-FUN011: the decode check is jpeglib in its own process whatever is installed, and any
        libjpeg message fails the file."""
        import fetch_photos

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            clean = folder / "clean.jpg"
            Image.effect_noise((256, 256), 64).save(clean, quality=90)
            data = clean.read_bytes()
            damaged = folder / "damaged.jpg"
            damaged.write_bytes(data[: len(data) * 2 // 3] + b"\xff\xd9")
            (folder / "bin").mkdir()
            (folder / "bin/djpeg").write_text("#!/bin/sh\nexit 2\n")
            (folder / "bin/djpeg").chmod(0o755)
            outcomes = []
            for path_value in (os.environ["PATH"], f"{folder / 'bin'}:{os.environ['PATH']}"):
                with patch.dict(os.environ, PATH=path_value):
                    outcomes.append((fetch_photos.decodes(str(clean)), fetch_photos.decode_check(str(damaged))[:2]))
            self.assertEqual(outcomes[0], outcomes[1])
            self.assertTrue(outcomes[0][0])
            ok, messages = outcomes[0][1]
            self.assertFalse(ok)
            self.assertTrue(messages, "the decoder's warning is reported")
            self.assertRegex(fetch_photos.decode_check(str(clean))[2], r"^jpeglib \S+ \(libjpeg \S+\)$")

    def test_a_stuffed_zero_in_the_header_breaks_the_structure(self):
        """AUD-020-SEC002 and AUD-021-SEC001: a stuffed zero (FF 00) or a reserved code below C0 is no header
        marker; decoders skip it and find the markers it hides, so the walker refuses the file."""
        from fetch_photos import frame_problem, is_complete_jpeg

        with TemporaryDirectory() as directory:
            plain = jpeg(Path(directory) / "plain.jpg", (64, 48))
            self.assertIsNone(frame_problem(plain))
            for code in (0x00, 0x02, 0xBF):
                hidden = Path(directory) / f"hidden-{code:02x}.jpg"
                data = plain.read_bytes()
                hidden.write_bytes(data[:2] + bytes([0xFF, code]) + struct.pack(">H", 4) + b"ab" + data[2:])
                with self.subTest(code=hex(code)):
                    self.assertEqual(frame_problem(hidden), "no complete frame header before the first scan")
                    self.assertFalse(is_complete_jpeg(hidden))

    def test_component_ids_r_g_b_are_rgb_even_with_jfif(self):
        """AUD-021-FUN009: the ids R, G, B mean RGB coding whatever segments come with them, as jpeglib reads
        them; otherwise JFIF means YCbCr, and without it an Adobe transform 0 means RGB."""
        from fetch_photos import colour_problem

        def info(ids, jfif, adobe):
            return dict(components=[(i, 1, 1, 0) for i in ids], jfif=jfif, adobe_transform=adobe)
        rgb, ycc = (0x52, 0x47, 0x42), (1, 2, 3)
        for ids, jfif, adobe, refused in ((rgb, True, None, True), (rgb, False, None, True), (rgb, True, 1, True),
                                          (ycc, True, 0, False), (ycc, False, 0, True), (ycc, False, None, False)):
            with self.subTest(ids=ids, jfif=jfif, adobe=adobe):
                self.assertIs(colour_problem(info(ids, jfif, adobe)) is not None, refused)

    def test_a_stale_digest_less_photo_is_set_aside_and_the_receipt_step_passes_without_it(self):
        """AUD-022-FUN006: an earlier, leniently acquired photo that fails the strict decode check is moved aside
        with its receipt before the photo is downloaded again; when the download fails, the receipt step
        passes with the other photos."""
        import fetch_photos
        import source_roster

        with TemporaryDirectory() as directory:
            photos, work = Path(directory, "photos"), Path(directory, "work")
            work.mkdir()
            rows = []
            for name, damaged in (("1.jpg", True), ("2.jpg", False)):
                path = photos / "imagine/x" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                pixels = np.random.default_rng(2 if damaged else 3).integers(0, 256, (256, 256, 3), dtype=np.uint8)
                Image.fromarray(pixels).save(path, quality=90)  # fixed noise: mostly entropy-coded data
                if damaged:  # extraneous bytes before the end marker: a warning, which the strict check refuses
                    path.write_bytes(path.read_bytes()[:-2] + b"\x00\x00\xff\xd9")
                row = dict(set="imagine", path=f"imagine/x/{name}", kind="http", url=f"https://imagine.invalid/{name}",
                           bytes=None, train_ok=True)
                Path(f"{path}.download.json").write_text(json.dumps(dict(url=row["url"], sha256=digest(path))))
                rows.append(row)
            stale = photos / "imagine/x/1.jpg"
            with patch.object(fetch_photos, "fetch_http", side_effect=RuntimeError("connection refused")), \
                    patch.object(fetch_photos, "time"), self.assertRaises(RuntimeError):
                fetch_photos.get(rows[0], str(photos), [])
            self.assertFalse(stale.exists() or Path(f"{stale}.download.json").exists())
            self.assertTrue(Path(f"{stale}.not-kept").exists())
            with patch.object(source_roster, "first_download_sets", return_value={"imagine"}):
                source_roster.check_photos(work, photos, "".join(json.dumps(r) + "\n" for r in rows).encode(), create=True)
            self.assertEqual(sorted(json.loads((work / "photo-digests.json").read_text())), ["imagine/x/2.jpg"])

    def test_a_published_file_that_does_not_decode_cleanly_is_not_fetched_again(self):
        """AUD-020-FUN011: bytes that match a published digest fail permanently; a digest-less download is
        tried again."""
        import fetch_photos

        with TemporaryDirectory() as directory:
            source = Path(directory) / "source.jpg"
            Image.effect_noise((256, 256), 64).save(source, quality=90)  # mostly entropy-coded data
            data = source.read_bytes()
            damaged = data[: len(data) * 2 // 3] + b"\xff\xd9"
            row = dict(set="vision", path="vision/x.jpg", kind="http", url="https://x.invalid/x.jpg",
                       sha256=hashlib.sha256(damaged).hexdigest(), bytes=len(damaged))

            def download(row_, target, resolve, dest):
                Path(target + ".part").write_bytes(damaged)
                return target + ".part"
            with patch.object(fetch_photos, "fetch_http", side_effect=download) as fetch, \
                    patch.object(fetch_photos, "time"):
                with self.assertRaises(fetch_photos.Permanent) as caught:
                    fetch_photos.get(row, directory, [])
            self.assertEqual((caught.exception.reason, fetch.call_count), ("damaged-jpeg", 1))
            # A decoder that did not run or report (a start failure, its time limit) says nothing about the
            # bytes: the download is tried again, not failed for good.
            with patch.object(fetch_photos, "fetch_http", side_effect=download) as fetch, \
                    patch.object(fetch_photos, "time"), \
                    patch.object(fetch_photos, "decode_check", return_value=(False, ["timed out after 180 s"], None)):
                with self.assertRaises(Exception) as caught:
                    fetch_photos.get(row, directory, [])
            self.assertNotIsInstance(caught.exception, fetch_photos.Permanent)
            self.assertGreater(fetch.call_count, 1)

    def test_the_decoder_runs_without_the_stages_secrets_or_input(self):
        """CORE-55: the decoding process runs C code on bytes from the network: it inherits no secret of the
        stage (a provider's instance key) and no standard input."""
        import fetch_photos

        report = json.dumps(dict(ok=True, messages=[], decoder="jpeglib x (libjpeg y)")).encode()
        with patch.dict(os.environ, CONTAINER_API_KEY="secret-instance-key", RUNPOD_API_KEY="secret"), \
                patch.object(fetch_photos.subprocess, "run", return_value=Mock(returncode=0, stdout=report, stderr=b"")) as run:
            self.assertEqual(fetch_photos.decode_check("photo.jpg"), (True, [], "jpeglib x (libjpeg y)"))
        env, stdin = run.call_args.kwargs["env"], run.call_args.kwargs.get("stdin")
        self.assertFalse({"CONTAINER_API_KEY", "RUNPOD_API_KEY"} & env.keys())
        self.assertLessEqual(env.keys(), {"PATH", "LD_LIBRARY_PATH", "TMPDIR", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"})
        self.assertIs(stdin, subprocess.DEVNULL)

    def test_the_ca_bundle_takes_a_bare_name_chained_to_a_system_root(self):
        """AUD-020-SEC005: a path is refused, a certificate that does not chain to a system root is refused,
        and the bundle is named by its inputs, so a changed intermediate makes a new one."""
        import fetch_photos

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for name in ("../harica-geant-tls-r1.pem", "/etc/hostname", ""):
                with self.assertRaises(fetch_photos.Permanent):
                    fetch_photos.ca_bundle(directory, name)
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=self-signed",
                            "-keyout", str(folder / "key.pem"), "-out", str(folder / "self.pem"), "-days", "2"],
                           check=True, capture_output=True)
            original = Path(fetch_photos.__file__).with_name("harica-geant-tls-r1.pem").read_bytes()
            (folder / "harica-geant-tls-r1.pem").write_bytes(original)
            with patch.object(fetch_photos, "__file__", str(folder / "fetch_photos.py")):
                with self.assertRaisesRegex(fetch_photos.Permanent, "does not chain"):
                    fetch_photos.ca_bundle(directory, "self.pem")
                first = fetch_photos.ca_bundle(directory, "harica-geant-tls-r1.pem")
                (folder / "harica-geant-tls-r1.pem").write_bytes(original + b"\n")
                second = fetch_photos.ca_bundle(directory, "harica-geant-tls-r1.pem")
                # A good intermediate followed by a self-signed certificate: openssl verify checks the first
                # alone, curl would trust both (CORE-55).
                (folder / "two.pem").write_bytes(original + (folder / "self.pem").read_bytes())
                with self.assertRaisesRegex(fetch_photos.Permanent, "exactly one certificate"):
                    fetch_photos.ca_bundle(directory, "two.pem")
            self.assertNotEqual(first, second)
            self.assertTrue(Path(first).is_file() and Path(second).is_file())

    def test_a_list_path_that_climbs_out_of_the_stage_is_refused(self):
        """AUD-020-SEC006: flickr_originals.py refuses a list path with a `..`, empty or absolute part
        before it links anything."""
        from source_roster import MANIFESTS

        for bad in ("flickr/../../outside-stage/10.jpg", "/tmp/outside-stage/10.jpg", "flickr//10.jpg"):
            with self.subTest(path=bad), TemporaryDirectory() as directory:
                out = Path(directory)
                server, disk, stage = out / "server", out / "disk", out / "stage"
                server.mkdir()
                row = flickr_row("10", path=bad)
                data = {name: f'{{"path": "{name}"}}\n'.encode() for name in MANIFESTS}
                data["photos-flickr.jsonl"] = json.dumps(row, sort_keys=True).encode() + b"\n"
                for name, content in data.items():
                    (server / name).write_bytes(content)
                policy = dict(combined_sha256=hashlib.sha256(b"".join(data[n] for n in MANIFESTS)).hexdigest(),
                              files={n: hashlib.sha256(data[n]).hexdigest() for n in MANIFESTS},
                              first_download_sets=["flickr"], note="n")
                (server / "source-roster.json").write_text(json.dumps(policy, indent=1, sort_keys=True) + "\n")
                jpeg(disk / "10.jpg", (64, 48))
                done = run_server("flickr_originals.py", "--server", server, "--originals", disk, "--stage", stage)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("canonical relative path", done.stderr)
                self.assertFalse((out / "outside-stage").exists())
                self.assertFalse(stage.exists() and any(stage.rglob("*.jpg")))

    def test_pillow_older_than_the_floor_is_refused(self):
        import PIL
        from fetch_photos import require_fixed_pillow

        with patch.object(PIL, "__version__", "12.2.0"), self.assertRaisesRegex(SystemExit, "13.0.0 or later"):
            require_fixed_pillow()
        require_fixed_pillow()


if __name__ == "__main__":
    from suite import main
    main()
