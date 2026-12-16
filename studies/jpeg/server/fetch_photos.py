"""Downloads the public photos of photos.jsonl onto the server and checks every file.

Each line of photos.jsonl names a photo by its relative path (the same as on the laptop), its
source and its check: plain files are downloaded and compared with their SHA-256; CSAFE photos are
read out of the remote figshare ZIP archives with one HTTP range request each, inflated and
compared with the archive's CRC-32 (and with the SHA-256 when the laptop has the photo).
A row of kind "upload" (a Flickr original held locally, pinned by flickr_originals.py) is
never downloaded: its file must already be under --dest with the listed SHA-256. A row that
names the original's width and height (Flickr) accepts only a JPEG of that size, in either
orientation, whose EXIF names a camera make or model (original_problem), so that a reduced copy
served in place of the original is refused; a file of an earlier download that fails this is
moved aside (`.not-original`) and its receipt removed before the photo is fetched again.
Rerunning skips verified files, so an interrupted download continues where it stopped. Each host
gets a few parallel connections at most. Network errors, HTTP 408, 429 and 5xx, and a file that
fails its check (size, digest, a truncated or undecodable JPEG) are tried again; a 404 or 410 or
Flickr's "photo unavailable" image (the source removed the photo), another 4xx, a file that is not
the original and a missing upload are not, and fetch-report.json names the reason of every
failure. Needs Python 3.8+ and curl.

  python3 -I fetch_photos.py photos.jsonl --dest /workspace/photos
  options: --sets SET,... --limit N (per set, for a test) --resolve HOST:443:IP (as curl's)
Exit code 0 only when every selected photo is present and verified.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves the script's folder out
from workdone import tick  # noqa: E402
from logs import read_lines, read_text  # noqa: E402

UA = "MnemoCodeResearchFetcher/1.0 (steganalysis research; public photo datasets)"
PER_HOST = {"lesc.dinfo.unifi.it": 4, "ndownloader.figshare.com": 8, "upload.wikimedia.org": 2,
            "img.photographyblog.com": 2, "alaska.utt.fr": 2,
            "kisi.pcz.pl": 2}
# Room for the ZIP local header after the member's offset: 30 bytes, the name and the extra field.
LOCAL_HEADER_ROOM = 30 + 1024


class Permanent(RuntimeError):
    """A failure that another attempt cannot change; `reason` names it in fetch-report.json."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def host_of(url):
    return re.sub(r"^https?://([^/]+).*", r"\1", url)


