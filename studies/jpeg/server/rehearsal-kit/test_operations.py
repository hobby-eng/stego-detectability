"""Regressions for the operation scripts after the AUD-020 and AUD-021 audits: the heat guard's cgroup and CPU
sensor, the lock of the work folder and the check of the test's opening before a stage deletes or replaces
results, the identity and the entries of a deployment package, the stage scripts' isolated Python (every
server module appends its own folder after the installed packages, so that no module planted beside them
stands in for one), leftover processes and timed steps, the locked Python environment and the stop after the census.
Synthetic inputs and stub stages: no network, no GPU, no photographs. The guard's cgroup tests need a systemd
user scope or a delegated cgroup v2 subtree, and are skipped where the guard says it has neither."""
import base64
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server  # noqa: E402,F401

SERVER = Path(__file__).resolve().parent.parent
PATH = os.pathsep.join((os.path.dirname(sys.executable), "/usr/local/bin", "/usr/bin", "/bin"))
NO_PROVIDER = ("PROVIDER", "RUNPOD_POD_ID", "CONTAINER_ID", "CONTAINER_API_KEY")


def wait_for(condition, seconds, step=0.2):
    """Whether `condition()` holds within `seconds`."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(step)
    return condition()


def alive(pid):
    """Whether process `pid` exists and is not a zombie."""
    try:
        with open(f"/proc/{pid}/stat") as stream:
            return stream.read().rpartition(")")[2].split()[0] != "Z"
    except (FileNotFoundError, IndexError):
        return False


def stop_ours(pid, mark):
    """KILL for `pid` while it is one of this test's processes: its command line names `mark`."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as stream:
            ours = mark.encode() in stream.read()
        if ours:
            os.kill(pid, signal.SIGKILL)
    except (FileNotFoundError, ProcessLookupError):
        pass


def pid_in(path):
    """The process number in `path`, or None while it is not written."""
    try:
        text = Path(path).read_text().strip()
    except FileNotFoundError:
        return None
    return int(text) if text.isdigit() else None


def growing(path, seconds=1.0):
    """Whether the file grows within `seconds`."""
    def size():
        try:
            return Path(path).stat().st_size
        except FileNotFoundError:
            return 0
    before = size()
    time.sleep(seconds)
    return size() > before


def stage_env(directory, **settings):
    """A plain environment for a stage script: no provider, no wheelhouse, a home and a volume of the test's own."""
    env = dict(PATH=PATH, HOME=str(directory), LANG="C.UTF-8", VOLUME=str(Path(directory, "volume")),
               WORK=str(Path(directory, "volume/real-stego")))
    env.update(settings)
    return env


# A child that appends to the file its first argument names, ten times a second.
TICKER = 'while :; do echo >> "$0"; sleep 0.1; done'
# The guarded command: a ticker in another session (setsid) and one of its own, then it waits for "release"
# and exits 3.
COMMAND = ('setsid bash -c "$0" "$1/s.ticks" & echo $! > "$1/s.pid"; '
           'bash -c "$0" "$1/p.ticks" & echo $! > "$1/p.pid"; '
           'while [ ! -e "$1/release" ]; do sleep 0.1; done; exit 3')


