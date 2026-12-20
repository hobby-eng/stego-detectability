"""AUD-020-FUN016 re-run: the two decisions of the original reproduction (p6_public_reasons.sh), written as
admit.confirmation() writes them at fc245a3 (admit.py:1068-1077: a Mode 2 null-test failure and a Mode 1
power shortfall, each with a winner, admitted None, a note and no steps), published by
final_report.public_summary. The verified-archive gate is replaced by a stub that returns the index fields
public_summary reads (the gate is not under test here)."""
import hashlib
import json
import os
import sys
import tempfile
from unittest import mock

server = sys.argv[1]
sys.path.insert(0, server)
import final_report  # noqa: E402

with tempfile.TemporaryDirectory() as work:
    seal = os.path.join(work, "dev-seal.json")
    with open(seal, "w") as f:
        json.dump(dict(version=3, plan=["cpu|m1ju-keep2|0.01"]), f)
    sealed = hashlib.sha256(open(seal, "rb").read()).hexdigest()
    decisions = {
        # admit.py:1068-1071 (the null gate fails at the confirmation)
        "2|all bands": dict(winner="m2-binary", admitted=None, null_test=dict(passes=False, reason="the classifier separates the twins"),
                            note="null test: the classifier separates the twins; mode 2 is not confirmed"),
        # admit.py:1072-1077 (power not reached on development)
        "1|band 95-96": dict(winner="m1ju-keep2", admitted=None, power=dict(reached=False),
                             note="power target not reached on development: inconclusive"),
        # a confirmed decision of the same run (the plan is not empty)
        "1|all bands": dict(winner="m1ju-keep2", alpha=0.05, proposed="0.01", admitted=None,
                            steps=[dict(load="0.01", status="fail", judges={})]),
    }
    with open(os.path.join(work, "admit-confirm.json"), "w") as f:
        json.dump(dict(stage="confirm", seal=sealed, decisions=decisions, score_receipts={}), f)
    digest = hashlib.sha256(open(os.path.join(work, "admit-confirm.json"), "rb").read()).hexdigest()
    index = dict(seal=sealed, artifacts=[dict(path="admit-confirm.json", sha256=digest)])
    with mock.patch.object(final_report, "require_report_archive", return_value=index):
        final_report.public_summary(work, os.path.join(work, "public.json"), "pack", sealed)
    public = json.load(open(os.path.join(work, "public.json")))
    print(json.dumps(public, indent=1))
    reasons = {k: v["reason"] for k, v in public["decisions"].items()}
    print("reasons:", reasons)
    print("null-test failure and power shortfall distinguishable:", reasons["2|all bands"] != reasons["1|band 95-96"])

# The empty plan: the public summary carries the development record's reasons (seal.empty_plan).
with tempfile.TemporaryDirectory() as work:
    with open(os.path.join(work, "dev-seal.json"), "w") as f:
        json.dump(dict(version=3, plan=[]), f)
    sealed = hashlib.sha256(open(os.path.join(work, "dev-seal.json"), "rb").read()).hexdigest()
    with open(os.path.join(work, "admit-confirm.json"), "w") as f:
        json.dump(dict(stage="confirm", seal=sealed, nothing_to_confirm=True, decisions={}, score_receipts={}), f)
    family = dict(mode=2, proposed="0.02", power=dict(reached=False, worst_projected=0.013, target=0.01), rungs=[])
    with open(os.path.join(work, "admit-dev.json"), "w") as f:
        json.dump(dict(winners={"1": None, "2": "m2-binary"}, families={
            "m2-binary": family,
            "m1ju-a": dict(mode=1, last_passing=None, proposed=None, rungs=[dict(load="0.01", status="fail")])}), f)
    digest = hashlib.sha256(open(os.path.join(work, "admit-confirm.json"), "rb").read()).hexdigest()
    index = dict(seal=sealed, artifacts=[dict(path="admit-confirm.json", sha256=digest)])
    with mock.patch.object(final_report, "require_report_archive", return_value=index):
        final_report.public_summary(work, os.path.join(work, "public.json"), "pack", sealed)
    print("empty plan:", json.dumps(json.load(open(os.path.join(work, "public.json"))), indent=None))
