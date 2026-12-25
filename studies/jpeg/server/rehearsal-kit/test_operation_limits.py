"""Regressions for the operation scripts after AUD-023: the heat guard's sensors and its refused requests, the
statuses and clocks of the watchdog, the setup time of the Python environment, the markers of a sharded stage,
the reasons a stage goes on or stops with, the deadline of the laptop's download loop, the length of stage
names and the list of change lists. Synthetic inputs and stub commands: no network, no GPU, no photographs."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule  # noqa: E402,F401
import test_operations as operations  # noqa: E402  (its helpers; as a module, so that its tests are not run again)

SERVER = operations.SERVER


def shell(script, directory, *args, timeout=60, **settings):
    """The end of a bash script with watch.sh's functions and a plain `say`; $1 is the folder."""
    return subprocess.run(["bash", "-c", f'source "{SERVER}/watch.sh"\nsay() {{ echo "$*"; }}\n{script}', "_",
                           str(directory), *map(str, args)], env=operations.stage_env(directory, **settings),
                          capture_output=True, text=True, timeout=timeout)


def piece(script, pattern):
    """The part of a stage script that `pattern` matches, from its text."""
    found = re.search(pattern, (SERVER / script).read_text(), re.S)
    if found is None:
        raise AssertionError(f"{script} no longer holds the part this test runs: {pattern}")
    return found.group(1)


def stub(folder, name, body):
    """An executable shell script `name` in folder/bin."""
    path = Path(folder, "bin", name)
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"#!/bin/bash\n{body}\n")
    path.chmod(0o755)


class GuardTests(unittest.TestCase):
    def test_one_of_two_sensors_lost_pauses_the_command_until_it_reads_again(self):
        """AUD-023-FUN005: the sensor that still reads, however cool, does not stand in for the lost one."""
        heat = operations.HeatGuardTests()
        with TemporaryDirectory() as directory:
            work = Path(directory)
            guard_sh, _ = heat.guard(directory)
            other = Path(directory, "zones/thermal_zone1")
            other.mkdir()
            (other / "type").write_text("TCPU\n")
            (other / "temp").write_text("50000\n")
            with open(work / "guard.err", "w") as err:
                guard = subprocess.Popen(["bash", str(guard_sh), "bash", "-c", operations.COMMAND, operations.TICKER,
                                          directory], env=heat.env(), stdout=subprocess.DEVNULL, stderr=err)
            try:
                self.assertTrue(operations.wait_for(lambda: operations.growing(work / "p.ticks"), 30),
                                (work / "guard.err").read_text())
                (other / "temp").rename(other / "gone")
                self.assertTrue(operations.wait_for(lambda: not operations.growing(work / "p.ticks"), 15),
                                "the command went on without one of its sensors")
                (other / "gone").rename(other / "temp")
                self.assertTrue(operations.wait_for(lambda: operations.growing(work / "p.ticks"), 15))
                (work / "release").touch()
                self.assertEqual(guard.wait(timeout=60), 3)
                self.assertIn("a temperature sensor does not read", (work / "guard.err").read_text())
            finally:
                heat.clean(guard, directory)

    def test_an_acpi_zone_lost_before_the_first_measurement_is_waited_for(self):
        lines = piece("guard.sh", r'\n(read -r cpu acpi < <\(sensors\)\nif .*?echo "guard: CPU [^\n]*\n)')
        script = f'set -u\nsensors() {{ echo "50000 unreadable"; }}\ncpu_names=(TCPU) acpi_names=(acpitz)\n{lines}echo waits'
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (0, "waits\n"), done.stderr)
        self.assertIn("CPU TCPU: 50 C; ACPI acpitz: unreadable", done.stderr)

    def test_the_limits_hold_to_the_millidegree(self):
        """AUD-023-FUN005: 85.001 C is above a limit of 85 C and 85.999 C below one of 86 C."""
        functions = "\n".join(piece("guard.sh", rf"\n({name}\(\) \{{.*?\}}\n)") for name in ("blind", "hot", "cool"))
        script = functions + ('CPU_HOT=86 CPU_COOL=85 ACPI_HOT=86 ACPI_COOL=85\n'
                              'for pair in "$@"; do read -r cpu acpi <<< "${pair/,/ }"\n'
                              'hot && h=hot || h=-; cool && c=cool || c=-; echo "$h$c"; done\n')
        cases = {"85000,0": "-cool", "85001,0": "--", "85999,0": "--", "86000,0": "hot-", "50000,85001": "--",
                 "50000,86000": "hot-", "unreadable,0": "hot-", "50000,unreadable": "hot-"}
        done = subprocess.run(["bash", "-c", script, "_", *cases], capture_output=True, text=True, timeout=30)
        self.assertEqual(dict(zip(cases, done.stdout.split(), strict=True)), cases, done.stderr)

    def test_a_refused_pause_or_resume_leaves_the_state_and_is_tried_again(self):
        """AUD-023-FUN006: the guard counts a pause only once the kernel took it, and says once that it could not."""
        heat = operations.HeatGuardTests()
        with TemporaryDirectory() as directory:
            work = Path(directory)
            guard_sh, temp = heat.guard(directory)
            text = guard_sh.read_text()
            for name in ("pause", "resume"):  # refused while DIRECTORY/refuse-NAME exists
                self.assertEqual(text.count(f"\n{name}() {{\n"), 1)
                text = text.replace(f"\n{name}() {{\n", f"\n{name}() {{\n  [ ! -e '{directory}/refuse-{name}' ] || return 1\n")
            guard_sh.write_text(text)
            (work / "refuse-pause").touch()
            with open(work / "guard.err", "w") as err:
                guard = subprocess.Popen(["bash", str(guard_sh), "bash", "-c", operations.COMMAND, operations.TICKER,
                                          directory], env=heat.env(), stdout=subprocess.DEVNULL, stderr=err)

            def told(words):
                return (work / "guard.err").read_text().count(words)
            try:
                self.assertTrue(operations.wait_for(lambda: operations.growing(work / "p.ticks"), 30))
                temp.write_text("99000\n")
                self.assertTrue(operations.wait_for(lambda: told("could not be paused"), 15))
                time.sleep(5)
                self.assertEqual(told("could not be paused"), 1, "said at every reading")
                (work / "refuse-pause").unlink()
                self.assertTrue(operations.wait_for(lambda: not operations.growing(work / "p.ticks"), 15),
                                "the pause was not tried again")
                (work / "refuse-resume").touch()
                temp.write_text("50000\n")
                self.assertTrue(operations.wait_for(lambda: told("could not be resumed"), 15))
                (work / "refuse-resume").unlink()
                self.assertTrue(operations.wait_for(lambda: operations.growing(work / "p.ticks"), 15),
                                "the command stayed paused after a refused resume")
                (work / "release").touch()
                self.assertEqual(guard.wait(timeout=60), 3)
                self.assertEqual(told(", 1 pauses"), 1, (work / "guard.err").read_text())
            finally:
                heat.clean(guard, directory)


