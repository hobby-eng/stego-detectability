"""Run each library test of stego-next under Miri in its own process with a time and memory limit
(AUD-021, audit-only).

  python3 -I miri_tests.py --manifest Cargo.toml --target-dir DIR [--target TRIPLE] [--timeout S]
                           [--mem SIZE] [--shard K/N] [--only SUBSTRING]... [--logs DIR] --out FILE

The tests are listed with `cargo miri test --lib -- --list` and run one by one with `--exact`, under
MIRIFLAGS as the environment sets it. Each run is a transient systemd user scope with MemoryMax=SIZE
(default 4G; an empty SIZE runs without a scope) and no swap, so that one test cannot exhaust the
machine. FILE gets one line per test: passed, failed with Miri's first error line, timed-out, or
out-of-memory (killed at the memory limit); with --logs, DIR gets the whole output of every test that did not
pass, one file per test. Exit code 1 when a test failed, 0 otherwise; a timed-out
or out-of-memory test is a gap the output names, not a failure."""
import argparse
import collections
import os
import signal
import subprocess
import sys

NIGHTLY = "+nightly-2026-12-06"


def cargo(args, a, timeout=None):
    """Run `cargo miri test --lib` with the common options; return (exit code or None, output)."""
    command = ["cargo", NIGHTLY, "miri", "test", "--locked", "--offline", "--lib", "--manifest-path", a.manifest,
               "--target-dir", a.target_dir, *(["--target", a.target] if a.target else []), "--", *args]
    if a.mem:
        # OOMPolicy=continue: the kernel kills the largest process (Miri or rustc) and cargo reports its signal.
        command = ["systemd-run", "--user", "--scope", "--quiet", "-p", f"MemoryMax={a.mem}", "-p", "MemorySwapMax=0",
                   "-p", "OOMPolicy=continue", *command]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
        return proc.returncode, out
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, _ = proc.communicate()
        return None, out


def first_error(output):
    """Miri's first error or panic line, for the summary."""
    for line in output.splitlines():
        if line.startswith(("error", "thread ")) or "Undefined Behavior" in line:
            return line.strip()[:200]
    return output.strip().splitlines()[-1][:200] if output.strip() else "no output"


def main():
    """List, shard and run the tests; write the summary."""
    ap = argparse.ArgumentParser()
    for name in ("--manifest", "--target-dir", "--out"):
        ap.add_argument(name, required=True)
    ap.add_argument("--target", default="")
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--mem", default="4G")
    ap.add_argument("--shard", default="1/1")
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--logs", default="")
    a = ap.parse_args()
    code, listing = cargo(["--list"], a)
    if code != 0:
        sys.exit(f"listing failed:\n{listing[-3000:]}")
    names = [line[:-len(": test")] for line in listing.splitlines() if line.endswith(": test")]
    names = [n for n in names if not a.only or any(s in n for s in a.only)]
    k, n = map(int, a.shard.split("/"))
    names = names[k - 1::n]
    counts = collections.Counter()
    with open(a.out, "w", encoding="utf-8") as out:
        for name in names:
            code, output = cargo(["--exact", name, "--test-threads=1"], a, a.timeout)
            killed = code == -signal.SIGKILL or "signal: 9, SIGKILL" in output
            outcome = ("timed-out" if code is None else "passed" if code == 0
                       else "out-of-memory" if killed else "failed")
            counts[outcome] += 1
            detail = (first_error(output) if outcome == "failed"
                      else f"killed at MemoryMax={a.mem}" if outcome == "out-of-memory" else "")
            out.write(f"{outcome}\t{name}" + (f"\t{detail}" if detail else "") + "\n")
            out.flush()
            if a.logs and outcome != "passed":
                os.makedirs(a.logs, exist_ok=True)
                with open(os.path.join(a.logs, name.replace("::", "__") + ".log"), "w", encoding="utf-8") as log:
                    log.write(output)
    print(f"{len(names)} tests; " + ", ".join(f"{counts[k]} {k}" for k in ("passed", "failed", "timed-out", "out-of-memory"))
          + f"; see {a.out}")
    sys.exit(1 if counts["failed"] else 0)


if __name__ == "__main__":
    main()
