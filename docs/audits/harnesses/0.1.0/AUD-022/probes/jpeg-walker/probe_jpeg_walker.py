"""AUD-022 acquisition probe (b): the JPEG header walker of fetch_photos.py (header_segments, jpeg_header,
frame_header, frame_problem, colour_problem) against what the decoders read: jpeglib (libjpeg 6b, the
decode child of decode_check and the in-process readers) and Pillow 13 (libjpeg-turbo 3.2, scenes.py and
census.py). Synthetic files only, written into this folder.

  python -IB probe_jpeg_walker.py TREE OUT_DIR

Every decoder call that could allocate for a declared frame runs in a child process under RLIMIT_AS
(1.5 GiB), so that the probe stays within the review's memory budget."""
import json
import os
import struct
import subprocess
import sys

TREE, OUT = sys.argv[1], sys.argv[2]
SERVER = os.path.join(TREE, "studies/jpeg/server")
sys.path.insert(0, SERVER)
import fetch_photos as fp  # noqa: E402

os.makedirs(OUT, exist_ok=True)
LIMIT = 1536 << 20


def seg(marker, payload):
    return b"\xff" + bytes([marker]) + struct.pack(">H", len(payload) + 2) + payload


def split(data):
    """(segments up to and including SOS, the rest) of a well-formed JPEG."""
    assert data[:2] == b"\xff\xd8"
    pos, segs = 2, []
    while True:
        assert data[pos] == 0xFF, pos
        marker = data[pos + 1]
        length = int.from_bytes(data[pos + 2:pos + 4], "big")
        segs.append((marker, data[pos + 4:pos + 2 + length]))
        pos += 2 + length
        if marker == 0xDA:
            return segs, data[pos:]


def join(segs, tail, after_soi=b""):
    return b"\xff\xd8" + after_soi + b"".join(seg(m, p) for m, p in segs) + tail


def sof_payload(width, height, components=((1, 0x22, 0), (2, 0x11, 1), (3, 0x11, 1)), precision=8):
    return bytes([precision]) + struct.pack(">HH", height, width) + bytes([len(components)]) + b"".join(
        bytes([i, s, t]) for i, s, t in components)


CHILD = r"""
import json, os, resource, sys, warnings
resource.setrlimit(resource.RLIMIT_AS, (%d, %d))
what, path = sys.argv[1], sys.argv[2]
out = {}
try:
    if what == "pillow-open":
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = 220_000_000
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with Image.open(path, formats=["JPEG"]) as im:
                out.update(size=list(im.size), layers=getattr(im, "layers", None), mode=im.mode,
                           frame=type(im).__name__, progressive=bool(im.info.get("progressive")))
        out["warnings"] = [type(w.message).__name__ for w in caught]
    elif what == "pillow-hash":
        sys.path.insert(0, sys.argv[3])
        import scenes
        out["phash"] = "%%016x" %% scenes.phash(path)
    elif what == "jpeglib":
        import jpeglib
        j = jpeglib.read_dct(path)
        out.update(size=[j.width, j.height], components=j.num_components, colour=j.jpeg_color_space.name)
except BaseException as error:
    out["error"] = f"{type(error).__name__}: {error}"[:160]
out["maxrss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
print(json.dumps(out))
""" % (LIMIT, LIMIT)


def child(what, path):
    done = subprocess.run([sys.executable, "-IB", "-c", CHILD, what, path, SERVER], capture_output=True, timeout=300)
    try:
        report = json.loads(done.stdout.decode().strip().splitlines()[-1])
    except (ValueError, IndexError):
        report = dict(error=f"exit {done.returncode}: {done.stderr.decode(errors='replace')[-160:]}")
    stderr = done.stderr.decode(errors="replace").strip()
    if stderr:
        report["stderr"] = stderr[-200:]
    return report


def walk(path):
    info = fp.frame_header(path)
    complete, size, _ = fp.jpeg_header(path)
    return dict(complete=complete, header_size=list(size) if size else None,
                walker_frame=None if not info else dict(marker=hex(info["marker"]) if info["marker"] else None,
                                                        size=[info["width"], info["height"]], frames=info["frames"],
                                                        jfif=info["jfif"], adobe=info["adobe_transform"]),
                frame_problem=fp.frame_problem(path),
                colour_problem=fp.colour_problem(info) if info else "n/a")


