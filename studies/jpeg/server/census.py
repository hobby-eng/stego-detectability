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

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import hash_order, part_of, training_eligible  # noqa: E402
from fetch_photos import (  # noqa: E402
    MAX_PHOTO_PIXELS, colour_problem, frame_header, frame_problem, require_fixed_pillow)
from logs import read_json, read_lines  # noqa: E402

# Camera photos of up to 200 MP are legitimate. Pillow keeps the study's limit, and frame_problem refuses a
# larger frame before Pillow opens the file (AUD-021-SEC001); only headers are read here.
Image.MAX_IMAGE_PIXELS = MAX_PHOTO_PIXELS
# The largest share of the present photos the census may find unreadable or of an unsupported frame
# before it stops: past it the inventory, not single files, is in doubt (AUD-020-FUN012).
UNREADABLE_SHARE = 0.01
# The exclusions the census decides after it has held a device out for the test (test_only below): a
# photo excluded for one of them still showed, when the device's part was decided, whether it may only be
# tested. parts.eligibility counts such a device's exclusions under the test (AUD-022-FUN005).
AFTER_SPLIT = frozenset({"editor", "training-restriction", "small", "missing-scene-hash", "scene-quarantine",
                         "detector-contact", "scene-of-detector-contact"})
# Camera makes recognized as the first word of an EXIF model that comes without its make: a model is one
# device key whether or not its photo names the make (AUD-020-FUN013).
MAKE_WORDS = {"canon": "canon", "nikon": "nikon", "sony": "sony", "fujifilm": "fujifilm", "olympus": "olympus",
              "panasonic": "panasonic", "pentax": "pentax", "samsung": "samsung", "apple": "apple", "iphone": "apple",
              "google": "google", "pixel": "google", "xiaomi": "xiaomi", "redmi": "xiaomi", "huawei": "huawei",
              "leica": "leica", "ricoh": "ricoh", "sigma": "sigma", "hasselblad": "hasselblad", "motorola": "motorola",
              "oneplus": "oneplus", "htc": "htc", "nokia": "nokia", "kodak": "kodak", "casio": "casio",
              "gopro": "gopro", "dji": "dji", "oppo": "oppo", "vivo": "vivo", "realme": "realme"}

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


def inferred_make(make, model):
    """The make of a photo, read from its model's first word when EXIF names a model without a make;
    "" when it cannot be known."""
    if clean(make) or not clean(model):
        return clean(make)
    return MAKE_WORDS.get(clean(model).casefold().split(" ", 1)[0], "")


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
    if not clean(make) and not clean(model):
        return "unknown:" + parts[0]  # no camera named: one key per set, never shared across sets
    make, model = inferred_make(make, model).casefold(), clean(model).casefold()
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


def arguments():
    """The census's arguments, and the parser that reports a wrong one."""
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
    return a, ap


def flickr_identity_reason(make, model, editor, exif, size):
    """Why the review of Flickr camera identities (section 5.2) leaves a Flickr photo out, or None: a missing
    or non-camera identity, one not reviewed, an editor's trace, or camera dimensions missing or other than
    the photo's."""
    camera = exif.get_ifd(0x8769)
    dims = (camera.get(40962, exif.get(40962)), camera.get(40963, exif.get(40963)))
    identity = clean(make + " " + model).casefold()
    if not make or not model:
        return "missing-camera-identity"
    if re.search(r"\b(?:mp210|mp240|mp250|scanner|camera zoom fx|classicinsta)\b", identity):
        return "non-camera-identity"
    if (make.casefold(), model.casefold()) not in camera_identities():
        return "unreviewed-camera-identity"
    if editor:
        return "edited-flickr-photo"
    if not all(isinstance(n, int) and n > 160 for n in dims):
        return "missing-camera-dimensions"
    if sorted(dims) != sorted(size):
        return "camera-dimensions-mismatch"
    return None


def exposure_exclusions(a, rows, found, groups, by_path):
    """Leave out every test photo a detector of an earlier experiment or a rehearsal has seen (exposed.json,
    from the registers of rehearsal/qa-exposure), with every test photo of its scene group (protocol,
    section 5.2); photos of other parts stay, since training on them harms no test. The number left out."""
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
    return len(out)


