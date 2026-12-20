"""AUD-020 synthetic reproductions for the reviewed JPEG study snapshot (aa81b0c).

Every test states the required behavior; on the reviewed snapshot each one fails on its assertion.
Synthetic inputs only: no photographs, network, GPU or writer."""
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[5]
SERVER = ROOT / "studies/jpeg/server"
sys.path.insert(0, str(SERVER))

import admit  # noqa: E402
import fetch_photos  # noqa: E402
import make_stego  # noqa: E402
import seal  # noqa: E402


def run_server(script, *args, cwd=None, env=None):
    return subprocess.run([sys.executable, "-I", str(SERVER / script), *map(str, args)],
                          capture_output=True, text=True, cwd=cwd, env=env)


def ranked_summary(mode1, jmipod, mode2):
    """A screening summary whose finalists follow from its own rows under the rule of section 4.4, as
    screen.py writes one: the declaration check takes no other since the remediation (AUD-020-API002)."""
    try:
        from screen_rule import rank
    except ImportError:  # the reviewed snapshot kept the rule in screen.py
        from screen import rank
    rows = []

    def add(model, mode, profile, pe):
        for load in (0.02, 0.05, 0.1, 0.2):
            rows.append(dict(name=f"{model}-{profile}-{load}", model=model, mode=mode, profile=profile, load=load,
                             map=dict(pe=pe), shift_rms=0.1))
    for pe, profile in zip((0.45, 0.43), mode1):
        add("juniward", 1, profile, pe)
    add("juniward", 1, "frozen1", 0.30)
    add("jmipod", 1, jmipod, 0.40)
    add("juniward", 2, mode2, 0.42)
    summary = dict(rows=rows, null_test=[dict(profile=mode2, load=load, passes=True) for load in (0.02, 0.05)])
    rank(summary, None)
    return summary


class ArchiveChecks(unittest.TestCase):
    def test_an_archive_cannot_supply_its_own_verification_index(self):
        """A result archive that carries science-index.json and a second manifest must not pass the
        report gate as a locally verified folder."""
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            payload, dest = work / "payload", work / "dest"
            payload.mkdir()
            dest.mkdir()
            (payload / "admit-confirm.json").write_text('{"stage": "confirm", "decisions": {}}\n')
            (payload / "census.csv").write_text("path,split\nx.jpg,test\n")
            inner = "".join(f"{hashlib.sha256((payload / n).read_bytes()).hexdigest()}  ./{n}\n"
                            for n in ("admit-confirm.json", "census.csv"))
            (payload / "MANIFEST-confirm.sha256").write_text(inner)
            forged = dict(scope="confirm", complete=True, verified=True,
                          manifest_sha256=hashlib.sha256(inner.encode()).hexdigest())
            (payload / "science-index.json").write_text(json.dumps(forged) + "\n")
            role = "confirm-diagnostics"
            members = sorted(p.name for p in payload.iterdir())
            (payload / f"MANIFEST-{role}.sha256").write_text("".join(
                f"{hashlib.sha256((payload / n).read_bytes()).hexdigest()}  ./{n}\n" for n in members))
            archive = work / f"results-{role}.tar"
            with tarfile.open(archive, "w") as stream:
                for name in members + [f"MANIFEST-{role}.sha256"]:
                    stream.add(payload / name, arcname=f"./{name}")
            run_server("science_index.py", "--work", dest, "--archive", role, "--unpack", archive)
            from science_index import require_report_archive
            with self.assertRaises((ValueError, OSError, SystemExit),
                                   msg="a forged index from the archive passed the report gate"):
                require_report_archive(dest, {"full", "confirm"})

    def test_a_sparse_member_cannot_expand_past_the_archive(self):
        """A plain tar member is written at most as large as the archive that carries it."""
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            payload, dest = work / "payload", work / "dest"
            (payload / "scores").mkdir(parents=True)
            dest.mkdir()
            member = payload / "scores/B1-x-0.05.jsonl"
            with open(member, "wb") as stream:
                stream.write(b'{"a": 1}\n')
                stream.truncate(64 << 20)
            digest = hashlib.sha256(member.read_bytes()).hexdigest()
            (payload / "MANIFEST-full.sha256").write_text(f"{digest}  ./scores/B1-x-0.05.jsonl\n")
            archive = work / "results-full.tar"
            subprocess.run(["tar", "--sparse", "-C", str(payload), "-cf", str(archive),
                            "./MANIFEST-full.sha256", "./scores/B1-x-0.05.jsonl"], check=True)
            member.unlink()
            run_server("science_index.py", "--work", dest, "--archive", "full", "--unpack", archive)
            written = dest / "scores/B1-x-0.05.jsonl"
            size = written.stat().st_size if written.exists() else 0
            self.assertLessEqual(size, archive.stat().st_size,
                                 f"a {archive.stat().st_size}-byte archive wrote a {size}-byte member")


