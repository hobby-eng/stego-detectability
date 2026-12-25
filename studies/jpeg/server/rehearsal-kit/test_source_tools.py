"""Regressions for the list, photo, shard and publication programs after AUD-023: one acceptance rule for every
photo, the frozen list's roles, answers of the Commons API that are errors, one comparison of shard records,
records published after their text, the figures' index, and the observer's list of pods. Synthetic inputs and
stub commands; no network."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import SERVER, collect as tearDownModule, refuse_overrides as setUpModule, run_server, said  # noqa: E402,F401
import test_operations as operations  # noqa: E402  (helpers only: as modules, so that their tests are not run again)
import test_photo_sources as photos  # noqa: E402


class AcceptanceTests(unittest.TestCase):
    """AUD-023-FUN002 and FUN003: a photo already there, a new download and an upload pass one check."""

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dest = Path(folder.name)

    def photo(self, name, warned=False):
        path = photos.jpeg(self.dest / f"flickr/Model/{name}.jpg", (64, 48))
        if warned:  # extraneous bytes before the end marker: the decoder completes with a warning
            path.write_bytes(path.read_bytes()[:-2] + b"\x00\x00\xff\xd9")
        return path

    def get(self, row, data=None):
        """fetch_photos.get with a download that brings `data`; (outcome or error, downloads, waits)."""
        import fetch_photos

        def download(row_, target, resolve, dest):
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target + ".part").write_bytes(data)
            return target + ".part"
        with patch.object(fetch_photos, "fetch_http", side_effect=download) as fetch, \
                patch.object(fetch_photos, "time") as clock:
            try:
                outcome = fetch_photos.get(row, str(self.dest), [])
            except Exception as error:  # noqa: BLE001 - the test looks at what was raised
                outcome = error
        return outcome, fetch.call_count, clock.sleep.call_count

    def test_a_decoder_warning_refuses_the_photo_however_it_came(self):
        import source_roster

        for way in ("kept", "new", "upload"):
            with self.subTest(way=way):
                path = self.photo(way, warned=True)
                data = path.read_bytes()
                row = photos.flickr_row(way, sha256=photos.digest(path), bytes=len(data),
                                        kind="upload" if way == "upload" else "http")
                self.assertRaisesRegex(ValueError, "not accepted", source_roster.checked_photo, row, path, {"flickr"})
                if way == "new":
                    path.unlink()
                outcome, downloads, _ = self.get(row, data)
                self.assertEqual(getattr(outcome, "reason", outcome), "damaged-jpeg")
                self.assertEqual(downloads, 1 if way == "new" else 0)
                # The listed bytes stay, so that the next pass names the same reason.
                self.assertEqual(path.exists(), way != "new")
                self.assertEqual(getattr(self.get(row, data)[0], "reason", None), "damaged-jpeg")

    def test_a_silent_decoder_keeps_the_photo_and_its_receipt_for_another_try(self):
        import fetch_photos

        path = self.photo("silent")
        row = photos.flickr_row("silent")
        receipt = Path(f"{path}.download.json")
        receipt.write_text(json.dumps(dict(url=row["url"], sha256=photos.digest(path))))
        with patch.object(fetch_photos, "decode_check", return_value=(False, ["timed out after 180 s"], None)) as check:
            outcome, downloads, waits = self.get(row)
        self.assertIsInstance(outcome, fetch_photos.DecoderSilent)
        self.assertEqual((downloads, check.call_count, waits), (0, 3, 2))
        self.assertTrue(path.exists() and receipt.exists())
        self.assertEqual([p.name for p in path.parent.iterdir() if "not-" in p.name], [])
        self.assertEqual(self.get(row)[:2], ("kept", 0))  # the decoder is back

    def test_the_receipt_leaves_out_what_the_fetch_reported_as_failed(self):
        import fetch_photos
        import source_roster

        rows = []
        for name in ("whole", "silent"):
            path = self.photo(name)
            if name == "silent":  # other bytes than the first, with a comment
                path.write_bytes(b"\xff\xd8\xff\xfe\x00\x03x" + path.read_bytes()[2:])
            rows.append(photos.flickr_row(name, sha256=photos.digest(path), bytes=path.stat().st_size))
        payload = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
        real = fetch_photos.decode_check

        def silent(path):
            return (False, ["timed out after 180 s"], None) if "silent" in os.fspath(path) else real(path)
        with patch.object(fetch_photos, "decode_check", side_effect=silent), patch.object(fetch_photos, "time"), \
                patch("sys.stderr", io.StringIO()) as told, TemporaryDirectory() as directory:
            work = Path(directory)
            self.assertRaisesRegex(ValueError, "gave no answer", source_roster.check_photos, work, self.dest, payload, True)
            report = dict(roster_sha256="0" * 64, failures=[dict(path=rows[1]["path"], reason="error")])
            (self.dest / "fetch-report.json").write_text(json.dumps(report))  # of another list: it says nothing here
            self.assertRaisesRegex(ValueError, "gave no answer", source_roster.check_photos, work, self.dest, payload, True)
            report["roster_sha256"] = hashlib.sha256(payload).hexdigest()
            (self.dest / "fetch-report.json").write_text(json.dumps(report))
            source_roster.check_photos(work, self.dest, payload, True)
            self.assertEqual(list(json.loads((work / "photo-digests.json").read_text())), [rows[0]["path"]])
            self.assertEqual((work / "photos-used.jsonl").read_bytes(), payload.splitlines(keepends=True)[0])
            source_roster.check_photos(work, self.dest, payload, True)  # a rerun keeps the receipt
        self.assertIn(rows[1]["path"], told.getvalue())

    def test_a_clean_decode_is_recorded_for_these_bytes_and_this_decoder_only(self):
        import fetch_photos

        path = self.photo("once")
        row = photos.flickr_row("once", sha256=photos.digest(path), bytes=path.stat().st_size)
        self.assertEqual(self.get(row)[0], "kept")
        known = fetch_photos.checks_of(str(self.dest))
        self.assertEqual(known, {(row["sha256"], fetch_photos.decoder_version())})
        with patch.object(fetch_photos, "decode_check", side_effect=AssertionError("decoded again")):
            self.assertEqual(self.get(row)[0], "kept")
        with patch.object(fetch_photos, "decoder_version", return_value="another decoder"), \
                patch.object(fetch_photos, "decode_check", wraps=fetch_photos.decode_check) as check:
            self.assertEqual(self.get(row)[0], "kept")
        self.assertEqual(check.call_count, 1)
        with open(self.dest / "decode-checks.jsonl", "a") as stream:  # a stop cut the last line short
            stream.write('{"sha256": "')
        self.assertIn((row["sha256"], fetch_photos.decoder_version()), fetch_photos.checks_of(str(self.dest)))


class FrozenListTests(unittest.TestCase):
    def test_a_rebuilt_list_keeps_every_frozen_photo_in_its_role(self):
        """AUD-023-FUN004."""
        import build_photo_list as build

        frozen = [json.loads(line) for line in (SERVER / "photos.jsonl").read_text().splitlines()]
        with patch("sys.stderr", io.StringIO()) as told:
            build.require_frozen_photos(frozen + [dict(path="new/1.jpg", train_ok=True)])
            for name, change, words in (
                    ("alaska/", dict(group="primary"), "change their role"), ("alaska/", dict(train_ok=True), "change their role"),
                    ("camera-originals-500/", dict(train_ok=True), "change their role"), ("jpeg-expanded-2000/", None, "left out")):
                rows = [dict(r) for r in frozen]
                at = next(i for i, r in enumerate(rows) if r["path"].startswith(name))
                path = rows[at]["path"]
                if change is None:
                    del rows[at]
                else:
                    rows[at].update(change)
                with self.subTest(name=name, change=change):
                    self.assertRaisesRegex(SystemExit, f"^1 photos .*{words}", build.require_frozen_photos, rows)
                    self.assertIn(path, told.getvalue())
        # The builder's rules give the frozen roles: its diagnostic sets, and no other set.
        self.assertEqual({r["path"].split("/")[0] for r in frozen if r.get("group") == "diagnostic"}, build.DIAGNOSTIC)
        self.assertFalse([r["path"] for r in frozen
                          if (r["path"].split("/")[0] in build.DIAGNOSTIC) != (r.get("group") == "diagnostic")])


class CommonsTests(unittest.TestCase):
    """AUD-023-API001: an error in an answer with status 200 is no empty category."""
    PARAMS = dict(action="query", gcmtitle="Category:Taken with X")
    LAG, PAGE, EMPTY = dict(error=dict(code="maxlag")), dict(query=dict(pages=[1])), dict(batchcomplete=True)

    def ask(self, cache, *answers):
        """The result or error of a request the server answers with `answers` in turn, and the calls made."""
        import wikimedia_list as wikimedia

        def replies():
            for answer in answers:
                if isinstance(answer, Exception):
                    yield answer
                else:
                    reply = io.BytesIO(json.dumps(answer).encode())
                    reply.headers = {"Retry-After": "3"}
                    yield reply
        with patch.object(wikimedia, "time"), patch("urllib.request.urlopen", side_effect=replies()) as opened:
            try:
                return wikimedia.request(self.PARAMS, cache), opened.call_count
            except RuntimeError as error:
                return str(error), opened.call_count

    def test_an_error_is_tried_again_or_ends_the_run_and_is_never_cached(self):
        busy = urllib.error.HTTPError("u", 429, "busy", {"Retry-After": "x"}, io.BytesIO())
        self.addCleanup(busy.close)
        for answers, expected, calls, cached in (
                ([self.PAGE], self.PAGE, 1, 1), ([self.EMPTY], self.EMPTY, 1, 1), ([self.LAG, busy, self.PAGE], self.PAGE, 3, 1),
                ([[], self.PAGE], self.PAGE, 2, 1), ([dict(error=dict(code="badvalue"))], "refuses .*badvalue", 1, 0),
                ([self.LAG] * 8, "8 tries: maxlag", 8, 0)):
            with self.subTest(answers=len(answers), expected=expected), TemporaryDirectory() as cache:
                result, made = self.ask(cache, *answers)
                if isinstance(expected, str):
                    self.assertRegex(result, expected)
                else:
                    self.assertEqual(result, expected)
                self.assertEqual((made, len(os.listdir(cache))), (calls, cached))

    def test_a_resumed_run_asks_again_where_an_error_was_cached(self):
        with TemporaryDirectory() as cache:
            self.assertEqual(self.ask(cache, self.PAGE), (self.PAGE, 1))
            self.assertEqual(self.ask(cache), (self.PAGE, 0))
            (stored,) = Path(cache).iterdir()
            stored.write_text(json.dumps(self.LAG))  # as an earlier version cached it
            self.assertEqual(self.ask(cache, self.EMPTY), (self.EMPTY, 1))
            self.assertEqual(json.loads(stored.read_text()), self.EMPTY)

    def test_a_failed_run_leaves_the_earlier_list(self):
        import wikimedia_list as wikimedia

        with TemporaryDirectory() as directory:
            out = Path(directory, "list.jsonl")
            out.write_text("earlier\n")
            with patch.object(wikimedia, "request", side_effect=RuntimeError("maxlag")), \
                    patch.object(sys, "argv", ["wikimedia_list.py", str(out), str(Path(directory, "cache"))]):
                self.assertRaises(RuntimeError, wikimedia.main)
            self.assertEqual(out.read_text(), "earlier\n")


class ShardTests(unittest.TestCase):
    def test_import_and_merge_take_and_refuse_the_same_capacity_records(self):
        """AUD-023-API005: a wall time is no conflict; another capacity or another error is one, in both programs."""
        from import_share import take
        from merge_shards import merge

        first = dict(path="a.jpg", capacity=10, seconds=1)
        for other, agrees in ((dict(first, seconds=9), True), (dict(first, capacity=11), False),
                              (dict(path="a.jpg", error="no room"), False)):
            for route in ("import", "merge"):
                with self.subTest(other=other, route=route), TemporaryDirectory() as directory:
                    stage, work = Path(directory, "stage"), Path(directory, "work")
                    stage.mkdir()
                    work.mkdir()
                    (work / "capacity.jsonl").write_text(json.dumps(first) + "\n")
                    log = (stage if route == "import" else work) / "capacity-shard-1.jsonl"
                    log.write_text(json.dumps(other) + "\n")
                    with patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()):
                        if not agrees:
                            self.assertRaises((ValueError, SystemExit), *(
                                (take, str(stage), str(work), "capacity", "-shard-1", False) if route == "import"
                                else (merge, str(work), "capacity")))
                        elif route == "import":
                            self.assertEqual(take(str(stage), str(work), "capacity", "-shard-1", False), (0, 0))
                        else:
                            merge(str(work), "capacity")
                    self.assertEqual((work / "capacity.jsonl").read_text(), json.dumps(first) + "\n")

    def test_a_tree_that_is_not_the_helpers_is_refused_with_code_2(self):
        """AUD-023-API006: whatever is wrong with owner.json, nothing is taken."""
        from make_stego import variants_digest

        with TemporaryDirectory() as directory:
            stage, work, variants = (Path(directory, name) for name in ("stage", "work", "variants.json"))
            stage.mkdir()
            work.mkdir()
            variants.write_text("[]")
            own = dict(token="t", shard="1/2", variants=variants_digest(str(variants)))
            run = ("import_share.py", "--stage", stage, "--work", work, "--shard", "1/2", "--variants", variants, "--token", "t")
            for owner, words in ((None, "no readable owner.json"), ("{", "no readable owner.json"), ("[]", "no JSON object"),
                                 (json.dumps(dict(own, token="u", shard="0/2")), "another token, shard"),
                                 (json.dumps(dict(own, variants="0")), "another variants")):
                with self.subTest(owner=owner):
                    if owner is not None:
                        (stage / "owner.json").write_text(owner)
                    self.assertIn(words, run_server(*run, code=2).stderr)
                    self.assertEqual(list(work.iterdir()), [])
            (stage / "owner.json").write_text(json.dumps(own))
            run_server(*run, code=0)


class CommandLineTests(unittest.TestCase):
    def test_wrong_arguments_end_with_code_2_before_any_work(self):
        """AUD-023-API007 and API003."""
        with TemporaryDirectory() as directory:
            kept = Path(directory, "census-eligibility.json")
            kept.write_text("earlier\n")
            Path(directory, "census.csv").write_text("path,split,device\n")
            for arguments in ((), (Path(directory, "census.csv"), "more")):
                self.assertIn("usage:", run_server("parts.py", *arguments, code=2).stderr)
            self.assertEqual(kept.read_text(), "earlier\n")
        self.assertIn("--stage-recipe requires --work", run_server("source_roster.py", "--stage-recipe", "x.sh", code=2).stderr)

    def test_the_python_locks_pin_and_hash_every_package(self):
        """AUD-023-ARC004: each lock holds the versions its .in file names, with a hash for every package."""
        locks = sorted((SERVER / "requirements").glob("*.lock"))
        self.assertEqual([lock.stem for lock in locks], ["cpu-cp314", "cu132-cp312"])
        for lock in locks:
            wanted = [line for line in lock.with_suffix(".in").read_text().split("\n") if line and line[0] != "#"]
            entries = re.findall(r"(?m)^([a-z][^ \n]*)((?: \\\n +--hash=sha256:[0-9a-f]{64})+)$", lock.read_text())
            pinned = [name for name, _ in entries]
            with self.subTest(lock=lock.name):
                self.assertEqual(len(pinned), len(re.findall(r"(?m)^[^# \n]", lock.read_text())), "a package without a hash")
                self.assertEqual(set(wanted) - set(pinned), set())
                self.assertIn("pillow==13.0.0", pinned)

    def test_a_failed_program_is_named_with_what_it_said(self):
        """AUD-023-ARC005: the message has the program, both codes and the end of its error as visible text."""
        with self.assertRaisesRegex(AssertionError, r"(?s)^merge_shards\.py: expected exit 0, got exit 2, .*usage:"):
            run_server("merge_shards.py", code=0)
        done = subprocess.CompletedProcess([], 1, stderr="x" * 5000 + "\x1b[2J\nlast line")
        self.assertTrue(said(done).endswith("\\x1b[2J\nlast line"))
        self.assertLess(len(said(done)), 1600)
        self.assertIn("standard error: empty", said(subprocess.CompletedProcess([], 1, stderr=b"")))

    def test_the_census_counts_exclusions_and_edited_photos_apart(self):
        """AUD-023-DOC001."""
        from census import exclusions

        def row(split, editor=""):
            return dict(split=split, editor=editor)
        self.assertEqual(exclusions([row("train"), row("excluded")]),
                         "1 left out for all reasons; 0 touched by an editor, 0 of them left out")
        self.assertEqual(exclusions([row("test", "GIMP"), row("excluded", "GIMP"), row("excluded")]),
                         "2 left out for all reasons; 2 touched by an editor, 1 of them left out, the rest test only")


class PublicationTests(unittest.TestCase):
    def test_a_record_stands_only_beside_its_own_text(self):
        """AUD-023-BLD003: a run stopped between the two files leaves the Markdown and no JSON, which the stage
        takes for not done; and the stage removes both before a new analysis."""
        import admit
        import reference

        class Stopped(Exception):
            pass

        def no_json(path, data, **options):
            if str(path).endswith(".json"):
                raise Stopped
            Path(path).write_text(data)
        with TemporaryDirectory() as work, patch.dict(os.environ, VOLUME=work), patch("sys.stdout", io.StringIO()):
            for name, text in (("census.csv", "path,split,device,group,part,band\n"), ("scenes.json", '{"groups": []}'),
                               ("families.json", '[{"name": "r", "compare_reference": true}]'), ("stego.jsonl", "")):
                Path(work, name).write_text(text)
            with patch.object(admit, "development", return_value=dict(stage="dev", families={})), \
                    patch.object(admit, "write_text", no_json), patch.object(admit, "markdown", return_value="# new\n"), \
                    patch.object(sys, "argv", ["admit.py", "--work", work, "--stage", "dev"]):
                self.assertRaises(Stopped, admit.main)
            with patch.object(reference, "Scores"), patch.object(reference, "choose_pool", return_value=(None,)), \
                    patch.object(reference, "write_json", no_json), \
                    patch.object(sys, "argv", ["reference.py", "--work", work, "--stage", "dev"]):
                self.assertRaises(Stopped, reference.main)
            self.assertEqual(sorted(p.name for p in Path(work).glob("*-dev.*")), ["admit-dev.md", "reference-dev.md"])
        removed = re.search(r'\n +rm -f "\$WORK/admit-dev\.json"(?:.*\\\n)*.*\n', (SERVER / "gpu_stage.sh").read_text()).group(0)
        for name in ("admit-dev", "secondary-A", "reference-dev"):
            self.assertTrue(f"/{name}.json" in removed and f"/{name}.md" in removed, name)

    def test_the_figures_index_names_whole_files_of_its_run_only(self):
        """AUD-023-FUN001, BLD004 and ARC001: a foreign table stays, a stopped run leaves no index, and each source
        is read once."""
        import figures

        parts = [name for name in vars(figures) if name.endswith("_figures") or name in ("group_tables", "reference_figure", "curve_figure")]
        self.assertGreater(len(parts), 6)

        def drawn(run, stage, part, out):
            for number in range(3):
                out.save(f"roc-{number}", ["x"], [[number]], None, ["scores.csv", "absent.csv"])
        with TemporaryDirectory() as work:
            folder = Path(work, "figures")
            folder.mkdir()
            Path(work, "scores.csv").write_text("s\n")
            for name in ("by-hand-dev.csv", "by-quality-dev.csv", "by-quality-confirm.csv", "index-dev.json"):
                (folder / name).write_text("earlier\n")
            run = Mock(dev={}, conf=None)

            def go(roc):
                stubs = {name: Mock() for name in parts} | {"roc_figures": roc}
                with patch.multiple(figures, Run=Mock(return_value=run), tolerance_of=Mock(return_value=0.05), **stubs), \
                        patch.object(figures, "sha256", wraps=figures.sha256) as read, patch("sys.stdout", io.StringIO()), \
                        patch.object(sys, "argv", ["figures.py", "--work", work, "--stage", "dev", "--local-preview"]):
                    figures.main()
                return read.call_count
            self.assertRaises(KeyboardInterrupt, go, Mock(side_effect=KeyboardInterrupt))
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["by-hand-dev.csv", "by-quality-confirm.csv"])
            self.assertEqual(go(drawn), 1)
            index = json.loads((folder / "index-dev.json").read_text())
            self.assertEqual([list(entry["sources"]) for entry in index["figures"]], [["scores.csv"]] * 3)
            self.assertEqual((folder / "by-hand-dev.csv").read_text(), "earlier\n")


class PodListTests(unittest.TestCase):
    """AUD-023-API002 and DOC006: every line of the list is watched or refused aloud."""

    def watch(self, text, now=None):
        """watch_pods.sh over a list with this text, once, with ssh and vastai stubs that note their calls."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bin").mkdir()
            for name, answer in (("ssh", "exit 255"), ("vastai", """[ "$1" = stop ] || echo '{"actual_status": "running"}'""")):
                (root / "bin" / name).write_text(f'#!/bin/bash\necho "{name} $*" >> "{root}/calls"\n{answer}\n')
                (root / "bin" / name).chmod(0o755)
            if text is not None:
                (root / "pods").write_text(text)
            done = subprocess.run(["bash", str(SERVER / "watch_pods.sh"), str(root / "pods")], capture_output=True, text=True,
                                  timeout=60, env=operations.stage_env(directory, ONCE="1", KEY="none", SSH_POLL_SECONDS="5",
                                                                       PATH=f"{root / 'bin'}:{operations.PATH}"))
            calls = (root / "calls").read_text() if (root / "calls").exists() else ""
            return done, calls

    def test_the_last_line_counts_and_an_empty_or_missing_list_is_refused(self):
        for text in ("a 10.0.0.1 22\n", "a 10.0.0.1 22", "# pods\n\na 10.0.0.1 22 gpu run-1"):
            with self.subTest(text=text):
                done, calls = self.watch(text)
                self.assertEqual((done.returncode, calls.count("root@10.0.0.1")), (0, 1), done.stdout + done.stderr)
        done, calls = self.watch("a 10.0.0.1 22\nb 10.0.0.2 23")
        self.assertEqual((done.returncode, calls.count("root@")), (0, 2), done.stdout + done.stderr)
        for text, words in ((None, "cannot be read"), ("", "names no pod"), ("# a 10.0.0.1 22\n", "names no pod")):
            with self.subTest(text=text):
                done, calls = self.watch(text)
                self.assertEqual((done.returncode, calls), (2, ""), done.stdout)
                self.assertIn(words, done.stderr)

    def test_a_deadline_is_read_from_the_sixth_field_only(self):
        past = "1700000000"
        for line, words in ((f"a vast:7 - {past}", "sixth field"), (f"a vast:7 - gpu {past}", "sixth field"),
                            ("a vast:7 - gpu run soon", "UTC epoch"), (f"a 10.0.0.1 22 gpu run {past}", "Vast instance only"),
                            ("a vast:7", "at least"), ("a vast:7 22", "hyphen"), ("a 10.0.0.1 ssh", "port")):
            with self.subTest(line=line):
                done, calls = self.watch(f"{line}\nb 10.0.0.2 23\n")
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertRegex(done.stdout, f"line 1 of the pods list is not watched: .*{words}")
                self.assertNotIn("vastai", calls)
                self.assertIn("root@10.0.0.2", calls)
        for line, stops in ((f"a vast:7 - - - {past}", 1), (f"a vast:7 - gpu run {past}", 1), ("a vast:7 - gpu run 9999999999", 0),
                            ("a vast:7 -", 0), ("a vast:7 - gpu 20261225", 0)):
            with self.subTest(line=line):
                done, calls = self.watch(line)
                self.assertEqual((done.returncode, calls.count("vastai stop instance 7")), (0, stops), done.stdout + done.stderr)


if __name__ == "__main__":
    from suite import main
    main()
