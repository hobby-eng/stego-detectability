"""Pins the Flickr originals held locally and stages them for the photo volume (protocol, section 5.1).

Flickr no longer gives a script the original of a listed photo: the original's address (`..._o.jpg`)
has answered with a reduced copy (about 1,024 pixels, no EXIF) since 5 December 2026, and the
download page (`photo_download.gne`) asks for the photo to be taken from its page in a browser. Most
originals of the frozen list are kept on an external disk. Run this where that disk is:

  python3 -I flickr_originals.py --originals DIR --stage STAGE [--check]

It first checks the four lists against source-roster.json and stops if they differ; the one exception
is a run that stopped between its writes, whose Flickr list passes when it is byte for byte the list
that run announced in the roster before writing it (flickr_pending_sha256). For each row of
photos-flickr.jsonl it then looks for `<photo id>.jpg` anywhere under DIR. A file is the original
when it is a complete, decodable JPEG whose frame has the listed width and height (either order) and
whose EXIF names a camera make or model (fetch_photos.original_problem); a photo ID found twice with
different bytes is left out. An accepted original
  - is linked to STAGE under the row's path (copied when STAGE is on another file system);
  - gets its SHA-256 and size written into its row, whose kind becomes "upload": fetch_photos.py
    never downloads such a row and accepts only these bytes;
and source-roster.json gets the new digests of the list and, once, the digest of the list without
its pins. Every other row stays as it is: the fetcher downloads it and refuses a file that is not the
original. A row pinned by an earlier run must find the same bytes, or the run stops before writing
anything, and every staged file must have its pinned SHA-256 before the list names it; when no row
changes, the lists and the roster are not written. --check reports without
writing. The counts and every file left out go to STAGE/flickr-originals-report.json. Copy STAGE to
the photo volume before the CPU stage (RUNPOD.md, step 5). Runs on Linux and needs jpeglib, the fetcher's
decoder; curl, which the fetcher needs, is not used here.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from fetch_photos import decode_check, is_complete_jpeg, original_problem, sha256_of  # noqa: E402
from source_roster import MANIFESTS, check_paths, verified_manifest  # noqa: E402

LIST = "photos-flickr.jsonl"
UNPINNED = "flickr_unpinned_sha256"
PENDING = "flickr_pending_sha256"
NOTE = ("Version 3.10 pins the Flickr originals held locally (flickr_originals.py): their rows, of kind "
        "upload, carry the SHA-256 and size and are copied to the photo volume, not downloaded. "
        f"{UNPINNED} is the digest of the Flickr list with every pin removed.")


def photo_id(path):
    return os.path.basename(path)[:-len(".jpg")]


def find_originals(folder, wanted):
    """Every `<id>.jpg` under the folder whose ID is in `wanted`, by ID (an ID can be found twice)."""
    found = {}
    for root, _, files in os.walk(folder):
        for name in files:
            if name.lower().endswith(".jpg") and name[:-4] in wanted:
                found.setdefault(name[:-4], []).append(os.path.join(root, name))
    return found


def original_of(row, paths):
    """(path, sha256, size) of the row's original among the files found for its ID, or
    (None, reason, detail)."""
    if not paths:
        return None, "not-found", ""
    digests = {sha256_of(p): p for p in paths}
    if len(digests) > 1:
        return None, "different-files-for-one-id", ""
    digest, path = next(iter(digests.items()))
    if not is_complete_jpeg(path):
        return None, "incomplete-jpeg", ""
    if problem := original_problem(row, path):
        return None, "not-the-original", problem
    ok, messages, decoder = decode_check(path)
    if not ok:  # without a decoder's answer nothing is known about the file: the run can be repeated
        return None, "undecodable" if decoder else "decoder-silent", "; ".join(messages)[-300:]
    return (path, digest, os.path.getsize(path)), None, ""


def pinned(row, digest, size):
    return dict(row, kind="upload", sha256=digest, bytes=size)


def unpinned(lines):
    """The list as frozen before any pin: each pinned row back to kind "http", no digest, no size."""
    out = []
    for line in lines:
        row = json.loads(line)
        if row["kind"] == "upload":
            row = {k: v for k, v in row.items() if k != "sha256"}
            row.update(kind="http", bytes=None)
            line = json.dumps(row, sort_keys=True).encode() + b"\n"
        out.append(line)
    return b"".join(out)


def approved(server, lines):
    """Stop unless the lists are those of source-roster.json. The Flickr list may differ from the
    roster's only when it is exactly the list the roster announces as pending: a run that stopped
    after writing the list and before writing the roster that names it. Any other change, such as an
    edited or removed pin, stops the run before it writes anything. Either way every path of the lists
    must be canonical before anything is staged (AUD-020-SEC006)."""
    try:
        check_paths(b"".join(lines))
    except ValueError as error:
        raise SystemExit(f"{LIST}: {error}") from None
    try:
        verified_manifest(server)
        return
    except ValueError as error:
        policy = json.loads((server / "source-roster.json").read_bytes())
        others = all(hashlib.sha256((server / n).read_bytes()).hexdigest() == policy["files"][n]
                     for n in MANIFESTS if n != LIST)
        if not (others and policy.get(PENDING) == hashlib.sha256(b"".join(lines)).hexdigest()):
            raise SystemExit(f"the photo lists differ from source-roster.json ({error}); restore them first")


def stage(source, target, digest):
    """Link the original to its path under STAGE, or copy it when linking fails; a stale file there is
    replaced, a link to the same file kept, a leftover `.part` removed. Whichever way, the staged file
    must have the pinned SHA-256 (the original may have changed since the survey), or the run stops
    before any list is written."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    part.unlink(missing_ok=True)
    staged = target
    if not (target.exists() and os.path.samefile(source, target)):
        try:
            os.link(source, part)
        except OSError:
            shutil.copyfile(source, part)
        staged = part
    if sha256_of(staged) != digest:
        part.unlink(missing_ok=True)
        raise SystemExit(f"the staged {staged} differs from the pinned SHA-256 of {source}")
    if staged == part:
        os.replace(part, target)
        part.unlink(missing_ok=True)  # still there when it and the target were links to one file


