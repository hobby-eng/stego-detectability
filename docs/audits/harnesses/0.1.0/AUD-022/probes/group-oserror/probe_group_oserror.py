"""AUD-022 probe (AUD-020-FUN007 variant): a writer group of two variants of one photo, where the first
variant's result is valid and saved, and the second variant's save step meets an OSError other than ENOSPC
(stood in for by a file where its output folder goes: EEXIST from os.makedirs). The finding expects the first
variant to stay ok and the second to be recorded on its own.

  python -IB probe_group_oserror.py SERVER_DIR SCRATCH_DIR [--control]

--control runs the same group without the blocking file (both variants ok)."""
import csv, json, subprocess, sys
from pathlib import Path

import numpy as np
from PIL import Image

LAB = '''import json, shutil, struct, sys
import jpeglib, numpy as np
if sys.argv[1:] == ["--version"]:
    print("stego-lab 0.0-audit"); sys.exit(0)
if sys.argv[1] == "read":
    print(json.dumps({"recovered": True})); sys.exit(0)
_, _, source, profile, rate, share, seed, saved, changes, pmap = sys.argv
cover = jpeglib.read_dct(source)
vr, vc = cover.height // 8, cover.width // 8
np.zeros((vr, vc), "<f4").tofile(pmap)
stats = {"changes": 0, "full_blocks": [vr, vc], "length_kept": "no", "chroma_changes": 0,
         "decoy_bytes": None, "secret_bytes": 0, "read_back": True}
if rate == "0.05":
    y = cover.Y.copy(); y[0, 0, 0, 1] += 1
    out = jpeglib.read_dct(source); out.Y = y; out.write_dct(saved)
    with open(changes, "wb") as stream:
        stream.write(struct.pack("<Q", 1) + struct.pack("<IIBb", 0, 0, 1, 1))
    stats["changes"] = 1
else:
    shutil.copyfile(source, saved)
    with open(changes, "wb") as stream:
        stream.write(struct.pack("<Q", 0))   # a well-formed empty list: nothing wrong with this result
print(json.dumps(stats))
'''

server, root = Path(sys.argv[1]), Path(sys.argv[2])
control = "--control" in sys.argv
root.mkdir(parents=True)
(root / "photos").mkdir()
pixels = np.random.default_rng(3).integers(0, 256, (64, 64, 3), dtype=np.uint8)
Image.fromarray(pixels).save(root / "photos/p.jpg", quality=90, subsampling=0)
with open(root / "census.csv", "w", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=["path", "split", "band", "device", "megapixels", "group",
                                                "train_ok", "width", "height"])
    writer.writeheader()
    writer.writerow(dict(path="p.jpg", split="train", band="90-94", device="d1", megapixels="0.0",
                         group="primary", train_ok="True", width=64, height=64))
(root / "variants.json").write_text(json.dumps([dict(
    name=f"pv-full-{load}", writer="stego-core", model="juniward", rule="full,split=half",
    bytes=f"rate:{load}", splits=["train"]) for load in (0.05, 0.1)]))
lab = root / "lab.py"
lab.write_text(f"#!{sys.executable} -I\n" + LAB)
lab.chmod(0o755)
if not control:
    # Fault: the second variant's output folder cannot be made (an OSError that is not ENOSPC).
    (root / "work/stego").mkdir(parents=True)
    (root / "work/stego/pv-full-0.1").write_text("not a folder\n")
done = subprocess.run([sys.executable, "-I", str(server / "make_stego.py"), "--census", str(root / "census.csv"),
                       "--variants", str(root / "variants.json"), "--photos", str(root / "photos"), "--lab", str(lab),
                       "--work", str(root / "work"), "--jobs", "1", "--memory-gb", "4"],
                      capture_output=True, text=True, timeout=300)
print("make_stego exit", done.returncode)
for line in (root / "work/stego.jsonl").read_text().splitlines():
    r = json.loads(line)
    print(r["variant"], r["status"], (r.get("reason") or "")[:120])
print("first variant's JPEG kept on disk:", (root / "work/stego/pv-full-0.05/p.jpg").exists())