class WatchdogTests(unittest.TestCase):
    def test_a_command_that_ended_before_the_check_keeps_its_own_status(self):
        """AUD-023-FUN007: the command ends within the pause between two checks and the limit passes in the same
        pause; a command that still runs then is stopped."""
        for runner in ('watched "$1/log" 0 60', 'SUPERVISE_UNIT=1 supervised "$1/log" "$1/progress/x.json" 60 1'):
            for command, status in (("sleep 0.5; exit 0", 0), ("sleep 0.5; exit 5", 5), ("sleep 30", 124)):
                with self.subTest(runner=runner.split()[0], command=command), TemporaryDirectory() as directory:
                    done = shell(f"{runner} bash -c '{command}'\necho status $?", directory, WATCH_POLL="3", WATCH_GRACE="1")
                    self.assertIn(f"status {status}\n", done.stdout, done.stdout + done.stderr)

    def test_the_stall_of_an_earlier_attempt_is_not_this_ones(self):
        """AUD-023-FUN008: the log was last written two hours ago, and this run has a minute to write to it."""
        with TemporaryDirectory() as directory:
            log = Path(directory, "log")
            log.write_text("an earlier attempt\n")
            os.utime(log, (time.time() - 7200,) * 2)
            done = shell('watched "$1/log" 10 1 sleep 3\necho status $?', directory, WATCH_POLL="1", WATCH_GRACE="1")
            self.assertIn("status 0\n", done.stdout, done.stdout + done.stderr)

    def test_the_python_environment_is_made_within_the_setup_time(self):
        """AUD-023-BLD001: an installer that hangs is stopped when the setup time is spent; its log is named."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("wheels", "tmp", "work"):
                (root / name).mkdir()
            (root / "wheels/requirements.lock").write_text("")
            stub(root, "python3", 'case "$*" in *ensurepip*) exit 0 ;; esac\necho the installer began\nexec sleep 300')
            began = time.monotonic()
            done = shell('SETUP_LEFT=3\nlocked_python\necho "status $?, left $SETUP_LEFT"', directory, WATCH_GRACE="1",
                         SETUP_POLL="1", PATH=f"{root / 'bin'}:{operations.PATH}", PYTHON_WHEELHOUSE=str(root / "wheels"),
                         TMPDIR=str(root / "tmp"), WORK=str(root / "work"))
            self.assertLess(time.monotonic() - began, 30)
            self.assertIn("status 2, left 0\n", done.stdout, done.stdout + done.stderr)
            self.assertIn(f"see {root / 'work/python-env.log'}", done.stderr)
            self.assertIn("the installer began", (root / "work/python-env.log").read_text())
            self.assertEqual(list((root / "tmp").glob("stego-python.*")), [])


class MarkerTests(unittest.TestCase):
    """AUD-023-BLD002: a marker that cannot be written ends the branch before it reports success."""

    def test_a_marker_is_whole_or_refused(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "taken").mkdir()  # a folder has the marker's name
            done = shell('for f in none/x taken good good; do write_marker "$1/$f" "a token"; echo "$f $?"; done', directory)
            self.assertEqual(done.stdout.split("\n")[:4], ["none/x 1", "taken 1", "good 0", "good 0"], done.stderr)
            self.assertEqual((root / "good").read_text(), "a token\n")
            self.assertEqual(sorted(p.name for p in root.rglob("*.part")), [])

    def test_pods_that_write_one_marker_at_once_all_succeed(self):
        with TemporaryDirectory() as directory:
            done = shell('for round in $(seq 30); do for pod in 1 2 3 4 5 6; do\n'
                         '  write_marker "$1/m$round" "one text" || echo "refused $round $pod" &\n'
                         'done; wait; done; cat "$1"/m* | sort | uniq -c', directory)
            self.assertEqual(done.stdout.split(), ["30", "one", "text"], done.stderr)

    def test_no_pod_reports_success_without_its_marker(self):
        blocks = {
            "owner": (piece("cpu_stage.sh", r'\n(  write_marker "\$MARK-\$INDEX\.owner".*?exit 3; \}\n)'), "GOES ON"),
            "done": (piece("cpu_stage.sh", r'\n(  if \[ "\$status" = 0 \]; then\n    # The token.*?\n  fi\n)'), "this pod can be terminated"),
            "admitted": (piece("cpu_stage.sh", r'\n(if \[ -n "\$SHARD" \]; then\n  write_marker "\$MARK-admitted".*?\nfi\n)'),
                         "helper pods admitted"),
        }
        head = 'MARK="$1/marks/shards" INDEX=1 SHARD=1/2 status=0 token=T tools_hash=H census_hash=C\n'
        for marker, (block, success) in blocks.items():
            name = "shards-admitted" if marker == "admitted" else f"shards-1.{marker}"
            with self.subTest(marker=marker), TemporaryDirectory() as directory:
                root = Path(directory)
                broken = shell(f"{head}{block}\necho GOES ON", directory)       # the volume does not take the file
                (root / "marks" / name).mkdir(parents=True)
                renamed = shell(f"{head}{block}\necho GOES ON", directory)      # nor the rename
                for done in (broken, renamed):
                    self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
                    self.assertNotIn(success, done.stdout)
                    self.assertIn("rerun this script", done.stdout)
                shutil.rmtree(root / "marks" / name)
                again = shell(f"{head}{block}\necho GOES ON", directory)        # the volume is back
                self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
                self.assertIn(success, again.stdout)
                self.assertEqual((root / "marks" / name).read_text(), "H C\n" if marker == "admitted" else "T\n")


class StageReasonTests(unittest.TestCase):
    def census(self, directory, wide):
        work = Path(directory, "volume/real-stego")
        work.mkdir(parents=True)
        (work / "census.csv").write_text("path,split,reason\np0,train,\n")
        (work / "parts.log").write_text("{}\n")
        (work / "scenes.json").write_text(json.dumps(dict(
            distance=8, wide=list(range(wide)), diameters=[12] * wide, groups=[[f"g{i}/a", f"g{i}/b"] for i in range(wide)])))
        return work

    def test_the_census_check_lists_every_wide_group_and_fails_with_its_report(self):
        """AUD-023-DOC002 and BLD005."""
        block = 'WORK="$1/volume/real-stego" parts=0\n' + piece(
            "cpu_stage.sh", r'\n(if \[ "\$\{STOP_AFTER_CENSUS:-0\}" = 1 \]; then\n.*?\nfi\n)')
        for wide in (0, 20, 21):
            with self.subTest(wide=wide), TemporaryDirectory() as directory:
                work = self.census(directory, wide)
                done = shell(block, directory, STOP_AFTER_CENSUS="1")
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                table = (work / "wide-scenes.csv").read_text().split()
                self.assertEqual(len(table), 1 + 2 * wide)
                self.assertEqual(wide > 0, f"{wide - 1},2,12,g{wide - 1}/b" in table)
                self.assertEqual(done.stdout.count("  wide scene group"), min(wide, 20))
                self.assertEqual("and 1 more" in done.stdout, wide == 21)
        for lost in ("census.csv", "scenes.json"):
            with self.subTest(lost=lost), TemporaryDirectory() as directory:
                (self.census(directory, 1) / lost).unlink()
                done = shell(block, directory, STOP_AFTER_CENSUS="1")
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertRegex(done.stdout, f"No such file or directory: .*{lost}")
                self.assertNotIn("STOPPED AFTER THE CENSUS", done.stdout)

    def test_a_stage_that_goes_on_without_photos_says_why(self):
        """AUD-023-DOC005: the three grounds, and the stop past the limit without one."""
        block = 'WORK="$1/work" PHOTOS="$1/photos" fetched=0\n' + piece(
            "cpu_stage.sh", r'\n(if \[ "\$fetched" != 1 \]; then\n.*?\nfi\n)')
        for failed, census, partial, code, words in (
                (1, False, "0", 0, "at most 1 % is missing"), (2, True, "0", 0, "the census exists already"),
                (2, False, "1", 0, "accepted with ALLOW_PARTIAL=1"), (2, False, "0", 2, "PHOTO DOWNLOAD INCOMPLETE")):
            with self.subTest(words=words), TemporaryDirectory() as directory:
                work, photos = Path(directory, "work"), Path(directory, "photos")
                work.mkdir()
                photos.mkdir()
                roster = work / "photos-all.jsonl"
                roster.write_text("{}\n" * 100)
                (photos / "fetch-report.json").write_text(json.dumps(dict(
                    roster_sha256=operations.hashlib.sha256(roster.read_bytes()).hexdigest(), photos=100,
                    status=dict(new=100 - failed, failed=failed), failures=[{}] * failed, failure_reasons=dict(gone=failed))))
                if census:
                    (work / "census.csv").write_text("path\n")
                done = shell(block, directory, ALLOW_PARTIAL=partial)
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)
                self.assertIn(words, done.stdout)
                self.assertIn(f"{failed} of 100", done.stdout)

    def test_every_log_a_message_names_is_written_by_the_stages(self):
        """AUD-023-DOC007: a hint to a log that no command writes leads nowhere."""
        stages = [SERVER / name for name in ("cpu_stage.sh", "gpu_stage.sh", "confirm_stage.sh", "screen_gpu.sh")]
        text = "\n".join(path.read_text() for path in (*stages, SERVER / "watch.sh"))
        named = set(re.findall(r"see \$WORK/([a-z-]+\.log)", text))
        written = set(re.findall(r'(?:setup|watched|supervised|publication_step|timed) "\$WORK/([a-z-]+\.log)"', text))
        written |= set(re.findall(r'2?> ?"\$WORK/([a-z-]+\.log)"', text)) | set(re.findall(r"\blog=\S+/([a-z-]+\.log)\b", text))
        self.assertGreater(len(named), 5)
        self.assertEqual(named - written, set())


class DownloadLoopTests(unittest.TestCase):
    def loop(self, directory, hours, ssh, fetch="exit 1", **settings):
        """fetch_loop.sh in a folder of its own beside a stub fetch_results.sh, with a stub ssh; (result, seconds)."""
        root = Path(directory)
        stub(root, "ssh", f'echo call >> "{root}/calls"\n{ssh}')
        shutil.copy(SERVER / "fetch_loop.sh", root)
        (root / "fetch_results.sh").write_text(f'echo fetch >> "{root}/calls"\n{fetch}\n')
        began = time.monotonic()
        done = subprocess.run(["bash", str(root / "fetch_loop.sh"), "gpu", "full", "10.0.0.1", "22"], text=True,
                              env=operations.stage_env(directory, PATH=f"{root / 'bin'}:{operations.PATH}", KEY="none",
                                                       MAX_HOURS=hours, **settings), capture_output=True, timeout=120)
        calls = (root / "calls").read_text().split() if (root / "calls").exists() else []
        return done, time.monotonic() - began, calls

    def test_no_poll_transfer_or_pause_outlasts_the_deadline(self):
        """AUD-023-FUN009. MAX_HOURS takes part in a sum of seconds, so "4+0" leaves four seconds."""
        ready = json.dumps(dict(state="downloading", outcome="done", archive="full", archive_sha256="a" * 64,
                                archive_generation="local"))
        offered = f"printf '%s\\n' '{ready}' {'a' * 64} '' {'a' * 64} local"
        for name, hours, ssh, calls in (("no time", "0", offered, []), ("pause", "4+0", "exit 1", ["call"]),
                                        ("poll", "4+0", "sleep 60", ["call"]), ("transfer", "4+0", offered, ["call", "fetch"])):
            with self.subTest(name), TemporaryDirectory() as directory:
                done, seconds, made = self.loop(directory, hours, ssh, fetch="exec sleep 60")
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn("NOT DOWNLOADED", done.stdout)
                self.assertEqual(made, calls)
                self.assertLess(seconds, 30)
        with TemporaryDirectory() as directory:
            done, _, made = self.loop(directory, "1", offered, fetch="exit 0")
            self.assertEqual((done.returncode, made), (0, ["call", "fetch"]), done.stdout + done.stderr)

    def test_one_length_of_stage_names_holds_everywhere(self):
        """AUD-023-API004: 64 characters start, are fetched and are watched; 65 are refused at each start."""
        whole, long = "s" * 64, "s" * 65
        with TemporaryDirectory() as directory:
            env = operations.stage_env(directory, MAX_HOURS="0")
            for name, refused in ((whole, False), (long, True)):
                for script, arguments in (("run_stage.sh", (name, "-", "no-such-script.sh")),
                                          ("fetch_loop.sh", (name, "full", "10.0.0.1", "22"))):
                    with self.subTest(script=script, refused=refused):
                        done = subprocess.run(["bash", str(SERVER / script), *arguments], capture_output=True, text=True,
                                              timeout=60, env=dict(env, STAGE_TRIES="1", STOP_IF_FAILED="0"))
                        self.assertEqual("at most 64 characters" in done.stderr, refused, done.stdout + done.stderr)
                        self.assertNotEqual(done.returncode, 0)

        def judged(*names):
            rows = [dict(stage=n, state="running", reason="x", updated=1000, attempt=1, tries=3) for n in names]
            snapshot = "1000\n" + "".join(f"STATUS {json.dumps(row)}\n" for row in rows)
            return subprocess.run([sys.executable, "-I", str(SERVER / "watch_judge.py"), "pod", "30", "0", "gpu"],
                                  input=snapshot, capture_output=True, text=True, timeout=30)
        self.assertIn("gpu: running", judged(whole, "gpu").stdout)
        self.assertNotEqual(judged(long, "gpu").returncode, 0)


class ChangeListTests(unittest.TestCase):
    def test_an_export_carries_no_list_of_an_earlier_export(self):
        """AUD-023-BLD006: CHANGES=0, other files, CHANGES=1, and back."""
        block = 'WORK="$1/work"\nfail() { echo "$*"; exit 1; }\n' + piece(
            "pack_results.sh", r'\n(if \[ "\$\{CHANGES:-0\}" = 1 \]; then\n.*?\nfi\n)')
        with TemporaryDirectory() as directory:
            changes, listed = Path(directory, "work/changes"), Path(directory, "work/pod-logs/changes.sha256")
            changes.mkdir(parents=True)
            listed.parent.mkdir()
            for number, wanted in enumerate(("0", "1", "1", "0")):
                (changes / f"{number}.npz").write_bytes(b"list %d" % number)
                done = shell(block, directory, CHANGES=wanted)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                names = [line.split("/")[-1] for line in listed.read_text().splitlines()] if listed.exists() else None
                self.assertEqual(names, None if wanted == "1" else [f"{n}.npz" for n in range(number + 1)])


if __name__ == "__main__":
    from suite import main
    main()
