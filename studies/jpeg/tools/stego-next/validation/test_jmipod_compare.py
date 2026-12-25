"""Recovery and process-cleanup checks using synthetic data only."""

import io
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

import numpy as np
import jmipod_compare as comparison


class IdentityTests(unittest.TestCase):
    """The campaign's identity follows the probe's dep-info file (synthetic files)."""

    def setUp(self):
        scratch = comparison.ROOT / "target/jmipod-checkpoint-tests"
        scratch.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.sources = ["src/lib.rs", "src/jmipod/probability.rs",
                        "examples/jmipod_probe.rs", "examples/support/two words.rs"]
        for name in self.sources + list(comparison.CAMPAIGN_FILES):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"synthetic {name}\n")
        self.probe = self.root / "target/release/examples/jmipod_probe"
        self.probe.parent.mkdir(parents=True)
        self.probe.write_bytes(b"synthetic probe")
        self.write_dep_info(self.sources)

    def write_dep_info(self, names):
        escaped = [str(self.root / name).replace(" ", "\\ ") for name in names]
        self.probe.with_name("jmipod_probe.d").write_text(
            f"{self.probe}: {' '.join(escaped)}\n")

    def test_the_identity_lists_every_source_of_the_dep_info(self):
        identity = comparison.source_identity(self.probe, self.root)
        for name in self.sources + list(comparison.CAMPAIGN_FILES):
            self.assertEqual(identity[name], comparison.sha256(self.root / name))
        self.assertEqual(
            set(identity), set(self.sources) | set(comparison.CAMPAIGN_FILES))

    def test_a_source_outside_the_tree_or_another_binary_is_refused(self):
        self.write_dep_info(self.sources + ["../outside.rs"])
        with self.assertRaisesRegex(ValueError, "outside"):
            comparison.source_identity(self.probe, self.root)
        self.probe.with_name("jmipod_probe.d").write_text(
            f"{self.root / 'other'}: {self.root / 'src/lib.rs'}\n")
        with self.assertRaisesRegex(ValueError, "another binary"):
            comparison.dep_info_sources(self.probe, self.root)

    def test_an_unrebuilt_edit_is_refused(self):
        now = time.time()
        os.utime(self.probe, (now, now))
        comparison.check_probe(self.probe, self.root)
        # An edit of a library source after the last build of the probe.
        edited = self.root / "src/jmipod/probability.rs"
        os.utime(edited, (now + 10, now + 10))
        with self.assertRaisesRegex(ValueError, "older than src/jmipod/probability.rs"):
            comparison.check_probe(self.probe, self.root)
        os.utime(self.probe, (now + 20, now + 20))
        comparison.check_probe(self.probe, self.root)

    def test_a_resumed_campaign_compares_its_sources_both_ways(self):
        previous = comparison.source_identity(self.probe, self.root)
        script = "validation/jmipod_compare.py"
        comparison.compare_sources(previous, dict(previous), script)
        added = dict(previous, **{"src/new.rs": "0" * 64})
        with self.assertRaisesRegex(ValueError, r"added \['src/new.rs'\]"):
            comparison.compare_sources(previous, added, script)
        removed = dict(previous)
        del removed["src/lib.rs"]
        with self.assertRaisesRegex(ValueError, r"removed \['src/lib.rs'\]"):
            comparison.compare_sources(previous, removed, script)
        changed = dict(previous, **{"src/lib.rs": "0" * 64})
        with self.assertRaisesRegex(ValueError, "numerical source changed: src/lib.rs"):
            comparison.compare_sources(previous, changed, script)
        with_script = dict(previous, **{script: "1" * 64})
        comparison.compare_sources(with_script, dict(with_script, **{script: "2" * 64}), script)


