"""Perceptual hashes of the downloaded photos, for the census's scene-twin quarantine (DESIGN.md, step 2).

For every photo of the list: a 64-bit DCT perceptual hash of the luminance (32 x 32 greyscale, the
8 x 8 lowest frequencies without DC, each bit above or below their median). Near-identical hashes
(Hamming distance <= --distance) are joined into scene groups (union-find); census.py then
quarantines every group whose photos fall into different parts, or onto different devices of the
training part, and records each group's key in its `scene` column. Reads pixels at reduced size through
libjpeg's DCT scaling (PIL draft), so a 100 MP photo costs little. Writes scenes.json:
{"distance": D, "hashes": {path: hex}, "groups": [[path, ...], ...]} with groups of two or more.

  python3 -I scenes.py --list photos.jsonl --photos /workspace/photos --out scenes.json [--jobs N]
"""
import argparse
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves the script's folder out
from workdone import tick  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
N = 32
HASH_VERSION = 2
# The largest Hamming distance between the hashes of two photos of one scene. The census accepts an
# inventory made with this distance only; cpu_stage.sh remakes any other.
SCENE_DISTANCE = 8


def dct_matrix(n):
    d = np.zeros((n, n))
    for k in range(n):
        for i in range(n):
            d[k, i] = (math.sqrt(1 / n) if k == 0 else math.sqrt(2 / n)) * math.cos(math.pi * (2 * i + 1) * k / (2 * n))
    return d


D = dct_matrix(N)


def phash(path):
    with Image.open(path) as im:
        im.draft("L", (4 * N, 4 * N))
        oriented = ImageOps.exif_transpose(im)
        small = np.asarray(oriented.convert("L").resize((N, N), Image.Resampling.LANCZOS), dtype=np.float64)
    low = (D @ small @ D.T)[:8, :8].reshape(-1)[1:]
    bits = low > np.median(low)
    return int("".join("1" if b else "0" for b in bits).ljust(64, "0"), 2)


def one(task):
    root, path = task
    try:
        return path, phash(os.path.join(root, path))
    except Exception:  # noqa: BLE001 - unreadable here is unreadable for the census too
        return path, None


def groups_of(paths, hashes, distance):
    parent = list(range(len(paths)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    h = np.array(hashes, dtype=np.uint64)
    count = getattr(np, "bitwise_count", None)
    for start in range(0, len(h), 256):
        block = h[start:start + 256, None] ^ h[None, :]
        if count is not None:
            dist = count(block)
        else:
            dist = np.unpackbits(block.view(np.uint8), axis=-1).reshape(block.shape[0], block.shape[1], 64).sum(-1)
        for a, b in zip(*np.nonzero(dist <= distance)):
            a += start
            if a < b:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[ra] = rb
    groups = {}
    for i in range(len(paths)):
        groups.setdefault(find(i), []).append(paths[i])
    return [sorted(g) for g in groups.values() if len(g) > 1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", required=True)
    ap.add_argument("--photos", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--photo-digests", help="verified photo inventory used for a resumable census")
    ap.add_argument("--distance", type=int, default=SCENE_DISTANCE,
                    help="largest Hamming distance of one scene's hashes, 0 to 64")
    ap.add_argument("--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    if not 0 <= a.distance <= 64:
        ap.error("--distance must be between 0 and 64: a negative one groups no photos, not even identical ones")
    if a.jobs < 1:
        ap.error("--jobs must be positive")
    from seal import digest_of
    corpus = digest_of(a.photo_digests) if a.photo_digests else None
    with open(a.list) as stream:
        paths = [json.loads(line)["path"] for line in stream if line.strip()]
    paths = [p for p in paths if os.path.exists(os.path.join(a.photos, p))]
    with ProcessPoolExecutor(a.jobs) as pool:
        found = []
        for i, (p, h) in enumerate(pool.map(one, [(a.photos, p) for p in paths], chunksize=64), 1):
            if h is not None:
                found.append((p, h))
            if i % 64 == 0 or i == len(paths):
                tick(i, len(paths), "scene hashes: photos")
    hashes = {p: f"{h:016x}" for p, h in found}
    groups = groups_of([p for p, _ in found], [h for _, h in found], a.distance)
    with open(a.out + ".part", "w") as f:
        json.dump(dict(version=HASH_VERSION, distance=a.distance, corpus_sha256=corpus, hashes=hashes, groups=groups), f)
    os.replace(a.out + ".part", a.out)
    print(f"scenes: {len(hashes)} photos hashed, {len(groups)} groups of near-identical photos "
          f"({sum(len(g) for g in groups)} photos)", file=sys.stderr)


if __name__ == "__main__":
    main()
