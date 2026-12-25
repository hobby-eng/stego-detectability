"""Builds photos.jsonl, the list fetch_photos.py downloads on the server: every public photo we use
(the same relative paths as in Pictures/test/public-datasets) with its source URL and SHA-256, plus
new CSAFE MCSIDB photos read out of the figshare ZIP archives by range requests, checked by the
archive's CRC-32. Runs on the laptop; reads only the public-datasets folder and its download lists.

  python3 -I build_photo_list.py OUT.jsonl [--csafe-per-model N]
"""
import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = os.environ.get("PHOTO_ROOT", os.path.expanduser("~/Pictures/test/public-datasets"))
LISTS = os.environ.get("PHOTO_LISTS", Path(__file__).resolve().parents[3] / ".local/inputs/csafe")
SKIP_DIRS = {"duplicates", "failures", "candidates", "partial", "records", "pages", "pages-extension",
             "review-excluded", "sources"}
SETS = ["alaska", "camera-originals-500", "csafe-2026-11-09", "floreview-nat-2026-11-09",
        "jpeg-expanded-2000", "jpeg-extra-training-1000", "progressive-published-100", "vision",
        "vision-nat-rest-2026-11-09", "vision-nat-replacements-2026-11-15"]
# The diagnostic sets: test only, outside the primary cohort (protocol, section 5.2).
DIAGNOSTIC = {"alaska", "progressive-published-100"}
# The list this rebuilds: a regenerated list must keep every one of its photos, in its role.
FROZEN = Path(__file__).resolve().parent / "photos.jsonl"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def local_photos():
    for top in SETS:
        for dirpath, dirs, files in os.walk(os.path.join(ROOT, top)):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for f in sorted(files):
                if f.lower().endswith((".jpg", ".jpeg")) and not f.startswith("._") \
                        and os.path.getsize(os.path.join(dirpath, f)) > 0:
                    yield top, os.path.relpath(os.path.join(dirpath, f), ROOT)


def url_sources():
    """Relative path -> (url, recorded sha256 or None)."""
    by_path = {}
    for top in ["camera-originals-500", "jpeg-expanded-2000", "jpeg-extra-training-1000",
                "progressive-published-100"]:
        with open(os.path.join(ROOT, top, "manifest.json")) as stream:
            items = json.load(stream)
        for item in items:
            by_path[os.path.join(top, item["file"])] = (item["url"], item.get("sha256"))
    for top in ["vision", "alaska"]:
        with open(os.path.join(ROOT, top, "urls.txt")) as stream:
            urls = stream.read().split()
        for url in urls:
            by_path[os.path.join(top, url.rsplit("/", 1)[1])] = (url, None)
    host = "https://lesc.dinfo.unifi.it/"
    for top, inner in [("vision-nat-rest-2026-11-09", "VISION/"), ("vision-nat-replacements-2026-11-15", "VISION/"),
                       ("floreview-nat-2026-11-09", "FloreView/")]:
        for dirpath, _, files in os.walk(os.path.join(ROOT, top)):
            for f in files:
                rel = os.path.relpath(os.path.join(dirpath, f), os.path.join(ROOT, top))
                if rel.startswith(inner):
                    by_path[os.path.join(top, rel)] = (host + rel, None)
    return by_path


def csafe():
    with open(os.path.join(LISTS, "csafe.json")) as stream:
        archives = {f["name"]: f for f in json.load(stream)["files"] if f["name"].endswith(".zip")}
    with open(os.path.join(LISTS, "csafe-index.json")) as stream:
        return archives, json.load(stream)


def role(row):
    """What a row may be used for: its group, and whether it may train."""
    return row.get("group") or "primary", row.get("train_ok", True)