def write_atomic(path, data):
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    os.replace(part, path)


def roster_with(server, flickr_bytes, unpinned_digest, pending=None):
    """source-roster.json with the list's new digest, the combined digest, the unpinned digest, the
    digest of a list about to be written (`pending`, or none) and the note's sentence (the lists are
    written only when a row gets a pin, or to finish such a run)."""
    policy = json.loads((server / "source-roster.json").read_bytes())
    combined = hashlib.sha256()
    for name in MANIFESTS:
        data = flickr_bytes if name == LIST else (server / name).read_bytes()
        combined.update(data)
        if name == LIST:
            policy["files"][name] = hashlib.sha256(data).hexdigest()
    policy["combined_sha256"] = combined.hexdigest()
    policy[UNPINNED] = unpinned_digest
    if pending:
        policy[PENDING] = pending
    else:
        policy.pop(PENDING, None)
    if NOTE not in policy["note"]:
        policy["note"] += " " + NOTE
    return (json.dumps(policy, indent=1, sort_keys=True) + "\n").encode()


def survey(lines, originals, jobs):
    """Decide every row: (new lines, counts, rows left out, files to stage). Stops on a pinned row
    whose bytes cannot be found again."""
    rows = [json.loads(line) for line in lines]
    found = find_originals(originals, {photo_id(r["path"]) for r in rows})
    with ThreadPoolExecutor(jobs) as pool:
        results = list(pool.map(lambda r: original_of(r, found.get(photo_id(r["path"]), [])), rows))
    out, counts, left_out, files = [], Counter(), [], []
    for line, row, (original, reason, detail) in zip(lines, rows, results):
        if row["kind"] == "upload":
            if reason == "decoder-silent":
                raise SystemExit(f"{row['path']}: the decoder gave no answer about the pinned original ({detail}); run this again")
            if original is None or (original[1], original[2]) != (row["sha256"], row["bytes"]):
                raise SystemExit(f"{row['path']} was pinned to other bytes than those found now ({reason or 'differ'})")
            counts["pinned before"] += 1
            files.append((original[0], row["path"], row["sha256"]))
            out.append(line)
        elif original is None:
            counts[reason] += 1
            if reason != "not-found":
                left_out.append(dict(path=row["path"], reason=reason, detail=detail,
                                     files=found.get(photo_id(row["path"]), [])))
            out.append(line)
        else:
            counts["pinned now"] += 1
            files.append((original[0], row["path"], original[1]))
            out.append(json.dumps(pinned(row, original[1], original[2]), sort_keys=True).encode() + b"\n")
    return out, counts, left_out, files