class HeatGuardTests(unittest.TestCase):
    def guard(self, directory, zone_type="x86_pkg_temp", celsius=50):
        """A copy of guard.sh that reads one thermal zone of `zone_type` in `directory` instead of the machine's."""
        zone = Path(directory, "zones/thermal_zone0")
        zone.mkdir(parents=True)
        (zone / "type").write_text(zone_type + "\n")
        (zone / "temp").write_text(f"{celsius * 1000}\n")
        text = (SERVER / "guard.sh").read_text()
        self.assertEqual(text.count("/sys/class/thermal/thermal_zone*"), 1)
        copy = Path(directory, "guard.sh")
        copy.write_text(text.replace("/sys/class/thermal/thermal_zone*", f"{directory}/zones/thermal_zone*"))
        return copy, zone / "temp"

    @staticmethod
    def env(**settings):
        env = {k: v for k, v in os.environ.items() if k != "CPU_SENSOR"}
        env.update(CPU_HOT="90", CPU_COOL="85", ACPI_HOT="90", ACPI_COOL="85", **settings)
        return env

    def started(self, directory):
        """The guarded command's two tickers, once both run; skips where the guard has no cgroup of its own."""
        work = Path(directory)
        self.assertTrue(wait_for(lambda: pid_in(work / "s.pid") and pid_in(work / "p.pid"), 30),
                        (work / "guard.err").read_text())
        if "no cgroup of its own" in (work / "guard.err").read_text():
            self.skipTest("no systemd user scope or delegated cgroup v2 subtree on this machine")
        self.assertTrue(wait_for(lambda: growing(work / "s.ticks") and growing(work / "p.ticks"), 10))

    @staticmethod
    def clean(guard, directory):
        if guard.poll() is None:
            guard.terminate()
            try:
                guard.wait(timeout=30)
            except subprocess.TimeoutExpired:
                guard.kill()
                guard.wait()
        for name in ("s.pid", "p.pid"):
            if (pid := pid_in(Path(directory, name))) is not None:
                stop_ours(pid, directory)

    def test_work_started_in_another_session_is_paused_and_stopped_with_the_command(self):
        """AUD-020-FUN017: the guard runs its command in a cgroup of its own, so that a child the command starts in
        another session (setsid) is paused while the CPU is hot, goes on once it is cool and is stopped when the
        command ends, like the command's own child."""
        with TemporaryDirectory() as directory:
            work = Path(directory)
            guard_sh, temp = self.guard(directory)
            with open(work / "guard.err", "w") as err:
                guard = subprocess.Popen(["bash", str(guard_sh), "bash", "-c", COMMAND, TICKER, directory],
                                         env=self.env(), stdout=subprocess.DEVNULL, stderr=err)
            try:
                self.started(directory)
                temp.write_text("99000\n")
                self.assertTrue(wait_for(lambda: not growing(work / "s.ticks"), 15),
                                "the child in another session kept working while the CPU was hot")
                self.assertFalse(growing(work / "p.ticks"), "the command's own child kept working while hot")
                temp.write_text("50000\n")
                self.assertTrue(wait_for(lambda: growing(work / "s.ticks"), 15), "the child did not go on when cool")
                (work / "release").touch()
                self.assertEqual(guard.wait(timeout=60), 3, (work / "guard.err").read_text())
                for name in ("s.pid", "p.pid"):
                    self.assertTrue(wait_for(lambda: not alive(pid_in(work / name)), 10), f"{name} outlived the guard")
            finally:
                self.clean(guard, directory)

    def test_the_command_runs_in_a_child_of_the_callers_cgroup(self):
        """AUD-022-FUN002: where the guard may make a cgroup in its own and move a process into it, the command runs
        in a child of the caller's cgroup, so that the caller's memory limit and freeze hold for it; otherwise it
        says that it uses a scope beside the caller."""
        own = Path("/proc/self/cgroup").read_text().split("::", 1)[-1].strip()
        with TemporaryDirectory() as directory:
            work = Path(directory)
            guard_sh, _ = self.guard(directory)
            with open(work / "guard.err", "w") as err:
                done = subprocess.run(["bash", str(guard_sh), "sh", "-c", 'sed -n "s/^0:://p" /proc/self/cgroup > "$0"',
                                       str(work / "cgroup")], env=self.env(), stdout=subprocess.DEVNULL, stderr=err,
                                      timeout=120)
            told = (work / "guard.err").read_text()
            self.assertEqual(done.returncode, 0, told)
            if "beside its caller" in told or "no cgroup of its own" in told:
                self.skipTest("the caller's cgroup takes no child here: " + told.strip().splitlines()[-1])
            self.assertTrue((work / "cgroup").read_text().strip().startswith(f"{own}/guard."), told)

    def test_stopping_the_guard_stops_work_started_in_another_session(self):
        """AUD-020-FUN017: a guard stopped from outside (TERM) stops its command and what the command started in
        another session."""
        with TemporaryDirectory() as directory:
            work = Path(directory)
            guard_sh, _ = self.guard(directory)
            with open(work / "guard.err", "w") as err:
                guard = subprocess.Popen(["bash", str(guard_sh), "bash", "-c", COMMAND, TICKER, directory],
                                         env=self.env(), stdout=subprocess.DEVNULL, stderr=err)
            try:
                self.started(directory)
                guard.terminate()
                self.assertEqual(guard.wait(timeout=60), -signal.SIGTERM)
                for name in ("s.pid", "p.pid"):
                    self.assertTrue(wait_for(lambda: not alive(pid_in(work / name)), 10),
                                    f"{name} outlived the stopped guard")
            finally:
                self.clean(guard, directory)

    def test_a_machine_without_a_cpu_sensor_the_guard_knows_is_refused_unless_one_is_named(self):
        """AUD-021-FUN008: with only a thermal zone of a type the guard does not read (k10temp) it refuses to run
        the command (exit 2) instead of reading 0 C; with the sensor named in CPU_SENSOR it reads it, names it at
        the start, holds the command back while it is hot and runs it once it is cool."""
        with TemporaryDirectory() as directory:
            guard_sh, temp = self.guard(directory, "k10temp", 99)
            ran = Path(directory, "ran")
            done = subprocess.run(["bash", str(guard_sh), "touch", str(ran)], env=self.env(), capture_output=True,
                                  text=True, timeout=60)
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
            self.assertFalse(ran.exists(), "the command ran without a CPU sensor")
            named = self.env(CPU_SENSOR=str(temp))
            done = subprocess.run(["timeout", "-k", "3", "6", "bash", str(guard_sh), "touch", str(ran)], env=named,
                                  capture_output=True, text=True, timeout=60)
            self.assertNotEqual(done.returncode, 0)
            self.assertFalse(ran.exists(), "the command ran while the named sensor read 99 C")
            self.assertIn(str(temp), done.stderr, "the guard does not name the sensor it reads")
            temp.write_text("50000\n")
            done = subprocess.run(["bash", str(guard_sh), "touch", str(ran)], env=named, capture_output=True,
                                  text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(ran.exists())


class PackageTests(unittest.TestCase):
    STUB = "#!/usr/bin/env bash\necho STUB STAGE RAN\nexit 0\n"

    def package(self, folder):
        """A deployment package of run_stage.sh, provider.sh, a stub stage and stego-core/COMMIT, with its manifest
        and identity as pack.sh writes them; returns the identity."""
        (folder / "stego-core").mkdir(parents=True)
        for name in ("run_stage.sh", "provider.sh"):
            shutil.copyfile(SERVER / name, folder / name)
        (folder / "stub_stage.sh").write_text(self.STUB)
        (folder / "stego-core/COMMIT").write_text("0" * 40 + "\n")
        names = sorted("./" + p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
        manifest = "".join(f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n" for n in names)
        (folder / "PACK-FILES.sha256").write_text(manifest)
        identity = hashlib.sha256(manifest.encode()).hexdigest()
        (folder / "PACK-IDENTITY").write_text(identity + "\n")
        return identity

    @staticmethod
    def stage(folder, name, identity):
        env = {k: v for k, v in os.environ.items() if k not in NO_PROVIDER + ("EXPECTED_PACK_IDENTITY",)}
        env.update(VOLUME=str(folder.parent / f"volume-{name}"))
        if identity is not None:
            env["EXPECTED_PACK_IDENTITY"] = identity
        return subprocess.run(["bash", "run_stage.sh", name, "-", "stub_stage.sh"], cwd=folder, env=env,
                              capture_output=True, text=True, timeout=120)

    def test_an_expected_identity_needs_the_identity_file(self):
        """AUD-020-BLD001 (a): with EXPECTED_PACK_IDENTITY set, a folder without PACK-IDENTITY does not run."""
        with TemporaryDirectory() as directory:
            folder = Path(directory, "pack")
            identity = self.package(folder)
            done = self.stage(folder, "whole", identity)
            self.assertIn("STUB STAGE RAN", done.stdout, "positive control: the verified package did not run")
            (folder / "PACK-IDENTITY").unlink()
            done = self.stage(folder, "no-identity", identity)
            self.assertNotIn("STUB STAGE RAN", done.stdout + done.stderr, "the stage ran without PACK-IDENTITY")
            self.assertEqual(done.returncode, 2)

    def test_a_package_runs_only_with_what_its_manifest_lists(self):
        """AUD-020-BLD001 (b): a verified package with an entry its manifest does not list (an input, a module, a
        link, a folder) does not run; the cargo build folders are allowed, and Python's bytecode caches, which an
        interpreter would read in place of a listed module, are removed before the start."""
        with TemporaryDirectory() as directory:
            folder = Path(directory, "pack")
            identity = self.package(folder)
            (folder / "stego-core/target/release").mkdir(parents=True)
            (folder / "stego-core/target/release/stego-lab").write_bytes(b"built")
            (folder / "__pycache__").mkdir()
            (folder / "__pycache__/source_roster.cpython-314.pyc").write_bytes(b"planted")
            done = self.stage(folder, "built", identity)
            self.assertIn("STUB STAGE RAN", done.stdout, done.stdout + done.stderr)
            self.assertFalse((folder / "__pycache__").exists(), "a bytecode cache stayed in the package")
            extras = {"screen-jmipod.json": lambda p: p.write_text('[{"name": "not-in-the-package"}]'),
                      "torch.py": lambda p: p.write_text('print("PLANTED")\n'),
                      "link.json": lambda p: p.symlink_to(folder / "stub_stage.sh"),
                      "requests": lambda p: (p.mkdir(), (p / "record.json").write_text("{}"))}
            for name, make in extras.items():
                with self.subTest(entry=name):
                    make(folder / name)
                    done = self.stage(folder, f"extra-{name}", identity)
                    self.assertNotIn("STUB STAGE RAN", done.stdout + done.stderr,
                                     f"the stage ran with {name}, which the manifest does not list")
                    self.assertIn(name, done.stdout + done.stderr, "the refusal does not name the entry")
                    path = folder / name
                    if path.is_dir() and not path.is_symlink():
                        shutil.rmtree(path)
                    else:
                        path.unlink()

    def test_the_stage_python_takes_no_module_from_the_package_folder(self):
        """AUD-020-BLD001: the stage scripts start Python isolated (-I), their inline code never puts the package
        folder ahead of the installed packages, and source_roster.py and train.py import torch and timm from the
        installed ones even with a planted torch.py or timm.py beside them. Every server module appends its folder
        after the installed packages, so train.py, whose imports reach jpeglib, SciPy and Pillow through them, takes
        those from the installed packages too (AUD-020-BLD001)."""
        for script in ("cpu_stage.sh", "gpu_stage.sh", "screen_gpu.sh", "confirm_stage.sh", "watch.sh",
                       "run_stage.sh", "pack_results.sh", "provider.sh"):
            text = (SERVER / script).read_text()
            for found in re.finditer(r'(?:\bpython3|/bin/python")[ \t]+(?=[^\s\]|;&)])(\S+)', text):
                with self.subTest(script=script, call=found.group(0)):
                    self.assertIn(found.group(1), ("-I", "--version"), f"{script}: {found.group(0)}")
            self.assertFalse('sys.path.insert(0, ".")' in text, f"{script} puts the package folder first")
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            for path in SERVER.glob("*.py"):
                shutil.copyfile(path, folder / path.name)
            for module in ("torch", "timm"):
                (folder / f"{module}.py").write_text(f'print("PLANTED {module}.py", flush=True)\n')
            env = dict(PATH=PATH, HOME=directory, ALLOW_CPU="1", CUDA_VISIBLE_DEVICES="")
            done = subprocess.run([sys.executable, "-I", str(folder / "source_roster.py"), "--cuda-slots"], env=env,
                                  capture_output=True, text=True, timeout=300)
            self.assertNotIn("PLANTED", done.stdout + done.stderr)
            self.assertEqual(done.stdout.strip(), "cpu", done.stderr)
            code = ("import sys; sys.path.append(sys.argv[1]); import train; "
                    "train.make_model('resnet18', False, False, 2); print('MODEL MADE')")
            done = subprocess.run([sys.executable, "-I", "-c", code, directory], env=env, capture_output=True,
                                  text=True, timeout=300)
            self.assertNotIn("PLANTED", done.stdout + done.stderr)
            self.assertIn("MODEL MADE", done.stdout, done.stderr[-2000:])
            for module in ("jpeglib", "scipy", "PIL"):
                planted = folder / f"{module}.py"
                planted.write_text(f'print("PLANTED {module}.py", flush=True)\nraise ImportError("planted")\n')
                done = subprocess.run([sys.executable, "-I", str(folder / "train.py"), "--help"], env=env,
                                      capture_output=True, text=True, timeout=300)
                planted.unlink()
                with self.subTest(module=module):
                    self.assertNotIn("PLANTED", done.stdout + done.stderr)
                    self.assertIn("usage: train.py", done.stdout, done.stderr[-2000:])


class WorkFolderTests(unittest.TestCase):
    def folder(self, directory):
        work = Path(directory, "volume/real-stego")
        work.mkdir(parents=True)
        (work / "admit-dev.json").write_text("{}\n")
        (work / "dev-seal.json").write_text("{}\n")
        return work

    @staticmethod
    def run_stage_script(script, directory, **settings):
        return subprocess.run(["bash", str(SERVER / script)], env=stage_env(directory, **settings),
                              capture_output=True, text=True, timeout=120)

    def test_a_development_stage_does_not_start_once_the_seal_is_recorded(self):
        """AUD-020-FUN018: the CPU, GPU and network screening stages refuse a work folder whose development
        seal is recorded (VOLUME/RECORDED-dev), as after the test's opening, and delete nothing."""
        for script in ("cpu_stage.sh", "gpu_stage.sh", "screen_gpu.sh"):
            with self.subTest(stage=script), TemporaryDirectory() as directory:
                work = self.folder(directory)
                Path(directory, "volume/RECORDED-dev").write_text("0" * 64 + "\n")
                done = self.run_stage_script(script, directory)
                self.assertEqual(done.returncode, 2)
                self.assertIn("DEVELOPMENT WORK IS CLOSED", done.stderr, done.stderr)
                self.assertTrue((work / "admit-dev.json").exists() and (work / "dev-seal.json").exists())

    def test_every_stage_locks_its_work_folder(self):
        """AUD-020-FUN018: every stage takes the lock of its work folder and stops, saying so, while another stage
        holds it; the pods of one sharded CPU stage and the two halves of a confirmation share it, but a
        development stage never shares it with a confirmation."""
        with TemporaryDirectory() as directory:
            work = self.folder(directory)
            with open(work / ".stage.lock", "a") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                for script in ("cpu_stage.sh", "gpu_stage.sh", "screen_gpu.sh", "confirm_stage.sh"):
                    with self.subTest(stage=script):
                        done = self.run_stage_script(script, directory)
                        self.assertEqual(done.returncode, 2)
                        self.assertIn("IS IN USE", done.stderr, done.stderr)
            # A confirmation half (PART=cpu) holds the folder: the other half gets in; a second CPU half and a
            # CPU shard do not.
            with open(work / ".stage.lock", "a") as stage, \
                    open(work / ".stage-confirmation.confirmation.lock", "a") as kind, \
                    open(work / ".stage-member.confirmation.confirmation.cpu.lock", "a") as member:
                fcntl.flock(stage, fcntl.LOCK_SH)
                fcntl.flock(kind, fcntl.LOCK_SH)
                fcntl.flock(member, fcntl.LOCK_EX)
                done = self.run_stage_script("confirm_stage.sh", directory, PART="gpu")
                self.assertNotIn("IS IN USE", done.stderr)
                self.assertIn("PYTHON_WHEELHOUSE", done.stderr, "the other half did not get past the lock")
                done = self.run_stage_script("confirm_stage.sh", directory, PART="cpu")
                self.assertIn("IS IN USE", done.stderr, "two CPU halves shared the folder")
                done = self.run_stage_script("cpu_stage.sh", directory, SHARD="0/2")
                self.assertIn("IS IN USE", done.stderr, "a development stage shared the folder with a confirmation")
            # Shard 0 of a screening in two shards (of this unpacked tree, which has no PACK-IDENTITY) holds it: its
            # shard 1 gets in; another shard 0 of it, and the pods of another sharded stage, do not.
            with open(work / ".stage.lock", "a") as stage, \
                    open(work / ".stage-development.screen-of-2-unpacked.lock", "a") as kind, \
                    open(work / ".stage-member.development.screen-of-2-unpacked.0.lock", "a") as member:
                fcntl.flock(stage, fcntl.LOCK_SH)
                fcntl.flock(kind, fcntl.LOCK_SH)
                fcntl.flock(member, fcntl.LOCK_EX)
                for settings, shared in ((dict(STAGE="screen", SHARD="1/2"), True), (dict(STAGE="screen", SHARD="0/2"), False),
                                         (dict(STAGE="main", SHARD="1/8"), False), (dict(STAGE="screen", SHARD="1/3"), False)):
                    with self.subTest(**settings):
                        done = self.run_stage_script("cpu_stage.sh", directory, **settings)
                        self.assertEqual("IS IN USE" not in done.stderr, shared, done.stderr[-300:])
            self.assertTrue((work / "admit-dev.json").exists())

    def step4(self):
        """The start of the GPU stage's step 4, up to the analysis: what it deletes, and the checks before."""
        found = re.search(r"\n(# 4\. The development analysis.*?)\nfailed_runs=", (SERVER / "gpu_stage.sh").read_text(),
                          re.S)
        self.assertIsNotNone(found)
        return (f'source "{SERVER}/watch.sh"\nsay() {{ echo "$*"; }}\nfam() {{ :; }}\nFAMILIES=\n'
                f"{found.group(1)}\necho STEP 4 GOES ON\n")

    def test_the_development_analysis_is_kept_once_the_test_is_opened(self):
        """AUD-020-FUN018: a GPU stage that reaches step 4 after the test was opened, or the seal recorded, stops
        before deleting the development analysis and its seal; the check holds the records lock that the
        opening takes, so an opening in progress is waited for."""
        script = self.step4()
        for closed in ("test-opened", "RECORDED-dev", None):
            with self.subTest(closed=closed), TemporaryDirectory() as directory:
                work = self.folder(directory)
                if closed == "test-opened":
                    (work / "test-opened").write_text("0" * 64 + "\n")
                elif closed:
                    Path(directory, "volume/RECORDED-dev").write_text("0" * 64 + "\n")
                done = subprocess.run(["bash", "-c", script], env=stage_env(directory), capture_output=True,
                                      text=True, timeout=60)
                kept = (work / "admit-dev.json").exists() and (work / "dev-seal.json").exists()
                if closed:
                    self.assertTrue(kept, f"the development analysis was deleted after {closed}")
                    self.assertNotIn("STEP 4 GOES ON", done.stdout)
                    self.assertEqual(done.returncode, 2)
                else:
                    self.assertFalse((work / "admit-dev.json").exists(), "positive control: nothing was deleted")
                    self.assertIn("STEP 4 GOES ON", done.stdout, done.stderr)
        with TemporaryDirectory() as directory:
            work = self.folder(directory)
            with open(work / ".records.lock", "a") as opening:
                fcntl.flock(opening, fcntl.LOCK_EX)
                step = subprocess.Popen(["bash", "-c", script], env=stage_env(directory), stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                try:
                    time.sleep(1.5)
                    self.assertTrue((work / "admit-dev.json").exists(), "step 4 deleted while the test was opening")
                    (work / "test-opened").write_text("0" * 64 + "\n")
                    fcntl.flock(opening, fcntl.LOCK_UN)
                    self.assertEqual(step.wait(timeout=60), 2)
                finally:
                    if step.poll() is None:
                        step.kill()
                        step.wait()
            self.assertTrue((work / "admit-dev.json").exists() and (work / "dev-seal.json").exists())


class LeftoverTests(unittest.TestCase):
    def test_nothing_of_an_attempt_outlives_it_and_a_busy_runner_says_so(self):
        """AUD-020-BLD002: a process that a stage leaves in its own group is stopped when the attempt ends, so that
        it keeps no lock; a runner that finds its lock held says so."""
        stub = ('#!/usr/bin/env bash\nexec -a "$LEFTOVER/left" sleep 300 &\necho $! > "$LEFTOVER/left.pid"\n'
                'echo "stub stage: exiting 0"\nexit 0\n')
        with TemporaryDirectory() as directory:
            folder = Path(directory, "pack")
            folder.mkdir()
            for name in ("run_stage.sh", "provider.sh"):
                shutil.copyfile(SERVER / name, folder / name)
            (folder / "stub_stage.sh").write_text(stub)
            env = {k: v for k, v in os.environ.items() if k not in NO_PROVIDER + ("EXPECTED_PACK_IDENTITY",)}
            env.update(VOLUME=str(Path(directory, "volume")), LEFTOVER=directory, WATCH_LEFTOVER_GRACE="1")
            log = Path(directory, "runner.log")

            def runner():
                # The runner's output goes to a file: a leftover would hold a pipe open.
                with open(log, "w") as stream:
                    code = subprocess.run(["bash", "run_stage.sh", "ops", "-", "stub_stage.sh"], cwd=folder, env=env,
                                          stdout=stream, stderr=subprocess.STDOUT, timeout=120).returncode
                return code, log.read_text()
            try:
                code, said = runner()
                self.assertEqual(code, 0, said)
                left = pid_in(Path(directory, "left.pid"))
                self.assertIsNotNone(left)
                self.assertTrue(wait_for(lambda: not alive(left), 10), "a process of the attempt outlived it")
                with open(Path(directory, "volume/status/ops.attempts.lock"), "a") as held:
                    fcntl.flock(held, fcntl.LOCK_EX)
                    code, said = runner()
                self.assertEqual(code, 7)
                self.assertIn("ops.attempts.lock", said, "the busy lock is not reported")
            finally:
                if (left := pid_in(Path(directory, "left.pid"))) is not None:
                    stop_ours(left, directory)

    def test_a_timed_confirmation_step_stops_its_whole_group(self):
        """AUD-020-BLD002: a publication step of the confirmation that outlasts its time is stopped with what it
        started, and so is the pack of the results; no step stops only its first process."""
        text = (SERVER / "confirm_stage.sh").read_text()
        self.assertFalse("--foreground" in text, "a timed step of the confirmation stops only its first process")
        function = re.search(r"\npublication_step\(\) \{\n.*?\n\}\n", text, re.S)
        self.assertIsNotNone(function)
        with TemporaryDirectory() as directory:
            step = Path(directory, "step.sh")
            step.write_text('exec -a "$1/left" sleep 300 &\necho $! > "$1/left.pid"\nwait\n')
            script = (f'source "{SERVER}/watch.sh"\n{function.group(0)}\n'
                      f'publication_step "$1/step.log" 2 bash "$1/step.sh" "$1"\necho "status $?"\n')
            env = dict(stage_env(directory), WATCH_GRACE="1", WATCH_LEFTOVER_GRACE="1")
            log = Path(directory, "step.out")
            try:
                # The output goes to a file: a leftover would hold a pipe open.
                with open(log, "w") as stream:
                    subprocess.run(["bash", "-c", script, "_", directory], env=env, stdout=stream,
                                   stderr=subprocess.STDOUT, timeout=120)
                self.assertIn("status 124", log.read_text())
                left = pid_in(Path(directory, "left.pid"))
                self.assertIsNotNone(left)
                self.assertTrue(wait_for(lambda: not alive(left), 10), "the step's child outlived its time limit")
            finally:
                if (left := pid_in(Path(directory, "left.pid"))) is not None:
                    stop_ours(left, directory)


def wheel(folder, name, version, files):
    """A pure-Python wheel of `files` (path: text) in `folder`; returns its line of a hashed requirements lock."""
    dist = name.replace("-", "_")
    info = f"{dist}-{version}.dist-info"
    contents = {path: text.encode() for path, text in files.items()}
    contents[f"{info}/METADATA"] = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n".encode()
    contents[f"{info}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    record = [f"{path},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}"
              for path, data in contents.items()]
    contents[f"{info}/RECORD"] = ("\n".join(record + [f"{info}/RECORD,,"]) + "\n").encode()
    path = Path(folder, f"{dist}-{version}-py3-none-any.whl")
    with zipfile.ZipFile(path, "w") as archive:
        for member, data in contents.items():
            archive.writestr(member, data)
    return f"{name}=={version} --hash=sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}\n"


class PythonEnvironmentTests(unittest.TestCase):
    def test_repeated_stage_starts_leave_at_most_one_python_environment(self):
        """AUD-020-BLD003: the locked Python environment of a stage goes when the stage ends; one that a killed
        stage left behind goes at the next start, so that repeated starts leave at most one."""
        with TemporaryDirectory() as directory:
            wheels, scratch = Path(directory, "wheels"), Path(directory, "tmp")
            wheels.mkdir()
            scratch.mkdir()
            lock = (wheel(wheels, "probe-pkg", "0.0.1", {"probe_pkg/__init__.py": "VALUE = 1\n"})
                    + wheel(wheels, "fake-pil", "13.0.0", {"PIL/__init__.py": '__version__ = "13.0.0"\n'}))
            (wheels / "requirements.lock").write_text(lock)
            env = dict(PATH=PATH, HOME=directory, LANG="C.UTF-8", TMPDIR=str(scratch), PYTHON_WHEELHOUSE=str(wheels))
            start = 'source "$1/watch.sh" && locked_python && python3 -I -c "import probe_pkg"'
            killed = 'source "$1/watch.sh" && locked_python && kill -KILL $$'
            for number, (script, ends) in enumerate(((start, True), (start, True), (killed, False), (start, True)), 1):
                done = subprocess.run(["bash", "-c", script, "_", str(SERVER)], env=env, capture_output=True,
                                      text=True, timeout=600)
                left = sorted(p.name for p in scratch.glob("stego-python.*"))
                with self.subTest(start=number):
                    if ends:
                        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
                        self.assertEqual(left, [], f"environments left after start {number}")
                    else:
                        self.assertEqual(done.returncode, -signal.SIGKILL)
                        self.assertLessEqual(len(left), 1, left)
            # The image VAST.md pins has pip but no ensurepip (Debian's python3-venv is not installed there).
            python = Path(directory, "bin/python3")
            python.parent.mkdir()
            python.write_text('#!/bin/bash\ncase "$*" in *"import ensurepip"*) exit 1 ;; *"-m venv /"*) exit 1 ;; esac\n'
                              'exec /usr/bin/python3 "$@"\n')
            python.chmod(0o755)
            if subprocess.run(["/usr/bin/python3", "-I", "-m", "pip", "--version"], capture_output=True).returncode == 0:
                done = subprocess.run(["bash", "-c", start, "_", str(SERVER)], capture_output=True, text=True, timeout=600,
                                      env=dict(env, PATH=f"{python.parent}:{PATH}"))
                self.assertEqual(done.returncode, 0, done.stderr[-2000:])


class CensusStopTests(unittest.TestCase):
    def test_the_cpu_stage_stops_after_the_census_when_asked(self):
        """AUD-020-DOC008: with STOP_AFTER_CENSUS=1 the CPU stage stops after the census and the parts check,
        before anything is written on the census, and names what to check: the exclusions by reason, the scene
        groups wider than the hash distance with their sizes and diameters, and the parts."""
        found = re.search(r"\n(# The sizes of the parts.*?)\n# 3\. Stego", (SERVER / "cpu_stage.sh").read_text(), re.S)
        self.assertIsNotNone(found)
        script = f'source "{SERVER}/watch.sh"\nsay() {{ echo "$*"; }}\nSTAGE=main\n{found.group(1)}\necho AFTER THE CENSUS CHECK\n'
        for stop in ("1", None):
            with self.subTest(stop=stop), TemporaryDirectory() as directory:
                package, work = Path(directory, "pack"), Path(directory, "volume/real-stego")
                package.mkdir()
                work.mkdir(parents=True)
                (package / "parts.py").write_text('print(\'{"B cohort (one photo per scene)": {"photos": 4}}\')\n'
                                                  'print("HALF B TOO SMALL for the 1 % threshold")\nraise SystemExit(3)\n')
                for name in ("variants.json", "families.json"):
                    (package / name).write_text("[]\n")
                (work / "census.csv").write_text("path,split,reason\np1,train,\np2,excluded,small\np3,excluded,small\n"
                                                 "p4,excluded,scene-quarantine\np5,test,\n")
                (work / "scenes.json").write_text('{"distance": 8, "groups": [["p1", "p5"], ["p2", "p3", "p4"]], '
                                                  '"diameters": [3, 12], "wide": [1]}')
                env = stage_env(directory, ALLOW_SMALL_B="1", **({"STOP_AFTER_CENSUS": stop} if stop else {}))
                done = subprocess.run(["bash", "-c", script], cwd=package, env=env, capture_output=True, text=True,
                                      timeout=60)
                if stop:
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertNotIn("AFTER THE CENSUS CHECK", done.stdout, "the stage went on after the census")
                    self.assertFalse((work / "variants.json").exists(), "the stage wrote on the census")
                    for named in ("STOPPED AFTER THE CENSUS", "small 2", "scene-quarantine 1",
                                  "3 photos, diameter 12 bits", "parts.log", "HALF B TOO SMALL"):
                        self.assertIn(named, done.stdout, done.stdout)
                else:
                    self.assertIn("AFTER THE CENSUS CHECK", done.stdout, done.stdout + done.stderr)
                    self.assertTrue((work / "variants.json").exists(), "positive control: the stage did not go on")


if __name__ == "__main__":
    from suite import main
    main()
