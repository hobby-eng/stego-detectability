"""AUD-022: do the earlier harnesses, as the fixes left them, still fail on the commits they audited?

  python3 -I docs/audits/harnesses/0.1.0/AUD-022/adapted_checks.py PYTHON

Run from the repository root with PYTHON, the study's environment. For AUD-018 (9e01047), AUD-020
(aa81b0c) and AUD-021 (4c1d0aa) it extracts the audited commit's studies/jpeg into a temporary folder,
adds the harness folder as the current commit holds it, and runs its study_checks.py there with GIT_DIR
pointing at this repository (one AUD-021 check reads the history). Every test must fail there, as each
audit recorded, and each check adapted after the audit must fail on its original assertion (the message
below). Then AUD-021's decision_mutants.sh must find, on 4c1d0aa, both suites passing with every rule
changed (exit 1), as its README states for the reviewed commit.

Prints one line per check and exits 1 when one does not hold, 2 when an extraction fails."""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HARNESSES = "docs/audits/harnesses/0.1.0"
CASES = [
    ("AUD-018", "9e01047010cb0216c95efd1b4c573db5689589aa", 15, {
        "test_added_rung_record_digest_must_resolve_to_a_request":
            "a registered midpoint was accepted with a digest belonging to no development record"}),
    ("AUD-020", "aa81b0c3c6de52f78d38e3a3ab794b3daa22b26f", 16, {
        "test_a_declared_frame_size_is_bounded_before_the_decode": "reached the decoder",
        "test_declared_rungs_carry_no_undeclared_writer_keys": "passed the declaration check"}),
    ("AUD-021", "4c1d0aa18e3dfcdacfb9979638e415b89bb110b9", 20, {
        "test_an_exact_folded_error_of_045_passes_both_null_tests": "not greater than or equal to 0.45",
        "test_scene_groups_do_not_chain_photos_that_are_not_near_identical": "are one scene"}),
]


def extract(commit, paths, into):
    archive = subprocess.run(["git", "archive", commit, *paths], capture_output=True)
    unpacked = subprocess.run(["tar", "-x", "-C", into], input=archive.stdout)
    return archive.returncode == 0 and unpacked.returncode == 0


def failures(log):
    """test name -> the text of its failure reports (FAIL or ERROR), from a verbose unittest log."""
    found, name, kind, lines = {}, None, None, []
    for line in log.splitlines() + ["=" * 70]:
        head = re.match(r"^(FAIL|ERROR): (test\w+) ", line)
        if head or line.startswith("=" * 70) or line.startswith("-" * 70 + "\nRan"):
            if name:
                found.setdefault(name, []).append((kind, "\n".join(lines)))
            name, kind, lines = (head.group(2), head.group(1), []) if head else (None, None, [])
            continue
        if name:
            lines.append(line)
    return found


def main():
    python = sys.argv[1]
    repo = Path.cwd()
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
               GIT_DIR=str(repo / ".git"))
    for name in [k for k in env if k.startswith("REHEARSAL_")]:
        del env[name]
    bad = 0
    with tempfile.TemporaryDirectory(prefix="aud022-adapted-") as top:
        for audit, commit, tests, adapted in CASES:
            tree = Path(top) / audit
            tree.mkdir()
            if not (extract(commit, ["studies/jpeg"], tree) and extract("HEAD", [f"{HARNESSES}/{audit}"], tree)):
                print(f"cannot extract {audit} or {commit[:7]}")
                return 2
            done = subprocess.run([python, "-IB", f"{HARNESSES}/{audit}/study_checks.py", "-v"], cwd=tree, env=env,
                                  capture_output=True, text=True)
            log = done.stdout + done.stderr
            ran = re.search(r"^Ran (\d+) tests?", log, re.M)
            found = failures(log)
            failed = {n for n, reports in found.items() if any(k == "FAIL" for k, _ in reports)}
            errored = {n for n, reports in found.items() if all(k == "ERROR" for k, _ in reports)}
            ok = ran and int(ran.group(1)) == tests and len(failed) == tests and not errored
            print(f"{'ok  ' if ok else 'BAD '} {audit} on {commit[:7]}: {ran.group(1) if ran else 'no'} tests, "
                  f"{len(failed)} failing, {len(errored)} only erroring (expected all {tests} failing)")
            bad |= not ok
            for test, message in adapted.items():
                texts = " ".join(t for k, t in found.get(test, []) if k == "FAIL")
                held = message in texts
                print(f"{'ok  ' if held else 'BAD '} {audit} adapted {test} fails on its original assertion")
                bad |= not held
        mutants = subprocess.run(["bash", f"{HARNESSES}/AUD-021/decision_mutants.sh", python], cwd=Path(top) / "AUD-021",
                                 env=dict(env, TMPDIR=top), capture_output=True, text=True)
        held = mutants.returncode == 1
        last = [line for line in mutants.stdout.splitlines() if line.strip()][-1:] or ["no output"]
        print(f"{'ok  ' if held else 'BAD '} AUD-021 decision_mutants.sh on 4c1d0aa exits {mutants.returncode} "
              f"(README: 1, both suites pass with every rule changed): {last[0]}")
        bad |= not held
    return bad


if __name__ == "__main__":
    sys.exit(main())
