"""What the regression modules share: the refusal of partition overrides, server programs run with
resource warnings on, and a runner that fails on any file left open (AUD-017-ARC001)."""
import gc
import os
from pathlib import Path
import subprocess
import sys
import unittest
import warnings

SERVER = Path(__file__).resolve().parent.parent


def refuse_overrides():
    """The REHEARSAL_* overrides change the partition and the list sizes, so that a test could pass on
    a rule it does not exercise; the AUD-017 harness refuses them the same way."""
    overrides = sorted(key for key in os.environ if key.startswith("REHEARSAL_"))
    if overrides:
        raise RuntimeError(f"unset {', '.join(overrides)} before running the regressions")


def collect():
    """A file held in a reference cycle closes only when the garbage is collected: collect it while the
    runner's warning filters still show the warning, so that main() counts it."""
    gc.collect()


def run_server(script, *args):
    """Run a server program with resource warnings on; fail on an unclosed file in it."""
    done = subprocess.run([sys.executable, "-I", "-W", "always::ResourceWarning", SERVER / script, *map(str, args)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if "ResourceWarning" in done.stderr:
        raise AssertionError(f"{script} left a file open:\n{done.stderr[-2000:]}")
    return done


def main():
    """unittest.main, failing the run on any file left open. Such a file is reported from a finalizer,
    which no test sees: as a warning (the runner shows each once) or, under -W error::ResourceWarning,
    as an unraisable exception. Both are counted."""
    reports = []
    show_warning, unraisable_hook = warnings.showwarning, sys.unraisablehook

    def note_warning(message, category, *args, **kwargs):
        if issubclass(category, ResourceWarning):
            reports.append(str(message))
        show_warning(message, category, *args, **kwargs)

    def note_unraisable(event):
        reports.append(repr(event.exc_value))
        unraisable_hook(event)
    warnings.showwarning, sys.unraisablehook = note_warning, note_unraisable
    outcome = unittest.main(module="__main__", exit=False).result
    gc.collect()
    if reports:
        print(f"{len(reports)} unclosed files or failing finalizers reported", file=sys.stderr)
    sys.exit(0 if outcome.wasSuccessful() and not reports else 1)
