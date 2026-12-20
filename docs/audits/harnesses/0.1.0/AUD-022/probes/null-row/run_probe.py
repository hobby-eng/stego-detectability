"""AUD-022 decision probe p12: a screening summary whose Mode 2 finalist's null test could not be computed at one
load (screen.null_test writes the row without "classifier" and "passes" when the pairs or devices are too few:
fewer than 95 % of the eligible photos paired, fewer than 30 devices, or a fold too small). Section 8.4: such a
Mode 2 profile has no passing null test and goes no further; Mode 1 is not concerned.
Declares the Mode 1 finalists, J-MiPOD and standard J-UNIWARD from that summary with main_variants.py.
Run: python -IB run_probe.py SERVER_DIR"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

SERVER = Path(sys.argv[1]).resolve()
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(SERVER))
from main_variants import screened_finalists  # noqa: E402

summary = json.loads((HERE / "summary.json").read_text())
try:
    print("screened_finalists:", sorted(screened_finalists(json.loads(json.dumps(summary)))))
except ValueError as error:
    print("screened_finalists: refused:", error)
with tempfile.TemporaryDirectory() as directory:
    out = Path(directory)
    (out / "summary.json").write_text(json.dumps(summary))
    paths = ("--variants", out / "variants.json", "--families", out / "families.json", "--screening", out / "summary.json")
    done = subprocess.run([sys.executable, "-IB", str(SERVER / "main_variants.py"), "--finalist", "juniward|grow1",
                           "--finalist", "juniward|hfz8", "--finalist", "jmipod|grow1", *map(str, paths)],
                          capture_output=True, text=True)
    print(f"main_variants.py (Mode 1, J-MiPOD, standard): exit {done.returncode}; "
          f"{(done.stdout + done.stderr).strip().splitlines()[-1][:200]}")
