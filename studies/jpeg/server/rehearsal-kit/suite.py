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


def said(done, limit=1500):
    """What a finished program ended with, for a failure's message: its exit code and the end of its standard
    error as visible text."""
    text = done.stderr if isinstance(done.stderr, str) else (done.stderr or b"").decode(errors="replace")
    text = "".join(c if c.isprintable() or c == "\n" else repr(c)[1:-1] for c in text.strip()[-limit:])
    return f"exit {done.returncode}, standard error: {text or 'empty'}"


def run_server(script, *args, code=None):
    """Run a server program with resource warnings on; fail on an unclosed file in it and, when `code` is given,
    on another exit code, naming the program and what it said (AUD-023-ARC005). A test that expects a refusal
    gives its code or checks the result itself."""
    done = subprocess.run([sys.executable, "-I", "-W", "always::ResourceWarning", SERVER / script, *map(str, args)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if "ResourceWarning" in done.stderr:
        raise AssertionError(f"{script} left a file open:\n{done.stderr[-2000:]}")
    if code is not None and done.returncode != code:
        raise AssertionError(f"{script}: expected exit {code}, got {said(done)}")
    return done


def screening_summary(mode1=("grow1", "hfz8"), jmipod="grow1", mode2="grow1,coder=binary", passes=(True, True)):
    """A screening summary as screen.py writes it, whose finalists follow from its own rows under the rule
    of section 4.4 (screen_rule.rank): `mode1` the two Mode 1 J-UNIWARD finalists in order (a σ variant
    as "BASE,sigma=E"), `jmipod` the J-MiPOD finalist's profile, `mode2` the Mode 2 finalist or None,
    `passes` its null tests at 0.02 and 0.05. Other candidates score lower."""
    sys.path.insert(0, str(SERVER))
    from screen_rule import rank

    rows = []

    def add(model, mode, profile, pe, **extra):
        for load in (0.02, 0.05, 0.1, 0.2):
            rows.append(dict(name=f"{model}-{profile}-{load}", model=model, mode=mode, profile=profile, load=load,
                             map=dict(pe=pe), shift_rms=0.1, **extra))
    for pe, profile in zip((0.45, 0.43), mode1):
        base, _, sigma = profile.partition(",sigma=")
        add("juniward", 1, profile, pe, **(dict(sigma_of=base, sigma=int(sigma)) if sigma else {}))
    for profile in ("frozen1", "keep2", "full"):
        if profile not in mode1:
            add("juniward", 1, profile, 0.30)
    add("jmipod", 1, jmipod, 0.40)
    add("jmipod", 1, "shrink1", 0.20)
    nulls = []
    if mode2:
        add("juniward", 2, mode2, 0.42)
        add("juniward", 2, "grow1,coder=binary,loop=8" if mode2 != "grow1,coder=binary,loop=8" else "grow1,coder=binary", 0.30)
        nulls = [dict(profile=mode2, load=load, passes=ok) for load, ok in zip((0.02, 0.05), passes)]
    summary = dict(rows=rows, null_test=nulls)
    rank(summary, None)
    return summary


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
