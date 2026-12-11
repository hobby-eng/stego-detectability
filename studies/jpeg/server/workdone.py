"""Proof of useful work for the stage scripts' watchdog (watch.sh, supervised; AUD-006-BLD001/BLD002).

A long step calls tick() each time it finishes a unit of work: a photo, a batch of training steps, an
ensemble, a downloaded file. tick() rewrites the file the environment names in PROGRESS_FILE, whole, with
the count, the total when known, what the unit is and the time. The watchdog stops a step whose file has
not been rewritten for its idle limit, whatever the step prints: a log that keeps growing is no proof of
work. Without PROGRESS_FILE, tick() does nothing.
"""
import json
import os
import time


def tick(done, total=None, what=""):
    path = os.environ.get("PROGRESS_FILE")
    if not path:
        return
    part = f"{path}.part.{os.getpid()}"
    try:
        with open(part, "w") as f:
            json.dump(dict(done=done, total=total, what=what, at=round(time.time(), 1), pid=os.getpid()), f)
        os.replace(part, path)
    except OSError:
        pass  # a full disk or a gone folder: the watchdog sees no tick and acts on that
