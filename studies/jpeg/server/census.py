"""Census of the downloaded photos and their train/test split (DESIGN.md, step 2).

Reads only JPEG headers. Writes census.csv: quality of the luminance table, coding, size, camera,
the physical device where a dataset names it, the quality band and the split. Test devices are held
out whole: 20 % of device keys by a fixed hash, and two of the ten units of every CSAFE model, so
that the test has both unseen units of trained models and unseen models. A file whose EXIF Software
or XMP names an editor (Lightroom, Photoshop, ...) is never trained on: on a test device it stays in
the test (column `editor`, reported as its own group), on a training device its split is `excluded`.

  python3 -I census.py --list photos.jsonl --photos /workspace/photos --scenes scenes.json --out census.csv
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
from functools import cache
from pathlib import Path

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves the script's folder out
from base import hash_order, part_of, training_eligible  # noqa: E402
from logs import read_json, read_lines  # noqa: E402

# Camera photos of 100-200 MP are legitimate; only headers are read here.
Image.MAX_IMAGE_PIXELS = None

BASE = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69,
        56, 14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81,
        104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99]
TEST_SHARE = 0.2
CSAFE_TEST_UNITS = {"9", "10"}


def ijg(q, ordered=False):
    s = 5000 // q if q < 50 else 200 - 2 * q  # integer division, as libjpeg's jpeg_quality_scaling
    t = [min(255, max(1, (b * s + 50) // 100)) for b in BASE]
    return t if ordered else sorted(t)


TABLES = {q: ijg(q) for q in range(1, 101)}


def quality(table):
    """The nearest IJG quality by the sorted steps (the frozen band rule), and whether the table is that
    quality's standard table step for step in natural order, as Pillow reports it (AUD-009-DOC003)."""
    t = sorted(table)
    best = min(TABLES, key=lambda q: sum(abs(a - b) for a, b in zip(t, TABLES[q])))
    return best, list(table) == ijg(best, ordered=True)


def band(q):
    if q < 90:
        return "<90"
    if q < 95:
        return "90-94"
    if q < 97:
        return "95-96"
    if q < 99:
        return "97-98"
    return "99-100"


def clean(text):
    return " ".join(str(text).replace("\x00", " ").split())


@cache
def camera_identities():
    path = Path(__file__).with_name("camera-identities.tsv")
    with path.open() as source:
        return {(clean(r["make"]).casefold(), clean(r["model"]).casefold()): r
                for r in csv.DictReader(source, delimiter="\t")}


def canonical_camera(make, model):
    key = clean(make).casefold(), clean(model).casefold()
    row = camera_identities().get(key, {})
    return row.get("canonical_make") or make, row.get("canonical_model") or model, row.get("reason", "")


def device_of(path, make, model, url=""):
    """The physical unit where the dataset names it, else the camera model. VISION and FloreView
    photos reached through other sets (their files under another folder) are recognized by their
    download address, so that one physical device never gets two keys and both sides of the split."""
    m = re.search(r"/VISION/dataset/(D\d\d)_", url)
    if m:
        return "vision:" + m.group(1)
    m = re.search(r"/FloreView/Dataset/(D\d\d)_", url)
    if m:
        return "floreview:" + m.group(1)
    parts = path.split("/")
    if parts[0].startswith("csafe"):
        return "csafe:" + parts[3]  # csafe-2026-11-09/<zip>/<model>/<unit>/...
    name = parts[-1]
    m = re.match(r"(D\d\d)_", name)
    if m and ("vision" in parts[0] or "/phones/" in path):
        return "vision:" + m.group(1)
    m = re.search(r"/Dataset/(D\d\d)_", path)
    if m:
        return "floreview:" + m.group(1)
    make, model, _ = canonical_camera(make, model)
    make, model = clean(make).casefold(), clean(model).casefold()
    make = {"pentax corporation": "pentax", "canon inc.": "canon", "canon inc": "canon",
            "nikon corporation": "nikon", "sony corporation": "sony",
            "samsung electronics": "samsung", "apple inc.": "apple"}.get(make, make)
    model = model.removeprefix(make + " ")
    return f"model:{make} {model}"


# Editors whose name in EXIF Software or in the XMP packet marks a processed file: its quantization
# tables and statistics are the editor's, not the camera's.
EDITORS = ("lightroom", "photoshop", "capture one", "snapseed", "gimp", "darktable", "rawtherapee", "dxo",
           "luminar", "affinity", "pixelmator", "acdsee", "paint.net", "imagemagick", "picasa", "photoscape",
           "fotor", "vsco", "polarr", "on1 photo", "photodirector", "skylum", "corel", "paintshop")


def editor_of(software, applist):
    """The editor that touched the file, or "" for a camera original as far as the file shows."""
    text = software.lower()
    for marker, data in applist:
        if marker == "APP1" and data.startswith(b"http://ns.adobe.com/xap/1.0/"):
            text += " " + data.decode("utf-8", "replace").lower()
    return next((e for e in EDITORS if e in text), "")