class PhotoChecks(unittest.TestCase):
    def test_a_declared_frame_size_is_bounded_before_the_decode(self):
        """A small digest-less download that declares a huge frame is refused before any decode."""
        side = 16384

        def seg(marker, body):
            return b"\xff" + bytes([marker]) + struct.pack(">H", len(body) + 2) + body

        one_code = bytes([1] + [0] * 15) + b"\x00"
        bomb = (b"\xff\xd8" + seg(0xDB, b"\x00" + bytes([1] * 64))
                + seg(0xC0, b"\x08" + struct.pack(">HH", side, side) + b"\x01\x01\x11\x00")
                + seg(0xC4, b"\x00" + one_code) + seg(0xC4, b"\x10" + one_code)
                + seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + bytes((side // 8) ** 2 * 2 // 8) + b"\xff\xd9")
        row = dict(set="imagine", path="imagine/1.jpg", kind="http", url="https://imagine.invalid/1.jpg",
                   bytes=None, train_ok=True)
        decoded = []
        with tempfile.TemporaryDirectory() as directory:
            def download(row_, target, resolve, dest):
                Path(target + ".part").write_bytes(bomb)
                return target + ".part"

            with mock.patch.object(fetch_photos, "fetch_http", side_effect=download), \
                    mock.patch.object(fetch_photos, "decodes", side_effect=lambda p: decoded.append(p) or True), \
                    mock.patch.object(fetch_photos, "decode_check", create=True,
                                      side_effect=lambda p: decoded.append(p) or (True, [], "stub")), \
                    mock.patch.object(fetch_photos, "time"):
                try:
                    fetch_photos.get(row, directory, [])
                except RuntimeError:
                    pass
        self.assertEqual(decoded, [], f"a {len(bomb)}-byte file declaring {side} x {side} pixels reached the decoder")

    def test_a_flickr_row_cannot_be_staged_outside_the_stage(self):
        """flickr_originals.py refuses a list path that climbs out of the stage folder."""
        from source_roster import MANIFESTS

        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            srv, disk, stage = out / "server", out / "disk", out / "stage"
            srv.mkdir()
            disk.mkdir()
            row = dict(bytes=None, height=48, kind="http", license=1, make="Canon", model="Canon EOS 5D",
                       owner="1@N01", page="https://flickr.invalid/photos/1@N01/10/",
                       path="flickr/../../outside-stage/10.jpg", set="flickr", train_ok=True,
                       url="https://flickr.invalid/1/10_x_o.jpg", width=64)
            data = {name: f'{{"path": "{name}"}}\n'.encode() for name in MANIFESTS}
            data["photos-flickr.jsonl"] = json.dumps(row, sort_keys=True).encode() + b"\n"
            for name, content in data.items():
                (srv / name).write_bytes(content)
            policy = dict(combined_sha256=hashlib.sha256(b"".join(data[n] for n in MANIFESTS)).hexdigest(),
                          files={n: hashlib.sha256(data[n]).hexdigest() for n in MANIFESTS},
                          first_download_sets=["flickr"], note="n")
            (srv / "source-roster.json").write_text(json.dumps(policy, indent=1, sort_keys=True) + "\n")
            exif = Image.Exif()
            exif[271], exif[272] = "Canon", "Canon EOS 5D"
            Image.new("RGB", (64, 48), (10, 200, 90)).save(disk / "10.jpg", quality=90, exif=exif.tobytes())
            run_server("flickr_originals.py", "--server", srv, "--originals", disk, "--stage", stage)
            self.assertFalse((out / "outside-stage/10.jpg").exists(), "an original was linked outside STAGE")

    def test_variant_names_are_single_path_components(self):
        """The writer refuses a variant name that would place its claims or results outside the work tree."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / "work"
            work.mkdir()
            manifest = root / "variants.json"
            manifest.write_text(json.dumps([dict(name="../../escaped", writer="stego-core", model="juniward",
                                                 rule="full,split=half", bytes="rate:0.05", splits=["train"])]))
            try:
                variants = make_stego.load_variants(str(manifest))
                make_stego.claim_identities(str(work / "variant-ids"), variants, "0" * 64)
            except (SystemExit, ValueError):
                pass
            self.assertFalse((root / "escaped").exists(), "a claim file was written outside the work tree")

    def test_census_refuses_a_scene_inventory_of_another_hash_version(self):
        """The census takes only a scene inventory of the current hash version."""
        import scenes

        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "list.jsonl").write_text("")
            (work / "scenes.json").write_text(json.dumps(dict(version=scenes.HASH_VERSION - 1,
                                                              distance=scenes.SCENE_DISTANCE,
                                                              corpus_sha256="0" * 64, hashes={}, groups=[])))
            done = run_server("census.py", "--list", work / "list.jsonl", "--photos", work, "--scenes",
                              work / "scenes.json", "--out", work / "census.csv")
            self.assertNotEqual(done.returncode, 0, "a version-1 scene inventory was accepted")


class DecisionChecks(unittest.TestCase):
    def test_declared_rungs_carry_no_undeclared_writer_keys(self):
        """--check refuses a rung variant edited to carry a hidden share or another rung's seeds."""
        mode2 = "grow1,coder=binary"
        summary = ranked_summary(("grow1", "hfz8"), "grow1", mode2)
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out / "summary.json").write_text(json.dumps(summary))
            paths = ("--variants", out / "variants.json", "--families", out / "families.json",
                     "--screening", out / "summary.json")
            spec = [x for f in ("juniward|grow1", "juniward|hfz8", "jmipod|grow1", f"juniward|{mode2}")
                    for x in ("--finalist", f)]
            self.assertEqual(run_server("main_variants.py", *spec, *paths).returncode, 0)
            self.assertEqual(run_server("main_variants.py", "--check", *paths).returncode, 0)
            variants = json.loads((out / "variants.json").read_text())
            for v in variants:
                if v["name"] == "m2ju-grow1_binary-0.05":
                    v["share"] = 0.5
                if v["name"] == "m1ju-grow1-0.05":
                    v["seed_of"] = "m1ju-grow1-0.02"
            (out / "variants.json").write_text(json.dumps(variants))
            self.assertNotEqual(run_server("main_variants.py", "--check", *paths).returncode, 0,
                                "rung variants with share and seed_of passed the declaration check")

    def test_an_unconverged_finetune_of_the_rung_makes_the_judge_inconclusive(self):
        """Protocol 8.1: a fine-tune of the rung that stopped at its epoch limit makes the judge's
        conclusion at that rung inconclusive, whichever model is selected."""
        rng = np.random.default_rng(3)
        loads = ["0.02", "0.05", "0.1"]
        rungs = [f"f-{x}" for x in loads]
        a = {f"A/{i}": dict(path=f"A/{i}", device=f"a{i % 40}", band="x") for i in range(1000)}
        b = {f"B/{i}": dict(path=f"B/{i}", device=f"b{i % 40}", band="x") for i in range(1000)}
        base = {p: float(rng.random()) for p in [*a, *b]}

        def rows_for(run):
            lift = 0.0 if run.startswith("B1-") else 0.002
            out = []
            for p, r in a.items():
                out.append(dict(path=p, variant="original", part="A", device=r["device"], band="x",
                                max=base[p], mean=base[p], top5=base[p]))
                for v in rungs:
                    s = base[p] + (lift if p.endswith("7") else 0.0)
                    out.append(dict(path=p, variant=v, part="A", device=r["device"], band="x", max=s, mean=s, top5=s))
            for p, r in b.items():
                out.append(dict(path=p, variant="original", part="B", device=r["device"], band="x",
                                max=base[p], mean=base[p], top5=base[p]))
            return out

        class Scores:
            def rows(self, run, part):
                return [r for r in rows_for(run) if r["part"] == part]

            def eligible_photos(self, part, band=None):
                return dict(dict(A=a, B=b).get(part, {}))

            def result(self, run):
                stopped = "max epochs" if run == "B1-f-0.05" else "converged"
                return dict(stopped=stopped, plateau_reached=stopped == "converged")

        judge = admit.judge_at(Scores(), "B", "f", loads, rungs, 1, "max", "A", 0.05, rng)
        self.assertNotEqual(admit.decide({"B": judge}, 0.0, 1.0), "pass",
                            f"rung 0.05 passed on {judge['model']} although B1-f-0.05 stopped at its epoch limit")

    def test_the_null_gate_requires_a_null_network_on_its_plateau(self):
        """The Mode 2 null gate does not pass on a null network that stopped without a plateau."""
        from null_net import sources_of

        family = dict(name="m2ju-grow1_binary", mode=2, profile="grow1,coder=binary",
                      null_twin="nm2ju-grow1_binary-0.02")
        with tempfile.TemporaryDirectory() as work:
            def write(rel, data):
                path = os.path.join(work, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "wb") as stream:
                    stream.write(data if isinstance(data, bytes) else data.encode())

            write("runs/B1-m2ju-grow1_binary-null/best.pt", b"weights")
            write("scores/B1-m2ju-grow1_binary-null.jsonl", "")
            write("scores/B1-m2ju-grow1_binary-null.jsonl.model", hashlib.sha256(b"weights").hexdigest() + "\n")
            write("scores/B1-m2ju-grow1_binary-null.jsonl.recipe", "r\n")
            for name in ("census.csv", "scenes.json", "stego.jsonl"):
                write(name, name)
            write("screening/screen/pair_scores.npz", b"pairs")
            nulls = [dict(profile=family["profile"], load=load, passes=True, hidden_directions=dict(p=0.5),
                          classifier=dict(devices=40, folded_pe_ci=[0.47, 0.53])) for load in (0.02, 0.05)]
            write("screening/screen/summary.json", json.dumps(dict(
                null_test=nulls, pair_scores_sha256=hashlib.sha256(b"pairs").hexdigest())))
            sources = sources_of(work, family["name"], os.path.join(work, "scores/B1-m2ju-grow1_binary-null.jsonl"),
                                 os.path.join(work, "census.csv"))
            write(f"null-net-{family['name']}.json", json.dumps(dict(
                family=family["name"], twin=family["null_twin"], sources=sources, pairs_A=1000, pairs_B=1000,
                cohort_A=1000, cohort_B=1000, devices_A=40, devices_B=40, criterion=0.45,
                folded_B_95=[0.46, 0.5], passes=True)))
            for stopped in ("max epochs", "time guard"):
                write("runs/B1-m2ju-grow1_binary-null/results.json", json.dumps(dict(
                    stopped=stopped, plateau_reached=False, args=dict(batch_pairs=8))))
                with self.subTest(stopped=stopped):
                    self.assertFalse(admit.null_gate(work, family)["passes"],
                                     f"the null gate passed on a null network stopped at {stopped}")

    def test_a_band_without_matched_half_a_photos_leaves_no_rung_pending(self):
        """A band decided on its own whose half A has no matched photos gets no proposal; its
        intermediate rung is not pending work that keeps the bracket open."""
        loads = ("0.01", "0.02", "0.05", "0.0707", "0.1", "0.2")
        name = "m1ju-full"
        variants = [f"{name}-{x}" for x in loads]
        rng = np.random.default_rng(5)

        def photos(part, n, devices, band):
            return {f"{part}/p{i}.jpg": dict(path=f"{part}/p{i}.jpg", device=f"{part}-d{i % devices}", band=band)
                    for i in range(n)}

        cohort = dict(A=photos("A", 1000, 40, "97-98"), B=photos("B", 1000, 40, "97-98"),
                        test=photos("test", 1000, 40, "95-96"))
        clean = {p: float(rng.random()) for part in cohort.values() for p in part}
        rows = []
        for part in ("A", "B"):
            for p, r in cohort[part].items():
                rows.append(dict(path=p, variant="original", part=part, device=r["device"], band=r["band"],
                                 max=clean[p], mean=clean[p], top5=clean[p]))
                if part == "A":
                    for v in variants:
                        rows.append(dict(path=p, variant=v, part=part, device=r["device"], band=r["band"],
                                         max=clean[p], mean=clean[p], top5=clean[p]))

        class Scores:
            work, eligible = "", cohort

            def rows(self, run, part):
                return [r for r in rows if r["part"] == part]

            def eligible_photos(self, part, band=None):
                return {p: r for p, r in cohort.get(part, {}).items() if band is None or r["band"] == band}

            def result(self, run):
                return {}

        family = dict(name=name, mode=1, rungs=variants)
        with mock.patch.object(admit, "margin", return_value=dict(family=name, margin=0.0)), \
                mock.patch.object(admit, "registered_curve_family", return_value=name), \
                mock.patch.object(admit, "coverage_check", return_value=dict(factor=1.0, studies=0, cells=[])), \
                mock.patch.object(admit, "curve_family_choice", return_value={}), \
                mock.patch.object(admit, "null_gate", return_value=dict(required=False, passes=True)), \
                mock.patch.object(admit, "control_judge", return_value=dict(informative=True)), \
                mock.patch.object(admit, "power", return_value=dict(load="0.2", worst_projected=0.0,
                                                                    test_devices=40, reached=True)):
            dev = admit.development(SimpleNamespace(work="", census=""), Scores(), [family], np.random.default_rng(1))
        self.assertEqual(seal.open_rungs(dev), {}, "a band with no matched half-A photos keeps a rung pending")

    def test_a_bound_equal_to_the_tolerance_passes(self):
        """With no widening (factor 1, margin 0) a bound of exactly 2 pp passes, as section 9.3 says."""
        judge = dict(status="pass", excess=0.002, upper=0.02, roc_excess=0.0, roc_upper=0.0, reasons=[])
        self.assertEqual(admit.decide({"B": judge}, 0.0, 1.0), "pass", f"bound {judge.get('bound')!r} failed")

    def test_an_exact_one_point_difference_is_not_a_tie(self):
        """Section 4.4: only a P_E difference of less than 1 pp is a tie broken by the smaller shift."""
        from screen import finalists

        def rows(pe_low, pe_high):
            out = []
            for profile, pe, shift in (("low", pe_low, 0.1), ("high", pe_high, 0.9)):
                for load in (0.05, 0.1):
                    out.append(dict(profile=profile, load=load, name=f"{profile}-{load}", map=dict(pe=pe),
                                    shift_rms=shift))
            return out

        for low, high in ((400, 410), (440, 450), (200, 210)):
            with self.subTest(pe=(low, high)):
                chosen = finalists(rows(low / 1000, high / 1000), ["high", "low"])
                self.assertEqual(chosen[0]["profile"], "high")


class WriterChecks(unittest.TestCase):
    LAB = '''import json, shutil, struct, sys
import jpeglib, numpy as np
if sys.argv[1:] == ["--version"]:
    print("stego-lab 0.0-audit"); sys.exit(0)
if sys.argv[1] == "read":
    print(json.dumps({"recovered": True})); sys.exit(0)
_, _, source, profile, rate, share, seed, saved, changes, pmap = sys.argv
cover = jpeglib.read_dct(source)
vr, vc = cover.height // 8, cover.width // 8
np.zeros((vr, vc), "<f4").tofile(pmap)
stats = {"changes": 0, "full_blocks": [vr, vc], "length_kept": "no", "chroma_changes": 0,
         "decoy_bytes": None, "secret_bytes": 0, "read_back": True}
if rate == "0.05":
    y = cover.Y.copy(); y[0, 0, 0, 1] += 1
    out = jpeglib.read_dct(source); out.Y = y; out.write_dct(saved)
    with open(changes, "wb") as stream:
        stream.write(struct.pack("<Q", 1) + struct.pack("<IIBb", 0, 0, 1, 1))
    stats["changes"] = 1
else:
    shutil.copyfile(source, saved)
    with open(changes, "wb") as stream:
        stream.write(struct.pack("<Q", 0) + bytes(5))
print(json.dumps(stats))
'''

    def case(self, root, loads):
        root.mkdir(parents=True)
        (root / "photos").mkdir()
        pixels = np.random.default_rng(3).integers(0, 256, (64, 64, 3), dtype=np.uint8)
        Image.fromarray(pixels).save(root / "photos/p.jpg", quality=90, subsampling=0)
        with open(root / "census.csv", "w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["path", "split", "band", "device", "megapixels", "group",
                                                        "train_ok", "width", "height"])
            writer.writeheader()
            writer.writerow(dict(path="p.jpg", split="train", band="90-94", device="d1", megapixels="0.0",
                                 group="primary", train_ok="True", width=64, height=64))
        (root / "variants.json").write_text(json.dumps([dict(
            name=f"pv-full-{load}", writer="stego-core", model="juniward", rule="full,split=half",
            bytes=f"rate:{load}", splits=["train"]) for load in loads]))
        lab = root / "lab.py"
        lab.write_text(f"#!{sys.executable} -I\n" + self.LAB)
        lab.chmod(0o755)
        return ["make_stego.py", "--census", root / "census.csv", "--variants", root / "variants.json",
                "--photos", root / "photos", "--lab", lab, "--work", root / "work", "--jobs", "1", "--memory-gb", "4"]

    def test_a_malformed_result_in_a_group_keeps_the_earlier_valid_result(self):
        """A writer group whose second variant returns a malformed change list keeps the first one's
        valid result as ok."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "group"
            args = self.case(root, (0.05, 0.1))
            subprocess.run([sys.executable, "-I", str(SERVER / args[0]), *map(str, args[1:])],
                           capture_output=True, text=True, timeout=300)
            records = {json.loads(line)["variant"]: json.loads(line)["status"]
                       for line in (root / "work/stego.jsonl").read_text().splitlines() if line.strip()}
            self.assertEqual(records.get("pv-full-0.05"), "ok", f"records {records}")

    def test_a_resume_hashes_each_finished_file_once_before_its_first_step(self):
        """A resumed writer reads each finished file at most once before its next progress step, so that
        verification of a large work folder does not outlast the idle limit."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "control"
            args = self.case(root, (0.05,))
            done = subprocess.run([sys.executable, "-I", str(SERVER / args[0]), *map(str, args[1:])],
                                  capture_output=True, text=True, timeout=300)
            self.assertEqual(done.returncode, 0, done.stderr[-400:])
            calls = {}
            original = make_stego.file_hash

            class Planned(Exception):
                pass

            def counted(path):
                key = os.path.relpath(path, root)
                calls[key] = calls.get(key, 0) + 1
                return original(path)

            def stop(*_args, **_kwargs):
                raise Planned

            argv = ["make_stego.py", *map(str, args[1:])]
            with mock.patch.object(make_stego, "file_hash", side_effect=counted), \
                    mock.patch.object(make_stego, "nonzero_counts", side_effect=stop), \
                    mock.patch.object(sys, "argv", argv), mock.patch("sys.stdout", io.StringIO()):
                with self.assertRaises(Planned):
                    make_stego.main()
            work = {k: v for k, v in calls.items() if k.startswith("work")}
            self.assertTrue(work, "positive control: the resume hashed no finished file")
            self.assertEqual(max(work.values()), 1, f"hashes per finished file before the first step: {work}")


class PackageChecks(unittest.TestCase):
    STUB = "#!/usr/bin/env bash\necho STUB STAGE RAN\nexit 0\n"

    def package(self, folder):
        folder.mkdir()
        for name in ("run_stage.sh", "provider.sh"):
            (folder / name).write_bytes((SERVER / name).read_bytes())
        (folder / "stub_stage.sh").write_text(self.STUB)

    def stage(self, folder, volume, identity):
        env = {k: v for k, v in os.environ.items()
               if k not in ("PROVIDER", "RUNPOD_POD_ID", "CONTAINER_ID", "CONTAINER_API_KEY")}
        env.update(VOLUME=str(volume), EXPECTED_PACK_IDENTITY=identity)
        return subprocess.run(["bash", "run_stage.sh", "audit", "-", "stub_stage.sh"], cwd=folder,
                              capture_output=True, text=True, env=env, timeout=120)

    def test_a_stage_refuses_to_run_without_its_identity_file(self):
        """With EXPECTED_PACK_IDENTITY set, a package without PACK-IDENTITY does not run."""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "pack"
            self.package(folder)
            done = self.stage(folder, Path(directory) / "volume", "0" * 64)
            self.assertNotIn("STUB STAGE RAN", done.stdout + done.stderr, "the stage ran without PACK-IDENTITY")

    def test_a_stage_refuses_files_outside_the_package_manifest(self):
        """A verified package with a file added after packing does not run."""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "pack"
            self.package(folder)
            listed = sorted(p.name for p in folder.iterdir())
            manifest = "".join(f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  ./{n}\n" for n in listed)
            (folder / "PACK-FILES.sha256").write_text(manifest)
            identity = hashlib.sha256(manifest.encode()).hexdigest()
            (folder / "PACK-IDENTITY").write_text(identity + "\n")
            (folder / "screen-jmipod.json").write_text('[{"name": "not-in-the-package"}]')
            done = self.stage(folder, Path(directory) / "volume", identity)
            self.assertNotIn("STUB STAGE RAN", done.stdout + done.stderr,
                             "the stage ran with a file that its manifest does not list")


if __name__ == "__main__":
    unittest.main(verbosity=2)
