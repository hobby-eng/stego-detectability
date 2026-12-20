"""parts.eligibility: the part an excluded photo's device belongs to. A Photography Blog device (test only:
train_ok false) whose only photo the census excluded as small has no primary test photo left; the census held
the device out for the test (census.py computes test_only before the small check). Usage: probe.py SERVER"""
import sys
sys.path.insert(0, sys.argv[1])
from census import held_out  # noqa: E402
from parts import eligibility  # noqa: E402

device = next(f"model:camera {k}" for k in range(100) if not held_out(f"model:camera {k}"))
rows = [dict(path="pb/a.jpg", split="excluded", reason="small", device=device, scene="", band="95-96", group="primary",
             set="camera-originals-500", train_ok="False")]
print(device, "held_out:", held_out(device))
print(eligibility(rows)["exclusions"])
