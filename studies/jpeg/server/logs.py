"""Append-only logs that survive a hard stop or a full disk.

General job logs can skip incomplete appends. Scientific score readers reject corrupt records.
"""
import csv
import json
import hashlib
import math
import os


def jsonl_records(path, *, strict=False, allow_torn_tail=False):
    """Yield records and their raw lines. Missing optional logs have no rows."""
    if not os.path.exists(path):
        return
    with open(path, "rb") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("expected a JSON object")
            except ValueError as error:
                if allow_torn_tail and not line.endswith(b"\n"):
                    break
                if strict:
                    raise ValueError(f"{path}:{number}: invalid JSONL record") from error
                continue
            yield row, line


def iter_jsonl(path):
    for row, _ in jsonl_records(path):
        yield row


def recover_appended_record(path):
    """Discard only a malformed unterminated final record before resuming a writer."""
    if not os.path.exists(path) or not os.path.getsize(path):
        return
    with open(path, "r+b") as stream:
        stream.seek(-1, os.SEEK_END)
        if stream.read(1) == b"\n":
            return
        end = stream.tell()
        start = end
        while start:
            size = min(start, 8192)
            start -= size
            stream.seek(start)
            last = stream.read(size).rfind(b"\n")
            if last >= 0:
                start += last + 1
                break
        stream.seek(start)
        try:
            json.loads(stream.read())
        except ValueError:
            stream.truncate(start)
        else:
            stream.write(b"\n")


def score_rows(path, *, include_unavailable=False):
    """Valid pooled scores, with exact duplicate rows collapsed."""
    seen = {}
    for row, _ in jsonl_records(path, strict=True):
        key = row["path"], row["variant"]
        unavailable = row.get("status") == "selection-unavailable"
        if not unavailable and not all(isinstance(row.get(k), (int, float)) and math.isfinite(row[k])
                                       for k in ("max", "mean", "top5")):
            raise ValueError(f"{path}: non-finite or missing pooled score for {key}")
        if not all(math.isfinite(value) for value in row.get("scores", ())):
            raise ValueError(f"{path}: non-finite window score for {key}")
        digest = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).digest()
        if key in seen:
            if seen[key] != digest:
                raise ValueError(f"{path}: conflicting scores for {key}")
            continue
        seen[key] = digest
        if not unavailable or include_unavailable:
            yield row


def read_jsonl(path):
    """The records of a JSON-lines file as a list; lines that do not parse are skipped."""
    return list(iter_jsonl(path))


def open_append(path, newline=None):
    """Opens a log for appending, first ending a last line that a stop cut short."""
    if os.path.exists(path) and os.path.getsize(path):
        with open(path, "rb") as fh:
            fh.seek(-1, os.SEEK_END)
            torn = fh.read(1) != b"\n"
        if torn:
            with open(path, "a") as fh:
                fh.write("\n")
    return open(path, "a", newline=newline)


def read_csv(path):
    """The rows of a CSV log; a row cut short (missing or extra fields) is skipped."""
    with open(path, newline="") as fh:
        return [r for r in csv.DictReader(fh) if None not in r and None not in r.values()]


# Small readers and writers that close their files when they return, also when parsing fails
# (AUD-017-ARC001).
def read_json(path):
    with open(path) as stream:
        return json.load(stream)


def read_rows(path):
    """Every row of a CSV table such as the census, as dictionaries."""
    with open(path, newline="") as stream:
        return list(csv.DictReader(stream))


def read_text(path):
    with open(path) as stream:
        return stream.read()


def read_bytes(path):
    with open(path, "rb") as stream:
        return stream.read()


def write_json(path, data, **options):
    with open(path, "w") as stream:
        json.dump(data, stream, **options)


def write_text(path, text):
    with open(path, "w") as stream:
        stream.write(text)


def read_lines(path):
    """The lines of a text file as iterating over it gives them: text mode reads \r\n and a lone
    \r as a newline and splits after each, never at the other separators of str.splitlines."""
    with open(path) as stream:
        return list(stream)
