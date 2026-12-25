"""Lists camera-original JPEGs on Wikimedia Commons for the photo list (files of at least 1 MB, a
limit set on 2026-11-10). Reads the API only (no images): per "Taken with <camera>" category, pages of 50 files
with size, SHA-1, uploader and EXIF; keeps a JPEG of >= 1,000,000 bytes whose EXIF Make and Model name
the category's camera and whose Software is empty or camera firmware (editors such as Lightroom or
darktable are left out), at most PER_USER files per uploader so that a few people's holidays do not
fill the set. Polite: one request every 7 s without a contact (Wikimedia's 10 per minute tier),
responses cached for a resumed run. An error the API reports in its answer is never cached nor taken for
an empty category: a temporary one (maxlag, a rate limit) is tried again, and any other, or one that stays,
ends the run with the earlier OUT.jsonl unchanged (AUD-023-API001). Writes photos-wikimedia.jsonl rows for
fetch_photos.py (checked there by the SHA-1 Commons reports).

  python3 -I wikimedia_list.py OUT.jsonl CACHE_DIR [--per-category 120] [--pages 10]
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from logs import read_json, write_json  # noqa: E402

UA = "MnemoCodeResearchFetcher/1.0 (steganalysis research; public photo datasets) python-urllib/3"
API = "https://commons.wikimedia.org/w/api.php"
CATEGORIES = [
    "Canon EOS R5", "Ricoh GR III", "Pentax K-1", "Sony ILCE-7M4", "Panasonic Lumix DC-G9", "Nikon Z 8",
    "OM System OM-1", "Fujifilm X-T5", "Leica Q2", "Nikon Z 9", "Nikon D3400", "Canon EOS 5D Mark IV",
    "Sony ILCE-6000", "Nikon D7500", "Nikon D750", "Canon EOS 6D Mark II", "Panasonic Lumix DC-GH5",
    "Canon EOS M50", "Canon EOS R6 Mark II", "Nikon D850", "Nikon Z 6", "Sony ILCE-7RM3", "Canon EOS 80D",
    "Canon EOS R7", "Canon EOS 800D", "Sony ILCE-7M3", "Fujifilm X-E3", "Sony ILCE-1", "Fujifilm X-T3",
    "Nikon Z 7", "Nikon D500", "Canon EOS 90D", "Nikon D5600", "Canon EOS 200D", "Sony ILCE-7RM4",
    "Fujifilm X-T2", "Sony ILCE-6400", "Canon EOS RP", "Canon PowerShot G7 X Mark II",
    "Panasonic Lumix DMC-GX80", "Canon EOS R", "Canon EOS R6", "Nikon Z 50", "Fujifilm X-T4", "Nikon Z f",
    "Fujifilm X-S10", "Leica Q (Typ 116)", "Pentax K-3 II", "Fujifilm X100V", "Leica M10", "Ricoh GR II",
    "Panasonic Lumix DC-S5",
]
EDITORS = re.compile(r"adobe|lightroom|photoshop|camera raw|darktable|gimp|rawtherapee|capture one|dxo|"
                     r"luminar|paintshop|affinity|snapseed|picasa|windows|microsoft|illuminator|digikam|"
                     r"shotwell|acdsee|aperture|skylum|on1|topaz|photos|polarr|pixelmator|silkypix|"
                     r"imagemagick|graphicsmagick|lightzone|photivo|filmulator|ufraw|irfanview|xnview|"
                     r"faststone|paint\.net|zoner|corel|hdr|stitch|panorama|hugin|ptgui", re.I)
FIRMWARE = re.compile(r"(?i)(ver\.?\s*\d|^v?\d+(\.\d+)+\s*$|firmware|\bv\d+\.\d+)")


TRIES = 8
# The API's own words for an error that passes: a lagging database, a rate limit, a read-only moment.
TEMPORARY = re.compile(r"maxlag|ratelimited|readonly|internal_api_error\w*")


def problem(data):
    """What makes an answer no page of the category: the API's error code, or "malformed"; None for a page
    (an empty category's page says batchcomplete)."""
    if not isinstance(data, dict):
        return "malformed"
    if "error" in data:
        error = data["error"]
        return str(error.get("code") or "unnamed") if isinstance(error, dict) else "unnamed"
    return None if data.keys() & {"query", "continue", "batchcomplete"} else "malformed"


def seconds(headers):
    """The answer's Retry-After in seconds, 30 without one."""
    value = headers.get("Retry-After") or ""
    return int(value) if value.isdigit() else 30


def request(params, cache):
    key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:24]
    path = os.path.join(cache, key + ".json")
    if os.path.exists(path):
        data = read_json(path)
        if problem(data) is None:
            return data
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(1, TRIES + 1):
        time.sleep(7)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                data, wait = json.load(r), seconds(r.headers)
            failure = problem(data)
            if failure is None:
                break
            if failure != "malformed" and not TEMPORARY.fullmatch(failure):
                raise RuntimeError(f"the API refuses {params.get('gcmtitle')}: {failure}")
        except urllib.error.HTTPError as e:
            failure, wait = f"HTTP {e.code}", seconds(e.headers) if e.code in (429, 503) else 30
        except (OSError, ValueError) as e:  # no connection, or an answer that is no JSON
            failure, wait = type(e).__name__, 30
        if attempt < TRIES:
            time.sleep(min(600, wait * attempt))
    else:
        raise RuntimeError(f"the API failed for {params.get('gcmtitle')} in {TRIES} tries: {failure}")
    write_json(path + ".part", data)
    os.replace(path + ".part", path)
    return data


