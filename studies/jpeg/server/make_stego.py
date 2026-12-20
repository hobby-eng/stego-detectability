"""Write and verify synthetic JPEG pairs through the pinned stego-core research CLI."""
import argparse
import csv
import errno
import hashlib
import json
import os
import shutil
import subprocess
import signal
import sys
import threading
import uuid
import time
import tempfile
import warnings
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

import jpeglib
import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from workdone import tick
from base import (budgeted, capped, memory_budget, memory_of, path_needs_count, trellis_gb,  # noqa: E402
                  training_eligible, variant_seed)
from logs import jsonl_records, open_append, read_jsonl, recover_appended_record  # noqa: E402
from screen_variants import plain_name  # noqa: E402


# Bound the time for each subprocess and for the independent progress watcher.
WRITE_PER_MEGAPIXEL, READBACK_PER_MEGAPIXEL = 40, 5
STALL_GRACE, STALL_GRACE_PER_MEGAPIXEL, IDLE_SECONDS, PROGRESS_SECONDS, STALL_EXIT = 600, 20, 1800, 30, 6


def time_limit(row, per_megapixel):
    """Seconds a writer may take on this photo before it counts as hung: generous, but bounded."""
    return 900 + per_megapixel * float(row["megapixels"] or 0)


class Lost(Exception):
    """A job that did not produce a result about the program: retried by the next run."""


class Killed(Lost):
    """The writer was killed from outside (out of memory, most likely)."""


class Recount(Lost):
    """The photo has another number of non-zero coefficients than the memory plan of its job was made
    with: no writer ran. Carries the photo, its number now, its positions and the file's stamp
    (stamp_of); the run keeps them, and the next run plans the job with them."""


# A job whose writer was killed this many times in all is recorded as an error, so that one photo
# that does not fit in memory even with fewer processes cannot block the stage.
KILLS_BEFORE_ERROR = 3


def run(cmd, work, timeout=900):
    started = time.time()
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        # What the writer printed before the limit stays: a group's finished payloads (each prints
        # its record after writing its files) are kept, and only the unfinished ones become errors.
        out = e.stdout or ""
        out = out.decode(errors="replace") if isinstance(out, bytes) else out
        return -9, out + "\ntimeout", time.time() - started
    # SIGKILL from outside (the kernel's out-of-memory killer, or the pool's cleanup) says nothing
    # about the program; so does a failure on a full disk.
    if done.returncode == -9:
        raise Killed("writer killed (out of memory?)")
    if done.returncode != 0 and shutil.disk_usage(work).free < 5 * 2**30:
        raise Lost("disk nearly full")
    return done.returncode, done.stdout + done.stderr, time.time() - started


def pm1_problems(y, index, delta, rule, vis_rows, vis_cols):
    """Why a stego-core result breaks the planned +-1 profile, if it does."""
    problems = []
    rows, cols = y.shape[:2]
    if index.size and (index.min() < 0 or index.max() >= y.size):
        return ["index outside the luminance plane"]
    block, mode = np.divmod(index, 64)
    br, bc = np.divmod(block, cols)
    q0 = y.reshape(-1)[index].astype(np.int32)
    q1 = q0 + delta.astype(np.int32)
    if np.any(mode == 0):
        problems.append("DC changed")
    if np.any((br >= vis_rows) | (bc >= vis_cols)):
        problems.append("change outside the full visible blocks")
    if np.any(np.abs(delta) != 1):
        problems.append("change other than +-1")
    if np.any(np.abs(q1) > 1023):
        problems.append("beyond the AC limit")
    # The rule is the profile's first word (`grow1,coder=binary,loop=8` follows grow1).
    base = rule.split(",")[0]
    if base in ("keep2", "grow1", "frozen1") and np.any((q0 == 0) | (q1 == 0)):
        problems.append("a zero appeared or disappeared")
    if base == "keep2" and np.any((np.abs(q0) < 2) | (np.abs(q1) < 2)):
        problems.append("keep2: |q| < 2 touched or produced")
    if base == "grow1" and np.any((np.abs(q0) == 1) & (np.abs(q1) != 2)):
        problems.append("grow1: a unit did not grow")
    if base == "frozen1" and np.any(np.abs(q0) < 2):
        problems.append("frozen1: a unit changed")
    if base.startswith("hfz"):
        u, v = np.divmod(mode, 8)
        if np.any((q0 == 0) & (u + v >= int(base[3:]))):
            problems.append(f"{base}: a zero of a high-frequency mode changed")
    if base == "shrink1":
        if np.any(q0 == 0):
            problems.append("shrink1: a zero changed")
        shrunk = block[(np.abs(q0) == 1) & (q1 == 0)]
        if shrunk.size and np.bincount(shrunk).max() > 1:
            problems.append("shrink1: more than one unit became zero in a block")
    if base not in ("keep2", "grow1", "frozen1", "full", "shrink1") and not base.startswith("hfz"):
        problems.append(f"unknown rule {base}")
    if len(np.unique(index)) != index.size:
        problems.append("a coefficient listed twice")
    return problems


def lab_profile(variant):
    """Use the product mode and its tuning. The former writer's coder fields name study profiles."""
    rule, *options = variant["rule"].split(",")
    mode = "decoy" if "coder=binary" in options else "standard"
    tuning = [p for p in options if p not in ("coder=binary", "split=half", "hidden=max")]
    return ",".join([f"{mode}/{rule}/{variant['model']}", *tuning])


