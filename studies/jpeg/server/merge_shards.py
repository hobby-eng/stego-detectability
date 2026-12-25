"""Joins the per-shard logs of make_stego.py --shard into stego.jsonl and capacity.jsonl.

Run on one pod after every shard has finished. The joint file is rebuilt as the union of itself and
every shard log, so that a rerun adds what is new; a shard record equal to one the writer retired from
the joint file (its .incomplete.jsonl) stays out. Repeated records must identify the same outcome and
saved bytes.
  python3 -I merge_shards.py --work /workspace/real-stego
"""
import argparse
import glob
import json
import os
import re
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from logs import jsonl_records  # noqa: E402


def writer_identity(row):
    # Wall time belongs to an attempt, while every other recorded value describes its outcome.
    identity = {field: value for field, value in row.items() if field != "seconds"}
    if isinstance(identity.get("stats"), dict):
        identity["stats"] = {field: value for field, value in identity["stats"].items() if field != "seconds"}
    return identity


def capacity_outcome(row):
    return row.get("capacity"), row.get("error")


# What identifies a record of each log, and what two records of one key must agree on. import_share.py
# compares by the same rules (AUD-023-API005). The current writer logs no capacity records: that log
# comes from an earlier writer.
LOGS = {"capacity": (lambda r: r.get("path"), capacity_outcome),
        "stego": (lambda r: (r.get("path"), r.get("variant")), writer_identity)}


def merge(work, name):
    key, outcome = LOGS[name]
    joint = os.path.join(work, f"{name}.jsonl")
    pattern = re.compile(rf"{re.escape(name)}-shard-\d+[.]jsonl")
    shard_logs = glob.glob(os.path.join(work, f"{name}-shard-*.jsonl"))
    sources = [joint] + sorted(path for path in shard_logs if pattern.fullmatch(os.path.basename(path)))
    # A result the writer retired from the joint log (its files were incomplete: make_stego.py moves it
    # to .incomplete.jsonl) stays retired: a share's log must not bring it back, so that a rerun writes
    # the job again (AUD-017-FUN001).
    retired = {(key(r), json.dumps(outcome(r), sort_keys=True))
               for r, _ in jsonl_records(joint + ".incomplete.jsonl")}
    records, conflicts = {}, []
    for path in sources:
        for r, _ in jsonl_records(path, strict=True):
            k = key(r)
            if path != joint and (k, json.dumps(outcome(r), sort_keys=True)) in retired:
                continue
            if k not in records:
                records[k] = r
            elif outcome(records[k]) != outcome(r):
                conflicts.append((k, outcome(records[k]), outcome(r), os.path.basename(path)))
    if conflicts:
        for k, first, other, path in conflicts[:20]:
            print(f"{name}: CONFLICT for {k}: {first} and {other} (in {path})", file=sys.stderr)
        sys.exit(f"{name}: {len(conflicts)} conflicting records; remove the wrong ones from the shard logs, then rerun")
    before = sum(1 for _ in jsonl_records(joint, strict=True))
    part = joint + ".part"
    with open(part, "w") as out:
        for r in records.values():
            out.write(json.dumps(r) + "\n")
    os.replace(part, joint)
    print(f"{name}: {len(records) - before} records added, {len(records)} in total")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    a = ap.parse_args()
    for name in LOGS:
        merge(a.work, name)


if __name__ == "__main__":
    main()
