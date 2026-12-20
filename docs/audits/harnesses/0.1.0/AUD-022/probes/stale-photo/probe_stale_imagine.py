"""AUD-022 probe N6: a digest-less IMAGINE photo kept with its receipt by an earlier, lenient acquisition, whose
bytes carry only a libjpeg warning: get() leaves it in place when the new download fails, and the receipt step
(source_roster.py --create-receipt) then stops the CPU stage on it.  python -IB probe_stale_imagine.py TREE"""
import hashlib, json, os, shutil, sys
from pathlib import Path
from unittest import mock
sys.path.insert(0, os.path.join(sys.argv[1], "studies/jpeg/server"))
import fetch_photos as fp, source_roster as sr
from PIL import Image
import numpy as np
here = Path(__file__).resolve().parent
photos, work = here / "photos", here / "work"
shutil.rmtree(photos, ignore_errors=True); shutil.rmtree(work, ignore_errors=True)
(photos / "imagine/x").mkdir(parents=True); work.mkdir()
target = photos / "imagine/x/1.jpg"
Image.fromarray(np.random.default_rng(2).integers(0, 256, (256, 256, 3), dtype=np.uint8)).save(target, quality=90)
target.write_bytes(target.read_bytes()[:-2] + b"\x00\x00\xff\xd9")  # extraneous bytes before EOI: a warning only
row = dict(set="imagine", path="imagine/x/1.jpg", kind="http", url="https://imagine.invalid/1.jpg", bytes=None, train_ok=True)
(photos / "imagine/x/1.jpg.download.json").write_text(json.dumps(dict(url=row["url"], sha256=hashlib.sha256(target.read_bytes()).hexdigest())))
print("decode_check:", fp.decode_check(str(target))[:2])
with mock.patch.object(fp, "fetch_http", side_effect=RuntimeError("curl exit 7, HTTP none: connection refused")), \
        mock.patch.object(fp, "time"):
    try:
        fp.get(row, str(photos), [])
    except Exception as error:
        print("get():", type(error).__name__, str(error)[:60], "| reason:", getattr(error, "reason", "error"))
print("old file still there:", target.exists(), "| its receipt:", (photos / "imagine/x/1.jpg.download.json").exists())
with mock.patch.object(sr, "first_download_sets", return_value={"imagine"}):
    try:
        sr.check_photos(work, photos, (json.dumps(row) + "\n").encode(), create=True)
        print("receipt step: passed")
    except ValueError as error:
        print("receipt step (source_roster --create-receipt) stops the stage:", error)
