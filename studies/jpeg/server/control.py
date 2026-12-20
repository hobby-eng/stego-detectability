"""The control experiment of protocol 3.5, section 10: our data handling, stego and detectors on the
setting of Boroumand, Chen and Fridrich (SRNet, IEEE TIFS 2019), where published numbers exist.

Data: BOSSbase 1.01 and BOWS2 (10,000 grey 512 x 512 images each), resized to 256 x 256 (bicubic with
antialiasing, as Matlab's imresize; Pillow's filter is the same kernel, not bit-exact) and compressed
at JPEG quality 75 and 95 (libjpeg's standard tables). Split by SHA-256 of the file name: BOSSbase's
first 4,000 for training with all of BOWS2, the next 1,000 for choosing the epoch, the last 5,000 for
the test. Stego: J-UNIWARD of conseal 2026.11, its ORIGINAL implementation on the rounded decompressed
cover, 0.4 bits per non-zero AC, the optimal simulator; one seed per image and quality. Not our code.
Detectors: SRNet from Jin's public weights fine-tuned (luminance), our EfficientNet-B4 from ImageNet
with the recipe of the main stage (three channels, the colour ones zero for grey images), and DCTR and
GFR with Kodovsky's ensemble (reported only). The control's weights start no judge of the main run.

Criteria fixed in advance: both networks learn (their best P_E on the selection set is below 0.45; a
network fine-tuned from Jin's weights may be at its best after the first epoch already, so "falling"
is reported, not required); "EfficientNet is not weaker than SRNet" only if the one-sided 95 %
upper bound of the test P_E difference (EfficientNet minus SRNet; images resampled in pairs, 10,000
rounds) is below 0.02, else that is recorded as a limitation of the main detector. Published SRNet
P_E (0.067 at quality 75, 0.176 at 95) is context only.

  python3 -I control.py fetch    --data /workspace/control              (CPU; downloads, checks sizes)
  python3 -I control.py prepare  --data /workspace/control --jobs N     (CPU; resize, JPEG, stego)
  python3 -I control.py features --data /workspace/control --jobs N     (CPU; DCTR, GFR, ensembles)
  python3 -I control.py train    --data /workspace/control --qf 75 --model efficientnet_b4 --work W --out RUN
  python3 -I control.py bench    --out bench.json                      (GPU; memory and pairs per second at
                                                                         8 pairs of 512 x 512 in FP32)
  python3 -I control.py evaluate --data /workspace/control --runs RUNS (the criteria; control.json, .md)
Receipted results can be reused. Incomplete preparation is rebuilt from the verified archives.
"""
import argparse
import collections
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from logs import read_json, read_text, write_sealed_json, write_sealed_text  # noqa: E402

SOURCES = {  # address, size in bytes (read 2026-11-13); the SHA-256 is recorded at the first download
    "BOSSbase_1.01.zip": ("https://dde.binghamton.edu/download/ImageDB/BOSSbase_1.01.zip", 1671626159),
    "bows2-1g.tar.gz": ("https://dud.inf.tu-dresden.de/~westfeld/rsp/bows2-1g.tar.gz", 183938734),
    "bows2-2g.tar.gz": ("https://dud.inf.tu-dresden.de/~westfeld/rsp/bows2-2g.tar.gz", 527918712),
    "bows2-3g.tar.gz": ("https://dud.inf.tu-dresden.de/~westfeld/rsp/bows2-3g.tar.gz", 1100713256),
}
QUALITIES = (75, 95)
RATE = 0.4
SIDE = 256
PGM_LIMIT = 512 * 512 + 1024  # bytes of a source image: an 8-bit 512 x 512 PGM and its header
PRODUCTION_SPLIT = (4000, 1000, 5000)
SPLIT = tuple(int(x) for x in os.environ["REHEARSAL_CONTROL_SPLIT"].split(",")) \
    if os.environ.get("REHEARSAL_CONTROL_SPLIT") else PRODUCTION_SPLIT
GFR_STEPS = {75: (2, 4, 6, 8), 95: (0.1, 1, 1.5, 2)}  # sealwatch's documented steps per quality
MARGIN = 0.02
LEARN = 0.45
PUBLISHED_SRNET = {75: 0.067, 95: 0.176}
# "Both reliably catch the high-load case" (protocol section 10): each network's test P_E at the control's
# one load, 0.4 bits per non-zero AC, at most this at each quality (AUD-021-DOC002). Provisional values,
# about two to three times the published SRNet error; their choice is open (TODO.md at the repository root).
RELIABLE_PE = {75: 0.20, 95: 0.35}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


# ---- fetch -----------------------------------------------------------------------------------------

def fetch(a):
    raw = os.path.join(a.data, "raw")
    os.makedirs(raw, exist_ok=True)
    record_path = os.path.join(a.data, "sources.json")
    record = read_json(record_path) if os.path.exists(record_path) else {}
    for name, (url, size) in SOURCES.items():
        path = os.path.join(raw, name)
        prior = record.get(name, {}).get("sha256")
        if prior and os.path.isfile(path) and os.path.getsize(path) == size:
            if sha256(path) == prior:
                continue
            os.replace(path, path + ".corrupt")
        if not prior and os.path.isfile(path):
            # A first download takes every byte from the source: a file already here, complete or partial,
            # has no receipt to vouch for it and is set aside (AUD-020-SEC009).
            os.replace(path, path + ".unverified")
        for attempt in range(1, 6):
            # -C - resumes the partial file of an earlier attempt of this run; a broken connection is tried again.
            fetched = subprocess.run(["curl", "-sSfL", "--retry", "5", "--retry-delay", "30", "--max-time", "7200",
                            "-C", "-", "-o", path, url], check=False)
            if fetched.returncode == 0 and os.path.exists(path) and os.path.getsize(path) == size:
                break
            if os.path.exists(path) and os.path.getsize(path) >= size:
                os.replace(path, path + ".unverified")
            print(f"fetch {name}: attempt {attempt}, {os.path.getsize(path) if os.path.exists(path) else 0} of {size} bytes",
                  flush=True)
            time.sleep(60)
        if not os.path.exists(path) or os.path.getsize(path) != size:
            sys.exit(f"fetch: {name} incomplete; rerun to resume")
        digest = sha256(path)
        if prior and digest != prior:
            sys.exit(f"{name}: downloaded bytes differ from the recorded SHA-256")
        record[name] = dict(url=url, size=size, sha256=digest)
        write_json(record_path, record)
        print(f"fetch {name}: {size} bytes, SHA-256 {record[name]['sha256']}", flush=True)
        from workdone import tick
        tick(len(record), None, "control: archives fetched")
    images = list_images(a.data)
    counts = {s: len(v) for s, v in images.items()}
    if counts != {"boss": 10000, "bows": 10000}:
        sys.exit(f"fetch: the archives hold {counts} grey images, not 10,000 each: integrity check failed")
    record["images"] = counts
    write_json(record_path, record)
    print(f"fetch: archives complete, {counts}", flush=True)