class LimitTests(unittest.TestCase):
    """A case past its attempt or time limit ends as a recorded failure."""

    def test_cases_past_their_attempts_are_not_started_again(self):
        attempts = {1: 1, 2: 3, 3: 2}
        self.assertEqual(comparison.requeue_or_fail([1, 2, 3], attempts, 3), ([1, 3], [2]))
        self.assertEqual(comparison.requeue_or_fail([4], {}, 1), ([4], []))

    def test_an_overdue_case_is_stopped_and_reported(self):
        scratch = comparison.ROOT / "target/jmipod-checkpoint-tests"
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            logs = [(Path(folder) / f"{i}.log").open("w") for i in range(2)]
            jobs = [subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"],
                                     stdout=log, stderr=log, start_new_session=True)
                    for log in logs]
            active = [(4, jobs[0], 0, logs[0]), (5, jobs[1], 0, logs[1])]
            try:
                started = {4: 0.0, 5: 95.0}
                self.assertEqual(comparison.end_overdue(active, started, 100.0, 10), [4])
                self.assertEqual([item[0] for item in active], [5])
                self.assertIsNotNone(jobs[0].poll())
                self.assertTrue(logs[0].closed)
                self.assertIsNone(jobs[1].poll())
                self.assertEqual(comparison.end_overdue(active, started, 100.0, 10), [])
            finally:
                comparison.stop_jobs(active)

    def test_a_case_that_exited_within_its_limit_is_not_overdue(self):
        scratch = comparison.ROOT / "target/jmipod-checkpoint-tests"
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as folder:
            log = (Path(folder) / "7.log").open("w")
            job = subprocess.Popen([sys.executable, "-c", "pass"], stdout=log, stderr=log,
                                   start_new_session=True)
            job.wait()
            active = [(7, job, 0, log)]
            try:
                # The pass comes long after the limit, but the job ended before it.
                self.assertEqual(comparison.end_overdue(active, {7: 0.0}, 100.0, 10), [])
                self.assertEqual([item[0] for item in active], [7])
            finally:
                comparison.stop_jobs(active)