def write_lists(server, lines, out):
    """Write the pinned list and the roster, unless neither would change. Before the list changes,
    the roster announces the digest of the list about to be written, so that a run stopped between
    the two writes can be repeated: approved() then accepts exactly that list, and this writes the
    roster that names it, without the announcement."""
    frozen = unpinned(lines)
    if unpinned(out) != frozen:
        raise SystemExit("a row changed in more than its pin; nothing written")
    digest = hashlib.sha256(frozen).hexdigest()
    flickr = b"".join(out)
    policy = json.loads((server / "source-roster.json").read_bytes())
    if flickr == b"".join(lines) and PENDING not in policy:
        try:
            verified_manifest(server)
            return False
        except ValueError:
            pass  # approved() let it through: finish the stopped run
    pending = hashlib.sha256(flickr).hexdigest()
    if policy.get(PENDING) != pending:
        write_atomic(server / "source-roster.json", roster_with(server, b"".join(lines), digest, pending))
    write_atomic(server / LIST, flickr)
    write_atomic(server / "source-roster.json", roster_with(server, flickr, digest))
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--originals", type=Path, required=True, help="folder that holds the Flickr originals")
    ap.add_argument("--stage", type=Path, required=True, help="folder to stage them in, by their list paths")
    ap.add_argument("--server", type=Path, default=Path(__file__).resolve().parent,
                    help="folder with the photo lists and source-roster.json (this one)")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--check", action="store_true", help="report only; write nothing")
    a = ap.parse_args()
    if not a.originals.is_dir():
        ap.error(f"--originals {a.originals} is not a folder")
    if a.jobs < 1:
        ap.error("--jobs must be positive")
    if importlib.util.find_spec("jpeglib") is None:
        ap.error("the decoding check needs the Python module jpeglib")
    lines = (a.server / LIST).read_bytes().splitlines(keepends=True)
    approved(a.server, lines)
    out, counts, left_out, files = survey(lines, a.originals, a.jobs)
    report = dict(rows=len(lines), counts=dict(counts), left_out=left_out)
    print(json.dumps(dict(rows=len(lines), counts=dict(counts))))
    if a.check:
        return
    a.stage.mkdir(parents=True, exist_ok=True)
    root = a.stage.resolve()
    targets = [(source, (root / path).resolve(), digest) for source, path, digest in files]
    if outside := [str(t) for _, t, _ in targets if not t.is_relative_to(root)]:
        raise SystemExit(f"list paths resolve outside --stage {root}: {', '.join(outside[:5])}")
    for source, target, digest in targets:
        stage(source, target, digest)
    written = write_lists(a.server, lines, out)
    write_atomic(a.stage / "flickr-originals-report.json", (json.dumps(report, indent=1) + "\n").encode())
    print(f"{len(files)} originals staged in {a.stage}; "
          + (f"{LIST} and source-roster.json updated" if written else "the lists are unchanged"))


if __name__ == "__main__":
    main()
