"""AUD-022 decision probe p07 (AUD-020-FUN015): null_net.py's exit code for errors of its evidence that its
judgement does not classify. Exit 1 is the failed-test code, which gpu_stage.sh reports as
"MODE 2 NULL TEST FAILED (network) ... mode 2 goes no further until the fault is found".
Run: python -IB run_probe.py SERVER_DIR"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SERVER = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SERVER / "rehearsal-kit"))
sys.path.insert(0, str(SERVER))
from test_decision_rules import null_work  # noqa: E402

FAMILY, TWIN = "m2ju-grow1_binary", "nm2ju-grow1_binary-0.02"


def case(label, edit):
    with tempfile.TemporaryDirectory() as work:
        null_work(work, FAMILY, TWIN, 20, 0)
        (Path(work) / "families.json").write_text(json.dumps([dict(name=FAMILY, mode=2, null_twin=TWIN)]))
        edit(Path(work))
        done = subprocess.run([sys.executable, "-IB", str(SERVER / "null_net.py"), "--work", work, "--family", FAMILY],
                              capture_output=True, text=True)
        last = (done.stdout + done.stderr).strip().splitlines()[-1][:150]
        print(f"{label}: exit {done.returncode}; last line: {last}")


def conflicting_rows(work):
    scores = work / "scores" / f"B1-{FAMILY}-null.jsonl"
    first = json.loads(scores.read_text().splitlines()[0])
    with open(scores, "a") as stream:
        stream.write(json.dumps(dict(first, max=0.5)) + "\n")


def receipt_without_stats(work):
    lines = [json.loads(x) for x in (work / "stego.jsonl").read_text().splitlines()]
    lines[1].pop("stats")
    (work / "stego.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))


def census_without_band(work):
    text = (work / "census.csv").read_text().splitlines()
    (work / "census.csv").write_text("\n".join(line.rsplit(",", 1)[0] for line in text) + "\n")


case("control: the evidence as written", lambda work: None)
case("conflicting duplicate score rows", conflicting_rows)
case("a writer receipt without stats", receipt_without_stats)
case("a census without its band column", census_without_band)
case("no families.json", lambda work: (work / "families.json").unlink())
case("scores of another checkpoint (classified)", lambda work: (work / "runs" / f"B1-{FAMILY}-null" / "best.pt").write_bytes(b"other"))