class SupervisorTests(unittest.TestCase):
    """What the supervisor records about cases that end or are stopped (AUD-023-FUN010, FUN011)."""

    def setUp(self):
        scratch = comparison.ROOT / "target/jmipod-checkpoint-tests"
        scratch.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def supervise(self, worker, samples, cancelled, cases=(0, 1), ends=False):
        """supervise() over `cases` with `worker` as every case's program and the memory samples of
        `samples` in turn (one before the first pass, then one a pass, the last one repeated); with
        `ends`, each pass waits for the case it started. Its status and the progress it leaves."""
        args = SimpleNamespace(cases=list(cases), output=self.folder, jobs=1, attempts=1,
                               case_seconds=60, resume=False, manifest=self.folder / "m.json",
                               manifest_sha256="0", probe=self.folder / "probe")
        manifest = {"cases": [{"width": 8, "height": 8}] * 2, "public_root": "."}
        popen, left, jobs = subprocess.Popen, list(samples), []

        def start(_command, **options):
            jobs.append(popen([sys.executable, "-c", worker], **options))
            return jobs[-1]

        def sleep(_seconds):
            if ends and jobs:
                jobs[-1].wait(timeout=60)
            time.sleep(0.05)

        def memory():
            return dict(MemTotal=10**12, MemAvailable=left.pop(0) if len(left) > 1 else left[0],
                        SwapBytes=0, MemoryFullAvg10=0.0)
        clock = SimpleNamespace(monotonic=time.monotonic, time=time.time, sleep=sleep)
        with mock.patch.object(comparison, "prepare_campaign", return_value={}), \
                mock.patch.object(comparison, "source_identity", return_value={}), \
                mock.patch.object(comparison, "check_probe"), \
                mock.patch.object(comparison, "memory", memory), \
                mock.patch.object(comparison, "time", clock), \
                mock.patch.object(comparison, "RATES", ()), \
                mock.patch.object(comparison.subprocess, "Popen", start), \
                mock.patch("sys.stdout", io.StringIO()):
            status = comparison.supervise(args, manifest, cancelled)
        return status, json.loads((self.folder / "progress.json").read_text())

    def test_a_case_that_ended_before_a_low_memory_sample_keeps_its_result(self):
        for code, field in ((0, "completed"), (3, "failed")):
            with self.subTest(code=code):
                _, progress = self.supervise(f"raise SystemExit({code})", [10**12, 10**12, 1, 10**12],
                                             [None], cases=[0], ends=True)
                self.assertEqual(progress[field], [0])
                self.assertEqual(progress["failure_reasons"], {} if code == 0 else {"0": "exit 3"})
                self.assertEqual((progress["active"], progress["pending"]), ([], []))

    def test_a_running_case_is_stopped_for_memory_and_named(self):
        _, progress = self.supervise("import time; time.sleep(60)", [10**12, 10**12, 1, 10**12],
                                     [None], cases=[0])
        self.assertEqual(progress["failed"], [0])
        self.assertIn("stopped for memory", progress["failure_reasons"]["0"])

    def test_the_last_progress_of_a_cancelled_run_names_no_running_case(self):
        class Cancelled(list):
            """[None] that becomes SIGTERM after so many looks: a pass that starts a case takes three."""
            def __init__(self, looks):
                super().__init__([None])
                self.left = looks

            def __getitem__(self, index):
                self.left -= 1
                return signal.SIGTERM if self.left < 0 else None
        for worker, looks, ends, completed, pending in (
                ("import time; time.sleep(60)", 4, False, [], [0, 1]),
                ("pass", 3, True, [0], [1])):  # it ended after the last pass that looked
            with self.subTest(completed=completed):
                status, progress = self.supervise(worker, [10**12], Cancelled(looks), ends=ends)
                self.assertEqual(status, 128 + signal.SIGTERM)
                self.assertEqual((progress["active"], progress["pending"], progress["completed"], progress["failed"]),
                                 ([], pending, completed, []))


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        scratch = comparison.ROOT / "target/jmipod-checkpoint-tests"
        scratch.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)

    def test_synced_json_replaces_the_previous_complete_document(self):
        path = self.folder / "result.json"
        comparison.write_json(path, {"generation": 1})
        comparison.write_json(path, {"generation": 2})
        self.assertEqual(json.loads(path.read_text()), {"generation": 2})
        self.assertFalse(path.with_name("result.json.pending").exists())

    def test_a_refused_sync_preserves_the_previous_document(self):
        path = self.folder / "result.json"
        comparison.write_json(path, {"generation": 1})
        # Fault: the filesystem refuses syncing the newly written file.
        with mock.patch.object(comparison.os, "fsync",
                               side_effect=OSError("sync refused")):
            with self.assertRaises(OSError):
                comparison.write_json(path, {"generation": 2})
        self.assertEqual(json.loads(path.read_text()), {"generation": 1})

    def test_truncated_and_unbound_fisher_caches_are_refused(self):
        path = self.folder / "fi.npy"
        values = np.arange(1, 129, dtype=np.float64).reshape(1, 2, 8, 8)
        context = {"fixture": "public synthetic fixture"}
        comparison.save_information(path, values, context)
        loaded = comparison.load_information(path, context, values.shape)
        np.testing.assert_array_equal(loaded, values)
        self.assertIsNone(comparison.load_information(
            path, {"fixture": "different input"}, values.shape,
        ))
        self.assertIsNone(comparison.load_information(
            path, context, (2, 1, 8, 8),
        ))
        path.write_bytes(path.read_bytes()[:32])
        self.assertIsNone(comparison.load_information(
            path, context, values.shape,
        ))
        np.save(path, values)
        path.with_suffix(".meta.json").unlink()
        self.assertIsNone(comparison.load_information(
            path, context, values.shape,
        ))

    def test_invalid_fisher_values_do_not_become_valid_cache_entries(self):
        shape = (1, 1, 8, 8)
        for value in [0.0, -1.0, float("inf"), float("nan")]:
            array = np.full(shape, value, dtype=np.float64)
            self.assertFalse(comparison.valid_information(array, shape))
        self.assertFalse(comparison.valid_information(
            np.ones(shape, dtype=np.float32), shape,
        ))

    def legacy_row(self):
        path = self.folder / "result-0.05.json"
        context = {
            "calculation_contract": comparison.LEGACY_CALCULATION,
            "rate": 0.05, "payload_bits": 2.5, "positions": 64,
        }
        row = {"rate_bpnzac": 0.05, "payload_bits": 2.5,
               "rust": {"positions": 64}, "passes": True}
        comparison.write_json(path, row)
        return path, row, context, comparison.sha256(path)

    def test_only_reviewed_legacy_digests_can_be_migrated(self):
        path, row, context, digest = self.legacy_row()
        self.assertIsNone(comparison.load_result(path, context))
        self.assertIsNone(comparison.load_result(path, context, "0" * 64))
        changed = dict(context, calculation_contract="0" * 64)
        self.assertIsNone(comparison.load_result(path, changed, digest))
        self.assertEqual(comparison.load_result(path, context, digest), row)
        self.assertEqual(comparison.load_result(path, context), row)
        comparison.write_json(path, dict(row, payload_bits=3.0))
        self.assertIsNone(comparison.load_result(path, context))

    def test_migration_propagates_a_sync_refusal(self):
        path, _row, context, digest = self.legacy_row()
        # Fault: storage fails while publishing the recovery binding.
        with mock.patch.object(comparison.os, "fsync",
                               side_effect=OSError("sync refused")):
            with self.assertRaises(OSError):
                comparison.load_result(path, context, digest)

    def test_group_cleanup_stops_an_orphaned_grandchild(self):
        pid_path = self.folder / "child.pid"
        log = (self.folder / "process.log").open("w")
        code = (
            "import subprocess,sys,time;from pathlib import Path;"
            "p=subprocess.Popen([sys.executable,'-c',"
            "'import time;time.sleep(30)']);"
            "Path(sys.argv[1]).write_text(str(p.pid));time.sleep(30)"
        )
        job = subprocess.Popen(
            [sys.executable, "-c", code, str(pid_path)],
            stdout=log, stderr=log, start_new_session=True,
        )
        child = None
        try:
            deadline = time.monotonic() + 5
            while not pid_path.exists():
                if time.monotonic() >= deadline:
                    self.fail("test child did not start")
                time.sleep(0.01)
            child = int(pid_path.read_text())
            job.terminate()
            job.wait(timeout=2)
            self.assertTrue(self.running(child))
        finally:
            comparison.stop_jobs([(0, job, 0, log)])
        self.assertIsNotNone(child)
        self.assertFalse(self.running(child))
        self.assertTrue(log.closed)
        self.assertIsNotNone(job.poll())

    def test_new_directory_sync_failures_are_not_silenced(self):
        path = self.folder / "new" / "nested"
        comparison.durable_directory(path)
        self.assertTrue(path.is_dir())
        # Fault: storage refuses persisting a newly created directory entry.
        with mock.patch.object(comparison.os, "fsync",
                               side_effect=OSError("sync refused")):
            with self.assertRaises(OSError):
                comparison.durable_directory(self.folder / "refused")

    def test_sigterm_before_ownership_registration_still_cleans_the_worker(self):
        pid_path = self.folder / "detached.pid"
        code = """
import subprocess,sys,time
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import jmipod_compare as comparison
active=[]
with comparison.supervisor_signals() as cancelled:
    try:
        log=open('/dev/null','w')
        job=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)'],
                             stdout=log,stderr=log,start_new_session=True)
        Path(sys.argv[2]).write_text(str(job.pid))
        while cancelled[0] is None:
            time.sleep(.01)
        active.append((0,job,0,log))
    finally:
        comparison.stop_jobs(active)
    result=128+cancelled[0]
raise SystemExit(result)
"""
        log = (self.folder / "supervisor.log").open("w")
        parent = subprocess.Popen(
            [sys.executable, "-I", "-c", code,
             str(comparison.ROOT / "validation"), str(pid_path)],
            stdout=log, stderr=log, start_new_session=True,
        )
        child = None
        try:
            deadline = time.monotonic() + 5
            while not pid_path.exists():
                if time.monotonic() >= deadline:
                    self.fail("test supervisor did not start")
                time.sleep(0.01)
            child = int(pid_path.read_text())
            parent.terminate()
            self.assertEqual(parent.wait(timeout=3), 128 + signal.SIGTERM)
            self.assertFalse(self.running(child))
        finally:
            if child is not None:
                try:
                    os.killpg(child, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            comparison.stop_jobs([(0, parent, 0, log)])

    @staticmethod
    def running(pid):
        try:
            text = Path(f"/proc/{pid}/stat").read_text()
        except FileNotFoundError:
            return False
        return text[text.rfind(")") + 2:].split()[0] != "Z"


if __name__ == "__main__":
    unittest.main()