def ca_bundle(dest, extra):
    """The system CA bundle plus one intermediate certificate that a site leaves out of its chain
    (verification stays on; the intermediate itself must chain to a system root)."""
    out = os.path.join(dest, ".ca", os.path.basename(extra) + ".bundle.pem")
    if not os.path.exists(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        system = next(p for p in ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")
                      if os.path.exists(p))
        here = os.path.dirname(os.path.abspath(__file__))
        with open(out + ".part", "w") as f:
            f.write(read_text(system) + "\n" + read_text(os.path.join(here, extra)))
        os.replace(out + ".part", out)
    return out


# Where Flickr redirects a request for a photo it no longer has (an image, with HTTP 200).
GONE_PAGES = ("photo_unavailable",)


def curl(url, out, resolve, byte_range=None, cacert=None):
    """curl itself tries timeouts, refused connections and HTTP 408, 429, 500, 502, 503 and 504
    again (after Retry-After when the server sends one); get() tries other network errors and 5xx
    again. A 404 or 410 and any other 4xx raise Permanent: another attempt would get the same
    answer; so does a redirect to Flickr's "photo unavailable" image."""
    cmd = ["curl", "-fsSL", "--retry", "5", "--retry-delay", "10", "--retry-connrefused",
           "--connect-timeout", "30", "--max-time", "1800", "-A", UA, "-o", out,
           "-w", "%{http_code} %{url_effective}"]
    if cacert:
        cmd += ["--cacert", cacert]
    for r in resolve:
        cmd += ["--resolve", r]
    if byte_range:
        cmd += ["-r", f"{byte_range[0]}-{byte_range[1]}"]
    run = subprocess.run(cmd + [url], capture_output=True, text=True)
    status, _, final = run.stdout.strip().partition(" ")
    if run.returncode == 0 and any(page in final for page in GONE_PAGES):
        raise Permanent("gone", f"redirected to {final[:200]}")
    if run.returncode != 0:
        message = f"curl exit {run.returncode}, HTTP {status or 'none'}: {run.stderr.strip()[:200]}"
        if status in ("404", "410"):
            raise Permanent("gone", message)
        if status.startswith("4") and status not in ("408", "429"):
            raise Permanent(f"http-{status}", message)
        raise RuntimeError(message)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha1_of(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# Start-of-frame markers: every one but DHT (C4), JPG (C8) and DAC (CC).
FRAME_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def jpeg_header(path):
    """(complete, size, exif) of a JPEG. Complete: its header segments are whole and its first image
    ends (the markers are walked to the first scan, and an end-of-image marker must follow it; inside
    the entropy-coded data every 0xFF is stuffed, so FF D9 is a real marker). A truncated download
    fails this. Size: (width, height) from the first frame header before the scan, or None. Exif:
    the payload of the first APP1 segment that starts with "Exif\\0\\0", or b""."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:3] != b"\xff\xd8\xff":
        return False, None, b""
    i, size, exif = 2, None, b""
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return False, size, exif
        marker = data[i + 1]
        if marker == 0xFF:  # fill byte
            i += 1
            continue
        if marker in (0x01,) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if length < 2 or i + 2 + length > len(data):
            return False, size, exif
        if marker in FRAME_MARKERS and size is None and length >= 8:
            size = (int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big"))
        if marker == 0xE1 and not exif and data[i + 4:i + 10] == b"Exif\0\0":
            exif = data[i + 10:i + 2 + length]
        if marker == 0xDA:
            return data.find(b"\xff\xd9", i + 2 + length) >= 0, size, exif
        i += 2 + length
    return False, size, exif


def jpeg_frame(path):
    """(complete, size) of a JPEG, as jpeg_header gives them."""
    return jpeg_header(path)[:2]


def is_complete_jpeg(path):
    return jpeg_header(path)[0]


def camera_tags(tiff):
    """(Make, Model) of the first image directory of an EXIF (TIFF) payload; empty strings when a
    tag is missing or the structure is broken."""
    order = {b"II*\0": "<", b"MM\0*": ">"}.get(tiff[:4])
    if order is None:
        return "", ""
    found = {}
    try:
        start = struct.unpack(order + "I", tiff[4:8])[0]
        for k in range(struct.unpack(order + "H", tiff[start:start + 2])[0]):
            entry = tiff[start + 2 + 12 * k:start + 14 + 12 * k]
            tag, kind, count = struct.unpack(order + "HHI", entry[:8])
            if tag in (0x010F, 0x0110) and kind == 2:
                offset = struct.unpack(order + "I", entry[8:12])[0]
                value = entry[8:8 + count] if count <= 4 else tiff[offset:offset + count]
                found[tag] = value.split(b"\0")[0].decode("latin-1").strip()
    except struct.error:
        pass
    return found.get(0x010F, ""), found.get(0x0110, "")


def original_problem(row, path):
    """None when the row names no size (every list but Flickr's) or the file can be the original;
    otherwise why not. The original has the listed width and height in either order (the list gives
    the original's size, the frame its stored one) and EXIF that names a camera make or model (every
    row of the list names a model). Flickr has answered requests for an original with a reduced copy
    of about 1,024 pixels without EXIF; for an original no larger than that (482 of the list), only
    the missing EXIF tells the copy apart."""
    if not (row.get("width") and row.get("height")):
        return None
    _, size, exif = jpeg_header(path)
    if size is None or sorted(size) != sorted((row["width"], row["height"])):
        found = "no frame size" if size is None else f"{size[0]}x{size[1]}"
        return f"{found}, the list names {row['width']}x{row['height']}: not the original"
    if not any(camera_tags(exif)):
        return "no EXIF camera make or model: not the original"
    return None


# Native decoders run in a separate process. A decoder abort is a failed file, so the other
# hosts and their retry accounting remain alive. Bound concurrent full-image allocations.
DECODE_SLOTS = threading.BoundedSemaphore(2)


def decode_components(path):
    import jpeglib
    image = jpeglib.read_dct(path)
    components = ("Y", "Cb", "Cr", "K")
    if image.num_components not in (1, 3, 4):
        return False
    for name in components[:image.num_components]:
        array = getattr(image, name)
        if array is None or array.ndim != 4 or array.shape[-2:] != (8, 8) or not array.size:
            return False
    return True


def decodes(path):
    decoder = shutil.which("djpeg")
    command = ([decoder, "-outfile", os.devnull, path] if decoder else
               [sys.executable, "-I", os.path.abspath(__file__), "--decode-file", path])
    with DECODE_SLOTS:
        try:
            run = subprocess.run(command, capture_output=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as error:
            print(f"JPEG verification failed for {path}: {error}", file=sys.stderr, flush=True)
            return False
    if run.returncode:
        print(f"JPEG verification failed for {path}: {command[0]} exit {run.returncode}, "
              f"SHA-256 {sha256_of(path)}, {run.stderr[-300:].decode(errors='replace')}", file=sys.stderr, flush=True)
    return run.returncode == 0


def verified(row, path):
    """Size and hash when the list has them; a list without either (IMAGINE) lets in only complete
    JPEGs (is_complete_jpeg); an incomplete file, or one that is not the listed original (its width
    and height, EXIF camera tags: original_problem), is downloaded again."""
    if not os.path.exists(path) or (row.get("bytes") and os.path.getsize(path) != row["bytes"]):
        return False
    if original_problem(row, path):
        return False
    if row.get("sha256"):
        return sha256_of(path) == row["sha256"]
    if row.get("sha1"):
        return sha1_of(path) == row["sha1"]
    if row.get("crc") is not None:
        with open(path, "rb") as f:
            return zlib.crc32(f.read()) == row["crc"]
    return is_complete_jpeg(path) and decodes(path)


def needs_download_receipt(row):
    return not (row.get("sha1") or row.get("sha256") or row.get("crc") is not None)


def download_receipt_holds(row, path, digest=None):
    """Check the first acquisition of a source without a published content digest."""
    try:
        with open(os.fspath(path) + ".download.json") as stream:
            receipt = json.load(stream)
        return receipt == dict(url=row["url"], sha256=digest or sha256_of(path))
    except (OSError, ValueError):
        return False


def fetch_http(row, target, resolve, dest):
    part = target + ".part"
    cacert = ca_bundle(dest, row["ca_extra"]) if row.get("ca_extra") else None
    curl(row["url"], part, resolve, cacert=cacert)
    return part


def fetch_zip(row, target, resolve, dest):
    part = target + ".part"
    raw_path = target + ".zipraw"
    start = row["offset"]
    curl(row["url"], raw_path, resolve, (start, start + LOCAL_HEADER_ROOM + row["csize"] - 1))
    with open(raw_path, "rb") as f:
        raw = f.read()
    os.remove(raw_path)
    if raw[:4] != b"PK\x03\x04":
        raise RuntimeError("no ZIP local header at the recorded offset")
    nlen, xlen = struct.unpack("<HH", raw[26:30])
    data = raw[30 + nlen + xlen: 30 + nlen + xlen + row["csize"]]
    if len(data) != row["csize"]:
        raise RuntimeError("short range response")
    if row["method"] == 8:
        data = zlib.decompress(data, -15)
    elif row["method"] != 0:
        raise RuntimeError(f"compression method {row['method']}")
    if len(data) != row["bytes"] or zlib.crc32(data) != row["crc"]:
        raise RuntimeError("CRC-32 or size mismatch")
    with open(part, "wb") as f:
        f.write(data)
    return part


def get(row, dest, resolve):
    target = os.path.join(dest, row["path"])
    unbound = needs_download_receipt(row)
    if verified(row, target) and (not unbound or download_receipt_holds(row, target)):
        return "kept"
    if row["kind"] == "upload":
        raise Permanent("not-uploaded", "the pinned original is missing or differs from its SHA-256: "
                        "upload it as RUNPOD.md describes (flickr_originals.py)")
    if unbound and os.path.exists(target) and original_problem(row, target):
        # An earlier download that is not the original (an older fetcher kept reduced copies): its
        # receipt would let the photo check accept it whatever this download brings. The file is
        # kept aside, out of every list path, in case its row's size is the error.
        os.replace(target, target + ".not-original")
        if os.path.exists(target + ".download.json"):
            os.remove(target + ".download.json")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    last = None
    for attempt in range(3):
        try:
            part = (fetch_zip if row["kind"] == "zip" else fetch_http)(row, target, resolve, dest)
            if row.get("bytes") and os.path.getsize(part) != row["bytes"]:
                raise RuntimeError(f"{os.path.getsize(part)} bytes, expected {row['bytes']}")
            if row.get("sha256") and sha256_of(part) != row["sha256"]:
                raise RuntimeError("SHA-256 mismatch")
            if row.get("sha1") and sha1_of(part) != row["sha1"]:
                raise RuntimeError("SHA-1 mismatch")
            if not is_complete_jpeg(part) or not decodes(part):
                raise RuntimeError("not a complete, decodable JPEG")
            if problem := original_problem(row, part):
                raise Permanent("not-original", problem)
            if unbound:
                receipt = target + ".download.json"
                with open(receipt + ".part", "w") as stream:
                    json.dump(dict(url=row["url"], sha256=sha256_of(part)), stream)
                os.replace(receipt + ".part", receipt)
            os.replace(part, target)
            return "new"
        except Exception as error:  # noqa: BLE001 - other failures are retried, then reported
            last = error
            for leftover in (target + ".part", target + ".zipraw"):
                if os.path.exists(leftover):
                    os.remove(leftover)
            if isinstance(error, Permanent):
                raise
            time.sleep(15 * (attempt + 1))
    raise RuntimeError(str(last))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("list")
    ap.add_argument("--dest", default="/workspace/photos")
    ap.add_argument("--sets", default="", help="comma-separated sets; all when empty")
    ap.add_argument("--limit", type=int, default=0, help="at most this many photos per set (a test)")
    ap.add_argument("--resolve", action="append", default=[], help="HOST:443:IP, passed to curl")
    a = ap.parse_args()
    if a.limit < 0:
        ap.error("--limit must be nonnegative")
    rows = [json.loads(line) for line in read_lines(a.list) if line.strip()]
    if a.sets:
        wanted = set(a.sets.split(","))
        rows = [r for r in rows if r["set"] in wanted]
    if a.limit:
        seen = Counter()
        rows = [r for r in rows if seen.update([r["set"]]) or seen[r["set"]] <= a.limit]
    total = sum(r.get("bytes") or 0 for r in rows)
    print(f"{len(rows)} photos, {total / 1e9:.1f} GB, to {a.dest}", flush=True)
    by_host = defaultdict(list)
    for r in rows:  # uploaded originals are only checked: they take no connection to their host
        by_host["upload" if r["kind"] == "upload" else host_of(r["url"])].append(r)
    lock = threading.Lock()
    status = Counter()
    failures = []
    done_bytes = [0]
    started = time.time()

    def work(host_rows, host):
        with ThreadPoolExecutor(PER_HOST.get(host, 2)) as pool:
            futures = {pool.submit(get, r, a.dest, a.resolve): r for r in host_rows}
            for future in as_completed(futures):
                r = futures[future]
                try:
                    outcome = future.result()
                except Exception as error:  # noqa: BLE001
                    outcome = "failed"
                    with lock:
                        failures.append(dict(path=r["path"], url=r["url"], error=str(error),
                                             reason=getattr(error, "reason", "error")))
                with lock:
                    status[outcome] += 1
                    done_bytes[0] += r.get("bytes") or 0
                    n = sum(status.values())
                    tick(n, len(rows), "photos fetched")
                    if n % 200 == 0 or n == len(rows):
                        rate = done_bytes[0] / 1e6 / max(1.0, time.time() - started)
                        print(f"{n} of {len(rows)}: {dict(status)}, {done_bytes[0] / 1e9:.1f} of"
                              f" {total / 1e9:.1f} GB, {rate:.0f} MB/s", flush=True)

    threads = [threading.Thread(target=work, args=(rs, h)) for h, rs in by_host.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    reasons = dict(Counter(item["reason"] for item in failures))
    report = dict(roster_sha256=sha256_of(a.list), photos=len(rows), status=dict(status), failures=failures,
                  failure_reasons=reasons,
                  minutes=round((time.time() - started) / 60, 1))
    target = os.path.join(a.dest, "fetch-report.json")
    with open(target + ".part", "w") as f:
        json.dump(report, f, indent=1)
    os.replace(target + ".part", target)
    print(json.dumps(dict(status=report["status"], failures=len(failures), failure_reasons=reasons,
                          minutes=report["minutes"])))
    for item in failures[:20]:
        print("FAILED", item["reason"], item["path"], item["error"])
    sys.exit(0 if not failures and len(rows) == status["new"] + status["kept"] else 1)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--decode-file":
        sys.exit(0 if decode_components(sys.argv[2]) else 1)
    main()
