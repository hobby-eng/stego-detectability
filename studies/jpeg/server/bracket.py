"""The bracket's intermediate rungs (protocol 3.5, section 9.3): from the development analysis
(admit-dev.json) to new variants.json and families.json, on the laptop, before the test is opened.

Every finalist keeps its profile, its STC setting, its rungs (the ladder and rungs added before) and the
run's training list and v0; the rungs admit.py proposes between its last passing and first failing rung
are added. The new files are written only when every variant of the run is in them unchanged: the
logs resume by photo and variant name, so a variant that changed under its name would mix two writers.
Then: pack.sh, the CPU stage again (it writes only the new rungs' stego, windows and judges D and E),
the GPU stage again (only the new rungs' fine-tunes and the scores they need) and admit.py --stage dev
again. The added rungs go into the protocol record (printed here) before the test is opened.

  python3 -I bracket.py --dev results/admit-dev.json --variants-in results/variants.json \
      --families-in results/families.json --variants variants.json --families families.json
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from main_variants import LADDER  # noqa: E402
from seal import open_rungs  # noqa: E402


def unchanged(variants, families, new_variants, new_families):
    """What the new files would change in the run's variants and families: nothing may change but the
    rung lists and the records of added rungs, which may only grow."""
    by_name, problems = {v["name"]: v for v in new_variants}, []
    for v in variants:
        if by_name.get(v["name"]) != v:
            problems.append(f"variant {v['name']}")
    grown = {f["name"]: f for f in new_families}
    for f in families:
        g = grown.get(f["name"], {})
        same = all(g.get(k) == v for k, v in f.items() if k not in ("rungs", "test", "added_rungs"))
        kept = all(entry in g.get("added_rungs", []) for entry in f.get("added_rungs", []))
        if (not same or not kept or not set(f["rungs"]) <= set(g.get("rungs", []))
                or not set(f["test"]) <= set(g.get("test", []))):
            problems.append(f"family {f['name']}")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", required=True, help="admit-dev.json of the run")
    ap.add_argument("--variants-in", required=True, help="the run's variants.json")
    ap.add_argument("--families-in", required=True, help="the run's families.json")
    ap.add_argument("--variants", required=True, help="the new variants.json")
    ap.add_argument("--families", required=True, help="the new families.json")
    a = ap.parse_args()
    with open(a.dev) as stream:
        dev = json.load(stream)
    with open(a.families_in) as stream:
        families = json.load(stream)
    with open(a.variants_in) as stream:
        variants = json.load(stream)
    train = {v.get("max_photos", {}).get("train") for v in variants} - {None}
    if len(train) != 1:
        sys.exit(f"the run's training lists differ: {sorted(train)}")
    parts = (a.variants + ".part", a.families + ".part")
    cmd = [sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "main_variants.py"),
           "--train-photos", str(train.pop()), "--variants", parts[0], "--families", parts[1], "--dev", a.dev,
           "--families-in", a.families_in]
    added = {}
    for f in families:
        cmd += ["--finalist", f"{f['model']}|{f['profile']}"]
        if f.get("compare_reference"):
            cmd += ["--reference", f"{f['model']}|{f['profile']}"]
        before = {float(v.rsplit("-", 1)[1]) for v in f["rungs"]} - set(LADDER)
        new = set(dev["families"].get(f["name"], {}).get("add_rungs") or [])
        for band in (dev.get("band_results") or {}).values():  # the bands decided on their own
            new |= set(band["families"].get(f["name"], {}).get("add_rungs") or [])
        if new - before:
            added[f["name"]] = sorted(new - before)
        if before | new:
            cmd += ["--extra", f"{f['name']}=" + ",".join(str(x) for x in sorted(before | new))]
    if not added:
        waiting = open_rungs(dev)
        if waiting:
            sys.exit(f'existing bracket rungs still require scoring: {waiting}')
        print("no rungs to add: the bracket is closed on development")
        return
    subprocess.run(cmd, check=True)
    with open(parts[0]) as new_variants, open(parts[1]) as new_families:
        problems = unchanged(variants, families, json.load(new_variants), json.load(new_families))
    if problems:
        for part in parts:
            os.remove(part)
        sys.exit("THE BRACKET WOULD CHANGE WHAT THE RUN HAS WRITTEN: " + ", ".join(problems[:10])
                 + f" ({len(problems)} in all); nothing was written")
    os.replace(parts[0], a.variants)
    os.replace(parts[1], a.families)
    print("rungs added for the protocol record: "
          + "; ".join(f"{name}: {', '.join(str(x) for x in loads)}" for name, loads in added.items()))


if __name__ == "__main__":
    main()
