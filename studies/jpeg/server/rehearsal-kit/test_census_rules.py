"""Regressions of the census rules: long headers, unreadable and RGB-coded photos, camera-less and diagnostic
photos, the scene inventory and the diameter of scene groups. Synthetic inputs."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server  # noqa: E402,F401


def photo(path, seed, exif=None, size=(520, 520), **options):
    """A random-pixel JPEG (distinct scenes for distinct seeds), with EXIF tags {tag: value} when given."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pixels = np.random.default_rng(seed).integers(0, 256, (size[1], size[0], 3), dtype=np.uint8)
    if exif:
        tags = Image.Exif()
        for tag, value in exif.items():
            tags[tag] = value
        options["exif"] = tags
    Image.fromarray(pixels).save(path, quality=92, **options)
    return path


def run_census(work, roster, *extra, digests=None):
    """scenes.py and census.py over `roster` (list rows) in `work`; the census rows by path, or the census's
    completed process when it fails."""
    import csv

    (work / "list.jsonl").write_text("".join(json.dumps(r) + "\n" for r in roster))
    common = ("--list", work / "list.jsonl", "--photos", work)
    more = ("--photo-digests", digests) if digests else ()
    done = run_server("scenes.py", *common, "--jobs", "1", "--out", work / "scenes.json", *more)
    if done.returncode:
        return done
    done = run_server("census.py", *common, "--scenes", work / "scenes.json", "--out", work / "census.csv", *more, *extra)
    if done.returncode:
        return done
    with open(work / "census.csv", newline="") as stream:
        return {r["path"]: r for r in csv.DictReader(stream)}


