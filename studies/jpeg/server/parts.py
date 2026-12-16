"""The sizes of the census parts (protocol 3.4, section 9.2): photos and device groups of the
training part, the screening photos after the common list, halves A and B (primary clean photos) and
the test, and of the admission's cohort in A, B and the test (one photo per scene). Exits 3 when the
cohort's half B is too small to set the 1 % false-alarm threshold (fewer than 1,000 clean photos or
30 device groups), so that the main stage stops before any stego.
  python3 -I parts.py census.csv
"""
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves the script's folder out
from base import TRAIN_PHOTOS, part_of, representatives, screening_photos, training_list  # noqa: E402
from logs import read_rows  # noqa: E402

MIN_B_PHOTOS, MIN_B_DEVICES = 1000, 30


def main():
    rows = read_rows(sys.argv[1])
    photos, devices = collections.Counter(), collections.defaultdict(set)
    for r in rows:
        part = part_of(r["split"], r["device"])
        if part in ("A", "B", "test") and (r.get("group") or "primary") != "primary":
            part += " (other groups)"
        photos[part] += 1
        devices[part].add(r["device"])
    training = training_list(rows)
    sizes = {p: dict(photos=photos[p], device_groups=len(devices[p])) for p in sorted(photos)}
    sizes["common training list"] = dict(photos=min(TRAIN_PHOTOS, len(training)))
    sizes["screening photos after it"] = dict(photos=len(screening_photos(rows)))
    # The admission's cohort: one photo per scene and part (base.representatives, scenes.json beside the
    # census). Its half B is what sets the threshold, so the rule is about it.
    cohort = representatives(sys.argv[1], os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "scenes.json"))
    for part in ("A", "B", "test"):
        chosen = cohort.get(part, {})
        sizes[f"{part} cohort (one photo per scene)"] = dict(photos=len(chosen),
                                                             device_groups=len({r["device"] for r in chosen.values()}))
    print(json.dumps(sizes))
    b = sizes["B cohort (one photo per scene)"]
    if b["photos"] < MIN_B_PHOTOS or b["device_groups"] < MIN_B_DEVICES:
        print(f"HALF B TOO SMALL for the 1 % threshold: {b['photos']} clean photos (one per scene) and {b['device_groups']} "
              f"device groups, at least {MIN_B_PHOTOS} and {MIN_B_DEVICES} needed (protocol 9.2)")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