def run_case(name, data, decode=True, pillow=True, jpeglib_inproc=True, phash=False):
    path = os.path.join(OUT, name + ".jpg")
    with open(path, "wb") as stream:
        stream.write(data)
    row = dict(case=name, bytes=len(data), **walk(path))
    if decode:
        ok, messages, decoder = fp.decode_check(path)
        row["decode_check"] = dict(ok=ok, messages=messages[:3], decoder=decoder)
    if pillow:
        row["pillow_open"] = child("pillow-open", path)
    if jpeglib_inproc:
        row["jpeglib"] = child("jpeglib", path)
    if phash:
        row["scenes_phash"] = child("pillow-hash", path)
    print(json.dumps(row), flush=True)
    return row


def main():
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(7)
    picture = Image.fromarray(rng.integers(0, 256, (48, 64, 3), dtype=np.uint8))
    for name, kwargs in (("base", dict(quality=90)), ("prog", dict(quality=90, progressive=True)),
                         ("rgb", dict(quality=90, keep_rgb=True, subsampling=0))):
        picture.save(os.path.join(OUT, f"_{name}.jpg"), **kwargs)
    base = open(os.path.join(OUT, "_base.jpg"), "rb").read()
    prog = open(os.path.join(OUT, "_prog.jpg"), "rb").read()
    rgb = open(os.path.join(OUT, "_rgb.jpg"), "rb").read()
    segs, tail = split(base)
    sof_at = next(i for i, (m, _) in enumerate(segs) if m in (0xC0, 0xC1, 0xC2))

    def with_sof(marker=None, payload=None):
        out = list(segs)
        m, p = out[sof_at]
        out[sof_at] = (marker or m, payload if payload is not None else p)
        return out

    rows = []
    rows.append(run_case("01-baseline", base))
    rows.append(run_case("02-sof1-extended", join(with_sof(0xC1), tail)))
    rows.append(run_case("03-progressive", prog))
    for marker in (0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
        rows.append(run_case(f"04-sof{marker - 0xC0}", join(with_sof(marker), tail), pillow=True))
    dac = list(segs)
    dac.insert(sof_at, (0xCC, b"\x00\x10"))
    rows.append(run_case("05-dac", join(dac, tail)))
    dhp = list(segs)
    dhp.insert(sof_at, (0xDE, sof_payload(20000, 20000)))
    rows.append(run_case("06-dhp-declaring-20000x20000", join(dhp, tail), decode=False, jpeglib_inproc=True))
    twice = list(segs)
    twice.insert(sof_at + 1, segs[sof_at])
    rows.append(run_case("07-two-frame-headers", join(twice, tail)))
    # A frame header between the scans of a progressive file: after the first SOS.
    psegs, ptail = split(prog)
    second_sos = ptail.find(b"\xff\xda")
    psof = next(p for m, p in psegs if m == 0xC2)
    after_sos = join(psegs, ptail[:second_sos] + seg(0xC2, psof) + ptail[second_sos:])
    rows.append(run_case("08-frame-header-after-first-scan", after_sos))
    for w, h in ((65535, 65535), (14833, 14833), (14832, 14832), (16320, 12240)):
        rows.append(run_case(f"09-declared-{w}x{h}", join(with_sof(payload=sof_payload(w, h)), tail),
                             decode=False, pillow=True, jpeglib_inproc=False))
    rows.append(run_case("10-zero-width", join(with_sof(payload=sof_payload(0, 48)), tail), decode=True))
    rows.append(run_case("10-zero-height", join(with_sof(payload=sof_payload(64, 0)), tail), decode=True))
    fill = b"\xff\xd8" + b"".join(b"\xff\xff\xff" + seg(m, p)[1:] for m, p in segs) + tail
    rows.append(run_case("11-fill-bytes-before-every-marker", fill))
    head = join(segs, b"")
    rows.append(run_case("12-ends-after-a-marker", base[:2] + b"\xff\xdb", pillow=False, jpeglib_inproc=False))
    rows.append(run_case("12-ends-inside-a-length", base[:2] + b"\xff\xdb\x00", pillow=False, jpeglib_inproc=False))
    rows.append(run_case("12-ends-inside-the-header", head[:len(head) // 2], pillow=False, jpeglib_inproc=False))
    for length in (0, 1):
        bad = base[:2] + b"\xff\xfe" + struct.pack(">H", length) + base[2:]
        rows.append(run_case(f"13-com-length-{length}", bad))
    big_app = [(0xEF, b"X" * 65533)] * 20
    rows.append(run_case("14-twenty-65535-byte-app15-segments", join(big_app + list(segs), tail)))
    # A stuffed zero (FF 00) between header segments: the walker reads it as a segment of type 0 with a
    # length, libjpeg and Pillow's parser discard it and look for markers inside what the walker skipped.
    hidden_header = [s for s in segs if s[0] != 0xE0 and s[0] != 0xC0 and s[0] != 0xDA]
    hidden_sof = (0xC2, sof_payload(4000, 3000))
    sos = next(p for m, p in segs if m == 0xDA)
    region = b"".join(seg(m, p) for m, p in hidden_header) + seg(*hidden_sof) + seg(0xDA, sos)
    stuffed = b"\xff\xd8" + b"\xff\x00" + struct.pack(">H", len(region) + 2) + region + b"".join(
        seg(m, p) for m, p in segs) + tail
    rows.append(run_case("15-stuffed-zero-hides-a-4000x3000-progressive-frame", stuffed, phash=True))
    hidden_sof3 = (0xC3, sof_payload(64, 48, ((1, 0x11, 0), (2, 0x11, 0), (3, 0x11, 0))))
    region3 = b"".join(seg(m, p) for m, p in hidden_header) + seg(*hidden_sof3) + seg(0xDA, sos)
    stuffed3 = b"\xff\xd8" + b"\xff\x00" + struct.pack(">H", len(region3) + 2) + region3 + b"".join(
        seg(m, p) for m, p in segs) + tail
    rows.append(run_case("15-stuffed-zero-hides-a-lossless-sof3", stuffed3, phash=True))
    # The same with a progressive grayscale frame of 20000 x 20000 (400 MP) and a valid first (DC) scan: libjpeg
    # keeps the whole image's coefficients, 800 MB, before it meets the walker's own frame header.
    hidden_big = (0xC2, sof_payload(20000, 20000, ((1, 0x11, 0),)))
    region_big = b"".join(seg(m, p) for m, p in hidden_header) + seg(*hidden_big) + seg(0xDA, bytes([1, 1, 0x00, 0, 0, 0]))
    stuffed_big = b"\xff\xd8" + b"\xff\x00" + struct.pack(">H", len(region_big) + 2) + region_big + b"".join(
        seg(m, p) for m, p in segs) + tail
    rows.append(run_case("15-stuffed-zero-hides-a-20000x20000-progressive-frame", stuffed_big, decode=False,
                         jpeglib_inproc=True, phash=True))
    # RGB coding: Adobe transform 0 and ids R, G, B, as Pillow writes with keep_rgb; then with a JFIF APP0
    # shorter than the 14 bytes libjpeg needs to take it for JFIF.
    rows.append(run_case("16-rgb-adobe0", rgb))
    rsegs, rtail = split(rgb)
    rows.append(run_case("16-rgb-adobe0-short-jfif-app0", join([(0xE0, b"JFIF\x00")] + rsegs, rtail)))
    rows.append(run_case("16-rgb-adobe0-full-jfif-app0",
                         join([(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")] + rsegs, rtail)))
    no_adobe = [(m, p) for m, p in rsegs if not (m == 0xEE and p[:5] == b"Adobe")]
    rows.append(run_case("16-rgb-ids-no-adobe-short-jfif", join([(0xE0, b"JFIF\x00")] + no_adobe, rtail)))
    with open(os.path.join(OUT, "results.json"), "w") as stream:
        json.dump(rows, stream, indent=1)


if __name__ == "__main__":
    main()