class CensusRuleTests(unittest.TestCase):
    def test_diagnostic_and_camera_less_photos_are_placed_as_the_protocol_says(self):
        """AUD-020-FUN013: the identity table's reasons are Flickr's; the diagnostic group is test only;
        a model without its make is one device key with the same model, or excluded with a reason."""
        with TemporaryDirectory() as directory:
            work = Path(directory)
            roster = [dict(path="alaska/00001.jpg", set="alaska", group="diagnostic", train_ok=False),
                      dict(path="vision/D01_I_nat_0001.jpg", set="vision", train_ok=True),
                      dict(path="wikimedia/Canon_EOS_90D/a.jpg", set="wikimedia", train_ok=True),
                      dict(path="wikimedia/Canon_EOS_90D/b.jpg", set="wikimedia", train_ok=True),
                      dict(path="wikimedia/ILCE-7M3/c.jpg", set="wikimedia", train_ok=True)]
            photo(work / roster[0]["path"], 1)
            photo(work / roster[1]["path"], 2)
            photo(work / roster[2]["path"], 3, {271: "Canon", 272: "Canon EOS 90D"})
            photo(work / roster[3]["path"], 4, {272: "Canon EOS 90D"})
            photo(work / roster[4]["path"], 5, {272: "ILCE-7M3"})
            rows = run_census(work, roster)
            self.assertIsInstance(rows, dict, getattr(rows, "stderr", ""))
        alaska, vision, made, unmade, unknown = (rows[r["path"]] for r in roster)
        self.assertEqual((alaska["split"], alaska["reason"], alaska["group"]), ("test", "", "diagnostic"))
        self.assertTrue(alaska["device"].startswith("diagnostic:"), alaska["device"])
        self.assertEqual((vision["device"], vision["reason"]), ("vision:D01", ""))
        self.assertEqual(made["device"], "model:canon eos 90d")
        self.assertEqual(unmade["device"], made["device"])
        self.assertEqual((unknown["split"], unknown["reason"]), ("excluded", "missing-camera-make"))

    def test_an_rgb_coded_jpeg_is_excluded(self):
        """AUD-021-FUN009: component 0 of an RGB-coded JPEG is red, not luminance."""
        with TemporaryDirectory() as directory:
            work = Path(directory)
            roster = [dict(path="wikimedia/rgb.jpg", set="wikimedia", train_ok=True),
                      dict(path="wikimedia/ycc.jpg", set="wikimedia", train_ok=True)]
            camera = {271: "Canon", 272: "Canon EOS 40D"}
            photo(work / roster[0]["path"], 6, camera, keep_rgb=True, subsampling=0)
            photo(work / roster[1]["path"], 7, camera)
            rows = run_census(work, roster)
            self.assertIsInstance(rows, dict, getattr(rows, "stderr", ""))
        self.assertEqual(rows[roster[0]["path"]]["reason"], "unsupported-jpeg-colour")
        self.assertEqual(rows[roster[1]["path"]]["reason"], "")

    def test_a_large_groups_diameter_is_computed_in_rows(self):
        """CORE-50: the diameter of a group of hundreds of photos, worked out a few rows at a time, with or
        without numpy's bit count, is the largest distance of two of its hashes."""
        import scenes

        rng = np.random.default_rng(11)
        values = [int(x) for x in rng.integers(0, 1 << 62, 300, dtype=np.uint64)]
        values[123] ^= (1 << 64) - 1 >> 1  # one hash far from the rest
        hashes = {f"p{i}.jpg": f"{v:016x}" for i, v in enumerate(values)}
        expected = max(bin(a ^ b).count("1") for a in values for b in values)
        self.assertEqual(scenes.diameter(list(hashes), hashes, rows=7), expected)
        with patch.object(scenes.np, "bitwise_count", None):
            self.assertEqual(scenes.diameter(list(hashes), hashes, rows=64), expected)

    def test_the_writer_refuses_an_rgb_coded_cover(self):
        """AUD-021-FUN009: the writer refuses an RGB-coded cover before any write; a YCbCr cover goes on."""
        from argparse import Namespace
        from unittest import mock
        import make_stego

        class Reached(Exception):
            """The writer got past its format checks to the write itself."""

        with TemporaryDirectory() as directory:
            work = Path(directory)
            camera = {271: "Canon", 272: "Canon EOS 40D"}
            photo(work / "photos/wikimedia/rgb.jpg", 6, camera, keep_rgb=True, subsampling=0)
            photo(work / "photos/wikimedia/ycc.jpg", 7, camera)
            (work / "scratch").mkdir()
            a = Namespace(photos=str(work / "photos"), work=str(work), lab="/nonexistent/stego-lab")
            group = [dict(name="m1ju-full-0.05", rule="full", model="juniward", bytes="rate:0.05")]

            def row(name):
                return dict(path=f"wikimedia/{name}.jpg", split="train", band="90-94", device="canon|canon eos 40d",
                            megapixels="0.27")
            with mock.patch.object(make_stego, "run", side_effect=Reached):
                refused = make_stego.core_job((a, row("rgb"), group, None))
                with self.assertRaises(Reached):
                    make_stego.core_job((a, row("ycc"), group, None))
        self.assertEqual([r["status"] for r in refused], ["refused-format"])
        self.assertIn("YCbCr", refused[0]["reason"])

    def test_long_headers_are_read_and_unreadable_photos_listed_with_a_bound(self):
        """AUD-020-FUN012: a valid JPEG with more than 1 MiB of header segments is classified, an unreadable
        file is a census row with its reason, and more than 1 % of them stops the census."""
        with TemporaryDirectory() as directory:
            work = Path(directory)
            roster = [dict(path=f"imagine/c/{n}.jpg", set="imagine", train_ok=True) for n in range(100)]
            for n, row in enumerate(roster):
                photo(work / row["path"], 100 + n, {271: "Canon", 272: "Canon EOS R5"}, size=(16, 16))
            long = work / roster[0]["path"]
            data = long.read_bytes()
            padding = b"".join(b"\xff\xe2" + (65535).to_bytes(2, "big") + bytes(65533) for _ in range(20))
            long.write_bytes(data[:2] + padding + data[2:])
            broken = [dict(path=f"imagine/c/broken{n}.jpg", set="imagine", train_ok=True) for n in range(2)]
            for row in broken:
                (work / row["path"]).write_bytes(b"\xff\xd8\xff\xe0 not a JPEG")
            rows = run_census(work, roster + broken[:1])
            self.assertIsInstance(rows, dict, getattr(rows, "stderr", ""))
            self.assertNotEqual(rows[roster[0]["path"]]["quality"], "")
            self.assertEqual((rows[broken[0]["path"]]["split"], rows[broken[0]["path"]]["reason"]),
                             ("excluded", "unreadable-jpeg"))
            done = run_census(work, roster + broken)
            self.assertNotIsInstance(done, dict)
            self.assertIn("more than 1%", done.stderr)

    def test_the_census_takes_a_scene_inventory_of_this_hash_and_these_photos_only(self):
        """AUD-020-API004: another hash version or another photo inventory is refused."""
        import scenes

        with TemporaryDirectory() as directory:
            work = Path(directory)
            roster = [dict(path="imagine/a.jpg", set="imagine", train_ok=True)]
            photo(work / roster[0]["path"], 8, {271: "Canon", 272: "Canon EOS R5"})
            digests = work / "photo-digests.json"
            digests.write_text(json.dumps({roster[0]["path"]: "0" * 64}))
            self.assertIsInstance(run_census(work, roster, digests=digests), dict)
            inventory = json.loads((work / "scenes.json").read_text())
            common = ("--list", work / "list.jsonl", "--photos", work, "--out", work / "census.csv")
            for change, more in ((dict(version=scenes.HASH_VERSION - 1), ("--photo-digests", digests)),
                                 (dict(corpus_sha256="1" * 64), ("--photo-digests", digests)),
                                 ({}, ())):
                (work / "other.json").write_text(json.dumps(dict(inventory, **change)))
                with self.subTest(change=change, digests=bool(more)):
                    done = run_server("census.py", *common, "--scenes", work / "other.json", *more)
                    self.assertEqual(done.returncode, 2, done.stderr)

    def test_scene_groups_record_their_diameter_and_wide_ones_are_listed(self):
        """AUD-021-FUN010: a chain of photos 8 bits apart is one group (every near-identical pair stays on one
        side) whose diameter, 64 bits, marks it for the check after the census; a twin pair is unchanged."""
        import scenes

        hashes = [0]
        for step in range(8):
            hashes.append(hashes[-1] ^ (0xFF << (8 * step)))
        paths = [f"photo-{i}.jpg" for i in range(len(hashes))] + ["twin-a.jpg", "twin-b.jpg"]
        hashes += [0x0F0F0F0F0F0F0F0F, 0x0F0F0F0F0F0F0F0E]
        groups = scenes.groups_of(paths, hashes, scenes.SCENE_DISTANCE)
        by_hex = {p: f"{h:016x}" for p, h in zip(paths, hashes)}
        diameters = {tuple(g): scenes.diameter(g, by_hex) for g in groups}
        chain = next(g for g in diameters if "photo-0.jpg" in g)
        self.assertEqual((len(chain), diameters[chain]), (9, 64))
        self.assertEqual(diameters[("twin-a.jpg", "twin-b.jpg")], 1)
        with TemporaryDirectory() as directory:
            work = Path(directory)
            roster = [dict(path=f"imagine/{n}.jpg", set="imagine", train_ok=True) for n in "ab"]
            for row in roster:
                photo(work / row["path"], 9, {271: "Canon", 272: "Canon EOS R5"})
            self.assertIsInstance(run_census(work, roster), dict)
            inventory = json.loads((work / "scenes.json").read_text())
        self.assertEqual((inventory["diameters"], inventory["wide"]), ([0], []))


if __name__ == "__main__":
    from suite import main
    main()