def luma_table_id(path):
    """The quantization table selector of the first frame component (luminance), read from the SOF
    header; None when it cannot be found."""
    with open(path, "rb") as f:
        data = f.read(1 << 20)
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return data[i + 4 + 6 + 2] if i + 12 < len(data) else None  # first component's Tq
        if marker in (0xDA, 0xD9):
            return None
        i += 2 + length
    return None


def held_out(key):
    if key.startswith("csafe:"):
        return key.rsplit("_", 1)[-1] in CSAFE_TEST_UNITS
    digest = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)
    return digest / 0xFFFFFFFF < TEST_SHARE


def exposed_paths(roster, register, photo_digests):
    """Reconcile known paths, recorded digests and exact source identities."""
    def source(row):
        if not row.get("url"):
            return None
        return row["url"], row.get("offset"), row.get("csize")

    def identities(row):
        return {(key, row[key]) for key in ("sha256", "sha1") if row.get(key)}

    by_path = {row["path"]: row for row in roster}
    paths = {row["path"] for row in register}
    known = set()
    sources = set()
    for entry in register:
        row = by_path.get(entry["path"], {})
        known.update(identities(entry) | identities(row))
        if photo_digests.get(entry["path"]):
            known.add(("sha256", photo_digests[entry["path"]]))
        if location := source(entry) or source(row):
            sources.add(location)
    for row in roster:
        name = row["path"]
        if (identities(row) & known or source(row) in sources
                or ("sha256", photo_digests.get(name)) in known):
            paths.add(name)
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", required=True)
    ap.add_argument("--photos", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scenes", required=True,
                    help="scenes.json of scenes.py: quarantine scene groups split across parts or across devices "
                    "of the training part")
    ap.add_argument("--exposed", default="", help="register of photographs already seen by a detector")
    ap.add_argument("--photo-digests", default="", help="verified SHA-256 of present roster photographs")
    ap.add_argument("--source-list", default="", help="complete frozen roster for exposure aliases")
    a = ap.parse_args()
    if not a.scenes:
        ap.error('--scenes requires a scene inventory path')
    rows = [json.loads(line) for line in read_lines(a.list) if line.strip()]
    fields = ["path", "set", "make", "model", "device", "quality", "exact", "progressive", "width",
              "height", "megapixels", "bytes", "band", "split", "train_ok", "software", "editor", "group",
              "reason", "scene"]
    found, unreadable = [], 0
    for r in rows:
        p = os.path.join(a.photos, r["path"])
        if not os.path.exists(p):
            continue
        try:
            table = luma_table_id(p)
            with Image.open(p) as im:
                if table not in im.quantization:
                    raise ValueError("no luminance quantization table")
                q, exact = quality(im.quantization[table])
                exif = im.getexif()
                make, model = clean(exif.get(271, "")), clean(exif.get(272, ""))
                software = clean(exif.get(305, ""))
                editor = editor_of(software, getattr(im, "applist", []))
                width, height = im.size
                _, _, reason = canonical_camera(make, model)
                if r["set"] == "flickr":
                    camera = exif.get_ifd(0x8769)
                    dims = (camera.get(40962, exif.get(40962)), camera.get(40963, exif.get(40963)))
                    identity = clean(make + " " + model).casefold()
                    if not make or not model:
                        reason = "missing-camera-identity"
                    elif re.search(r"\b(?:mp210|mp240|mp250|scanner|camera zoom fx|classicinsta)\b", identity):
                        reason = "non-camera-identity"
                    elif (make.casefold(), model.casefold()) not in camera_identities():
                        reason = "unreviewed-camera-identity"
                    elif editor:
                        reason = "edited-flickr-photo"
                    elif not all(isinstance(n, int) and n > 160 for n in dims):
                        reason = "missing-camera-dimensions"
                    elif sorted(dims) != sorted(im.size):
                        reason = "camera-dimensions-mismatch"
                if getattr(im, "layers", 0) != 3:
                    reason = "unsupported-jpeg-components"
                else:
                    _, hx, vy, _ = im.layer[0]
                    if any(not x or not y or hx % x or vy % y or 64 % (hx // x) or 64 % (vy // y)
                           for _, x, y, _ in im.layer[1:]):
                        reason = "unsupported-jpeg-sampling"
                progressive = bool(im.info.get("progressive") or im.info.get("progression"))
        except Exception:  # noqa: BLE001 - an unreadable file is counted and left out
            unreadable += 1
            continue
        found.append(dict(path=r["path"], set=r["set"], make=make, model=model,
                          device=device_of(r["path"], make, model, r.get("url", "")), quality=q, exact=exact,
                          progressive=progressive, width=width, height=height,
                          megapixels=round(width * height / 1e6, 2), bytes=os.path.getsize(p),
                          band=band(q), train_ok=r.get("train_ok", True), software=software, editor=editor,
                          group=r.get("group") or ("edited" if editor else "primary"), reason=reason, scene=""))
        if len(found) % 1000 == 0:
            print(len(found), "photos", flush=True)
    # A device with any test-only photo (Photography Blog) is held out whole, so that no camera
    # model is on both sides.
    test_only = {x["device"] for x in found if not x["train_ok"] and not x["reason"] and x["group"] == "primary"}
    with open(a.out + ".part", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for x in found:
            x["split"] = "test" if (held_out(x["device"]) or x["device"] in test_only) else "train"
            # A file an editor touched is never trained on: on a test device it stays in the test as
            # its own group (the editor column), on a training device it is left out entirely.
            if x["reason"]:
                x["split"] = "excluded"
            if x["editor"] and x["split"] == "train":
                x["split"], x["reason"] = "excluded", "editor"
            if x["split"] == "train" and not training_eligible(x):
                x["split"], x["reason"] = "excluded", "training-restriction"
            # A photo too small for one whole 64 x 64-block window cannot be scored: out before stego.
            if min(x["width"], x["height"]) < 512:
                x["split"], x["reason"] = "excluded", "small"
        # Scene twins: a group of near-identical photos (scenes.py) whose members fall into different
        # parts (training, A, B, test), or onto different devices of the training part, is quarantined
        # whole, so that no scene is on two sides. The training part is cut by device again later (the
        # screening's assessment devices, the network screening's validation devices, the classical null
        # test's folds), so one scene there stays on one device (AUD-017-FUN002).
        quarantined = 0
        if a.scenes:
            with open(a.scenes) as source:
                scenes = json.load(source)
            from scenes import SCENE_DISTANCE
            if scenes.get("distance") != SCENE_DISTANCE:
                ap.error(f"--scenes {a.scenes} was made with distance {scenes.get('distance')!r}, not the "
                         f"study's {SCENE_DISTANCE}: run scenes.py again")
            hashes = scenes["hashes"]
            for row in found:
                if row["split"] != "excluded" and not re.fullmatch(r"[0-9a-fA-F]{16}", str(hashes.get(row["path"], ""))):
                    row["split"], row["reason"] = "excluded", "missing-scene-hash"
            groups = scenes["groups"]
        else:
            groups = []
        by_path = {x["path"]: x for x in found}
        if a.scenes:
            for g in groups:
                members = [by_path[p] for p in g if p in by_path and by_path[p]["split"] != "excluded"]
                parts = set()
                for member in members:
                    part = part_of(member["split"], member["device"])
                    parts.add((part, member["device"] if part == "train" else None))
                if len(parts) > 1:
                    for x in members:
                        x["split"], x["reason"] = "excluded", "scene-quarantine"
                        quarantined += 1
            # Every photo of a group carries the group's key, its first path in hash order: the lists
            # cut from the training part keep a scene on one side (base.screening_photos,
            # base.common_training; AUD-017-FUN002).
            for g in groups:
                key = min(g, key=hash_order)
                for p in g:
                    if p in by_path:
                        by_path[p]["scene"] = key
        # A test photo that a detector of an earlier experiment or a rehearsal has seen (exposed.json, from
        # the registers of rehearsal/qa-exposure) leaves the test, and so does every test photo of its
        # scene group (protocol, section 5.2). Photos of other parts stay: training on them harms no test.
        exposed = 0
        if a.exposed:
            digests = read_json(a.photo_digests) if a.photo_digests else {}
            sources = ([json.loads(line) for line in read_lines(a.source_list) if line.strip()]
                       if a.source_list else rows)
            seen = exposed_paths(sources, read_json(a.exposed)["photos"], digests)
            in_test = {x["path"] for x in found if x["split"] != "excluded" and part_of(x["split"], x["device"]) == "test"}
            out = seen & in_test
            for g in groups:
                if seen.intersection(g):
                    out |= set(g) & in_test
            for p in out:
                by_path[p]["reason"] = "detector-contact" if p in seen else "scene-of-detector-contact"
                by_path[p]["split"] = "excluded"
            exposed = len(out)
        for x in found:
            w.writerow(x)
    done = len(found)
    os.replace(a.out + ".part", a.out)
    print(f"scene quarantine: {quarantined} photos", file=sys.stderr)
    if a.exposed:
        print(f"seen by a detector before: {exposed} test photos left out with their scene groups", file=sys.stderr)
    edited = sum(1 for x in found if x["editor"])
    print(f"{done} photos, {unreadable} unreadable, {edited} touched by an editor "
          f"({sum(1 for x in found if x['split'] == 'excluded')} left out, the rest test only)", file=sys.stderr)


if __name__ == "__main__":
    main()