def checked_tar(path):
    """Walk the headers of a (gzip-compressed) control tar as a stream before tarfile reads it: tarfile reads a
    pax header or a GNU long name whole into memory before any member check, so one larger than
    science_index.EXTENDED_LIMIT is refused here, and so is every form that would move the next header
    where this walk does not look (a pax size record, a sparse member, a global pax header). tarfile skips
    the data of a regular member only: a directory, link, device or FIFO header with a size of its own would
    hide the headers behind it from this walk while tarfile reads them, so it is refused. Each regular
    member's data is skipped in bounded reads (AUD-020-SEC009)."""
    import gzip

    from science_index import EXTENDED_LIMIT, pax_keywords, tar_number

    with (gzip.open if path.endswith(".gz") else open)(path, "rb") as stream:
        while len(header := stream.read(512)) == 512 and header.count(0) != 512:
            kind, size = header[156:157], tar_number(header[124:136])
            if size < 0 or kind in (b"g", b"S"):
                raise ValueError(f"{os.path.basename(path)}: a tar header of a kind the control archives never hold")
            padded = (size + 511) // 512 * 512
            if kind in (b"x", b"X", b"L", b"K"):
                if size > EXTENDED_LIMIT:
                    raise ValueError(f"{os.path.basename(path)}: a tar extended header of {size} bytes, more than "
                                     f"{EXTENDED_LIMIT}")
                data = stream.read(padded)
                if kind in (b"x", b"X") and any(k == b"size" or k.startswith(b"GNU.sparse") for k in pax_keywords(data)):
                    raise ValueError(f"{os.path.basename(path)}: a pax size record or sparse member")
                continue
            directory = kind == b"\0" and header[:100].split(b"\0", 1)[0].endswith(b"/")
            if kind not in (b"0", b"\0", b"7") or directory:
                if size:
                    raise ValueError(f"{os.path.basename(path)}: a tar header of type {kind!r} with {size} bytes of "
                                     "data, which tarfile does not skip")
                continue
            while padded and (chunk := stream.read(min(padded, 1 << 20))):
                padded -= len(chunk)


def list_images(data):
    """{"boss": [member names], "bows": [(archive, member)]} of the PGM files in the archives."""
    raw = os.path.join(data, "raw")
    out = {"boss": [], "bows": []}
    with zipfile.ZipFile(os.path.join(raw, "BOSSbase_1.01.zip")) as z:
        out["boss"] = sorted(n for n in z.namelist() if n.lower().endswith(".pgm"))
    for name in sorted(SOURCES):
        # fetch requires all three archives; a rehearsal's stand-ins may be fewer
        if name.startswith("bows2") and os.path.exists(os.path.join(raw, name)):
            checked_tar(os.path.join(raw, name))
            with tarfile.open(os.path.join(raw, name)) as t:
                out["bows"] += [(name, m.name) for m in t.getmembers() if m.isfile() and m.name.lower().endswith(".pgm")]
    names = {"boss": out["boss"], "bows": [member for _, member in out["bows"]]}
    for source, members in names.items():
        if len({key_of(source, m) for m in members}) != len(members):
            raise ValueError(f"{source}: duplicate control image identity")
        if not os.environ.get("REHEARSAL_CONTROL_SPLIT") and len(members) != 10000:
            raise ValueError(f"{source}: expected 10000 distinct images, found {len(members)}")
    return out


# ---- prepare ---------------------------------------------------------------------------------------

def key_of(source, member):
    return f"{source}:{os.path.basename(member)}"


def rehearsal_subset(images):
    """A rehearsal (REHEARSAL_CONTROL_SPLIT set) prepares only what its split uses: the first training,
    selection and test BOSSbase images and as many BOWS2 images as BOSSbase training ones, in SHA-256 order
    of the key. The full run takes every image (BOSSbase 4,000 / 1,000 / 5,000, all of BOWS2 for training)."""
    if not os.environ.get("REHEARSAL_CONTROL_SPLIT"):
        return images
    rank = lambda key: hashlib.sha256(key.encode()).hexdigest()
    boss = sorted(images["boss"], key=lambda m: rank(key_of("boss", m)))[:sum(SPLIT)]
    bows = sorted(images["bows"], key=lambda am: rank(key_of("bows", am[1])))[:SPLIT[0]]
    if len(boss) != sum(SPLIT) or len(bows) != SPLIT[0]:
        raise ValueError(f"incomplete rehearsal control: {len(boss)} BOSSbase and {len(bows)} BOWS2 images")
    return {"boss": sorted(boss), "bows": sorted(bows)}