def require_frozen_photos(rows):
    """Stop unless the rebuilt list keeps every photo of the frozen one, each in its role (AUD-023-FUN004)."""
    with open(FROZEN) as stream:
        frozen = {row["path"]: role(row) for row in map(json.loads, filter(str.strip, stream))}
    built = {row["path"]: role(row) for row in rows}
    dropped = sorted(frozen.keys() - built.keys())
    if dropped:
        for rel in dropped[:20]:
            print("dropped:", rel, file=sys.stderr)
        sys.exit(f"{len(dropped)} photos of the frozen {FROZEN.name} would be left out; roster was not written")
    changed = sorted(rel for rel in frozen if built[rel] != frozen[rel])
    if changed:
        for rel in changed[:20]:
            print(f"role changed: {rel}: (group, train_ok) {frozen[rel]} becomes {built[rel]}", file=sys.stderr)
        sys.exit(f"{len(changed)} photos of the frozen {FROZEN.name} would change their role; roster was not written")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--csafe-per-model", type=int, default=1000, help="new natural photos per CSAFE model")
    a = ap.parse_args()
    sources = url_sources()
    archives, index = csafe()
    csafe_members = {}
    for name, members in index.items():
        for m in members:
            csafe_members[os.path.join("csafe-2026-11-09", name[:-4], m["path"])] = (name, m)
    rows, missing = [], []
    for top, rel in local_photos():
        path = os.path.join(ROOT, rel)
        row = dict(set=top, path=rel, bytes=os.path.getsize(path), sha256=sha256(path))
        if top in DIAGNOSTIC:
            row.update(group="diagnostic", train_ok=False)
        if rel in csafe_members:
            name, m = csafe_members[rel]
            row.update(kind="zip", url=archives[name]["download_url"], offset=m["offset"], csize=m["csize"],
                       method=m["method"], crc=m["crc"])
        elif rel in sources:
            url, recorded = sources[rel]
            if recorded and recorded != row["sha256"]:
                raise SystemExit(f"{rel}: local SHA-256 differs from the recorded one")
            row.update(kind="http", url=url)
        else:
            missing.append(rel)
            continue
        rows.append(row)
    have = {r["path"] for r in rows}
    # New CSAFE photos: natural scenes, an even spread over each model's ten phones and its lenses.
    new = []
    for name, members in sorted(index.items()):
        model = name[:-4]
        folders = defaultdict(list)
        for m in sorted(members, key=lambda m: m["path"]):
            rel = os.path.join("csafe-2026-11-09", model, m["path"])
            # Not macOS "._" side files, nor the folders CSAFE itself marks as corrupt.
            usable = "/._" not in m["path"] and "_corrupt/" not in m["path"] and m["usize"] > 0
            if "/natural/" in m["path"] and m["path"].lower().endswith((".jpg", ".jpeg")) and usable and rel not in have:
                folders[os.path.dirname(m["path"])].append((rel, m))
        per_folder = -(-a.csafe_per_model // max(1, len(folders)))
        picked = []
        for items in folders.values():
            take = min(per_folder, len(items))
            picked += [items[i * len(items) // take] for i in range(take)]
        for rel, m in picked[: a.csafe_per_model]:
            new.append(dict(set="csafe-2026-11-09", path=rel, bytes=m["usize"], kind="zip",
                            url=archives[name]["download_url"], offset=m["offset"], csize=m["csize"],
                            method=m["method"], crc=m["crc"], new=True))
    for row in rows + new:
        # Photography Blog reserves its photos against AI training (robots.txt ai-train=no,
        # EU 2019/790 Art. 4): test covers only.
        row["train_ok"] = row.get("train_ok", True) and "photographyblog.com" not in row["url"]
    if missing:
        for rel in missing[:20]:
            print("no source:", rel, file=sys.stderr)
        sys.exit(f"{len(missing)} photos have no source; roster was not written")
    require_frozen_photos(rows + new)
    with open(a.out, "w") as f:
        for row in rows + new:
            f.write(json.dumps(row, sort_keys=True) + "\n")
    hosts = Counter(re.sub(r"^https?://([^/]+).*", r"\1", r["url"]) for r in rows + new)
    print(f"{len(rows)} photos we have, {len(new)} new CSAFE photos, {len(missing)} without a source")
    print(f"total {sum(r['bytes'] for r in rows + new) / 1e9:.1f} GB")
    print("hosts:", hosts.most_common())
    print("new CSAFE by model:", Counter(r["path"].split("/")[1] for r in new))


if __name__ == "__main__":
    main()