def exclusions(found):
    """The census's last line: every exclusion, and apart from them the photos an editor touched
    (AUD-023-DOC001)."""
    left_out = [x for x in found if x["split"] == "excluded"]
    edited = sum(1 for x in found if x["editor"])
    gone = sum(1 for x in left_out if x["editor"])
    return (f"{len(left_out)} left out for all reasons; {edited} touched by an editor, {gone} of them left out"
            + (", the rest test only" if edited > gone else ""))


def main():
    a, ap = arguments()
    rows = [json.loads(line) for line in read_lines(a.list) if line.strip()]
    fields = ["path", "set", "make", "model", "device", "quality", "exact", "progressive", "width",
              "height", "megapixels", "bytes", "band", "split", "train_ok", "software", "editor", "group",
              "reason", "scene"]
    require_fixed_pillow()
    found, unreadable = [], []
    for r in rows:
        p = os.path.join(a.photos, r["path"])
        if not os.path.exists(p):
            continue
        try:
            # One marker walker reads the whole header, however long its segments (AUD-020-FUN012); a
            # frame the study does not decode never reaches Pillow (AUD-021-SEC001).
            info = frame_header(p)
            if info is None or info["marker"] is None:
                raise ValueError("no complete frame header before the first scan")
            if problem := frame_problem(p):
                raise LookupError(problem)
            table = info["components"][0][3]
            with Image.open(p, formats=["JPEG"]) as im:
                if table not in im.quantization:
                    raise ValueError("no luminance quantization table")
                q, exact = quality(im.quantization[table])
                exif = im.getexif()
                make, model = clean(exif.get(271, "")), clean(exif.get(272, ""))
                software = clean(exif.get(305, ""))
                editor = editor_of(software, getattr(im, "applist", []))
                width, height = im.size
                # The identity table's reasons are the Flickr review's (section 5.2); other sets keep
                # their photos whatever their EXIF names (AUD-020-FUN013).
                reason = canonical_camera(make, model)[2] if r["set"] == "flickr" else ""
                device = device_of(r["path"], make, model, r.get("url", ""))
                if (device.startswith("model:") and model and not inferred_make(make, model)
                        and r.get("group") != "diagnostic"):
                    reason = "missing-camera-make"  # a model without its make could split one model in two
                if r["set"] == "flickr":
                    reason = flickr_identity_reason(make, model, editor, exif, im.size) or reason
                if getattr(im, "layers", 0) != 3:
                    reason = "unsupported-jpeg-components"
                elif colour_problem(info):
                    # RGB coding: component 0 is red, not luminance (AUD-021-FUN009).
                    reason = "unsupported-jpeg-colour"
                else:
                    _, hx, vy, _ = im.layer[0]
                    if any(not x or not y or hx % x or vy % y or 64 % (hx // x) or 64 % (vy // y)
                           for _, x, y, _ in im.layer[1:]):
                        reason = "unsupported-jpeg-sampling"
                progressive = bool(im.info.get("progressive") or im.info.get("progression"))
        except Exception as error:  # noqa: BLE001 - an unreadable file is listed with its reason and left out
            code = "unsupported-frame" if isinstance(error, LookupError) else "unreadable-jpeg"
            unreadable.append((r["path"], code, str(error)[:200]))
            device = device_of(r["path"], "", "", r.get("url", ""))
            found.append(dict(path=r["path"], set=r["set"], make="", model="",
                              device=("diagnostic:" + device) if r.get("group") == "diagnostic" else device,
                              quality="", exact="", progressive="", width="", height="", megapixels="",
                              bytes=os.path.getsize(p), band="", train_ok=r.get("train_ok", True), software="", editor="",
                              group=r.get("group") or "primary", reason=code, scene=""))
            continue
        if r.get("group") == "diagnostic":
            device = "diagnostic:" + device  # outside the primary cohort: never a primary photo's device key
        found.append(dict(path=r["path"], set=r["set"], make=make, model=model,
                          device=device, quality=q, exact=exact,
                          progressive=progressive, width=width, height=height,
                          megapixels=round(width * height / 1e6, 2), bytes=os.path.getsize(p),
                          band=band(q), train_ok=r.get("train_ok", True), software=software, editor=editor,
                          group=r.get("group") or ("edited" if editor else "primary"), reason=reason, scene=""))
        if len(found) % 1000 == 0:
            print(len(found), "photos", flush=True)
    present = len(found)
    if unreadable and len(unreadable) > UNREADABLE_SHARE * present:
        for path, code, detail in unreadable[:20]:
            print(f"{code}: {path}: {detail}", file=sys.stderr)
        sys.exit(f"census: {len(unreadable)} of {present} present photos are unreadable or of an unsupported "
                 f"frame, more than {UNREADABLE_SHARE:.0%}: check the photo volume before the census")
    # A device with any test-only photo (Photography Blog) is held out whole, so that no camera
    # model is on both sides. The exclusions of AFTER_SPLIT come after this.
    test_only = {x["device"] for x in found if not x["train_ok"] and not x["reason"] and x["group"] == "primary"}
    with open(a.out + ".part", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for x in found:
            x["split"] = "test" if (held_out(x["device"]) or x["device"] in test_only) else "train"
            # The diagnostic group (ALASKA, Unsplash) is test only, outside the primary cohort (section 5.2;
            # AUD-020-FUN013).
            if x["group"] == "diagnostic":
                x["split"] = "test"
            # A file an editor touched is never trained on: on a test device it stays in the test as
            # its own group (the editor column), on a training device it is left out entirely.
            if x["reason"]:
                x["split"] = "excluded"
            if x["editor"] and x["split"] == "train":
                x["split"], x["reason"] = "excluded", "editor"
            if x["split"] == "train" and not training_eligible(x):
                x["split"], x["reason"] = "excluded", "training-restriction"
            # A photo too small for one whole 64 x 64-block window cannot be scored: out before stego.
            if x["split"] != "excluded" and x["width"] != "" and min(x["width"], x["height"]) < 512:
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
            from scenes import HASH_VERSION, SCENE_DISTANCE
            if scenes.get("distance") != SCENE_DISTANCE:
                ap.error(f"--scenes {a.scenes} was made with distance {scenes.get('distance')!r}, not the "
                         f"study's {SCENE_DISTANCE}: run scenes.py again")
            # The inventory must be of this hash and of these photos (AUD-020-API004).
            if scenes.get("version") != HASH_VERSION:
                ap.error(f"--scenes {a.scenes} has hash version {scenes.get('version')!r}, not {HASH_VERSION}: "
                         "run scenes.py again")
            from seal import digest_of
            corpus = digest_of(a.photo_digests) if a.photo_digests else None
            if scenes.get("corpus_sha256") != corpus:
                ap.error(f"--scenes {a.scenes} was made for another photo inventory "
                         f"({scenes.get('corpus_sha256')!r}, not {corpus!r}): run scenes.py again")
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
        exposed = exposure_exclusions(a, rows, found, groups, by_path) if a.exposed else 0
        for x in found:
            w.writerow(x)
    done = len(found)
    os.replace(a.out + ".part", a.out)
    print(f"scene quarantine: {quarantined} photos", file=sys.stderr)
    if a.scenes and (wide := scenes.get("wide") or []):
        sizes = sorted((len(scenes["groups"][i]), scenes["diameters"][i]) for i in wide)
        print(f"scene groups wider than the distance {SCENE_DISTANCE}: {len(wide)}, the largest {sizes[-1][0]} photos "
              f"and {max(d for _, d in sizes)} bits apart: check them (scenes.json, 'wide') before the stego step "
              "(AUD-021-FUN010)", file=sys.stderr)
    if a.exposed:
        print(f"seen by a detector before: {exposed} test photos left out with their scene groups", file=sys.stderr)
    print(f"{done} photos, {len(unreadable)} unreadable or of an unsupported frame, {exclusions(found)}", file=sys.stderr)


if __name__ == "__main__":
    main()