def file_hash(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class InvalidResult(ValueError):
    """A recorded file failed independent validation."""


def save_result(a, path, variant, directory, cover, stats):
    """Compare the change list with the independently reopened file before retaining all three."""
    saved = os.path.join(directory, "stego.jpg")
    jpeg = jpeglib.read_dct(saved)
    if (jpeg.Y.shape != cover.Y.shape or (jpeg.width, jpeg.height) != (cover.width, cover.height)
            or not np.array_equal(jpeg.qt, cover.qt)
            or not np.array_equal(jpeg.quant_tbl_no, cover.quant_tbl_no)
            or not np.array_equal(jpeg.samp_factor, cover.samp_factor)):
        raise InvalidResult("the recorded JPEG changed dimensions, quantization or sampling")
    if getattr(cover, "K", None) is not None or getattr(jpeg, "K", None) is not None:
        raise InvalidResult("four-component JPEG is outside the study")
    with open(os.path.join(directory, "changes"), "rb") as stream:
        raw = stream.read()
    dtype = np.dtype([("row", "<u4"), ("col", "<u4"), ("mode", "u1"), ("delta", "i1")])
    # The header and the record size are checked before the list is parsed: a malformed list is an
    # invalid result of this variant only (AUD-020-FUN007).
    if len(raw) < 8 or (len(raw) - 8) % dtype.itemsize:
        raise InvalidResult("the change list is not a count followed by whole change records")
    changes = np.frombuffer(raw[8:], dtype=dtype)
    vr, vc = cover.height // 8, cover.width // 8
    if (len(changes) != int.from_bytes(raw[:8], "little")
            or len(changes) != stats["changes"] or list(stats["full_blocks"]) != [vr, vc]
            or np.any(changes["row"] >= vr) or np.any(changes["col"] >= vc) or np.any(changes["mode"] >= 64)):
        raise InvalidResult("invalid stego-core change list")
    index = (changes["row"].astype(np.int64) * cover.Y.shape[1] + changes["col"]) * 64 + changes["mode"]
    delta = changes["delta"]
    diff = (jpeg.Y.astype(np.int32) - cover.Y).ravel()
    problems = pm1_problems(cover.Y, index, delta, variant["rule"], vr, vc)
    if problems or np.count_nonzero(diff) != len(index) or not np.array_equal(diff[index], delta):
        raise InvalidResult("recorded JPEG differs from change list or rule: " + "; ".join(problems))
    chroma_changes = 0
    for name in ("Cb", "Cr"):
        before, after = getattr(cover, name), getattr(jpeg, name)
        if before is not None:
            chroma_changes += np.count_nonzero(before != after)
    if chroma_changes and stats["length_kept"] != "yes":
        raise InvalidResult("the writer changed chroma without recording file-length preservation")
    if stats["length_kept"] == "yes" and os.path.getsize(saved) != os.path.getsize(os.path.join(a.photos, path)):
        raise InvalidResult("the recorded JPEG did not preserve file length")
    if chroma_changes != stats["chroma_changes"]:
        raise InvalidResult("recorded chroma changes differ from stego-core's count")
    if os.path.getsize(os.path.join(directory, "map")) != 4 * vr * vc:
        raise InvalidResult("the selection map does not have one value per full block")
    pmap = np.fromfile(os.path.join(directory, "map"), "<f4").reshape(vr, vc)
    if not np.isfinite(pmap).all():
        raise InvalidResult("selection map contains non-finite values")
    stem = os.path.join("changes", variant["name"], path)
    files = [stem + ".npz", stem + ".pmap.npy", os.path.join("stego", variant["name"], path)]
    np.savez_compressed(os.path.join(directory, "codes.npz"), index=index, delta=delta)
    np.save(os.path.join(directory, "pmap.npy"), pmap)
    # All three files or none: a move that fails takes back the ones before it, so that a variant whose
    # result could not be kept leaves no file of it (AUD-020-FUN007).
    moved = []
    try:
        for source, relative in zip(("codes.npz", "pmap.npy", "stego.jpg"), files):
            target = os.path.join(a.work, relative)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.replace(os.path.join(directory, source), target)
            moved.append(target)
    except OSError:
        for target in moved:
            try:
                os.remove(target)
            except OSError:
                pass
        raise
    locations = hashlib.sha256(np.sort(index).astype("<u8").tobytes()).hexdigest()
    return files, locations


def core_job(task):
    a, row, group, planned = task
    path = row["path"]
    source = os.path.join(a.photos, path)
    cover = jpeglib.read_dct(source)
    cover_sha = file_hash(source)
    vr, vc = cover.height // 8, cover.width // 8
    count = nonzero_ac(cover.Y, vr, vc)
    if planned is not None and count != planned:
        raise Recount(path, count, 63 * vr * vc, stamp_of(source))
    for name in ("Cb", "Cr"):
        if getattr(cover, name, None) is None or getattr(cover, "K", None) is not None:
            return [dict(failure(row, v["name"], "study requires three-component JPEG"), status="refused-format") for v in group]
    # Component 0 must be luminance: an RGB-coded JPEG's is red (AUD-021-FUN009; the census excludes it).
    if getattr(getattr(cover, "jpeg_color_space", None), "name", "") != "JCS_YCbCr":
        return [dict(failure(row, v["name"], "study requires a YCbCr-coded JPEG"), status="refused-format") for v in group]
    out = []
    with tempfile.TemporaryDirectory(dir=os.path.join(a.work, "scratch")) as directory:
        saved, changes, pmap = (os.path.join(directory, x) for x in ("stego.jpg", "changes", "map"))
        for v in group:
            # Request the largest share the lab accepts. The pinned writer applies its coded cap
            # and steps down through record classes when the decoy has too few free directions.
            share = str(0.9999999999999999 if "hidden=max" in v["rule"].split(",") else v.get("share", 0))
            args = [lab_profile(v), v["bytes"].removeprefix("rate:"), share,
                    str(variant_seed(path, v.get("seed_of", v["name"])))]
            rec = dict(failure(row, v["name"], ""), writer="stego-core", cover_sha256=cover_sha)
            code, output, seconds = run([a.lab, "write", source, *args, saved, changes, pmap], directory,
                                        time_limit(row, WRITE_PER_MEGAPIXEL))
            rec.update(exit=code, seconds=seconds, output_written=(code == 0))
            if code != 0:
                rec["reason"] = output.strip()[-400:]
                if code == 3:
                    error = json.loads(output)["error"]
                    if error in ("the message does not fit into this photo in this mode",
                                 "the photo is too small to hold a message") or error.startswith(
                                     "the secret does not fit behind this decoy;"):
                        rec["status"] = "refused-capacity"
                    elif error == "the written photo did not read back correctly; nothing was saved":
                        rec["status"] = "readback-failed"
                    elif error.startswith("the coder could not place"):
                        rec["status"] = "refused-coding"
                    elif error.startswith(("the system did not give the memory", "the job was stopped",
                                           "the system's random source failed", "a key derivation or cipher step failed")):
                        rec["status"] = "error"
                    else:
                        rec["status"] = "refused-writer"
                out.append(rec)
                continue
            try:
                stats = json.loads(output)
                decoy = stats["decoy_bytes"]
                secret = int(stats["secret_bytes"])
            except (ValueError, KeyError, TypeError) as error:
                out.append(dict(rec, status="invalid", reason=f"unreadable writer statistics: {error!r}"[:400]))
                continue
            code, output, _ = run([a.lab, "read", saved, *args, str(secret),
                                   "-" if decoy is None else str(decoy)], directory,
                                  time_limit(row, READBACK_PER_MEGAPIXEL))
            try:
                recovered = code == 0 and json.loads(output)["recovered"] is True and stats["read_back"] is True
            except (ValueError, KeyError, TypeError):
                recovered = False
            rec.update(stats=stats, recovered=recovered)
            if not recovered or (float(share) > 0 and not stats["secret_bytes"]):
                rec.update(status="readback-failed", reason="synthetic payload failed closed-file read-back")
            else:
                try:
                    rec["files"], rec["luma_sites_sha256"] = save_result(a, path, v, directory, cover, stats)
                except (InvalidResult, KeyError, TypeError, ValueError) as error:
                    # This variant's result only: the group's other variants keep theirs (AUD-020-FUN007).
                    out.append(dict(rec, status="invalid", reason=str(error)[:400] or repr(error)))
                    continue
                except OSError as error:
                    # A full disk is no result: the job is tried again (is_lost). Any other failure to keep
                    # this variant's files is its own error; the variants before it keep their results.
                    if error.errno == errno.ENOSPC:
                        raise
                    out.append(dict(rec, status="error", reason=f"the result could not be kept: {error!r}"[:400]))
                    continue
                rec["files_sha256"] = {path: file_hash(os.path.join(a.work, path)) for path in rec["files"]}
                rec["jpeg_sha256"] = rec["files_sha256"][rec["files"][-1]]
                rec.update(status="ok", reason=None, changes=stats["changes"])
            out.append(rec)
    return out


def nonzero_ac(y, vr, vc):
    """The non-zero AC coefficients of the full blocks of a luminance: what the stego-core uses as the rate denominator."""
    return int(np.count_nonzero(np.asarray(y)[:vr, :vc].reshape(vr * vc, 64)[:, 1:]))


def stamp_of(file):
    """A file's size and modification time, or None when it is not there: what ties a kept count to
    its file. A stat check, not a digest of the content."""
    try:
        found = os.stat(file)
    except OSError:
        return None
    return [found.st_size, found.st_mtime_ns]


def count_job(task):
    """One photo's number of non-zero coefficients, for the memory plan of the jobs whose trellis path
    depends on it, with the file's stamp as it was before the read."""
    a, row = task
    file = os.path.join(a.photos, row["path"])
    stamp = stamp_of(file)
    jpeg = jpeglib.read_dct(file)
    vr, vc = jpeg.height // 8, jpeg.width // 8
    return dict(path=row["path"], file=stamp, positions=63 * vr * vc, nonzero=nonzero_ac(jpeg.Y, vr, vc))


def keep_count(a, suffix, path, nonzero, positions, stamp):
    """The number a job found in its photo (Recount), for the next run's plan."""
    with open_append(os.path.join(a.work, f"nonzero{suffix}.jsonl")) as log:
        log.write(json.dumps(dict(path=path, file=stamp, positions=positions, nonzero=nonzero)) + "\n")


def nonzero_counts(a, grouped_tasks, folders, suffix, kills, budget, progress, pool_of=ProcessPoolExecutor):
    """{photo: its number of non-zero AC coefficients} for the stego-core jobs that are still to
    do and whose memory plan needs it (base.path_needs_count). A photo is read once: the number is kept
    in nonzero{suffix}.jsonl of this pod's own tree (a.work; a helper's is never taken into the shared
    tree, and whoever goes on with its share counts again), where a later run and every other profile
    find it for as long as the file keeps its size and modification time. That is a stat check, not a
    digest, so the job itself counts again before its writer runs (core_job).

    A count is one job of the pool: planned by the photo's memory, with the time limit of one CLI run
    and the progress watcher's eye on it. A count that failed leaves the photo without a number, and
    its jobs are planned with every position. A count whose worker died ends the run with exit 3, as a
    lost capacity analysis does; one that KILLS_BEFORE_ERROR runs left unfinished (wedged) is given up,
    and the photo is planned with every position. None of this is a record about a writer."""
    wanted = {}
    for _, r, group in grouped_tasks:
        if (path_needs_count(group[0]["rule"], [v["bytes"] for v in group])
                and not left_unfinished(kills, (r, [v["name"] for v in group]))):
            wanted[r["path"]] = r
    if not wanted:
        return {}
    known = {}
    for folder in folders:
        for name in ("nonzero.jsonl", f"nonzero{suffix}.jsonl"):
            known.update(done_keys(os.path.join(folder, name), lambda r: r["path"]))
    stamps = {path: stamp_of(os.path.join(a.photos, path)) for path in wanted}
    need = [r for path, r in wanted.items() if path not in known or known[path].get("file") != stamps[path]]
    lost, started = 0, time.time()
    if need:
        with pool_of(a.jobs) as pool, open_append(os.path.join(a.work, f"nonzero{suffix}.jsonl")) as log:
            given_up = {r["path"] for r in need if kills.get((r["path"], "nonzero"), 0) >= KILLS_BEFORE_ERROR}
            for path in sorted(given_up):
                known[path] = dict(path=path, file=stamps[path], positions=None, nonzero=None,
                                   error=f"the count was left unfinished by {KILLS_BEFORE_ERROR} runs (wedged)")
                log.write(json.dumps(known[path]) + "\n")
            log.flush()
            items = [(count_job, (a, r), memory_of(r), (r, ["nonzero"])) for r in need if r["path"] not in given_up]
            watch = Watch(progress, {(r["path"], ("nonzero",)): time_limit(r, READBACK_PER_MEGAPIXEL) for r in need})
            for i, (f, (r, _)) in enumerate(budgeted(pool, items, budget, a.jobs, watch), 1):
                try:
                    rec = f.result()
                except Exception as error:  # noqa: BLE001 - lost (retried) or recorded below
                    if is_lost(error):
                        lost += 1
                        print(f"count lost {r['path']}: {error!r}"[:300], file=sys.stderr, flush=True)
                        continue
                    # The photo could not be read: its jobs are planned with every position.
                    rec = dict(path=r["path"], file=stamps[r["path"]], positions=None, nonzero=None, error=repr(error)[:400])
                log.write(json.dumps(rec) + "\n")
                log.flush()
                known[rec["path"]] = rec
                if i % 200 == 0 or i == len(items):
                    print(f"non-zero counts {i}/{len(items)}, {time.time() - started:.0f} s", flush=True)
    if lost:
        print(f"{lost} count jobs lost (a worker died); run again to retry them", flush=True)
        sys.exit(3)
    return {path: known[path]["nonzero"] for path in wanted if known.get(path, {}).get("nonzero") is not None}


def writer_items(grouped_tasks, nonzero=None):
    """The jobs of the stego step as base.budgeted takes them: (function, task, estimated GB, key). A
    stego-core job's variants share one rule (they are grouped by it), so the first one's rule
    is the job's. `nonzero`: nonzero_counts' numbers by photo; a job whose plan uses its photo's number
    is given it, and checks it against the photo before its writer runs."""
    items = []
    for a, row, group in grouped_tasks:
        rule, payloads = group[0]["rule"], [v["bytes"] for v in group]
        count = (nonzero or {}).get(row["path"]) if path_needs_count(rule, payloads) else None
        items.append((core_job, (a, row, group, count), memory_of(row) + trellis_gb(row, rule, payloads, count),
                      (row, [v["name"] for v in group])))
    return items


def verify_writer_files(work, record):
    """Check the saved JPEG, change list and selection map as one writer result."""
    stem = os.path.join("changes", record["variant"], record["path"])
    jpeg = os.path.join("stego", record["variant"], record["path"])
    expected = {stem + ".npz", stem + ".pmap.npy", jpeg}
    digests = record.get("files_sha256") or {}
    if set(record.get("files") or []) != expected or set(digests) != expected:
        raise ValueError(f"{jpeg}: incomplete writer artifact receipt")
    for path, digest in digests.items():
        if file_hash(os.path.join(work, path)) != digest:
            raise ValueError(f"{path}: differs from the writer receipt")
    if digests[jpeg] != record.get("jpeg_sha256"):
        raise ValueError(f"{jpeg}: conflicting writer receipts")


class RecordCheck:
    """Whether a writer record's files are its receipt's: each record is hashed at most once in a run,
    and `progress` steps after every record checked, so that a resume over a large or slow volume is not
    taken for a stalled run (AUD-020-FUN004)."""

    def __init__(self, progress=None):
        self.checked, self.progress = {}, progress

    def __call__(self, log, record):
        if record.get("status") != "ok":
            return True
        key = (os.path.dirname(os.path.abspath(log)), json.dumps(record, sort_keys=True))
        if key not in self.checked:
            try:
                verify_writer_files(os.path.dirname(log), record)
                self.checked[key] = True
            except (OSError, ValueError):
                self.checked[key] = False
            if self.progress is not None:
                self.progress.step()
        return self.checked[key]


def retire_incomplete_results(path, check=None):
    """Keep incomplete writer receipts as recovery evidence outside the canonical result log."""
    check = check or RecordCheck()
    recover_appended_record(path)
    records = [row for row, _ in jsonl_records(path, strict=True)]
    complete, incomplete = [], []
    for row in records:
        (complete if check(path, row) else incomplete).append(row)
    if not incomplete:
        return
    with open_append(path + ".incomplete.jsonl") as evidence:
        for row in incomplete:
            evidence.write(json.dumps(row) + "\n")
    with open(path + ".part", "w") as pending:
        for row in complete:
            pending.write(json.dumps(row) + "\n")
    os.replace(path + ".part", path)


def done_keys(path, key, require_files=False, check=None):
    check = check or RecordCheck()
    return {key(r): r for r in read_jsonl(path)
            if not require_files or check(path, r)}


# What chooses the photos of a variant; everything else decides the bytes written for a photo.
IDENTITY_FREE = ("max_photos", "splits")


def claim_identities(folder, variants, writer_hash):
    """The names of variants that already have results under another definition (AUD-003). The logs
    resume by photo and variant name, so a variant that changed under its name (another rule, model or
    size) would mix two writers' results; each name is bound here to the first definition that wrote."""
    os.makedirs(folder, exist_ok=True)
    clashes = []
    for v in variants:
        kept = {k: value for k, value in v.items() if k not in IDENTITY_FREE}
        if "hidden=max" in v["rule"].split(","):
            kept["hidden_policy"] = "largest-supported-record"
        mine = hashlib.sha256(json.dumps([writer_hash, kept], sort_keys=True).encode()).hexdigest()
        path = os.path.join(folder, v["name"])
        if not os.path.exists(path):
            part = f"{path}.{uuid.uuid4().hex}.part"
            with open(part, "x") as f:
                f.write(mine + "\n")
            try:
                os.link(part, path)
            except FileExistsError:
                pass
            finally:
                os.remove(part)
        with open(path) as claim:
            if claim.read().strip() != mine:
                clashes.append(v["name"])
    return clashes


def failure(row, variant, reason):
    """The record of a job that raised instead of returning one: a result about that photo."""
    return dict(path=row["path"], variant=variant, split=row["split"], band=row["band"], device=row["device"],
                megapixels=float(row["megapixels"] or 0), status="error", reason=reason[:400])


FENCE_SECONDS = 10


def variants_digest(spec):
    """SHA-256 of the variant files (comma-separated), in the order given: the list a helper's tree was
    written for."""
    digest = hashlib.sha256()
    for name in spec.split(","):
        with open(name, "rb") as stream:
            digest.update(stream.read())
    return digest.hexdigest()


def fenced(a):
    """Why this helper no longer owns its share ("" while it does): the first pod took the share over
    (the fence file), or a later start of the helper owns it (the owner file names another token)."""
    if a.fence and os.path.exists(a.fence):
        return "the first pod took this share over"
    if a.owner:
        try:
            with open(a.owner) as stream:
                current = stream.read().strip()
        except OSError:
            current = ""
        if current != a.token:
            return "a later start of this helper owns the share"
    return ""


def descendants(root):
    """The ids of the processes below `root`, read from /proc."""
    parents = {}
    for name in os.listdir("/proc"):
        if name.isdigit():
            try:
                # "pid (name) state parent ..."; the name may hold spaces and brackets.
                with open(f"/proc/{name}/stat") as stream:
                    parents[int(name)] = int(stream.read().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                continue
    found, layer = [], {root}
    while layer:
        layer = {pid for pid, parent in parents.items() if parent in layer}
        found += sorted(layer)
    return found


def signal_all(pids, sig):
    for pid in pids:
        try:
            os.kill(pid, sig)
        except OSError:
            pass


def stop_and_exit(status):
    """Ends this run at once with `status`, whatever its jobs are doing. Its workers and their writers
    are first frozen, so that none finishes a job or starts a process meanwhile; then this process
    exits, and a short-lived child kills the frozen ones by their process ids. Were they killed first,
    the main thread would see its pool break and might exit with another status before this one."""
    started = descendants(os.getpid())
    signal_all(started, signal.SIGSTOP)
    # What a worker started between the listing and its freeze.
    started = sorted(set(started) | set(descendants(os.getpid())))
    signal_all(started, signal.SIGSTOP)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)  # fork in a process with threads: the child only signals
        sweeper = os.fork()
    if sweeper == 0:
        signal_all(started, signal.SIGKILL)
        os._exit(0)
    os._exit(status)


def group_seconds(row, group):
    return len(group) * (time_limit(row, WRITE_PER_MEGAPIXEL) + time_limit(row, READBACK_PER_MEGAPIXEL))


class Progress:
    """What is in work and until when (AUD-001-BLD003). The main loop names every job that starts and
    ends and every step of its own; the watcher thread judges them and writes the progress file."""

    def __init__(self, path):
        self.completed = 0
        self.last_report = 0.0
        self.path, self.lock, self.jobs, self.stepped = path, threading.Lock(), {}, time.time()

    def started(self, job, seconds, megapixels, path, names):
        with self.lock:
            self.jobs[job] = (time.time() + seconds + STALL_GRACE + STALL_GRACE_PER_MEGAPIXEL * megapixels, path, names)
            self.stepped = time.time()

    def finished(self, job):
        with self.lock:
            self.jobs.pop(job, None)
            self.stepped = time.time()
            self.completed += 1
            if self.stepped - self.last_report >= 10:
                tick(self.completed, None, "writer jobs")
                self.last_report = self.stepped

    def step(self):
        self.stepped = time.time()

    def judge(self):
        """The jobs in work that are past their deadline (photo, names), the seconds the main loop has
        gone without a job in work and without a step (0 while jobs are in work), the number of jobs in
        work and the latest of their deadlines."""
        now = time.time()
        with self.lock:
            late = [(path, names) for deadline, path, names in self.jobs.values() if now > deadline]
            idle = 0.0 if self.jobs else now - self.stepped
            return late, idle, len(self.jobs), max((d for d, _, _ in self.jobs.values()), default=now)

    def write(self, in_work, deadline):
        """The progress file: the time, the jobs in work, the latest deadline. Whole or not at all."""
        if self.path:
            with open(self.path + ".part", "w") as f:
                f.write(f"{int(time.time())} {in_work} {int(deadline)}\n")
            os.replace(self.path + ".part", self.path)


class Watch:
    """base.budgeted's hooks: each job's time limit by its photo and names."""

    def __init__(self, progress, seconds):
        self.progress, self.seconds = progress, seconds

    def started(self, future, key):
        row, names = key
        self.progress.started(future, self.seconds.get((row["path"], tuple(names)), 4 * 3600),
                              float(row["megapixels"] or 0), row["path"], list(names))

    def finished(self, future):
        self.progress.finished(future)


def left_unfinished(kills, key):
    """True for a job (photo row, variant names) that KILLS_BEFORE_ERROR earlier runs left without a
    record: `kills` counts, by photo and variant, the times a run was stopped with the job in work
    (wedged; a job whose writer was killed is recorded by the run that sees its last kill)."""
    row, names = key
    return max(kills.get((row["path"], n), 0) for n in names) >= KILLS_BEFORE_ERROR


def watch_progress(progress, kills_path):
    """A run that is alive but wedged ends itself with exit STALL_EXIT, and the stage script runs it
    again (AUD-001-BLD003): a job in work has outlived every time limit its writers have, so its worker
    is not coming back, or the main loop stands still with nothing in work. The late jobs are counted
    like killed ones: after KILLS_BEFORE_ERROR runs a job is recorded as an error, not tried again.
    While all is well the progress file is rewritten every PROGRESS_SECONDS; when this whole process
    stands still, the file goes stale and the stage script stops the run from outside."""
    progress.write(0, time.time())
    while True:
        time.sleep(PROGRESS_SECONDS)
        late, idle, in_work, deadline = progress.judge()
        if late or idle > IDLE_SECONDS:
            why = (f"{len(late)} of {in_work} jobs in work have outlived their writers' time limits" if late
                   else f"no job in work and no step of the main loop for {idle:.0f} s")
            try:
                with open_append(kills_path) as log:
                    for path, names in late:
                        for name in names:
                            log.write(json.dumps(dict(path=path, variant=name, stalled=True)) + "\n")
            except OSError:
                pass
            print(f"STALLED: {why}; stopping what this run started (exit {STALL_EXIT})", flush=True)
            stop_and_exit(STALL_EXIT)
        progress.write(in_work, deadline)


def watch_fence(a):
    """A helper stops within seconds of losing its share, whatever its jobs are doing, and always with
    exit 5 (AUD-002-BLD002, AUD-003; stop_and_exit). Nothing a helper wrote is in the shared tree: it
    writes into its own, and only the first pod moves that on (import_share.py), never after the fence."""
    while True:
        time.sleep(FENCE_SECONDS)
        reason = fenced(a)
        if reason:
            print(f"FENCED: {reason}; stopping", flush=True)
            stop_and_exit(5)


def is_lost(error):
    """Kills from outside, a dead worker and a full disk are not results; anything else is."""
    return isinstance(error, (Lost, BrokenProcessPool, MemoryError)) or \
        (isinstance(error, OSError) and error.errno == errno.ENOSPC)


def load_variants(files):
    """The variants of one or more comma-separated manifest files, in order. Every name is a
    variant's identity in the plan, the log and the claims, so two variants, in one file or in two,
    may not share one: the run stops before it plans or writes anything."""
    variants = []
    for name in files.split(","):
        with open(name) as stream:
            variants.extend(json.load(stream))
    repeated = sorted(name for name, count in Counter(v["name"] for v in variants).items() if count > 1)
    if repeated:
        raise SystemExit(f"--variants {files}: the names {', '.join(repeated)} are given to more than one variant")
    # A screening list is the generator's own: a list edited by a key that changes what the writer does
    # (a share, another variant's seeds) never reaches it (AUD-021-API001).
    for name in files.split(","):
        with open(name) as stream:
            listed = json.load(stream)
        if listed and all(v.get("family") == "screen" for v in listed):
            from screen_variants import generated

            models = {v.get("model") for v in listed}
            profiles = list(dict.fromkeys(v.get("profile") for v in listed if v.get("mode") == 1))
            expected = generated() if models == {"juniward"} else generated(next(iter(models)), ";".join(profiles))
            if len(models) != 1 or listed != expected:
                raise SystemExit(f"--variants {name}: the screening list differs from screen_variants.py's")
    # A name is a path component of the claims, the stego files and the change lists (AUD-020-SEC007).
    try:
        for v in variants:
            plain_name(v["name"], "variant name")
            for key in ("family", "seed_of", "null_of"):
                if key in v:
                    plain_name(v[key], key)
    except ValueError as error:
        raise SystemExit(f"--variants {files}: {error}") from None
    return variants


def shard_of(path, count):
    """The share of a photo among `count` pods: its path's SHA-256 modulo `count`."""
    return int(hashlib.sha256(path.encode()).hexdigest(), 16) % count


def allowed_photos(rows, variants):
    """A variant's max_photos picks from the whole census, before sharding, so that the pods together
    write the same photos one pod would (AUD-017-FUN001: the cap has a name of its own, never the
    shard count's)."""
    allowed = {}
    for v in variants:
        for split, cap in (v.get("max_photos") or {}).items():
            allowed[(v["name"], "train" if split in ("screen", "B") else split)] = capped(rows, split, cap)
    return allowed


def in_plan(row, variant, allowed):
    """Whether the unsharded plan writes this photo for this variant."""
    if row["split"] == "train" and not training_eligible(row):
        return False
    chosen = allowed.get((variant["name"], row["split"]))
    return row["split"] in variant["splits"] and (chosen is None or row["path"] in chosen)


def planned(rows, variants, allowed):
    """Every (photo, variant) job of the unsharded plan."""
    return {(r["path"], v["name"]) for r in rows for v in variants if in_plan(r, v, allowed)}


# Exit statuses of --check-plan: planned jobs without a record (a run over the whole plan writes them),
# and records outside the plan (the pods wrote other photos than one pod would: a new work folder).
PLAN_MISSING, PLAN_OUTSIDE = 7, 8


def check_plan(work, rows, variants):
    """The records of the joint log against the frozen plan (AUD-017-FUN001): (the planned jobs without
    a record, the records of a listed variant outside the plan), each sorted. A record is a result or
    an error about the program. The log alone is read: the files of a result are checked where they are
    read (windows.py verifies every writer receipt), and a run of the writer retires a result whose
    files are incomplete before it resumes."""
    plan = planned(rows, variants, allowed_photos(rows, variants))
    recorded = set(done_keys(os.path.join(work, "stego.jsonl"), lambda r: (r["path"], r["variant"])))
    names = {v["name"] for v in variants}
    return sorted(plan - recorded), sorted(k for k in recorded - plan if k[1] in names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--census", required=True)
    ap.add_argument("--variants", required=True, help="variants JSON; several files comma-separated")
    ap.add_argument("--photos", default="", help="the photos (required unless --check-plan)")
    ap.add_argument("--lab", default="", help="pinned stego-lab executable (required unless --check-plan)")
    ap.add_argument("--work", required=True)
    ap.add_argument("--check-plan", action="store_true",
                    help="write nothing: compare --work's stego.jsonl (after merge_shards.py) with the unsharded "
                    "plan of the census and variants; exit 8 when a record lies outside the plan, 7 when a "
                    "planned job has no record")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--memory-gb", type=float, default=0,
                    help="memory for the writers' estimates (default: 85 %% of the cgroup's or machine's)")
    ap.add_argument("--limit", type=int, default=0, help="at most this many photos per split")
    ap.add_argument("--only", default="", help="comma-separated variant names")
    ap.add_argument("--fence", default="", help="a helper pod's share: stop (exit 5) as soon as this file "
                    "exists, because the first pod took the share over")
    ap.add_argument("--owner", default="", help="a helper pod's share: the file that names the start of the "
                    "helper that owns it; stop (exit 5) when it names another than --token")
    ap.add_argument("--token", default="", help="this start of the helper")
    ap.add_argument("--base", default="", help="a helper pod: the shared tree, whose logs say what is done; "
                    "--work is then the helper's own tree, the only place it writes (default: --work)")
    ap.add_argument("--progress", default="", help="a file this run rewrites every half minute while it is "
                    "healthy; the stage script stops a run whose file goes stale")
    ap.add_argument("--shard", default="", help="I/N: this pod takes the photos whose SHA-256 is I mod N "
                    "and writes stego-shard-I.jsonl and capacity-shard-I.jsonl (several CPU pods on one volume; "
                    "merge_shards.py joins them)")
    a = ap.parse_args()
    shard_index = shard_count = None
    if a.shard:
        try:
            shard_index, shard_count = map(int, a.shard.split("/"))
        except ValueError:
            ap.error("--shard must be I/N")
        if not 0 <= shard_index < shard_count:
            ap.error("--shard requires 0 <= I < N")
    if a.check_plan:
        if a.shard or a.limit or a.only:
            ap.error("--check-plan compares the whole plan: no --shard, --limit or --only")
        with open(a.census, newline="") as stream:
            rows = list(csv.DictReader(stream))
        variants = load_variants(a.variants)
        missing, outside = check_plan(a.work, rows, variants)
        for label, keys in (("planned jobs without a record", missing), ("records outside the plan", outside)):
            if keys:
                shown = ", ".join(f"{path} {name}" for path, name in keys[:10])
                print(f"PLAN MISMATCH: {len(keys)} {label}: {shown}{' ...' if len(keys) > 10 else ''}",
                      file=sys.stderr, flush=True)
        if outside or missing:
            sys.exit(PLAN_OUTSIDE if outside else PLAN_MISSING)
        print(f"plan check: every planned job of {len(variants)} variants has its record", flush=True)
        sys.exit(0)
    if not a.photos or not a.lab:
        ap.error("--photos and --lab are required to write")
    a.base = a.base or a.work
    os.makedirs(os.path.join(a.work, "scratch"), exist_ok=True)
    if a.fence or a.owner:
        reason = fenced(a)
        if reason:
            print(f"FENCED: {reason}; nothing to do", flush=True)
            sys.exit(5)
        threading.Thread(target=watch_fence, args=(a,), daemon=True).start()
    if a.token:
        # What this tree is: import_share.py takes it only for this start, share and variant list.
        with open(os.path.join(a.work, "owner.json"), "w") as stream:
            json.dump(dict(token=a.token, shard=a.shard, variants=variants_digest(a.variants)), stream)
    with open(a.census, newline="") as stream:
        rows = list(csv.DictReader(stream))
    if a.limit:
        kept, per_split = [], {}
        for r in rows:
            per_split[r["split"]] = per_split.get(r["split"], 0) + 1
            if per_split[r["split"]] <= a.limit:
                kept.append(r)
        rows = kept
    variants = load_variants(a.variants)
    if a.only:
        wanted = set(a.only.split(","))
        variants = [v for v in variants if v["name"] in wanted]
    if a.limit < 0 or a.jobs < 1 or not variants:
        ap.error("provide at least one variant, a nonnegative photo limit and a positive job count")
    for v in variants:
        if v.get("writer") != "stego-core" or not str(v["bytes"]).startswith("rate:"):
            ap.error(f"{v['name']}: expected a stego-core variant with a coded rate")
    version = subprocess.check_output([a.lab, "--version"], text=True).strip()
    if not version.startswith("stego-lab "):
        ap.error("expected the stego-lab version line")
    clashes = claim_identities(os.path.join(a.base, "variant-ids"), variants, file_hash(a.lab))
    if clashes:
        sys.exit(f"VARIANTS CHANGED under names that already have results: {', '.join(clashes[:10])} "
                 f"({len(clashes)} in all). Give the changed variants new names, or remove their results and "
                 f"their files in {os.path.join(a.base, 'variant-ids')}")
    allowed = allowed_photos(rows, variants)
    suffix = ""
    if a.shard:
        rows = [r for r in rows if shard_of(r["path"], shard_count) == shard_index]
        suffix = f"-shard-{shard_index}"
    # Photos in hash order, not census order: the census keeps a set's photos together, and 32 of
    # the 100 MP camera originals at once would not fit in a pod's memory.
    rows.sort(key=lambda r: hashlib.sha256(r["path"].encode()).hexdigest())
    write_photos(a, rows, variants, allowed, suffix, version)


def write_photos(a, rows, variants, allowed, suffix, version):
    # The jobs that earlier runs left unfinished, killed or wedged, by photo and variant ("capacity" for
    # the analysis): after KILLS_BEFORE_ERROR runs a job is recorded as an error, not tried again.
    kills_path = os.path.join(a.work, f"lost{suffix}.jsonl")
    kills = {}
    for r in read_jsonl(kills_path):
        kills[(r["path"], r["variant"])] = kills.get((r["path"], r["variant"]), 0) + 1
    # The watcher of this run's progress (AUD-001-BLD003).
    progress = Progress(a.progress)
    threading.Thread(target=watch_progress, args=(progress, kills_path), daemon=True).start()
    budget = a.memory_gb or memory_budget()
    folders = list(dict.fromkeys((a.base, a.work)))
    lost = 0
    progress.step()
    # Every finished record is checked once and the main loop steps after each, however many logs name
    # it (AUD-020-FUN004).
    check = RecordCheck(progress)
    log_path = os.path.join(a.work, f"stego{suffix}.jsonl")
    retire_incomplete_results(log_path, check)
    if suffix and a.work == a.base:
        retire_incomplete_results(os.path.join(a.work, "stego.jsonl"), check)
    done = {}
    for folder in folders:
        for name in dict.fromkeys(("stego.jsonl", f"stego{suffix}.jsonl")):
            done.update(done_keys(os.path.join(folder, name), lambda r: (r["path"], r["variant"]), True, check))
    covers = {}
    for record in done.values():
        if record.get("status") != "ok":
            continue
        path = record["path"]
        if path not in covers:
            covers[path] = file_hash(os.path.join(a.photos, path))
            progress.step()
        if covers[path] != record.get("cover_sha256"):
            raise ValueError(f"{path}: cover differs from the retained writer result")
    def wanted(r, v):
        return in_plan(r, v, allowed) and (r["path"], v["name"]) not in done
    groups = {}
    for row in rows:
        for v in variants:
            if wanted(row, v):
                key = row["path"], v["model"], v["rule"]
                groups.setdefault(key, (a, row, []))[2].append(v)
    pending = list(groups.values())
    print(f"{len(pending)} stego-core jobs on {a.jobs} processes ({version})", flush=True)
    nonzero = nonzero_counts(a, pending, folders, suffix, kills, budget, progress)
    progress.step()
    counts, recounted = {}, 0
    started = time.time()
    items = writer_items(pending, nonzero)
    seconds = {(r["path"], tuple(v["name"] for v in group)): group_seconds(r, group) for _, r, group in pending}
    given_up = [item[3] for item in items if left_unfinished(kills, item[3])]
    items = [item for item in items if not left_unfinished(kills, item[3])]
    total = len(items)
    progress.step()
    with ProcessPoolExecutor(a.jobs) as pool, open_append(log_path) as log, open_append(kills_path) as kill_log:
        # Recorded as errors, not tried again.
        for row, names in given_up:
            for name in names:
                rec = failure(row, name, f"left unfinished by {KILLS_BEFORE_ERROR} runs (killed or wedged)")
                log.write(json.dumps(rec) + "\n")
                counts[rec["status"]] = counts.get(rec["status"], 0) + 1
        log.flush()
        for i, (f, (row, names)) in enumerate(budgeted(pool, items, budget, a.jobs, Watch(progress, seconds)), 1):
            try:
                recs = f.result()
            except Exception as error:  # noqa: BLE001 - lost (retried) or recorded as an error
                if isinstance(error, Recount):
                    # Neither a result nor a kill: the photo's number is kept, and the job stays to do.
                    keep_count(a, suffix, *error.args)
                    recounted += 1
                    print(f"count changed {row['path']} {names}: the photo has {error.args[1]} non-zero coefficients, "
                          f"its plan was made with another number; planned again by the next run", flush=True)
                    continue
                if isinstance(error, (Killed, MemoryError)):
                    for name in names:
                        kills[(row["path"], name)] = kills.get((row["path"], name), 0) + 1
                        kill_log.write(json.dumps(dict(path=row["path"], variant=name)) + "\n")
                    kill_log.flush()
                if is_lost(error) and max(kills.get((row["path"], n), 0) for n in names) < KILLS_BEFORE_ERROR:
                    lost += 1
                    print(f"stego lost {row['path']} {names}: {error!r}"[:300], file=sys.stderr, flush=True)
                    continue
                reason = (f"out of memory {KILLS_BEFORE_ERROR} times: {error!r}" if isinstance(error, (Killed, MemoryError))
                          else f"exception: {error!r}")
                recs = [failure(row, name, reason) for name in names]
            for rec in recs if isinstance(recs, list) else [recs]:
                log.write(json.dumps(rec) + "\n")
                counts[rec.get("status")] = counts.get(rec.get("status"), 0) + 1
            log.flush()
            if i % 200 == 0 or i == total:
                rate = i / max(1.0, time.time() - started)
                print(f"stego {i}/{total} {counts}, {rate * 3600:.0f}/h, "
                      f"{(total - i) / max(rate, 1e-9) / 3600:.1f} h left", flush=True)
    if recounted:
        print(f"{recounted} jobs wait for a new plan (their photos' counts changed); run again to do them", flush=True)
    if lost:
        print(f"{lost} jobs lost (a writer or worker was killed); run again to retry them", flush=True)
    if lost or recounted:
        sys.exit(3)
    # "error" records (a writer crash or timeout on a photo) are results about the program, not a
    # failure of this run.
    sys.exit(0)


if __name__ == "__main__":
    main()
