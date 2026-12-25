"""The sizes of the census parts (protocol 3.4, section 9.2): photos and device groups of the
training part, the screening photos after the common list, halves A and B (primary clean photos) and
the test, and of the admission's cohort in A, B and the test (one photo per scene). Exits 3 when the
cohort's half B is too small to set the 1 % false-alarm threshold (fewer than 1,000 clean photos or
30 device groups), so that the main stage stops before any stego. Writes the census's eligibility and
exclusions beside it (census-eligibility.json; eligibility()), which the results archive carries and
final_report.py publishes (AUD-021-DOC001).
  python3 -I parts.py census.csv        (exactly one path; anything else exits 2 and writes nothing)
"""
import argparse
import collections
import json
import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import (  # noqa: E402
    MIN_B_DEVICES, MIN_B_PHOTOS, TRAIN_PHOTOS, part_of, representatives, screening_photos, training_list)
from logs import read_rows, write_json  # noqa: E402


def device_kind(device):
    """A physical unit a dataset names (vision:, floreview:, csafe:), or a key standing for a camera model."""
    return "model key" if device.split(":", 1)[0] in ("model", "unknown", "diagnostic") else "physical unit"


def eligibility(rows):
    """What the census admitted and left out, for publication (AUD-021-DOC001): the exclusions by reason with
    their sets, devices and the part their device belongs to; the scene-quarantine groups with their sizes and
    composition; and the eligible photos per part and quality band, physical units and model keys counted
    apart."""
    from census import AFTER_SPLIT, held_out

    # A device the census holds out whole for the test: a dataset names it (held_out), it is diagnostic, or
    # one of its primary photos may only be tested (Photography Blog, the census's test_only), as the census
    # decided it: a primary photo in the test, or one that cannot train and was excluded only after the
    # split (AUD-022-FUN005). Its excluded photos belong to the test too.
    def test_only(r):
        cannot_train = str(r.get("train_ok", True)).casefold() not in ("true", "1")
        return cannot_train and (r["split"] != "excluded" or r.get("reason") in AFTER_SPLIT)
    tested = {r["device"] for r in rows if (r.get("group") or "primary") == "primary"
              and (r["split"] == "test" or test_only(r))}

    def device_part(r):
        split = "test" if (r["device"] in tested or r.get("group") == "diagnostic"
                           or held_out(r["device"].removeprefix("diagnostic:"))) else "train"
        return part_of(split, r["device"])
    reasons, groups, eligible = {}, {}, {}
    for r in rows:
        if r["split"] == "excluded":
            e = reasons.setdefault(r["reason"] or "unstated", dict(photos=0, sets=collections.Counter(),
                                                                  parts=collections.Counter(), devices=set()))
            e["photos"] += 1
            e["sets"][r["set"]] += 1
            e["parts"][device_part(r)] += 1
            e["devices"].add(r["device"])
            if r["reason"] == "scene-quarantine":
                g = groups.setdefault(r.get("scene") or r["path"], dict(photos=0, parts=collections.Counter(), devices=set()))
                g["photos"] += 1
                g["parts"][device_part(r)] += 1
                g["devices"].add(r["device"])
            continue
        key = (part_of(r["split"], r["device"]), r.get("band") or "?", r.get("group") or "primary")
        cell = eligible.setdefault(key, dict(photos=0, units=set(), models=set()))
        cell["photos"] += 1
        cell["units" if device_kind(r["device"]) == "physical unit" else "models"].add(r["device"])
    return dict(
        exclusions={k: dict(photos=v["photos"], devices=len(v["devices"]), sets=dict(v["sets"]), parts=dict(v["parts"]))
                    for k, v in sorted(reasons.items())},
        quarantine_groups=[dict(scene=k, photos=v["photos"], devices=len(v["devices"]), parts=dict(v["parts"]))
                           for k, v in sorted(groups.items())],
        eligible=[dict(part=k[0], band=k[1], group=k[2], photos=v["photos"], physical_units=len(v["units"]),
                       model_keys=len(v["models"])) for k, v in sorted(eligible.items())])


def main():
    ap = argparse.ArgumentParser(description="The sizes of the census parts; writes census-eligibility.json beside it.")
    ap.add_argument("census", help="census.csv, with scenes.json beside it")
    census = os.path.abspath(ap.parse_args().census)
    folder = os.path.dirname(census)
    rows = read_rows(census)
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
    cohort = representatives(census, os.path.join(folder, "scenes.json"))
    for part in ("A", "B", "test"):
        chosen = cohort.get(part, {})
        sizes[f"{part} cohort (one photo per scene)"] = dict(photos=len(chosen),
                                                             device_groups=len({r["device"] for r in chosen.values()}))
    print(json.dumps(sizes))
    write_json(os.path.join(folder, "census-eligibility.json"), eligibility(rows), indent=1)
    b = sizes["B cohort (one photo per scene)"]
    if b["photos"] < MIN_B_PHOTOS or b["device_groups"] < MIN_B_DEVICES:
        print(f"HALF B TOO SMALL for the 1 % threshold: {b['photos']} clean photos (one per scene) and {b['device_groups']} "
              f"device groups, at least {MIN_B_PHOTOS} and {MIN_B_DEVICES} needed (protocol 9.2)")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
