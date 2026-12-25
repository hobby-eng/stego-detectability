"""Moves what a helper pod logged in its own tree into the tree it belongs to (AUD-002-BLD002, AUD-003).

A helper pod writes its share of the stego into a tree of its own (make_stego.py --base, --token), so
that nothing it writes after it lost the share can reach the shared tree. This script is the one way
its results get there: run by the first pod when the helper has finished, or before it takes the share
over; and by a later start of the same helper, which takes what its earlier start finished into its
own new tree. Each record the helper logged is moved together with the files it names. A record whose
files are not all there stays behind, and the script exits 4 once it has moved the rest; a final record
cut short exits 4 before anything is taken. The first pod then takes the share over and writes the
missing photos itself, and a later start of the same helper writes them again. Records the destination
already has are left alone, with their files, so running it twice changes nothing; one that names another
outcome for the same key is a conflict, by the rule of merge_shards.py.

The tree must be the one named: owner.json, written by make_stego.py, holds the start's token, the
share and the SHA-256 of the variant list, and all three must match what is asked for.

  python3 -I import_share.py --stage TREE --work DESTINATION --shard I/N --variants variants.json --token TOKEN
exit 0 done (also when nothing was new); 1 a log that does not read, a conflicting record or a file that does
not match its receipt; 2 refused: owner.json is missing, unreadable or no JSON object, or the tree is another
start's, share's or variant list's, or the arguments are wrong; 4 records left behind, as above
(AUD-020-DOC002, AUD-023-API006)
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from logs import jsonl_records, open_append, read_json, recover_appended_record  # noqa: E402
from make_stego import file_hash, variants_digest
from merge_shards import LOGS  # noqa: E402


def move(stage, work, record):
    """Check all members before moving any of them."""
    files = record.get("files") or []
    if record.get("status") != "ok":
        if files:
            raise ValueError("a refused shard result cannot import files")
        return True
    if not files:
        return False
    stem = Path(record["variant"]) / record["path"]
    expected = [f"changes/{stem}.npz", f"changes/{stem}.pmap.npy", f"stego/{stem}"]
    if stem.is_absolute() or ".." in stem.parts or len(Path(record["variant"]).parts) != 1 or files != expected:
        raise ValueError("shard files do not match the writer's artifact paths")
    roots = [Path(root).resolve() for root in (stage, work)]
    moves = [(roots[0] / rel, roots[1] / rel) for rel in files]
    for pair in moves:
        if any(path.resolve() != path for path in pair):
            raise ValueError("shard artifacts must not use symbolic links")
    for source, target in moves:
        if not os.path.isfile(source) and not os.path.isfile(target):
            return False
    if record.get("status") == "ok":
        digests = record.get("files_sha256")
        if not digests or set(digests) != set(files) or digests[files[-1]] != record.get("jpeg_sha256"):
            raise ValueError("shard result has no complete file receipt")
        for rel, (source, target) in zip(files, moves, strict=True):
            for path in (source, target):
                if os.path.isfile(path) and file_hash(path) != digests[rel]:
                    raise ValueError(f"shard file conflicts with its receipt: {rel}")
    for source, target in moves:
        if os.path.isfile(source):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.replace(source, target)
    return True


def take(stage, work, name, suffix, with_files):
    key, outcome = LOGS[name]
    recover_appended_record(os.path.join(work, f"{name}{suffix}.jsonl"))
    known = {}
    for log in (f"{name}.jsonl", f"{name}{suffix}.jsonl"):
        known.update((key(r), r) for r, _ in jsonl_records(os.path.join(work, log), strict=True))
    taken = left = 0
    with open_append(os.path.join(work, f"{name}{suffix}.jsonl")) as out:
        for r, _ in jsonl_records(os.path.join(stage, f"{name}{suffix}.jsonl"), strict=True):
            prior = known.get(key(r))
            if prior is not None and outcome(prior) != outcome(r):
                raise ValueError(f"conflicting shard result for {key(r)}")
            if with_files and not move(stage, work, r):
                left += 1
                continue
            if prior is None:
                out.write(json.dumps(r) + "\n")
                out.flush()
                known[key(r)] = r
                taken += 1
    return taken, left


def foreign(stage, wanted):
    """Why the tree is not the wanted start's, or None: owner.json must be an object with these values."""
    try:
        owner = read_json(os.path.join(stage, "owner.json"))
    except (OSError, ValueError) as error:
        return f"{stage} has no readable owner.json ({type(error).__name__}): not a helper's tree"
    if not isinstance(owner, dict):
        return f"{stage}/owner.json is no JSON object: not a helper's tree"
    wrong = [k for k, v in wanted.items() if owner.get(k) != v]
    return f"{stage} is another {', '.join(wrong)} than asked for" if wrong else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, help="the helper's own tree")
    ap.add_argument("--work", required=True, help="the tree its results belong to")
    ap.add_argument("--shard", required=True, help="I/N, the helper's share")
    ap.add_argument("--variants", required=True, help="the variant files of the run, comma-separated")
    ap.add_argument("--token", required=True, help="the start of the helper whose tree this must be")
    a = ap.parse_args()
    refusal = foreign(a.stage, dict(token=a.token, shard=a.shard, variants=variants_digest(a.variants)))
    if refusal:
        print(f"import_share: REFUSED, {refusal}", file=sys.stderr)
        return 2
    suffix = f"-shard-{a.shard.split('/')[0]}"
    for name in ("capacity", "stego"):
        path = os.path.join(a.stage, f"{name}{suffix}.jsonl")
        if os.path.isfile(path) and os.path.getsize(path):
            with open(path, "rb") as stream:
                stream.seek(-1, os.SEEK_END)
                if stream.read(1) != b"\n":
                    print(f"import_share: incomplete final record in {path}; recompute the incomplete shard",
                          file=sys.stderr)
                    return 4
    try:
        capacity, _ = take(a.stage, a.work, "capacity", suffix, False)
        stego, left = take(a.stage, a.work, "stego", suffix, True)
    except (OSError, ValueError) as error:
        print(f"import_share {a.shard}: {error}", file=sys.stderr)
        return 1
    if left:
        print(f"import_share {a.shard}: {left} records have missing files; retain and recover the shard", file=sys.stderr)
        return 4
    print(f"import_share {a.shard}: {stego} stego records and {capacity} capacity records taken")
    return 0


if __name__ == "__main__":
    sys.exit(main())