def split_of(keys):
    """BOSSbase by SHA-256 of the key: training, selection, test; BOWS2 all training."""
    boss = sorted((k for k in keys if k.startswith("boss:")), key=lambda k: hashlib.sha256(k.encode()).hexdigest())
    parts = {k: "train" for k in keys if k.startswith("bows:")}
    a, b, _ = SPLIT
    for i, k in enumerate(boss):
        parts[k] = "train" if i < a else ("select" if i < a + b else "test")
    return parts


def pgm_pixels(data):
    from PIL import Image
    img = Image.open(io.BytesIO(data), formats=("PPM",))  # Pillow's reader of PGM files
    if img.mode != "L" or img.size != (512, 512):
        raise ValueError(f"not a grey 512 x 512 image: {img.mode} {img.size}")
    return img


def prepare_job(task):
    """One image: resized, compressed at both qualities, its cover and J-UNIWARD stego coefficients."""
    key, data = task
    import tempfile
    import jpeglib
    from PIL import Image
    from conseal import juniward
    from base import luma_qt
    img = pgm_pixels(data).resize((SIDE, SIDE), Image.BICUBIC)  # Pillow resizes with antialiasing
    out = {}
    for qf in QUALITIES:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=qf, optimize=False, progressive=False)
        fd, path = tempfile.mkstemp(suffix=".jpg")
        with os.fdopen(fd, "wb") as f:
            f.write(buf.getvalue())
        try:
            jpeg = jpeglib.read_dct(path)
            x0 = jpeglib.read_spatial(path).spatial[:, :, 0]
        finally:
            os.remove(path)
        y0 = jpeg.Y.astype(np.int16)
        qt = luma_qt(jpeg).astype(np.int16)
        seed = int(hashlib.sha256(f"control|{key}|{qf}".encode()).hexdigest()[:8], 16)
        y1 = juniward.simulate_single_channel(x0, y0.astype(np.int32), qt.astype(np.float64), RATE, seed=seed,
                                              implementation=juniward.Implementation.JUNIWARD_ORIGINAL)
        out[qf] = (y0, np.asarray(y1, np.int16), qt)
    return key, out


def exact(y, qt):
    """The plane as the detectors' reference code reads it (AUD-003): the inverse DCT of the dequantized
    blocks, not rounded, not clipped and without the level shift of 128. DCTR.m and sealwatch's
    dctr.extract_from_file take it so (the shift undone); sealwatch's gfr.extract_from_file takes the
    same plane with the shift (decompressed without rounding)."""
    import scipy.fft
    blocks = scipy.fft.idctn(y.astype(np.float64) * qt, axes=(2, 3), norm="ortho")
    r, c = y.shape[:2]
    return blocks.transpose(0, 2, 1, 3).reshape(r * 8, c * 8)


def table_at(qf):
    """The luminance quantization table Pillow writes at quality qf. It is the same for every image, so a
    resumed run that did not keep the tables recovers them here (AUD-004-BLD004)."""
    import tempfile
    import jpeglib
    from PIL import Image
    from base import luma_qt
    fd, path = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    try:
        Image.new("L", (SIDE, SIDE), 128).save(path, format="JPEG", quality=qf, optimize=False, progressive=False)
        return luma_qt(jpeglib.read_dct(path)).astype(np.int16).tolist()
    finally:
        os.remove(path)


def write_json(path, value):
    """Whole or not at all."""
    with open(path + ".part", "w") as f:
        json.dump(value, f)
    os.replace(path + ".part", path)


def implementation(*packages):
    from importlib.metadata import version

    sources = ("control.py", "base.py", "train.py", "common.py")
    return dict(source={name: sha256(os.path.join(os.path.dirname(__file__), name)) for name in sources},
                packages={name: version(name) for name in packages},
                lock=os.environ.get("STEGO_PYTHON_LOCK_SHA256", ""))


def array_names():
    return [f"q{qf}-{kind}.npy" for qf in QUALITIES for kind in ("cover", "stego")]


