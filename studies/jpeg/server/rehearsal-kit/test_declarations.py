"""Regressions of the declarations and the writer: plain names, the generator's screening list, exact rung
variants, finalists and request records recomputed from their rows, the writer's resume and group results, its
refusal of an RGB-coded cover, the tools' identity and the judges' progress while they hash. Synthetic inputs."""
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
from test_study_rules import requesting  # noqa: E402


class DeclarationAndWriterTests(unittest.TestCase):
    def declare(self, out, summary, *finalists):
        (out / "summary.json").write_text(json.dumps(summary))
        paths = ("--variants", out / "variants.json", "--families", out / "families.json", "--screening", out / "summary.json")
        spec = [x for f in finalists for x in ("--finalist", f)]
        return run_server("main_variants.py", *spec, *paths), paths

    def test_rung_variants_are_exactly_the_generators(self):
        """AUD-020-API001: a rung edited to carry a hidden share or another rung's seeds is refused."""
        mode2 = "grow1,coder=binary"
        with TemporaryDirectory() as directory:
            out = Path(directory)
            done, paths = self.declare(out, screening_summary(("grow1", "hfz8"), "grow1", mode2), "juniward|grow1",
                                       "juniward|hfz8", "jmipod|grow1", f"juniward|{mode2}")
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(run_server("main_variants.py", "--check", *paths).returncode, 0)
            original = json.loads((out / "variants.json").read_text())
            for name, key, value in (("m2ju-grow1_binary-0.05", "share", 0.5), ("m1ju-grow1-0.05", "seed_of", "m1ju-grow1-0.02"),
                                     ("m1ju-grow1-0.05", "rule", "grow1,split=third")):
                edited = [dict(v, **{key: value}) if v["name"] == name else v for v in original]
                (out / "variants.json").write_text(json.dumps(edited))
                with self.subTest(key=key):
                    self.assertEqual(run_server("main_variants.py", "--check", *paths).returncode, 2)

    def test_a_screening_summary_is_a_decision_only_when_its_rows_give_its_finalists(self):
        """AUD-020-API002: finalists that the rule does not give for the summary's rows are refused, and the
        Mode 2 null test needs exactly one row with its outcome at each load."""
        from main_variants import screened_finalists

        mode2 = "grow1,coder=binary"
        good = screening_summary(("grow1", "hfz8"), "grow1", mode2)
        self.assertEqual(len(screened_finalists(good)), 5)
        frozen = [r for r in good["rows"] if r["profile"] == "frozen1"]
        swapped = dict(good, mode1_finalists=["grow1", "frozen1"])
        reranked = dict(swapped, mode1_ranking=[e for e in good["mode1_ranking"] if e["profile"] != "hfz8"])
        lifted = dict(good, rows=[dict(r, map=dict(pe=0.5)) if r in frozen else r for r in good["rows"]])
        third = dict(good, mode1_third_finalist="jmipod hfz8")
        nulls = good["null_test"]
        # AUD-022-FUN001: a null row without an outcome, one the screening could not support, does not pass:
        # Mode 2 is left out and the four other finalists stand.
        unsupported = dict(good, null_test=[{k: v for k, v in good["null_test"][0].items() if k != "passes"},
                                            good["null_test"][1]])
        self.assertEqual(screened_finalists(unsupported), screened_finalists(good) - {f"juniward|{mode2}"})
        for summary in (swapped, reranked, lifted, third, {k: v for k, v in good.items() if k != "rows"},
                        dict(good, null_test=nulls + nulls[:1]), dict(good, null_test=nulls[:1]),
                        dict(good, null_test=[dict(nulls[0], passes="yes"), nulls[1]])):
            with self.subTest(fields=sorted(k for k in summary if summary.get(k) != good.get(k))), self.assertRaises(ValueError):
                screened_finalists(summary)

    def test_a_kept_request_must_be_what_its_own_statuses_request(self):
        """AUD-020-API003: a record of relaxed thresholds requests nothing, and add_rungs must follow from
        the record's own rung statuses."""
        from main_variants import requested_rungs

        self.assertEqual(requested_rungs(dict(families={"m1ju-full": requesting(0.0316)}), "m1ju-full"), {0.0316})
        for record in (dict(families={"m1ju-full": requesting(0.0316)}, rehearsal_relaxed=True),
                       dict(families={"m1ju-full": dict(requesting(0.0141), add_rungs=[0.0707])}),
                       dict(families={"m1ju-full": dict(add_rungs=[0.0707])}),
                       dict(families={}, band_results={"95-96": dict(families={"m1ju-full": dict(requesting(), add_rungs=[0.0707])})})):
            with self.subTest(record=record), self.assertRaises(ValueError):
                requested_rungs(record, "m1ju-full")

    def test_names_are_plain_path_components(self):
        """AUD-020-SEC007: a name with a separator or a parent part is refused by the writer, the
        declaration check and the screening's finalist check."""
        import make_stego
        from main_variants import check_manifests, screened_finalists
        from screen_variants import plain_name

        for name in ("m1ju-full-0.05", "nm2ju-grow1_binary-0.02", "grow1,coder=binary,loop=8"):
            self.assertEqual(plain_name(name), name)
        for name in ("../../escaped", "a/b", "..", ".", "", "a..b", "x y", None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                plain_name(name)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "variants.json").write_text(json.dumps([dict(name="../../escaped", writer="stego-core", model="juniward",
                                                                  rule="full,split=half", bytes="rate:0.05", splits=["train"])]))
            with self.assertRaises(SystemExit):
                make_stego.load_variants(str(root / "variants.json"))
            self.assertFalse((root.parent / "escaped").exists())
            done, paths = self.declare(root, screening_summary(("grow1", "hfz8"), "grow1", None),
                                       "juniward|grow1", "juniward|hfz8", "jmipod|grow1")
            self.assertEqual(done.returncode, 0, done.stderr)
            families, variants = (json.loads((root / n).read_text()) for n in ("families.json", "variants.json"))
            escaped = [dict(f, name="m1ju-grow1/../../out") if f["name"] == "m1ju-grow1" else f for f in families]
            self.assertRaises(ValueError, check_manifests, escaped, variants)
        bad = screening_summary(("grow1", "hfz8"), "grow1", None)
        self.assertRaises(ValueError, screened_finalists, dict(bad, mode1_finalists=["grow1/../x", "hfz8"]))

    def test_an_exact_one_point_difference_is_not_a_tie(self):
        """AUD-020-FUN006: only a P_E difference of less than 1 pp is a tie broken by the smaller shift."""
        from screen import finalists

        def rows(low, high):
            return [dict(profile=profile, load=load, name=f"{profile}-{load}", map=dict(pe=pe), shift_rms=shift)
                    for profile, pe, shift in (("low", low, 0.1), ("high", high, 0.9)) for load in (0.05, 0.1)]
        for low, high in ((400, 410), (440, 450), (200, 210), (1, 11)):
            with self.subTest(pe=(low, high)):
                self.assertEqual(finalists(rows(low / 1000, high / 1000), ["high", "low"])[0]["profile"], "high")
        self.assertEqual(finalists(rows(0.400, 0.4099), ["high", "low"])[0]["profile"], "low")  # a tie: smaller shift

    def test_the_screening_lists_are_the_generators(self):
        """AUD-021-API001: an edited screening list and a follow-up of other profiles are refused."""
        server = Path(__file__).resolve().parent.parent
        with TemporaryDirectory() as directory:
            work = Path(directory)
            listed = json.loads((server / "screen-variants.json").read_text())
            self.assertEqual(run_server("screen_variants.py", "--check", server / "screen-variants.json").returncode, 0)
            (work / "edited.json").write_text(json.dumps([dict(listed[0], share=0.5), *listed[1:]]))
            self.assertEqual(run_server("screen_variants.py", "--check", work / "edited.json").returncode, 2)
            summary = work / "summary.json"
            summary.write_text(json.dumps(screening_summary(("grow1", "hfz8,sigma=-4"), "grow1", None)))
            from screen_variants import generated
            for profiles, code in (("grow1;hfz8", 0), ("grow1;hfz10", 2), ("hfz8;grow1", 2)):
                (work / "followup.json").write_text(json.dumps(generated("jmipod", profiles)))
                done = run_server("screen_variants.py", "--check", server / "screen-variants.json",
                                  "--followup", work / "followup.json", "--summary", summary)
                with self.subTest(profiles=profiles):
                    self.assertEqual(done.returncode, code, done.stderr)

    LAB = """import json, shutil, struct, sys
import jpeglib, numpy as np
if sys.argv[1:] == ["--version"]:
    print("stego-lab 0.0-test"); sys.exit(0)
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
        stream.write(struct.pack("<Q", 0) + bytes(5))  # a malformed list: five bytes of no record
print(json.dumps(stats))
"""

    def writer_case(self, root, loads):
        import csv

        (root / "photos").mkdir(parents=True)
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
        return ["--census", root / "census.csv", "--variants", root / "variants.json", "--photos", root / "photos",
                "--lab", lab, "--work", root / "work", "--jobs", "1", "--memory-gb", "4"]

    def test_a_malformed_result_keeps_the_groups_other_results(self):
        """AUD-020-FUN007: the first variant of a group stays ok when the second returns a malformed list."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            run_server("make_stego.py", *self.writer_case(root, (0.05, 0.1)))
            records = {json.loads(line)["variant"]: json.loads(line)["status"]
                       for line in (root / "work/stego.jsonl").read_text().splitlines() if line.strip()}
        self.assertEqual(records, {"pv-full-0.05": "ok", "pv-full-0.1": "invalid"})

    def test_a_resume_checks_each_finished_file_once_with_progress(self):
        """AUD-020-FUN004: a resumed writer hashes each finished file at most once before its next step,
        and steps after each record it checks."""
        import io
        import make_stego

        with TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.writer_case(root, (0.05,))
            self.assertEqual(run_server("make_stego.py", *args).returncode, 0)
            calls, steps = {}, []
            original, step = make_stego.file_hash, make_stego.Progress.step

            class Planned(Exception):
                pass

            def counted(path):
                key = os.path.relpath(path, root)
                calls[key] = calls.get(key, 0) + 1
                return original(path)

            def stepped(progress):
                steps.append(sum(calls.values()))
                return step(progress)

            def stop(*_args, **_kwargs):
                raise Planned
            with patch.object(make_stego, "file_hash", side_effect=counted), \
                    patch.object(make_stego.Progress, "step", stepped), \
                    patch.object(make_stego, "nonzero_counts", side_effect=stop), \
                    patch.object(sys, "argv", ["make_stego.py", *map(str, args)]), patch("sys.stdout", io.StringIO()):
                with self.assertRaises(Planned):
                    make_stego.main()
        work = {k: v for k, v in calls.items() if k.startswith("work")}
        self.assertEqual(len(work), 3, work)
        self.assertEqual(max(work.values()), 1, work)
        self.assertGreaterEqual(len(steps), 3)

    def test_a_window_resume_ticks_while_it_hashes_finished_windows(self):
        """AUD-020-FUN004: the window step's resume hashes every finished window before any photo; it ticks
        before the first hash and at least every 10 seconds, so that the supervisor's idle limit does not
        stop it on a slow volume."""
        import csv
        from argparse import Namespace
        import windows

        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "windows"
            folder.mkdir()
            rows = [dict(path=f"imagine/c/{n}.jpg", key=f"k{n}", arrays_sha256=f"{n:064x}") for n in range(3)]
            with open(folder / "m1ju-x-0.05.csv", "w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            (folder / "done.jsonl").write_text("".join(json.dumps(dict(
                path=r["path"], variant="m1ju-x-0.05", rows_sha256=windows.window_rows_digest([r]))) + "\n" for r in rows))
            a = Namespace(work=str(root), oracle=False, estimated=False, random=True, sca_maps=False, costs_tool="")
            progress, seen = root / "progress.json", []

            def hashed(work, name, key, known=None):
                seen.append(json.loads(progress.read_text())["done"] if progress.exists() else None)
                return next(r["arrays_sha256"] for r in rows if r["key"] == key)
            # Each hash takes 11 seconds of the clock the step reads: a tick is due before every one.
            clock = iter(range(0, 1000, 11))
            with patch.dict(os.environ, {"PROGRESS_FILE": str(progress)}), \
                    patch.object(windows, "window_hash", side_effect=hashed), \
                    patch.object(windows.time, "monotonic", side_effect=lambda: next(clock)):
                done = windows.verify_completed_windows(a, {"m1ju-x-0.05"}, str(folder / "done.jsonl"))
        self.assertEqual(len(done), 3)
        self.assertEqual(seen, [1, 2, 3], "a finished window was hashed without a tick in the 10 seconds before it")

    def test_the_census_recipe_covers_the_photo_rules(self):
        """The census is made once and its recipe is checked at every start: it binds every file whose rules
        decide the census, the frame and colour rules of fetch_photos.py among them, so that a change of
        them is not used in silence."""
        import re
        import shutil
        import subprocess

        server = Path(__file__).resolve().parent.parent
        function = re.search(r"\ncensus_recipe\(\) \{\n.*?\n\}\n", (server / "cpu_stage.sh").read_text(), re.S).group(0)
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for name in ("exposed.json", "census.py", "scenes.py", "camera-identities.tsv", "fetch_photos.py"):
                (folder / name).write_text(name)
            for name in ("base.py", "screen_rule.py"):
                shutil.copy(server / name, folder / name)
            work = folder / "work"
            work.mkdir()
            for name in ("scenes.json", "photos-used.jsonl", "photo-digests.json", "photos-all.jsonl"):
                (work / name).write_text(name)
            (folder / "bin").mkdir()
            # The study's interpreter as the stage's python3 (a wrapper: a link would lose its environment).
            (folder / "bin/python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
            (folder / "bin/python3").chmod(0o755)
            env = {k: v for k, v in os.environ.items() if not k.startswith("REHEARSAL_")}
            env.update(PATH=f"{folder / 'bin'}:{os.environ['PATH']}", WORK=str(work))
            script = f"cd {folder}\n{function}\ncensus_recipe\n"

            def recipe(**settings):
                return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=dict(env, **settings),
                                      check=True).stdout
            first = recipe()
            partitioned = recipe(REHEARSAL_TEST_DEVICES="camera-1")  # the partition settings are in it too
            (folder / "fetch_photos.py").write_text("changed frame rules")
            second = recipe()
        self.assertRegex(first, r"^[0-9a-f]{64}\n$")
        self.assertNotEqual(first, partitioned)
        self.assertNotEqual(first, second)

    def test_a_changed_rustup_installer_is_refused_before_it_runs(self):
        """AUD-020-BLD006: the CPU stage runs the rustup installer it downloads only when the file has the
        SHA-256 pinned in the stage, never one fetched and piped to a shell."""
        import re
        import subprocess

        text = (Path(__file__).resolve().parent.parent / "cpu_stage.sh").read_text()
        self.assertNotRegex(text, r"curl[^\n]*\|\s*sh\b")
        install = re.search(r"timeout 1200 sh -c '(set -e\n.*?)'\n", text, re.S).group(1)
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            ran = folder / "installer-ran"
            (folder / "bin").mkdir()
            # A stand-in curl that writes an installer other than the published one.
            (folder / "bin/curl").write_text(
                "#!/bin/sh\nwhile [ $# -gt 1 ]; do [ \"$1\" = -o ] && out=$2; shift; done\n"
                f"printf '#!/bin/sh\\ntouch {ran}\\n' > \"$out\"\n")
            (folder / "bin/curl").chmod(0o755)
            done = subprocess.run(["sh", "-c", install], capture_output=True, text=True, timeout=60,
                                  env=dict(os.environ, PATH=f"{folder / 'bin'}:{os.environ['PATH']}", TMPDIR=str(folder)))
            self.assertNotEqual(done.returncode, 0)
            self.assertFalse(ran.exists())
        self.assertIn("FAILED", done.stdout + done.stderr)

    def test_a_production_gpu_stage_refuses_partition_overrides(self):
        """AUD-020-FUN008: REHEARSAL_* settings on a GPU stage that is not a marked rehearsal are refused, and
        a rehearsal's partition must be the one its census was cut with (census-partition.json)."""
        import re
        import shutil
        import subprocess

        server = Path(__file__).resolve().parent.parent
        text = (server / "gpu_stage.sh").read_text()
        check = re.search(r"\noverrides=.*?census-partition\.json\)\" >&2; exit 2; \}\n", text, re.S).group(0)
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for name in ("base.py", "screen_rule.py"):
                shutil.copy(server / name, folder / name)
            (folder / "bin").mkdir()
            (folder / "bin/python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
            (folder / "bin/python3").chmod(0o755)
            (folder / "census-partition.json").write_text("{}")
            clean = {k: v for k, v in os.environ.items() if not k.startswith("REHEARSAL_") and k != "ALLOW_CPU"}
            clean.update(PATH=f"{folder / 'bin'}:{os.environ['PATH']}", WORK=str(folder))

            def stage(**settings):
                return subprocess.run(["bash", "-c", f"cd {folder}\n{check}echo passed"], capture_output=True, text=True,
                                      timeout=60, env=dict(clean, **settings))
            refused = stage(REHEARSAL_TEST_SHARE="0.5")
            self.assertEqual(refused.returncode, 2)
            self.assertIn("rehearsal settings on a production GPU stage", refused.stderr)
            other = stage(REHEARSAL_TEST_DEVICES="camera-1", ALLOW_CPU="1")
            self.assertEqual(other.returncode, 2)
            self.assertIn("differ from the census", other.stderr)
            self.assertEqual(stage().stdout, "passed\n")

    def test_the_tools_identity_tells_trees_and_build_commands_apart(self):
        """AUD-021-BLD001: two trees whose files concatenate alike, and one build command changed, give
        different identities; the built binaries are recorded and checked before reuse."""
        import re
        import subprocess

        text = (Path(__file__).resolve().parent.parent / "cpu_stage.sh").read_text()
        function = re.search(r"\nsources\(\) \{\n.*?\n\}\n", text, re.S).group(0)
        builds = "\n".join(re.findall(r"\nBUILD_[A-Z]+=[^\n]*", text))
        line = re.search(r"\n\s*tools_hash=[^\n]*", text).group(0).strip()
        digests = []
        with TemporaryDirectory() as directory:
            for tree, files, command in (("a", {"x.rs": "AB", "y.rs": "C"}, ""), ("b", {"x.rs": "A", "y.rs": "BC"}, ""),
                                         ("c", {"x.rs": "AB", "y.rs": "C"}, "BUILD_TOOLS='cargo build --release'")):
                for name, body in files.items():
                    (Path(directory) / tree / "stego-next").mkdir(parents=True, exist_ok=True)
                    (Path(directory) / tree / "stego-next" / name).write_text(body)
                (Path(directory) / tree / "stego-core").mkdir()
                (Path(directory) / tree / "stego-core/z").write_text("")
                script = f"cd {Path(directory) / tree}; STAGE=main\n{function}{builds}\n{command}\n{line}\necho \"$tools_hash\"\n"
                digests.append(subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(len(set(digests)), 3, digests)
        self.assertIn("tools_kept && tools_run", text)
        # The built binaries are recorded by their paths in the package, and a start from another package folder
        # checks the binaries it will run, not those of the folder that built them.
        helpers = (re.search(r"\ntool_paths\(\) \{[^\n]*\n", text).group(0)
                   + re.search(r"\ntools_kept\(\) \{\n.*?\n\}\n", text, re.S).group(0))
        record = re.search(r"\n\s*(\(cd \"\$PACK\" && tool_paths [^\n]*\"\$TOOLS_SUMS\") \|\|", text).group(1)
        binaries = ("stego-core/target/release/stego-lab", "stego-next/target/release/examples/photo_costs",
                    "stego-next/target/release/examples/sca_dctr")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for pack in ("a", "b"):
                for name in binaries:
                    (root / pack / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / pack / name).write_text(f"{pack} {name}")
            (root / "work").mkdir()

            def started(pack, steps):
                setup = (f"PACK={root / pack}\nLAB=$PACK/{binaries[0]}\nCOSTS=$PACK/{binaries[1]}\nSCA=$PACK/{binaries[2]}\n"
                         f"TOOLS_SUMS={root / 'work/tools.sha256'}\n")
                return subprocess.run(["bash", "-c", setup + helpers + steps], capture_output=True, text=True).stdout
            self.assertEqual(started("a", record + "\ntools_kept && echo kept"), "kept\n")
            self.assertEqual(started("a", "tools_kept && echo kept || echo built again"), "kept\n")
            self.assertEqual(started("b", "tools_kept && echo kept || echo built again"), "built again\n")

    def test_judges_tick_while_they_hash_their_inputs(self):
        """AUD-021-FUN001: judge D and E's feature step ticks before it has hashed every input."""
        from types import SimpleNamespace
        import dctr_judge

        photos = [f"set/p{i:04d}.jpg" for i in range(50)]
        loads = ("0.01", "0.02", "0.05")
        family = dict(name="m1ju-x", model="juniward", profile="grow1", rungs=[f"m1ju-x-{x}" for x in loads])
        state = dict(hashes=0, ticks=[])

        class Stop(Exception):
            pass

        class Pool:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                raise Stop

            def __exit__(self, *exc):
                return False

        def counted_hash(path):
            state["hashes"] += 1
            return "0" * 64
        with TemporaryDirectory() as work, patch.multiple(
                dctr_judge, family_of=lambda w, n: family,
                read_rows=lambda path: [dict(path=p, quality="95") for p in photos],
                training_windows=lambda a, fam: {p: {x: (f"m1ju-x-{x}", [(0, 0)]) for x in loads} for p in photos},
                assigned=lambda a, windows: (len(photos), list(photos)), features_recipe=lambda a, fam: ["recipe"],
                file_hash=counted_hash, tick=lambda *a, **k: state["ticks"].append(state["hashes"]), ProcessPoolExecutor=Pool):
            a = SimpleNamespace(work=work, photos=work, census="census.csv", family="m1ju-x", jobs=1,
                                train_photos=len(photos), lab="", sca_tool="", max_failed_share=0.005)
            with self.assertRaises(Stop):
                dctr_judge.features(a)
        self.assertTrue(state["ticks"] and state["ticks"][0] < state["hashes"], state)


if __name__ == "__main__":
    from suite import main
    main()
