"""Validate the exact score inputs and receipt for each sealed confirmation job."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import scored_photos
from logs import jsonl_records, open_append, recover_appended_record, score_rows
from seal import digest_of, planned_comparisons


def load(path):
    with path.open() as stream:
        return json.load(stream)


class Confirmation:
    def __init__(self, work):
        self.work = Path(work)
        seal = (self.work / "dev-seal.json").read_bytes()
        self.seal = hashlib.sha256(seal).hexdigest()
        self.plan = [tuple(line.split("|")) for line in json.loads(seal)["plan"]]
        # What the jobs score (base.scored_photos): the cohort of every part and, in the test, the reported
        # photos beside it, whose rows are expected, checked and receipted like the cohort's while no decision
        # reads them (AUD-021-FUN011).
        self.scored = scored_photos(self.work / "census.csv", self.work / "scenes.json")
        self.test = self.scored.get("test", {})
        self.corpus = load(self.work / "photo-digests.json")
        self.stego = {}
        for row, _ in jsonl_records(self.work / "stego.jsonl", strict=True):
            if row["path"] in self.test and row["status"] == "ok" and row.get("recovered") is True:
                key = row["path"], row["variant"]
                receipt = {field: row[field] for field in ("cover_sha256", "jpeg_sha256")}
                if key in self.stego and self.stego[key] != receipt:
                    raise ValueError(f"conflicting writer receipts for {key}")
                self.stego[key] = receipt
        families = load(self.work / "families.json")
        self.rungs = {f["name"]: {v.rsplit("-", 1)[1]: v for v in f["rungs"]} for f in families}
        self.scopes = {}
        for band, family, load_id, variant, chosen in planned_comparisons(
            load(self.work / "admit-dev.json"), families
        ):
            for run in (chosen.get("B"), chosen.get("C"), f"D-{family}-{load_id}", f"E-{family}-{load_id}"):
                if run:
                    self.scopes.setdefault((run, variant), set()).add(band)

    def job(self, kind, name, jobs):
        if (kind, name, jobs) not in self.plan:
            raise ValueError(f"job outside the development seal: {kind}/{name}")
        if kind == "gpu":
            return self.work / "scores" / f"{name}.test-done", {name: jobs.split(",")}
        rungs = {load_id: self.rungs[name][load_id] for load_id in jobs.split(",")}
        runs = {f"{judge}-{name}-{load_id}": [variant]
                for load_id, variant in rungs.items() for judge in ("D", "E")}
        selection = f"S-{name}"
        runs[selection] = list(rungs.values())
        for load_id, variant in rungs.items():
            self.scopes[selection, variant] = self.scopes[f"D-{name}-{load_id}", variant]
        return self.work / "dctr" / name / "test.done", runs

    def receipt(self, kind, name, jobs):
        marker, runs = self.job(kind, name, jobs)
        recorded = {run: self.score_identity(run, variants) for run, variants in runs.items()}
        return marker, dict(seal=self.seal, jobs=jobs, score_rows=recorded)

    def prepare(self, kind, name, jobs):
        """Keep only test rows previously identified by this job's receipt."""
        marker, runs = self.job(kind, name, jobs)
        try:
            previous = load(marker)
        except (OSError, ValueError):
            previous = {}
        known = previous.get("score_rows", {}) if previous.get("seal") == self.seal and previous.get("jobs") == jobs else {}
        for run in runs:
            path = self.work / "scores" / f"{run}.jsonl"
            rows = known.get(run, [])
            expected = {(photo, variant): digest for photo, variant, digest in rows} if isinstance(rows, list) else {}
            for receipt, _ in jsonl_records(checkpoint_path(path), strict=True, allow_torn_tail=True):
                if receipt["seal"] == self.seal:
                    expected[receipt["path"], receipt["variant"]] = receipt["sha256"]
            pending = path.with_suffix(".part")
            with pending.open("wb") as stream:
                for row, raw in jsonl_records(path, strict=True, allow_torn_tail=True):
                    if row.get("part") != "test" or expected.get((row["path"], row["variant"])) == row_digest(row):
                        stream.write(raw)
            pending.replace(path)

    def expected_inputs(self, run, variants):
        expected = {}
        for variant in variants:
            bands = self.scopes[run, variant]
            for path, row in self.test.items():
                if None not in bands and row["band"] not in bands:
                    continue
                expected[path, "original"] = self.corpus[path]
                if receipt := self.stego.get((path, variant)):
                    if receipt["cover_sha256"] != self.corpus[path]:
                        raise ValueError(f"{path}: writer used a different cover")
                    expected[path, variant] = receipt["jpeg_sha256"]
        return expected

    def validate_rows(self, rows, expected, diagnostic, part="test"):
        seen = {}
        for row in rows:
            if row["part"] != part:
                continue
            key = row["path"], row["variant"]
            census = self.scored.get(part, {}).get(row["path"])
            if (key not in expected or row.get("input_sha256") != expected[key]
                    or row.get("device") != census["device"] or row.get("band") != census["band"]):
                raise ValueError(f"{diagnostic}: score input or cohort mismatch for {key}")
            digest = row_digest(row)
            if key in seen and seen[key] != digest:
                raise ValueError(f"{diagnostic}: conflicting rows for {key}")
            seen[key] = digest
        if seen.keys() != expected.keys():
            raise ValueError(f"{diagnostic}: {len(expected.keys() - seen.keys())} {part} rows missing")
        return [[*key, digest] for key, digest in sorted(seen.items())]

    def score_identity(self, run, variants):
        path = self.work / "scores" / f"{run}.jsonl"
        selection = run.startswith("S-")
        rows = ((row for row, _ in jsonl_records(path, strict=True)) if selection
                else score_rows(path, include_unavailable=run.startswith("E-")))
        if selection:
            rows = selection_rows(rows, run)
        return self.validate_rows(rows, self.expected_inputs(run, variants), run)