def exif(info):
    out = {}
    for item in info.get("metadata") or []:
        if isinstance(item, dict) and item.get("name") in ("Make", "Model", "Software"):
            out[item["name"]] = str(item.get("value") or "").replace("\x00", " ").strip()
    return out


def acceptable(info, camera):
    if info.get("mime") != "image/jpeg" or (info.get("size") or 0) < 1_000_000:
        return False
    e = exif(info)
    if not e.get("Make") or not e.get("Model"):
        return False
    from census import device_of

    # Keep model tokens intact, including generation and suffix. The EXIF model may already
    # include the maker or report Lumix separately from Panasonic.
    maker, _, _ = camera.partition(" ")
    expected = device_of("", maker, camera).replace("panasonic lumix ", "panasonic ")
    reported = device_of("", e["Make"], e["Model"]).replace("panasonic lumix ", "panasonic ")
    if reported != expected:
        return False
    software = e.get("Software", "")
    return software == "" or (bool(FIRMWARE.search(software)) and not EDITORS.search(software))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("cache")
    ap.add_argument("--per-category", type=int, default=120)
    ap.add_argument("--per-user", type=int, default=20)
    ap.add_argument("--pages", type=int, default=10)
    a = ap.parse_args()
    os.makedirs(a.cache, exist_ok=True)
    per_user, rows = {}, []
    for camera in CATEGORIES:
        taken, cont = 0, {}
        for page in range(a.pages):
            params = dict(action="query", format="json", formatversion="2", generator="categorymembers",
                          gcmtitle=f"Category:Taken with {camera}", gcmtype="file", gcmlimit="50",
                          prop="imageinfo", iiprop="url|size|mime|sha1|user|metadata",
                          iimetadataversion="latest", maxlag="5", **cont)
            data = request(params, a.cache)
            for p in (data.get("query") or {}).get("pages") or []:
                info = (p.get("imageinfo") or [{}])[0]
                user = info.get("user", "?")
                if taken >= a.per_category or per_user.get(user, 0) >= a.per_user or not acceptable(info, camera):
                    continue
                name = re.sub(r"[^A-Za-z0-9._-]+", "_", p["title"].split(":", 1)[-1])[-80:]
                slug = re.sub(r"[^A-Za-z0-9]+", "_", camera)
                rows.append(dict(set="wikimedia", path=f"wikimedia/{slug}/{info['sha1'][:8]}-{name}",
                                 url=info["url"], sha1=info["sha1"], bytes=info["size"], kind="http",
                                 user=user, page=info.get("descriptionurl"), train_ok=True))
                per_user[user] = per_user.get(user, 0) + 1
                taken += 1
            cont = data.get("continue") or {}
            if taken >= a.per_category or not cont:
                break
            cont = {k: v for k, v in cont.items() if k != "continue"}
        print(f"{camera}: {taken} files", flush=True)
    with open(a.out + ".part", "w") as f:
        for r in rows:
            f.write(json.dumps(r, sort_keys=True) + "\n")
    os.replace(a.out + ".part", a.out)
    print(f"{len(rows)} files from {len(per_user)} uploaders, "
          f"{sum(r['bytes'] for r in rows) / 1e9:.1f} GB", flush=True)


if __name__ == "__main__":
    main()