def prepared_identity(index):
    return hashlib.sha256(json.dumps(index, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def production_cohort(index):
    if index.get("rehearsal") is not False or index.get("boss_split") != list(PRODUCTION_SPLIT):
        return False
    order, parts = index.get("order", []), index.get("parts", [])
    if len(order) != 20000 or len(set(order)) != 20000 or len(parts) != len(order):
        return False
    boss = sorted((k for k in order if k.startswith("boss:")), key=lambda k: hashlib.sha256(k.encode()).hexdigest())
    bows = [k for k in order if k.startswith("bows:")]
    if len(boss) != 10000 or len(bows) != 10000:
        return False
    expected = {k: "train" for k in bows}
    for i, k in enumerate(boss):
        expected[k] = "train" if i < 4000 else ("select" if i < 5000 else "test")
    return all(expected[k] == part for k, part in zip(order, parts, strict=True))


def bounded(size, name):
    """A member is read only when its header declares at most a 512 x 512 PGM (AUD-020-SEC009)."""
    if not 0 <= size <= PGM_LIMIT:
        raise ValueError(f"control archive member {name!r} declares {size} bytes, more than a 512 x 512 PGM")


def zip_member(z, name):
    """A BOSSbase member's bytes, read only as far as its declared size: a member whose compressed data is
    larger than any deflate stream of its declared size, or that inflates past it, is refused before more
    than PGM_LIMIT bytes are inflated (AUD-020-SEC009)."""
    info = z.getinfo(name)
    bounded(info.file_size, name)
    # Deflate never needs more than the data plus 5 bytes a 64 KiB stored block and a little framing.
    if info.compress_size > info.file_size + 5 * (info.file_size // 65535 + 1) + 64:
        raise ValueError(f"control archive member {name!r}: {info.compress_size} compressed bytes for "
                         f"{info.file_size} declared")
    with z.open(info) as stream:
        data = stream.read(PGM_LIMIT + 1)
    if len(data) != info.file_size:
        raise ValueError(f"control archive member {name!r} holds {len(data)} bytes, not the {info.file_size} declared")
    return data


def source_images(data, images, done):
    """(key, bytes) of every listed source image not yet done, each read only after its size check."""
    with zipfile.ZipFile(os.path.join(data, "raw", "BOSSbase_1.01.zip")) as z:
        for m in images["boss"]:
            k = key_of("boss", m)
            if k not in done:
                yield k, zip_member(z, m)
    wanted = {m for _, m in images["bows"]}
    for archive in sorted({x for x, _ in images["bows"]}):
        checked_tar(os.path.join(data, "raw", archive))
        with tarfile.open(os.path.join(data, "raw", archive)) as t:
            for m in t.getmembers():
                if m.isfile() and m.name in wanted:
                    k = key_of("bows", m.name)
                    if k not in done:
                        bounded(m.size, m.name)
                        with t.extractfile(m) as stream:
                            yield k, stream.read(PGM_LIMIT + 1)


def prepare(a):
    from workdone import tick
    with open(os.path.join(a.data, "sources.json")) as source:
        receipts = json.load(source)
    for name, (_, size) in SOURCES.items():
        path = os.path.join(a.data, "raw", name)
        if os.path.getsize(path) != size or sha256(path) != receipts[name]["sha256"]:
            raise ValueError(f"{name}: control archive differs from its receipt")
    images = rehearsal_subset(list_images(a.data))
    keys = [key_of("boss", m) for m in images["boss"]] + [key_of("bows", m) for _, m in images["bows"]]
    parts = split_of(keys)
    out_dir = os.path.join(a.data, "arrays")
    os.makedirs(out_dir, exist_ok=True)
    index_path = os.path.join(out_dir, "index.json")
    order = sorted(keys)
    expected_parts = [parts[k] for k in order]
    if len(SPLIT) != 3 or any(count < 1 for count in SPLIT):
        raise ValueError("the control split requires three positive counts")
    binding = dict(order=order, parts=expected_parts, archives={n: receipts[n]["sha256"] for n in SOURCES},
                   preparation=implementation("numpy", "Pillow", "conseal", "jpeglib", "scipy"),
                   boss_split=list(SPLIT), rehearsal=bool(os.environ.get("REHEARSAL_CONTROL_SPLIT")))
    binding_path = os.path.join(out_dir, "split.json")
    if os.path.isfile(index_path):
        index = load_index(a.data)
        if any(index.get(k) != v for k, v in binding.items()):
            raise ValueError("control inputs or preparation changed; use a fresh CONTROL_DIR")
        print("prepare: arrays and generation verified", flush=True)
        return
    # Without a completed index, a partial memory map has no content receipt. Rebuild it from
    # the verified source archives before publishing a new index.
    write_json(binding_path, binding)
    done_path = os.path.join(out_dir, "done.txt")
    shape = (len(order), SIDE // 8, SIDE // 8, 8, 8)
    position = {k: i for i, k in enumerate(order)}
    arrays = {(qf, kind): np.lib.format.open_memmap(os.path.join(out_dir, f"q{qf}-{kind}.npy"),
                                                   mode="w+", dtype=np.int16, shape=shape)
              for qf in QUALITIES for kind in ("cover", "stego")}
    done = set()
    qts = {}
    qts_path = os.path.join(out_dir, "qts.json")

    started, n = time.time(), 0
    with ProcessPoolExecutor(a.jobs) as pool, open(done_path, "w") as log:
        pending = set()
        for task in source_images(a.data, images, done):
            pending.add(pool.submit(prepare_job, task))
            if len(pending) >= 4 * a.jobs:
                finished = next(as_completed(pending))
                pending.remove(finished)
                n += store(finished.result(), arrays, position, qts, log)
                tick(n, len(order), "control: images prepared")
        for f in as_completed(pending):
            n += store(f.result(), arrays, position, qts, log)
            tick(n, len(order), "control: images prepared")
            if n % 1000 == 0:
                print(f"prepare: {n} images, {time.time() - started:.0f} s", flush=True)
    for arr in arrays.values():
        arr.flush()
    for qf in QUALITIES:  # a resumed run may have stored no image of a quality
        if qf not in qts:
            qts[qf] = table_at(qf)
    write_json(qts_path, {str(k): v for k, v in qts.items()})
    done = set(read_text(done_path).split())
    if len(done) != len(order):
        sys.exit(f"prepare: {len(done)} of {len(order)} images; rerun to finish")
    # The split as the run asks for it: selection and test exactly as SPLIT says, whenever BOSSbase holds
    # enough images for it (the run's 10,000, a rehearsal's small split; a stand-in of a few is too small).
    sizes = collections.Counter(parts[k] for k in order)
    print(f"prepare: {dict(sizes)} images per part", flush=True)
    boss = sum(1 for k in order if k.startswith("boss:"))
    if boss >= sum(SPLIT) and (sizes["select"] != SPLIT[1] or sizes["test"] != SPLIT[2]):
        sys.exit(f"prepare: the parts hold {dict(sizes)}, not the {SPLIT[1]} selection and {SPLIT[2]} test images asked for")
    write_json(index_path, dict(binding, rate=RATE, side=SIDE, qts={str(qf): qts[qf] for qf in QUALITIES},
                                arrays={name: sha256(os.path.join(out_dir, name)) for name in array_names()}))
    print(f"prepare: {len(order)} images at qualities {QUALITIES}", flush=True)


def store(result, arrays, position, qts, log):
    key, out = result
    i = position[key]
    for qf, (y0, y1, qt) in out.items():
        arrays[(qf, "cover")][i] = y0
        arrays[(qf, "stego")][i] = y1
        if qts.setdefault(qf, qt.tolist()) != qt.tolist():
            raise ValueError(f"{key}: another quantization table at quality {qf}")
    log.write(key + "\n")
    log.flush()
    return 1


def load_index(data):
    folder = os.path.join(data, "arrays")
    with open(os.path.join(folder, "index.json")) as stream:
        index = json.load(stream)
    digests = index.get("arrays", {})
    if (digests.keys() != set(array_names()) or not all(index.get("qts", {}).get(str(q)) for q in QUALITIES)
            or any(sha256(os.path.join(folder, name)) != digest for name, digest in digests.items())):
        raise ValueError("prepared external-control arrays differ from their receipt; rebuild in a fresh CONTROL_DIR")
    return index


# ---- features and ensembles (CPU) ------------------------------------------------------------------

# What the control's DCTR and GFR features are computed from and how they are stored: the unrounded
# plane (exact), float32. The feature files live in a folder of this name and an ensemble's result
# records it, so that neither the files nor the results of another version are reused or reported (an
# earlier pack fed both extractors the rounded, clipped pixels, DCTR without the 128 shift;
# AUD-003-API001).
FEATURES = "exact-float32"


def feature_job(task):
    data, qf, kind, lo, hi = task
    import sealwatch as sw
    index = read_json(os.path.join(data, "arrays", "index.json"))
    qt = np.asarray(index["qts"][str(qf)], np.float64)
    arr = np.load(os.path.join(data, "arrays", f"q{qf}-{kind}.npy"), mmap_mode="r")
    d_out, g_out = [], []
    for i in range(lo, hi):
        # The detectors read the unrounded plane (exact); the rounded pixels of decoded() are the
        # simulator's input only.
        x = exact(np.asarray(arr[i]), qt)
        f = sw.dctr.extract(x, q=max(8 * (2 - qf / 50), 0.2))  # DCTR's step for quality >= 50
        d_out.append(np.concatenate([np.asarray(v, np.float32).ravel() for v in f.values()]))
        g = sw.gfr.extract(x + 128, quantization_steps=GFR_STEPS[qf])
        g_out.append(np.concatenate([np.asarray(v, np.float32).ravel() for v in g.values()]))
    return qf, kind, lo, np.stack(d_out), np.stack(g_out)


def feature_recipe(index):
    extractor = implementation("numpy", "scipy", "sealwatch")
    # CPU and GPU wheelhouses can carry different Torch builds. Neither is used to extract these features.
    del extractor["lock"]
    return dict(prepared=prepared_identity(index), extractor=extractor, format=FEATURES)


def feature_cache_holds(path):
    try:
        with open(path + ".sha256") as stream:
            return stream.read().strip() == sha256(path)
    except OSError:
        return False


def features(a):
    from workdone import tick
    index = load_index(a.data)
    recipe = feature_recipe(index)
    generation = prepared_identity(recipe)
    n = len(index["order"])
    out_dir = os.path.join(a.data, "features", generation)
    os.makedirs(out_dir, exist_ok=True)
    chunk = 200
    todo = []
    for qf in QUALITIES:
        for kind in ("cover", "stego"):
            for lo in range(0, n, chunk):
                if not feature_cache_holds(os.path.join(out_dir, f"q{qf}-{kind}-{lo:05d}.npz")):
                    todo.append((a.data, qf, kind, lo, min(n, lo + chunk)))
    started = time.time()
    with ProcessPoolExecutor(a.jobs) as pool:
        for i, f in enumerate(as_completed([pool.submit(feature_job, t) for t in todo]), 1):
            tick(i, len(todo), "control: feature chunks")
            qf, kind, lo, d, g = f.result()
            path = os.path.join(out_dir, f"q{qf}-{kind}-{lo:05d}.npz")
            np.savez(path + ".part.npz", dctr=d, gfr=g)
            os.replace(path + ".part.npz", path)
            with open(path + ".sha256.part", "w") as stream:
                stream.write(sha256(path) + "\n")
            os.replace(path + ".sha256.part", path + ".sha256")
            if i % 20 == 0 or i == len(todo):
                print(f"features: {i}/{len(todo)} chunks, {time.time() - started:.0f} s", flush=True)
    if load_index(a.data) != index:
        raise ValueError("prepared control generation changed during feature extraction")
    from sealwatch.ensemble_classifier.fld_ensemble_trainer import FldEnsembleTrainer
    from base import pe_auc
    parts = np.array(index["parts"])
    result_path = os.path.join(a.data, "ensembles.json")
    result = read_json(result_path) if os.path.exists(result_path) else {}
    for qf in QUALITIES:
        for feat in ("dctr", "gfr"):
            name = f"q{qf}-{feat}"
            scores = os.path.join(a.data, f"ensemble-scores-{name}.npz")  # each test pair, for the figures
            paths = {kind: [os.path.join(out_dir, f"q{qf}-{kind}-{lo:05d}.npz") for lo in range(0, n, chunk)]
                     for kind in ("cover", "stego")}
            chunks = [sha256(path) for group in paths.values() for path in group]
            old = result.get(name, {})
            if (old.get("generation") == generation and old.get("chunks_sha256") == chunks
                    and os.path.isfile(scores) and old.get("scores_sha256") == sha256(scores)):
                continue
            arrays = {}
            for kind, group in paths.items():
                values = []
                for path in group:
                    with np.load(path) as chunk_file:
                        values.append(chunk_file[feat])
                arrays[kind] = np.concatenate(values)
            cover, stego = arrays["cover"], arrays["stego"]
            tr, te = parts == "train", parts == "test"
            clf, _ = FldEnsembleTrainer(cover[tr].astype(np.float64), stego[tr].astype(np.float64), seed=11, verbose=0).train()
            cs = clf.predict_confidence(cover[te].astype(np.float64))
            ss = clf.predict_confidence(stego[te].astype(np.float64))
            np.savez(scores + ".part.npz", cover=cs, stego=ss, position=np.flatnonzero(te))
            os.replace(scores + ".part.npz", scores)
            pe, auc = pe_auc(np.concatenate([cs, ss]), np.r_[np.zeros(len(cs)), np.ones(len(ss))])
            result[name] = dict(pe=pe, auc=auc, train_pairs=int(tr.sum()), test_pairs=int(te.sum()), features=FEATURES,
                                generation=generation, recipe=recipe, chunks_sha256=chunks, scores_sha256=sha256(scores))
            write_json(result_path, result)
            print(f"ensemble {name}: test P_E {pe:.4f}, AUC {auc:.4f}", flush=True)


# ---- networks (GPU) --------------------------------------------------------------------------------

class ControlPairs:
    """Rows {"path": key, "i": index} of one quality: (cover, stego, qt, p, chroma, i) as train.Pairs
    yields them, the colour layers zero (grey images)."""

    def __init__(self, data, qf, rows, color):
        self.rows, self.color = rows, color
        self.cover = np.load(os.path.join(data, "arrays", f"q{qf}-cover.npy"), mmap_mode="r")
        self.stego = np.load(os.path.join(data, "arrays", f"q{qf}-stego.npy"), mmap_mode="r")
        self.qt = np.asarray(read_json(os.path.join(data, "arrays", "index.json"))["qts"][str(qf)], np.int16)

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, j):
        import torch as t
        i = self.rows[j]["i"]
        chroma = np.zeros((2, SIDE, SIDE), np.float32) if self.color else np.zeros((1,), np.float32)
        return (t.from_numpy(np.array(self.cover[i])), t.from_numpy(np.array(self.stego[i])), t.from_numpy(self.qt),
                t.from_numpy(np.zeros((1,), np.float32)), t.from_numpy(chroma), j)


def control_start(a):
    from train import jin_weights

    if a.init:
        return sha256(a.init)
    if not a.pretrained:
        return None
    if a.model == "srnet-jin":
        return sha256(jin_weights())
    weights = os.environ.get("STEGO_IMAGENET_WEIGHTS")
    expected = os.environ.get("STEGO_IMAGENET_SHA256")
    if not weights or not expected or sha256(weights) != expected:
        raise ValueError("control training requires the frozen ImageNet checkpoint")
    return expected


def control_identity(a, index):
    ignored = {"step", "work", "out", "data", "workers", "threads", "reuse_only"}
    recipe = {name: value for name, value in vars(a).items() if name not in ignored}
    return prepared_identity(dict(recipe=recipe, prepared=prepared_identity(index), start_sha256=control_start(a),
                                  trainer=implementation("numpy", "torch", "timm", "sealwatch")))


def receipt_holds(out):
    """Whether best.pt and last.pt are the bytes their receipt names (AUD-009-BLD003)."""
    try:
        lines = read_text(os.path.join(out, "checkpoints.sha256")).split("\n")
        named = dict(reversed(line.split("  ", 1)) for line in lines if line)
        required = {"best.pt", "last.pt", "results.json", "test_scores.npz"}
        return set(named) == required and all(sha256(os.path.join(out, n)) == named[n] for n in named)
    except (OSError, ValueError):
        return False


def reusable_control(out, identity):
    try:
        with open(os.path.join(out, "results.json")) as stream:
            result = json.load(stream)
        return result.get("control_identity") == identity and receipt_holds(out) and \
            os.path.getsize(os.path.join(out, "test_scores.npz")) > 0
    except (OSError, ValueError):
        return False


def train_net(a):
    import torch
    from train import fit, scores_of
    index = load_index(a.data)
    identity = control_identity(a, index)
    if reusable_control(a.out, identity):
        print(f"control train: {a.out} already holds this recipe and data", flush=True)
        return
    if a.reuse_only:
        sys.exit(3)
    rows = {p: [dict(path=k, i=i) for i, (k, part) in enumerate(zip(index["order"], index["parts"])) if part == p]
            for p in ("train", "select", "test")}
    if a.limit:
        rows = {p: r[:a.limit] for p, r in rows.items()}
    record = os.path.join(a.out, "results.json")
    if os.path.exists(record):
        os.remove(record)
    model, result, d, device, amp, chunks = fit(a, rows["train"], rows["select"],
                                                dataset=lambda part: ControlPairs(a.data, a.qf, part, a.color))
    loader = torch.utils.data.DataLoader(ControlPairs(a.data, a.qf, rows["test"], a.color), batch_size=a.batch_pairs,
                                         shuffle=False, num_workers=a.workers)
    cs, ss, order = scores_of(model, loader, d, device, amp, False, a.color, chunks)
    archive = os.path.join(a.out, "test_scores.npz")
    np.savez(archive + ".part.npz", cover=cs, stego=ss, order=order,
             photos=np.asarray([rows["test"][i]["path"] for i in order]))
    os.replace(archive + ".part.npz", archive)
    if load_index(a.data) != index:
        raise ValueError("prepared control generation changed during network training")
    result.update(qf=a.qf, control=True, control_identity=identity, prepared_identity=prepared_identity(index),
                  trainer=implementation("numpy", "torch", "timm", "sealwatch"), start_sha256=control_start(a),
                  cohort_counts={part: len(rows_) for part, rows_ in rows.items()}, rehearsal=bool(a.limit or index["rehearsal"]))
    with open(record + ".part", "w") as stream:
        json.dump(result, stream, indent=1)
    os.replace(record + ".part", record)
    with open(os.path.join(a.out, "checkpoints.sha256.part"), "w") as receipt:
        for name in ("best.pt", "last.pt", "results.json", "test_scores.npz"):
            print(f"{sha256(os.path.join(a.out, name))}  {name}", file=receipt)
    os.replace(os.path.join(a.out, "checkpoints.sha256.part"), os.path.join(a.out, "checkpoints.sha256"))
    print(f"control train {a.model} q{a.qf}: best selection P_E {result['val_pe']:.4f} at epoch {result['best_epoch']}",
          flush=True)


def bench(a):
    """GPU memory and throughput of judge B's network at 8 pairs of 512 x 512 in FP32 (section 10)."""
    import torch
    import torch.nn.functional as F
    from train import make_model
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = make_model("efficientnet_b4", False, False, 1, True).to(device).to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(model.parameters(), lr=4e-4, weight_decay=1e-2)
    x = torch.randn(2 * a.pairs, 3, 512, 512, device=device).contiguous(memory_format=torch.channels_last)
    y = torch.cat([torch.zeros(a.pairs), torch.ones(a.pairs)]).long().to(device)
    steps, start = a.steps, None
    warm = min(10, steps)
    for step in range(steps + warm):
        if step == warm:
            torch.cuda.synchronize() if device.type == "cuda" else None
            start = time.time()
        opt.zero_grad(set_to_none=True)
        loss = F.cross_entropy(model(x), y)
        loss.backward()
        opt.step()
    torch.cuda.synchronize() if device.type == "cuda" else None
    seconds = time.time() - start
    out = dict(device=str(device), name=torch.cuda.get_device_name(0) if device.type == "cuda" else "cpu",
               pairs_per_step=a.pairs, steps=steps, pairs_per_second=a.pairs * steps / seconds,
               peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 2) if device.type == "cuda" else None)
    write_json(a.out, out)
    print(f"bench: {out}", flush=True)


# ---- the criteria ----------------------------------------------------------------------------------

def ordered_control_scores(path, expected):
    with np.load(path) as z:
        cover, stego = z["cover"], z["stego"]
        if (z["order"].tolist() != list(range(len(expected))) or z["photos"].tolist() != expected
                or cover.shape != (len(expected),) or stego.shape != cover.shape
                or not np.isfinite(cover).all() or not np.isfinite(stego).all()):
            raise ValueError(f"{path}: control score order or values differ from the test cohort")
        return cover, stego


def evaluate(a):
    from base import pe_auc
    index = load_index(a.data)
    expected = [photo for photo, part in zip(index["order"], index["parts"], strict=True) if part == "test"]
    if not expected:
        raise ValueError("external control has no test cohort")
    prepared = prepared_identity(index)
    expected_recipe = feature_recipe(index)
    production = production_cohort(index) and not os.environ.get("REHEARSAL_CONTROL_SPLIT")
    counts = dict(collections.Counter(index["parts"]))
    out = dict(published_srnet=PUBLISHED_SRNET, margin=MARGIN, learn=LEARN, reliable_pe=RELIABLE_PE, qualities={},
               prepared_identity=prepared, cohort_counts=counts, rehearsal=not production)
    ens = read_json(os.path.join(a.data, "ensembles.json")) if os.path.exists(os.path.join(a.data, "ensembles.json")) else {}
    accepted = {}
    positions = [i for i, part in enumerate(index["parts"]) if part == "test"]
    for qf in QUALITIES:
        for detector in ("dctr", "gfr"):
            name = f"q{qf}-{detector}"
            record = ens.get(name, {})
            scores = os.path.join(a.data, f"ensemble-scores-{name}.npz")
            recipe = record.get("recipe") or {}
            extractor = recipe.get("extractor") or {}
            chunks = record.get("chunks_sha256") or []
            if (recipe.get("prepared") != prepared or recipe.get("format") != FEATURES
                    or extractor.get("source") != expected_recipe["extractor"]["source"]
                    or set(extractor.get("packages", {})) != {"numpy", "scipy", "sealwatch"}
                    or record.get("generation") != prepared_identity(recipe) or not chunks
                    or not os.path.isfile(scores) or record.get("scores_sha256") != sha256(scores)
                    or record.get("train_pairs") != counts.get("train") or record.get("test_pairs") != len(expected)):
                continue
            with np.load(scores) as archive:
                cover, stego = archive["cover"], archive["stego"]
                if (archive["position"].tolist() != positions or cover.shape != (len(expected),)
                        or stego.shape != cover.shape or not np.isfinite(cover).all() or not np.isfinite(stego).all()):
                    raise ValueError(f"{name}: ensemble scores do not match the registered test cohort")
                pe, auc = pe_auc(np.r_[cover, stego], np.r_[np.zeros(len(cover)), np.ones(len(stego))])
                if (pe, auc) != (record.get("pe"), record.get("auc")):
                    raise ValueError(f"{name}: ensemble metrics differ from the saved scores")
            accepted[name] = record
    ens = accepted
    trainer = implementation("numpy", "torch", "timm", "sealwatch")
    lines = ["# Control experiment (protocol section 10)", ""]
    rng = np.random.default_rng(20261113)
    ok = True
    for qf in QUALITIES:
        nets = {}
        for model in ("efficientnet_b4", "srnet-jin"):
            run = os.path.join(a.runs, f"control-{model}-q{qf}")
            if not os.path.exists(os.path.join(run, "results.json")) or not receipt_holds(run):
                ok = False  # no model, or one whose bytes are not those trained (AUD-009-BLD003)
                continue
            res = read_json(os.path.join(run, "results.json"))
            args = argparse.Namespace(**res.get("args", {}))
            if (getattr(args, "model", None) != model or res.get("qf") != qf
                    or getattr(args, "init", None) or getattr(args, "pretrained", None) is not True
                    or getattr(args, "color", None) is not (model == "efficientnet_b4")
                    or res.get("start_sha256") != control_start(args)
                    or res.get("prepared_identity") != prepared or res.get("cohort_counts") != counts
                    or res.get("rehearsal") is not False or res.get("trainer") != trainer):
                ok = False
                continue
            cs, ss = ordered_control_scores(os.path.join(run, "test_scores.npz"), expected)
            pe, auc = pe_auc(np.concatenate([cs, ss]), np.r_[np.zeros(len(cs)), np.ones(len(ss))])
            first = res["history"][0]["val_pe"]
            learned = bool(res["val_pe"] < LEARN)
            nets[model] = dict(test_pe=pe, test_auc=auc, selection_pe=res["val_pe"], first_epoch_pe=first,
                               learned=learned, reliable=bool(pe <= RELIABLE_PE[qf]), epochs=res["epochs_run"],
                               stopped=res["stopped"], cs=cs, ss=ss)
        q = dict(networks={m: {k: v for k, v in n.items() if k not in ("cs", "ss")} for m, n in nets.items()},
                 ensembles={k: v for k, v in ens.items() if k.startswith(f"q{qf}-")})
        if len(nets) == 2:
            e, s = nets["efficientnet_b4"], nets["srnet-jin"]
            n = len(e["cs"])

            def pe_of(cs, ss, idx):
                return pe_auc(np.concatenate([cs[idx], ss[idx]]), np.r_[np.zeros(idx.size), np.ones(idx.size)])[0]
            diffs = []
            for _ in range(10000):
                idx = rng.integers(0, n, n)  # one image's cover and stego together, for both networks
                diffs.append(pe_of(e["cs"], e["ss"], idx) - pe_of(s["cs"], s["ss"], idx))
            upper = float(np.quantile(diffs, 0.95))
            q.update(pe_difference=e["test_pe"] - s["test_pe"], pe_difference_upper=upper,
                     efficientnet_not_weaker=bool(upper < MARGIN), both_learn=bool(e["learned"] and s["learned"]),
                     both_reliable=bool(e["reliable"] and s["reliable"]))
            lines += [f"## Quality {qf}", "",
                      f"- EfficientNet-B4: test P_E {e['test_pe']:.4f}, AUC {e['test_auc']:.4f}; selection P_E {e['selection_pe']:.4f} "
                      f"(first epoch {e['first_epoch_pe']:.4f}), {e['epochs']} epochs ({e['stopped']}); learns: {e['learned']}",
                      f"- SRNet (Jin's start): test P_E {s['test_pe']:.4f}, AUC {s['test_auc']:.4f}; selection P_E {s['selection_pe']:.4f} "
                      f"(first epoch {s['first_epoch_pe']:.4f}), {s['epochs']} epochs ({s['stopped']}); learns: {s['learned']}; "
                      f"published SRNet {PUBLISHED_SRNET[qf]} (context only)",
                      f"- P_E difference (EfficientNet - SRNet) {q['pe_difference']:+.4f}, one-sided 95 % upper bound {upper:+.4f}: "
                      + ("EfficientNet is not weaker than SRNet (bound < 0.02)" if q["efficientnet_not_weaker"]
                         else "NOT SHOWN: recorded as a limitation of the main detector"),
                      f"- Both catch the high load reliably (test P_E at most {RELIABLE_PE[qf]}, provisional): "
                      + ("yes" if q["both_reliable"] else f"NO (EfficientNet {e['test_pe']:.4f}, SRNet {s['test_pe']:.4f})"),
                      "- Ensembles: " + (", ".join(f"{k} P_E {v['pe']:.4f}" for k, v in q["ensembles"].items())
                                         or f"none on the current features ({FEATURES}): run `control.py features`"), ""]
        else:
            lines += [f"## Quality {qf}", "", "Networks missing: " + ", ".join(m for m in ("efficientnet_b4", "srnet-jin") if m not in nets), ""]
        out["qualities"][str(qf)] = q
    bench_path = os.path.join(a.runs, "control-bench.json")
    if os.path.exists(bench_path):
        out["bench"] = read_json(bench_path)
        lines.append(f"Memory and throughput at 8 pairs of 512 x 512 (FP32): {json.dumps(out['bench'])}")
    out["complete"] = production and ok and len(ens) == 2 * len(QUALITIES) and all(
        len(q.get("networks", {})) == 2 for q in out["qualities"].values())
    # The success criterion of section 10: both networks learn and both catch the high load reliably, at
    # every quality; "not weaker" is the margin test's own claim beside it.
    out["success"] = all(q.get("both_learn") and q.get("both_reliable") for q in out["qualities"].values())
    lines.append(f"Success criterion (both learn, both reliable at the high load, every quality): "
                 f"{'met' if out['success'] else 'NOT MET'}")
    work = os.path.dirname(os.path.abspath(a.runs))
    write_sealed_json(work, os.path.join(a.runs, "control.json"), out)
    write_sealed_text(work, os.path.join(a.runs, "control.md"), "\n".join(lines) + "\n")
    print("\n".join(lines))
    sys.exit(0 if out["complete"] else 2)


def main():
    from train import add_training_args
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="step", required=True)
    for name in ("fetch", "prepare", "features"):
        p = sub.add_parser(name)
        p.add_argument("--data", required=True)
        p.add_argument("--jobs", type=int, default=os.cpu_count())
    p = sub.add_parser("train")
    p.add_argument("--data", required=True)
    p.add_argument("--qf", type=int, choices=QUALITIES, required=True)
    p.add_argument("--reuse-only", action="store_true", help="check whether the complete saved control matches this run")
    add_training_args(p)
    p = sub.add_parser("bench")
    p.add_argument("--out", required=True)
    p.add_argument("--steps", type=int, default=50)
    p.add_argument("--pairs", type=int, default=8, help="pairs per step (8, the protocol's; fewer only in a CPU rehearsal)")
    p = sub.add_parser("evaluate")
    p.add_argument("--data", required=True)
    p.add_argument("--runs", required=True)
    a = ap.parse_args()
    if a.step != "bench":
        from source_roster import require_external_control
        try:
            require_external_control()
        except (OSError, ValueError) as error:
            ap.exit(2, f"{error}\n")
    {"fetch": fetch, "prepare": prepare, "features": features, "train": train_net, "bench": bench,
     "evaluate": evaluate}[a.step](a)


if __name__ == "__main__":
    main()
