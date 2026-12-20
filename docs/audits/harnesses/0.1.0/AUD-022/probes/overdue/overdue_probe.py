"""CORE-56 probe of jmipod_compare.end_overdue as supervise() calls it: before polling the jobs.
A case that exits 0 before its limit, seen by the supervisor's next pass (every 5 s) after the
limit, is ended as overdue and recorded as failed."""
import subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])  # the validation folder of the crate under test
import jmipod_compare as c
limit = 2.0
with tempfile.TemporaryDirectory() as folder:
    log = (Path(folder) / "case.log").open("w")
    job = subprocess.Popen([sys.executable, "-c", "pass"], stdout=log, stderr=log, start_new_session=True)
    started = {7: time.monotonic()}
    job.wait()
    finished = time.monotonic() - started[7]
    time.sleep(limit + 0.5 - finished)  # the supervisor's next pass comes after the limit
    active = [(7, job, 0, log)]
    now = time.monotonic()
    overdue = c.end_overdue(active, started, now, limit)
    print(f"job exited {job.returncode} after {finished:.3f} s (limit {limit} s); "
          f"the supervisor's pass at {now - started[7]:.3f} s: end_overdue -> {overdue}; "
          f"supervise() records {overdue} as failed: 'exceeded {limit} s'")
