"""AUD-022 decision probe p10 (AUD-020-FUN008): which training records does the seal compare with the census's
partition? A learning-curve run (not a planned model) trained with REHEARSAL_VAL_DEVICES while the census
recorded no override; the seal is built with and without that run being a planned model.
Run: python -IB run_probe.py SERVER_DIR"""
import hashlib
import json
from pathlib import Path
import sys
import tempfile

SERVER = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SERVER))
import seal  # noqa: E402

with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    for name, text in (("families.json", "[]"), ("variants.json", "[]"), ("census.csv", "path\n"),
                       ("scenes.json", '{"groups": []}'), ("stego.jsonl", ""), ("census-partition.json", "{}")):
        (work / name).write_text(text)
    run = work / "runs" / "B1-m1ju-full-5000-0.05"
    run.mkdir(parents=True)
    for name in seal.TRAINING_FILES:
        (run / name).write_bytes(b"x" if name != "results.json" else json.dumps(dict(
            stopped="converged", plateau_reached=True, partition={"REHEARSAL_VAL_DEVICES": "camera-12"})).encode())
    (run / "checkpoints.sha256").write_text("".join(f"{hashlib.sha256((run / n).read_bytes()).hexdigest()}  {n}\n"
                                                    for n in seal.TRAINING_FILES))
    dev = dict(analysis_seed=20261112, analysis_inputs=seal.development_inputs(str(work)), winners={}, families={},
               band_results={}, margin=dict(gain=0.0, decide_20000=False))
    (work / "admit-dev.json").write_text(json.dumps(dev))
    try:
        built = seal.build(str(work))
        print("curve run with another partition, not a planned model: seal built;",
              "its results.json in the seal's files:", "runs/B1-m1ju-full-5000-0.05/results.json" in built["files"])
    except ValueError as error:
        print("refused:", error)
