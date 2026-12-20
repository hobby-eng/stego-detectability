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


def replace_whole(path, write):
    """Write `path` whole or not at all: `write(stream)` fills a unique part file beside it, which is
    flushed, synced and renamed over the path; a write that fails leaves the earlier file as it was
    (AUD-021-FUN007)."""
    import tempfile

    fd, part = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=f".{os.path.basename(path)}.",
                                suffix=".part")
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "w") as stream:
            write(stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(part, path)
    except BaseException:
        if os.path.exists(part):
            os.remove(part)
        raise


def write_json(path, data, **options):
    replace_whole(path, lambda stream: json.dump(data, stream, **options))


def write_text(path, text):
    replace_whole(path, lambda stream: stream.write(text))


class records_lock:
    """The lock of a work folder's sealed records: the opening of the test (seal.recorded_plan) and every
    replacement of a development record take it, and a replacement checks under it that the test is not
    opened and the seal not recorded (AUD-021-FUN006)."""

    def __init__(self, work):
        self.path = os.path.join(work, ".records.lock")

    def __enter__(self):
        import fcntl

        self.stream = open(self.path, "a")
        fcntl.flock(self.stream, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        self.stream.close()
        return False


def development_frozen(work):
    """Why the development records of `work` may no longer change, or None: the test is opened, or the
    development seal is recorded (VOLUME/RECORDED-dev)."""
    if os.path.exists(os.path.join(work, "test-opened")):
        return "the test has been opened"
    if os.path.exists(os.path.join(os.environ.get("VOLUME", "/workspace"), "RECORDED-dev")):
        return "the development seal is recorded (RECORDED-dev)"
    return None


def write_sealed(work, path, write):
    """Replace `path`, a development record the seal of the work folder `work` binds, whole
    (replace_whole), under the records lock and only while the test is closed and the development seal
    unrecorded, checked just before the replacement; otherwise SystemExit names the reason and the
    record stays as it was (AUD-021-FUN006, AUD-022-FUN003)."""
    with records_lock(work):
        if frozen := development_frozen(work):
            raise SystemExit(f"{os.path.basename(path)} is not replaced: {frozen}")
        replace_whole(path, write)


def write_sealed_json(work, path, data, **options):
    write_sealed(work, path, lambda stream: json.dump(data, stream, **options))


def write_sealed_text(work, path, text):
    write_sealed(work, path, lambda stream: stream.write(text))


def read_lines(path):
    """The lines of a text file as iterating over it gives them: text mode reads \r\n and a lone
    \r as a newline and splits after each, never at the other separators of str.splitlines."""
    with open(path) as stream:
        return list(stream)