def selection_rows(rows, run):
    for row in rows:
        if row.get("status") == "selection-unavailable":
            yield row
            continue
        if (not row.get("grid") or len(row["grid"]) != len(row["sums"])
                or not all(math.isfinite(value) for value in row["sums"])):
            raise ValueError(f"{run}: invalid selection grid for {(row['path'], row['variant'])}")
        yield row


def row_digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()


def checkpoint_path(scores):
    return str(scores) + ".test-progress"


@contextmanager
def score_checkpoint(work, scores, testing):
    if not testing:
        yield None
        return
    path = checkpoint_path(scores)
    recover_appended_record(path)
    seal = digest_of(Path(work) / "dev-seal.json")
    with open_append(path) as stream:
        yield stream, seal


def append_score(stream, row, checkpoint):
    stream.write(json.dumps(row) + "\n")
    if checkpoint is not None:
        stream.flush()
        journal, seal = checkpoint
        journal.write(json.dumps(dict(seal=seal, path=row["path"], variant=row["variant"], sha256=row_digest(row))) + "\n")
        journal.flush()


def receipts(work, plan):
    if not plan:
        return {}
    confirmation = Confirmation(work)
    digests = {}
    for kind, name, jobs in confirmation.plan:
        path, record = confirmation.receipt(kind, name, jobs)
        raw = path.read_bytes()
        if json.loads(raw) != record:
            raise ValueError(f"{path.name}: score receipt differs from the confirmation rows")
        digests[str(path.relative_to(confirmation.work))] = hashlib.sha256(raw).hexdigest()
    return digests


def check_jobs(work, plan):
    try:
        receipts(work, plan)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [str(error)]
    return []


def decision_receipt(work):
    work = Path(work)
    seal = work / "dev-seal.json"
    decision = work / "admit-confirm.json"
    result = load(decision)
    seal_hash = digest_of(seal)
    plan = load(seal)["plan"]
    if (result.get("seal") != seal_hash or bool(plan) == bool(result.get("nothing_to_confirm"))
            or result.get("score_receipts") != receipts(work, plan)):
        raise ValueError("confirmation decision does not identify its seal and scoring receipts")
    return {"seal": seal_hash, "decision": digest_of(decision)}


def check_decision(work):
    if load(Path(work) / "confirm.decided") != decision_receipt(work):
        raise ValueError("confirmation decision differs from its completion receipt")


def check_targeted(work):
    confirmation = Confirmation(work)
    expected = {}
    for kind, name, jobs in confirmation.plan:
        if kind != "cpu":
            continue
        _, runs = confirmation.job(kind, name, jobs)
        selection = f"S-{name}"
        expected.update(confirmation.expected_inputs(selection, runs[selection]))
    folder = confirmation.work / "targeted"
    scores = folder / "scores.jsonl"
    confirmation.validate_rows((row for row, _ in jsonl_records(scores, strict=True)), expected, "targeted")
    calibration = {(photo, "original"): confirmation.corpus[photo] for photo in confirmation.scored.get("B", {})}
    confirmation.validate_rows((row for row, _ in jsonl_records(scores, strict=True)), calibration, "targeted", part="B")
    summary = load(folder / "summary.json")
    if (summary.get("source") != confirmation.seal
            or summary.get("scores_sha256") != digest_of(scores)
            or summary.get("markdown_sha256") != digest_of(folder / "summary.md")):
        raise ValueError("targeted summary differs from its scored inputs")


def check_secondary(work):
    folder = Path(work)
    summary = load(folder / "secondary-test.json")
    if (summary.get("source") != digest_of(folder / "dev-seal.json")
            or summary.get("decision_sha256") != digest_of(folder / "admit-confirm.json")
            or summary.get("markdown_sha256") != digest_of(folder / "secondary-test.md")):
        raise ValueError("secondary summary differs from its confirmation inputs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", required=True)
    command = parser.add_mutually_exclusive_group()
    command.add_argument("--write", action="store_true")
    command.add_argument("--prepare", action="store_true")
    parser.add_argument("kind", choices=("gpu", "cpu", "decision", "targeted", "secondary"))
    parser.add_argument("name", nargs="?")
    parser.add_argument("jobs", nargs="?")
    args = parser.parse_args()
    try:
        if args.kind == "targeted":
            check_targeted(args.work)
            return
        if args.kind == "secondary":
            check_secondary(args.work)
            return
        if args.kind == "decision":
            if args.write:
                path = Path(args.work) / "confirm.decided"
                pending = path.with_suffix(".part")
                pending.write_text(json.dumps(decision_receipt(args.work), sort_keys=True) + "\n")
                pending.replace(path)
            else:
                check_decision(args.work)
            return
        confirmation = Confirmation(args.work)
        if args.prepare:
            confirmation.prepare(args.kind, args.name, args.jobs)
            return
        marker, receipt = confirmation.receipt(args.kind, args.name, args.jobs)
        if args.write:
            pending = marker.with_suffix(".part")
            pending.write_text(json.dumps(receipt, sort_keys=True) + "\n")
            pending.replace(marker)
        elif load(marker) != receipt:
            raise ValueError(f"{marker.name}: score receipt differs from the confirmation rows")
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
