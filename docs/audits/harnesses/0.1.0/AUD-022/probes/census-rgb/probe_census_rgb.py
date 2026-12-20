"""AUD-021-FUN009 variants: RGB-coded JPEGs (Adobe transform 0 and component ids R, G, B, as Pillow's keep_rgb
writes them) with a JFIF APP0 added, through scenes.py and census.py, and the writer's own colour check
(make_stego.core_job: jpeglib's jpeg_color_space must be JCS_YCbCr).  python -IB probe_census_rgb.py TREE OUT"""
import csv, json, os, struct, subprocess, sys
import numpy as np
from PIL import Image
import jpeglib
TREE, OUT = sys.argv[1], sys.argv[2]
SERVER = os.path.join(TREE, "studies/jpeg/server")
photos = os.path.join(OUT, "photos"); os.makedirs(photos, exist_ok=True)

def seg(m, p):
    return b"\xff" + bytes([m]) + struct.pack(">H", len(p) + 2) + p

image = Image.fromarray(np.random.default_rng(3).integers(0, 256, (600, 800, 3), dtype=np.uint8))
exif = Image.Exif(); exif[271], exif[272] = "Canon", "Canon EOS 40D"
image.save(os.path.join(OUT, "_rgb.jpg"), quality=92, keep_rgb=True, subsampling=0, exif=exif.tobytes())
image.save(os.path.join(photos, "ycbcr.jpg"), quality=92, exif=exif.tobytes())
rgb = open(os.path.join(OUT, "_rgb.jpg"), "rb").read()
variants = {"rgb.jpg": rgb,
            "rgb-full-jfif.jpg": rgb[:2] + seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00") + rgb[2:],
            "rgb-7-byte-jfif.jpg": rgb[:2] + seg(0xE0, b"JFIF\x00\x01\x01") + rgb[2:]}
for name, data in variants.items():
    open(os.path.join(photos, name), "wb").write(data)
names = ["ycbcr.jpg", *variants]
with open(os.path.join(OUT, "list.jsonl"), "w") as stream:
    for name in names:
        stream.write(json.dumps(dict(path=name, set="wikimedia", train_ok=True)) + "\n")
for script, *args in (("scenes.py", "--out", os.path.join(OUT, "scenes.json"), "--jobs", "1"),
                      ("census.py", "--scenes", os.path.join(OUT, "scenes.json"), "--out", os.path.join(OUT, "census.csv"))):
    done = subprocess.run([sys.executable, "-IB", os.path.join(SERVER, script), "--list", os.path.join(OUT, "list.jsonl"),
                           "--photos", photos, *args], capture_output=True, text=True)
    print(script, "exit", done.returncode, done.stderr.strip().splitlines()[-1:] )
rows = {r["path"]: r for r in csv.DictReader(open(os.path.join(OUT, "census.csv"), newline=""))}
for name in names:
    cover = jpeglib.read_dct(os.path.join(photos, name))
    writer = "refused-format" if cover.jpeg_color_space.name != "JCS_YCbCr" else "writes"
    r = rows[name]
    print(f"{name:<22} census split={r['split']:<9} reason={r['reason'] or '-':<24} quality={r['quality']} | jpeglib {cover.jpeg_color_space.name} -> writer {writer}")
