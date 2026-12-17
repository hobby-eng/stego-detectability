"""Recovery and process-cleanup checks using synthetic data only."""

import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import numpy as np
import jmipod_compare as comparison


class IdentityTests(unittest.TestCase):
    def test_the_campaign_identity_covers_every_source_of_the_probe(self):
        identity = comparison.source_identity()
        for source in ("examples/jmipod_probe.rs", "examples/support/fixture.rs", "src/model.rs"):
            self.assertIn(source, identity)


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
