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
moved aside (`.not-original`) and its receipt removed before the photo is fetched again, as is any
other earlier file without a published digest that this fetcher does not keep, such as one that fails
the strict decode check or has no receipt (`.not-kept`). A file already there, a new download and an
upload pass the same checks (accept_photo); a decode check that passed is recorded under --dest
(decode-checks.jsonl) by the file's SHA-256 and the decoder's version, and is not repeated for those
bytes. A refused file with a published digest stays where it is, since a new one would be the same, and
so does a file, with its receipt, when the decoder gives no answer (it did not start, or ran out of
time), a failure to try again. The receipt step (source_roster.py) leaves out every photo that
fetch-report.json names as a failure.
Rerunning skips verified files, so an interrupted download continues where it stopped. Each host
gets a few parallel connections at most. Network errors, HTTP 408, 429 and 5xx, and a file that
fails its check (size, digest, a truncated or undecodable JPEG) are tried again; a 404 or 410 or
Flickr's "photo unavailable" image (the source removed the photo), another 4xx, a response larger
than the row allows, a file that is not the original and a missing upload are not, and
fetch-report.json names the reason of every failure. No response is read past its limit: the
listed size, the requested ZIP range, or MAX_PHOTO_BYTES for a row without a size; a ZIP member
is inflated no further than its listed size. Runs on Linux (/proc/self/statm) with Python 3.8+, jpeglib
and curl, and openssl for a host whose certificate chain is completed from a packed file.

  python3 -I fetch_photos.py photos.jsonl --dest /workspace/photos
  options: --sets SET,... --limit N (per set, for a test) --resolve HOST:443:IP (as curl's)
Exit code 0 only when every selected photo is present and verified.
"""
import argparse
import functools
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from workdone import tick  # noqa: E402
from logs import open_append, read_lines, read_text  # noqa: E402

UA = "MnemoCodeResearchFetcher/1.0 (steganalysis research; public photo datasets)"
PER_HOST = {"lesc.dinfo.unifi.it": 4, "ndownloader.figshare.com": 8, "upload.wikimedia.org": 2,
            "img.photographyblog.com": 2, "alaska.utt.fr": 2,
            "kisi.pcz.pl": 2}
# Room for the ZIP local header after the member's offset: 30 bytes, the name and the extra field.
LOCAL_HEADER_ROOM = 30 + 1024
# The largest response taken for a row without a listed size, and the largest file read whole: above
# Flickr's 200 MB upload limit and five times the largest listed photo (48 MB).
MAX_PHOTO_BYTES = 256 << 20
# The largest frame a photo may declare: the frozen Flickr list holds originals of up to 169 MP, and phone
# sensors reach 200 MP (16,320 x 12,240). A header that declares more is refused before any decoder
# allocates for it (AUD-020-SEC002); scenes.py and census.py give Pillow the same limit.
MAX_PHOTO_PIXELS = 220_000_000
# The JPEG processes the study reads: baseline, extended sequential and progressive Huffman coding.
# Lossless, hierarchical and arithmetic-coded frames are refused before any decoder sees them
# (AUD-021-SEC001).
SUPPORTED_FRAMES = {0xC0: "baseline", 0xC1: "extended sequential", 0xC2: "progressive"}
# Address space one decoding process may add for a photo: the coefficients of the largest frame, libjpeg's
# whole-image buffers and jpeglib's arrays.
DECODE_MEMORY = 4 << 30
# Pillow before 13.0.0 overflows a heap buffer when draft() scales a lossless frame (PYSEC-2026-4332) and
# carries 97 other advisories; every program that opens photos with Pillow refuses an older one.
PILLOW_FLOOR = (13, 0, 0)


class Permanent(RuntimeError):
    """A failure that another attempt cannot change; `reason` names it in fetch-report.json."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def host_of(url):
    return re.sub(r"^https?://([^/]+).*", r"\1", url)


def ca_bundle(dest, extra):
    """The system CA bundle plus one intermediate certificate that a site leaves out of its chain
    (verification stays on). The intermediate must be a file beside this script, named bare, and must
    chain to a system root (openssl verify) before the bundle is written: curl takes every certificate of
    the bundle as an anchor. The bundle is named by the digest of both inputs, so a changed system store
    or intermediate makes a new one (AUD-020-SEC005)."""
    if not extra or os.path.basename(extra) != extra or extra in (".", ".."):
        raise Permanent("bad-ca", f"ca_extra must name a file beside fetch_photos.py, not {extra!r}")
    system = next(p for p in ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")
                  if os.path.exists(p))
    intermediate = os.path.join(os.path.dirname(os.path.abspath(__file__)), extra)
    # openssl verify checks the first certificate of the file alone, while curl would trust every one:
    # the file must hold exactly one (CORE-55).
    pinned = read_text(intermediate)
    if pinned.count("-----BEGIN CERTIFICATE-----") != 1 or pinned.count("-----BEGIN") != 1:
        raise Permanent("bad-ca", f"{extra} must hold exactly one certificate and nothing else")
    content = read_text(system) + "\n" + pinned
    digest = hashlib.sha256(content.encode()).hexdigest()[:24]
    out = os.path.join(dest, ".ca", f"{extra}.{digest}.bundle.pem")
    if not os.path.exists(out):
        checked = subprocess.run(["openssl", "verify", "-CAfile", system, intermediate], capture_output=True, text=True)
        if checked.returncode:
            raise Permanent("bad-ca", f"{extra} does not chain to a system root: {checked.stdout[-200:]}{checked.stderr[-200:]}")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        # Workers of one host can get here together: each writes its own file and publishes it whole.
        fd, part = tempfile.mkstemp(dir=os.path.dirname(out), prefix=".bundle-")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(content)
            os.replace(part, out)
        except BaseException:
            if os.path.exists(part):
                os.remove(part)
            raise
    return out


# Where Flickr redirects a request for a photo it no longer has (an image, with HTTP 200).
GONE_PAGES = ("photo_unavailable",)


def transfer(cmd, out, limit):
    """Run curl, and stop it once `out` holds more than `limit` bytes: a curl older than 8.4 does not
    stop a response without a length at --max-filesize. The file is looked at ten times a second, so
    such a curl can write past the limit what the source sends in that time; curl() removes the file
    before anything reads it. Exit code 63, curl's own for that case, when stopped here."""
    run = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    while True:
        try:
            stdout, stderr = run.communicate(timeout=0.1)
            return subprocess.CompletedProcess(cmd, run.returncode, stdout, stderr)
        except subprocess.TimeoutExpired:
            if os.path.exists(out) and os.path.getsize(out) > limit:
                run.kill()
                stdout, stderr = run.communicate()
                return subprocess.CompletedProcess(cmd, 63, stdout, stderr + "stopped above the size limit")


def curl(url, out, resolve, byte_range=None, cacert=None, max_bytes=None):
    """curl itself tries timeouts, refused connections and HTTP 408, 429, 500, 502, 503 and 504
    again (after Retry-After when the server sends one); get() tries other network errors and 5xx
    again. A 404 or 410 and any other 4xx raise Permanent: another attempt would get the same
    answer; so does a redirect to Flickr's "photo unavailable" image, and a response longer than
    the range, `max_bytes` or MAX_PHOTO_BYTES (curl stops it, or transfer() does when curl cannot;
    a larger file is removed before anything reads it)."""
    limit = byte_range[1] - byte_range[0] + 1 if byte_range else max_bytes or MAX_PHOTO_BYTES
    if os.path.exists(out):  # a file left by a stopped run would look like this response to transfer()
        os.remove(out)
    cmd = ["curl", "-fsSL", "--retry", "5", "--retry-delay", "10", "--retry-connrefused",
           "--connect-timeout", "30", "--max-time", "1800", "--max-filesize", str(limit), "-A", UA, "-o", out,
           "-w", "%{http_code} %{url_effective}"]
    if cacert:
        cmd += ["--cacert", cacert]
    for r in resolve:
        cmd += ["--resolve", r]
    if byte_range:
        cmd += ["-r", f"{byte_range[0]}-{byte_range[1]}"]
    run = transfer(cmd + [url], out, limit)
    status, _, final = run.stdout.strip().partition(" ")
    if run.returncode == 63 or (run.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > limit):
        if os.path.exists(out):
            os.remove(out)
        raise Permanent("too-large", f"HTTP {status or 'none'}: the response exceeds {limit} bytes")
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


def header_segments(stream):
    """(marker, payload) of every segment of a JPEG header in file order, read one segment at a time, up
    to the first scan (SOS) included; (None, b"") ends a file that breaks the structure. Every header
    reader of the study walks the markers with this one function (AUD-020-FUN012)."""
    if stream.read(2) != b"\xff\xd8":
        yield None, b""
        return
    while True:
        if stream.read(1) != b"\xff":
            yield None, b""
            return
        marker = stream.read(1)
        while marker == b"\xff":  # fill bytes
            marker = stream.read(1)
        if not marker or marker[0] == 0xD9:  # the end, or an end of image before any scan
            yield None, b""
            return
        code = marker[0]
        if code == 0x01 or 0xD0 <= code <= 0xD7:  # TEM and RSTn stand alone
            continue
        # A stuffed zero (FF 00) or a reserved code below C0 is no header marker. Decoders skip such bytes
        # and look for markers inside what a walker would take for one segment, so a frame hidden there
        # escapes the frame check: the structure is broken (AUD-020-SEC002, AUD-021-SEC001).
        if code < 0xC0:
            yield None, b""
            return
        length = int.from_bytes(stream.read(2), "big")
        payload = stream.read(length - 2) if length >= 2 else b""
        if length < 2 or len(payload) != length - 2:
            yield None, b""
            return
        yield code, payload
        if code == 0xDA:
            return


def jpeg_header(path):
    """(complete, size, exif) of a JPEG. Complete: its header segments are whole and its first image
    ends (the markers are walked to the first scan, and an end-of-image marker must follow it; inside
    the entropy-coded data every 0xFF is stuffed, so FF D9 is a real marker). A truncated download
    fails this. Size: (width, height) from the first frame header before the scan, or None. Exif:
    the payload of the first APP1 segment that starts with "Exif\\0\\0", or b"". A file larger than
    MAX_PHOTO_BYTES is not read and fails. The file is read in pieces, never whole."""
    if os.path.getsize(path) > MAX_PHOTO_BYTES:
        return False, None, b""
    size, exif = None, b""
    with open(path, "rb") as stream:
        for marker, payload in header_segments(stream):
            if marker is None:
                return False, size, exif
            if marker in FRAME_MARKERS and size is None and len(payload) >= 6:
                size = (int.from_bytes(payload[3:5], "big"), int.from_bytes(payload[1:3], "big"))
            if marker == 0xE1 and not exif and payload[:6] == b"Exif\0\0":
                exif = payload[6:]
            if marker == 0xDA:
                tail = b""
                for chunk in iter(lambda: stream.read(1 << 20), b""):
                    if b"\xff\xd9" in tail + chunk:
                        return True, size, exif
                    tail = chunk[-1:]
                return False, size, exif
    return False, size, exif


def frame_header(path):
    """The header facts the study decides on, or None for a header that breaks the structure:
    marker of the first frame (SOFn), its width, height and components [(id, h, v, table)], the number
    of frame headers before the first scan, whether a JFIF segment is present, the Adobe colour
    transform (None without an Adobe segment) and whether DAC or DHP (arithmetic or hierarchical coding)
    appear."""
    info = dict(marker=None, width=None, height=None, components=[], frames=0, jfif=False,
                adobe_transform=None, coding_tables=False)
    with open(path, "rb") as stream:
        for marker, payload in header_segments(stream):
            if marker is None:
                return None
            if marker in FRAME_MARKERS:
                info["frames"] += 1
                if info["marker"] is None:
                    count = payload[5] if len(payload) >= 6 else 0
                    if len(payload) < 6 + 3 * count:
                        return None
                    info.update(marker=marker, height=int.from_bytes(payload[1:3], "big"),
                                width=int.from_bytes(payload[3:5], "big"),
                                components=[(payload[6 + 3 * k], payload[7 + 3 * k] >> 4, payload[7 + 3 * k] & 15,
                                             payload[8 + 3 * k]) for k in range(count)])
            elif marker == 0xE0 and payload[:5] == b"JFIF\0":
                info["jfif"] = True
            elif marker == 0xEE and payload[:5] == b"Adobe" and len(payload) >= 12:
                info["adobe_transform"] = payload[11]
            elif marker in (0xCC, 0xDE):
                info["coding_tables"] = True
            if marker == 0xDA:
                return info
    return None


def frame_problem(path):
    """Why a photo's frame is outside what the study decodes, or None: a broken header, a process other
    than baseline, extended or progressive Huffman coding (AUD-021-SEC001), more than one frame header,
    or a declared frame without size or larger than MAX_PHOTO_PIXELS (AUD-020-SEC002). Only the header
    is read."""
    try:
        info = frame_header(path)
    except OSError as error:
        return f"unreadable header: {error}"
    if info is None or info["marker"] is None:
        return "no complete frame header before the first scan"
    if info["marker"] not in SUPPORTED_FRAMES or info["coding_tables"]:
        return f"SOF{info['marker'] - 0xC0} coding (lossless, hierarchical or arithmetic) is not read"
    if info["frames"] != 1:
        return f"{info['frames']} frame headers before the first scan"
    if not info["width"] or not info["height"]:
        return "the frame declares no size"
    if info["width"] * info["height"] > MAX_PHOTO_PIXELS:
        return f"the frame declares {info['width']} x {info['height']} pixels, more than {MAX_PHOTO_PIXELS:,}"
    return None


def colour_problem(info):
    """Why a three-component frame is not YCbCr as the writer's decoder reads it, or None: the component
    ids R, G, B mean RGB coding whatever segments come with them, as jpeglib reads them, a JFIF segment
    included (AUD-021-FUN009); otherwise a JFIF segment means YCbCr, and without one an Adobe
    segment with transform 0 means RGB. An RGB frame's first component is red, not luminance."""
    if len(info["components"]) != 3:
        return None
    ids = tuple(c[0] for c in info["components"])
    if ids == (0x52, 0x47, 0x42) or (not info["jfif"] and info["adobe_transform"] == 0):
        return "RGB-coded JPEG: its first component is not luminance"
    return None


def require_fixed_pillow():
    """Refuse a Pillow older than PILLOW_FLOOR before it opens any photo (AUD-021-SEC001)."""
    import PIL

    found = tuple(int(x) for x in re.findall(r"\d+", PIL.__version__)[:3])
    if found < PILLOW_FLOOR:
        sys.exit(f"Pillow {PIL.__version__} has known JPEG decoder flaws: install Pillow "
                 f"{'.'.join(map(str, PILLOW_FLOOR))} or later")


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


def decode_in_child(path):
    """In the decoding process: limit the address space to what is in use plus DECODE_MEMORY, decode
    every component's coefficients with jpeglib and catch libjpeg's messages, which it writes to the
    standard error stream. Prints one JSON line: ok, the messages and the decoder."""
    import resource
    import jpeglib

    with open("/proc/self/statm") as stream:
        in_use = int(stream.read().split()[0]) * os.sysconf("SC_PAGE_SIZE")
    resource.setrlimit(resource.RLIMIT_AS, (in_use + DECODE_MEMORY, in_use + DECODE_MEMORY))
    ok, failure = False, ""
    sys.stderr.flush()
    saved = os.dup(2)
    with tempfile.TemporaryFile() as messages:
        os.dup2(messages.fileno(), 2)
        try:
            ok = decode_components(path)
        except Exception as error:  # noqa: BLE001 - any failure of the decoder fails the file
            failure = f"{type(error).__name__}: {error}"
        finally:
            sys.stderr.flush()
            os.dup2(saved, 2)
            os.close(saved)
        messages.seek(0)
        text = messages.read(4096).decode(errors="replace")
    notes = [line.strip() for line in text.splitlines() if line.strip()] + ([failure] if failure else [])
    print(json.dumps(dict(ok=ok and not failure, messages=notes,
                          decoder=f"jpeglib {jpeglib.__version__} (libjpeg {jpeglib.version.get()})")))


# What the decoding process inherits of the environment: it runs C code on bytes from the network, so it
# gets no secret of the stage (a provider's instance key among them, provider.sh) and no standard input.
DECODE_ENVIRONMENT = ("PATH", "LD_LIBRARY_PATH", "TMPDIR")


def decode_check(path):
    """(ok, messages, decoder): one decoder on every machine, jpeglib in a separate process under an
    address-space limit, whatever else is installed. A photo decodes only when libjpeg completes
    without any message: a warning fails the file as djpeg's exit status did (AUD-020-FUN011). The
    decoder is None when the process did not run or report (a start failure, the time limit, a crash):
    that says nothing about the file, and the caller tries again."""
    command = [sys.executable, "-I", os.path.abspath(__file__), "--decode-file", path]
    env = {k: os.environ[k] for k in DECODE_ENVIRONMENT if k in os.environ}
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    with DECODE_SLOTS:
        try:
            run = subprocess.run(command, capture_output=True, timeout=180, env=env, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as error:
            return False, [str(error)], None
    try:
        report = json.loads(run.stdout.decode().strip().splitlines()[-1])
        messages = [str(m) for m in report["messages"]]
        clean = run.returncode == 0 and report["ok"] is True and not messages
        return clean, messages, str(report["decoder"])
    except (ValueError, IndexError, KeyError, TypeError):
        return False, [f"decoder exit {run.returncode}: {run.stderr[-300:].decode(errors='replace')}"], None


class DecoderSilent(RuntimeError):
    """The decoder gave no answer about a file (decode_check, decoder None): nothing is known about it."""


@functools.lru_cache(maxsize=1)
def decoder_version():
    """The decoder's name as decode_check reports it, or None when jpeglib does not load here."""
    try:
        run = subprocess.run([sys.executable, "-I", "-c", "import jpeglib; print(f'jpeglib {jpeglib.__version__} "
                              "(libjpeg {jpeglib.version.get()})')"], capture_output=True, text=True, timeout=180,
                             env={k: os.environ[k] for k in DECODE_ENVIRONMENT if k in os.environ},
                             stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return run.stdout.strip() or None if run.returncode == 0 else None


CHECKS_LOCK = threading.Lock()


def checks_of(dest):
    """The recorded clean decodes under `dest`: pairs of a file's SHA-256 and the decoder's name. A line
    that a stop cut short records nothing."""
    known = set()
    try:
        lines = read_lines(os.path.join(dest, "decode-checks.jsonl"))
    except OSError:
        return known
    for line in lines:
        try:
            entry = json.loads(line)
            known.add((entry["sha256"], entry["decoder"]))
        except (ValueError, KeyError, TypeError):
            continue
    return known


def require_clean_decode(path, digest, dest, checks, tries):
    """The one decode rule for every photo, new, kept or uploaded: libjpeg completes without a message.
    Returns the decoder's name; raises DecoderSilent when it gave no answer in `tries` tries, and ValueError
    with its messages when it refused the file. `checks` (checks_of) spares bytes this decoder passed before;
    a pass is recorded under `dest`, when one is given."""
    if checks and (digest, decoder_version()) in checks:
        return decoder_version()
    for attempt in range(tries):
        ok, messages, decoder = decode_check(path)
        if ok:
            if dest is not None:
                with CHECKS_LOCK, open_append(os.path.join(dest, "decode-checks.jsonl")) as stream:
                    stream.write(json.dumps(dict(sha256=digest, decoder=decoder)) + "\n")
            checks.add((digest, decoder))
            return decoder
        problem = "; ".join(messages)[-300:] or "no decoder report"
        if decoder is not None:
            raise ValueError(problem)
        if attempt + 1 < tries:
            time.sleep(5 * (attempt + 1))
    raise DecoderSilent(f"the decoder gave no answer: {problem}")


def accept_photo(row, path, dest, checks, digest=None, tries=3):
    """Raise unless the bytes at `path`, which already have the row's size and digest, are a photo the study
    takes: a complete JPEG, the listed original, a frame the study decodes and a clean decode. The frame size
    and EXIF are read from the header, so what they refuse never reaches the decoder. Returns the file's
    SHA-256 and the decoder's name. Bytes that match a published digest come back the same from another
    download, so their damage is permanent; without a digest another download may bring whole ones."""
    def damaged(problem):
        return RuntimeError(problem) if needs_download_receipt(row) else Permanent("damaged-jpeg", problem)

    if not is_complete_jpeg(path):
        raise damaged("not a complete JPEG")
    if problem := original_problem(row, path):
        raise Permanent("not-original", problem)
    if problem := frame_problem(path):
        raise Permanent("unsupported-frame", problem)
    digest = digest or sha256_of(path)
    try:
        return digest, require_clean_decode(path, digest, dest, checks, tries)
    except ValueError as error:
        raise damaged(f"not a cleanly decodable JPEG: {error}") from error


def verified(row, path):
    """Whether the file at `path` has the row's size and published digest; without a digest its receipt
    (download_receipt_holds) binds the bytes. What the photo must be is accept_photo's to say."""
    if not os.path.exists(path) or (row.get("bytes") and os.path.getsize(path) != row["bytes"]):
        return False
    if row.get("sha256"):
        return sha256_of(path) == row["sha256"]
    if row.get("sha1"):
        return sha1_of(path) == row["sha1"]
    if row.get("crc") is not None:
        crc = 0
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                crc = zlib.crc32(chunk, crc)
        return crc == row["crc"]
    return True


def needs_download_receipt(row):
    return not (row.get("sha1") or row.get("sha256") or row.get("crc") is not None)


def download_receipt_holds(row, path, digest=None):
    """Check the first acquisition of a source without a published content digest. Receipts written
    since AUD-020-FUN011 also name the decoder that checked the file."""
    try:
        with open(os.fspath(path) + ".download.json") as stream:
            receipt = json.load(stream)
        return (isinstance(receipt, dict) and set(receipt) <= {"url", "sha256", "decoder"}
                and receipt.get("url") == row["url"] and receipt.get("sha256") == (digest or sha256_of(path)))
    except (OSError, ValueError):
        return False


def fetch_http(row, target, resolve, dest):
    part = target + ".part"
    cacert = ca_bundle(dest, row["ca_extra"]) if row.get("ca_extra") else None
    curl(row["url"], part, resolve, cacert=cacert, max_bytes=row.get("bytes"))
    return part


def fetch_zip(row, target, resolve, dest):
    part = target + ".part"
    raw_path = target + ".zipraw"
    start = row["offset"]
    room = LOCAL_HEADER_ROOM + row["csize"]
    curl(row["url"], raw_path, resolve, (start, start + room - 1))
    if os.path.getsize(raw_path) > room:
        raise Permanent("too-large", f"the range response exceeds the {room} bytes requested")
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
        # One byte past the listed size is enough to refuse a member that inflates further.
        inflater = zlib.decompressobj(-15)
        data = inflater.decompress(data, row["bytes"] + 1)
        if len(data) <= row["bytes"] and not inflater.eof:
            raise RuntimeError("truncated deflate stream")
    elif row["method"] != 0:
        raise RuntimeError(f"compression method {row['method']}")
    if len(data) != row["bytes"] or zlib.crc32(data) != row["crc"]:
        raise RuntimeError("CRC-32 or size mismatch")
    with open(part, "wb") as f:
        f.write(data)
    return part


def set_aside(row, target):
    """Move a file this fetcher does not keep out of every list path and drop its receipt, which would let
    the photo check accept whatever a new download brings (AUD-022-FUN006)."""
    os.replace(target, target + (".not-original" if original_problem(row, target) else ".not-kept"))
    if os.path.exists(target + ".download.json"):
        os.remove(target + ".download.json")


def get(row, dest, resolve, checks=None):
    checks = checks_of(dest) if checks is None else checks
    target = os.path.join(dest, row["path"])
    unbound = needs_download_receipt(row)
    if verified(row, target) and (not unbound or download_receipt_holds(row, target)):
        # A file already there passes what a new download passes (AUD-023-FUN002). Without an answer of the
        # decoder it stays with its receipt, and the photo is tried again later (AUD-023-FUN003).
        try:
            accept_photo(row, target, dest, checks)
            return "kept"
        except DecoderSilent:
            raise
        except (Permanent, RuntimeError):
            if not unbound:  # the bytes are the listed ones: another copy would be the same
                raise
            set_aside(row, target)
    if row["kind"] == "upload":
        raise Permanent("not-uploaded", "the pinned original is missing or differs from its SHA-256: "
                        "upload it as RUNPOD.md describes (flickr_originals.py)")
    if unbound and os.path.exists(target):
        # A file without its receipt: the receipt step would stop on it, so it is kept aside; if no download
        # succeeds, the photo is a reported failure.
        set_aside(row, target)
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
            digest, decoder = accept_photo(row, part, dest, checks, tries=1)  # this loop is what tries again
            if unbound:
                receipt = target + ".download.json"
                with open(receipt + ".part", "w") as stream:
                    json.dump(dict(url=row["url"], sha256=digest, decoder=decoder), stream)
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
    done_bytes, fetched_bytes = [0], [0]  # of the rows gone through, and of the photos downloaded now
    checks = checks_of(a.dest)
    started = time.time()

    def work(host_rows, host):
        with ThreadPoolExecutor(PER_HOST.get(host, 2)) as pool:
            futures = {pool.submit(get, r, a.dest, a.resolve, checks): r for r in host_rows}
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
                    if outcome == "new":
                        fetched_bytes[0] += os.path.getsize(os.path.join(a.dest, r["path"]))
                    n = sum(status.values())
                    tick(n, len(rows), "photos fetched")
                    if n % 200 == 0 or n == len(rows):
                        rate = fetched_bytes[0] / 1e6 / max(1.0, time.time() - started)
                        print(f"{n} of {len(rows)}: {dict(status)}, rows of {done_bytes[0] / 1e9:.1f} of"
                              f" {total / 1e9:.1f} listed GB done; downloaded {fetched_bytes[0] / 1e9:.1f} GB,"
                              f" {rate:.0f} MB/s on average", flush=True)

    threads = [threading.Thread(target=work, args=(rs, h)) for h, rs in by_host.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    reasons = dict(Counter(item["reason"] for item in failures))
    report = dict(roster_sha256=sha256_of(a.list), photos=len(rows), status=dict(status), failures=failures,
                  failure_reasons=reasons, downloaded_bytes=fetched_bytes[0],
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
        decode_in_child(sys.argv[2])
        sys.exit(0)
    main()
