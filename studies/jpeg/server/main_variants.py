"""Declare the study finalists, including standard J-UNIWARD, and their training rungs."""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves the script's folder out
from screen_variants import tag, writer_rule  # noqa: E402

LADDER = (0.01, 0.02, 0.05, 0.1, 0.2)
STAGE1 = (0.2,)
STAGE2 = (0.02, 0.05, 0.1)
NULL_LOAD = 0.02
TRAIN_PHOTOS = 10000

def parse_load(value):
    rate = float(value)
    if not math.isfinite(rate) or not LADDER[0] <= rate <= LADDER[-1]:
        raise ValueError("coded loads must be between the registered ladder endpoints 0.01 and 0.2")
    return rate


def check_manifests(families, variants):
    names = {v["name"]: v for v in variants}
    if not families or len(names) != len(variants) or len({f["name"] for f in families}) != len(families):
        raise ValueError("expected finalists and distinct variant names")
    for variant in variants:
        if variant.get("writer") != "stego-core" or not variant.get("bytes", "").startswith("rate:"):
            raise ValueError(f"{variant['name']}: expected a stego-core coded-rate variant")
        if parse_load(variant["bytes"].removeprefix("rate:")) != variant["load"]:
            raise ValueError(f"{variant['name']}: coded rate and load disagree")
    used = set()
    for family in families:
        name, model, profile, mode = (family[k] for k in ("name", "model", "profile", "mode"))
        rungs = family["rungs"]
        if name != family_name(model, profile) or mode != (2 if "coder=binary" in profile else 1):
            raise ValueError(f"{name}: inconsistent finalist identity")
        loads = [names[key]["load"] for key in rungs]
        if loads != sorted(set(loads)) or not set(LADDER) <= set(loads):
            raise ValueError(f"{name}: missing, repeated or unordered registered rungs")
        for key, load in zip(rungs, loads, strict=True):
            record = names[key]
            if (key != f"{name}-{load}" or record["family"] != name or record["model"] != model
                    or record["mode"] != mode or record["rule"] != writer_rule(profile)
                    or record["splits"] != ["train", "test"] or record.get("null_of")):
                raise ValueError(f"{name}: {key} differs from the finalist declaration")
        if (family["stage1"] != [f"{name}-{load}" for load in STAGE1]
                or family["stage2"] != [f"{name}-{load}" for load in STAGE2]
                or family["test"] != rungs):
            raise ValueError(f"{name}: inconsistent training or test rungs")
        used.update(rungs)
        twin = family.get("null_twin")
        if mode == 2:
            coin = f"{name}-{NULL_LOAD}"
            expected = dict(names[coin], name=f"n{coin}", rule=profile + ",hidden=max",
                            splits=["train"], seed_of=coin, null_of=coin)
            if names.get(twin) != expected:
                raise ValueError(f"{name}: invalid or missing mandatory Mode 2 null twin")
            used.add(twin)
        elif twin:
            raise ValueError(f"{name}: Mode 1 cannot declare a Mode 2 null twin")
    if used != names.keys():
        raise ValueError("variant manifest contains cases outside the finalist declarations")


def curve_family(work, families):
    """The Mode 1 family least detected on A by B1 at both learning-curve loads."""
    best = None
    for family in families:
        if family["mode"] != 1 or family.get("reference"):
            continue
        name = family["name"]
        values = []
        for load in ("0.05", "0.1"):
            run = os.path.join(work, "runs", f"B1-{name}-{load}", "results.json")
            if not os.path.isfile(run):
                break
            with open(run) as stream:
                value = json.load(stream)["val_tpr1"]
            if not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError(f"{run}: invalid validation detection rate")
            values.append(value)
        if len(values) == 2 and (best is None or sum(values) < best[0]):
            best = (sum(values), name)
    return best[1] if best else None


def family_name(model, profile):
    mode = 2 if "coder=binary" in profile else 1
    return f"m{mode}{model[:2]}-{tag(profile)}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="validate existing finalist manifests")
    ap.add_argument("--finalist", action="append", help="MODEL|PROFILE, repeated")
    ap.add_argument("--extra-rungs", default="", help="comma-separated intermediate rungs of the bracket, every finalist")
    ap.add_argument("--extra", action="append", default=[],
                    help="FAMILY=LOADS: intermediate rungs of one finalist's bracket (comma-separated), repeated")
    ap.add_argument("--train-photos", type=int, default=TRAIN_PHOTOS,
                    help="size of the common training list")
    ap.add_argument("--reference", default="", choices=("", "juniward|full"),
                    help="compare the standard finalist with the others on A, using B1, D and E at 0.05 and 0.1")
    ap.add_argument("--variants", required=True)
    ap.add_argument("--families", required=True)
    a = ap.parse_args()
    if a.check:
        try:
            with open(a.families) as families, open(a.variants) as variants:
                check_manifests(json.load(families), json.load(variants))
        except (OSError, ValueError, KeyError, TypeError) as error:
            ap.error(str(error))
        return
    if not a.finalist or a.train_photos <= 0:
        ap.error("provide at least one finalist and a positive training count")
    try:
        common = set(LADDER) | {parse_load(x) for x in a.extra_rungs.split(",") if x}
        own = {}
        for spec in a.extra:
            fam, loads = spec.split("=", 1)
            own.setdefault(fam, set()).update(parse_load(x) for x in loads.split(",") if x)
    except ValueError as error:
        ap.error(str(error))
    variants, families = [], []
    for spec in dict.fromkeys([*a.finalist, "juniward|full"]):
        model, profile = spec.split("|", 1)
        name = family_name(model, profile)
        mode = 2 if "coder=binary" in profile else 1
        rungs = sorted(common | own.pop(name, set()))

        def vname(load, name=name):
            return f"{name}-{load}"
        for load in rungs:
            variants.append(dict(name=vname(load), writer="stego-core", model=model, rule=writer_rule(profile), bytes=f"rate:{load}",
                                 splits=["train", "test"], family=name, mode=mode, load=load,
                                 max_photos={"train": a.train_photos}))
        family = dict(name=name, model=model, profile=profile, mode=mode,
                      stage1=[vname(x) for x in STAGE1], stage2=[vname(x) for x in STAGE2],
                      rungs=[vname(x) for x in rungs], test=[vname(x) for x in rungs])
        if mode == 2:
            twin = dict(name=f"n{vname(NULL_LOAD)}", writer="stego-core", model=model, rule=profile + ",hidden=max",
                        bytes=f"rate:{NULL_LOAD}", splits=["train"], family=name, mode=mode, load=NULL_LOAD,
                        seed_of=vname(NULL_LOAD), null_of=vname(NULL_LOAD), max_photos={"train": a.train_photos})
            variants.append(twin)
            family["null_twin"] = twin["name"]
        families.append(family)
    if a.reference:
        next(f for f in families if f["name"] == "m1ju-full")["compare_reference"] = True
    if own:
        sys.exit(f"--extra names no finalist: {', '.join(sorted(own))}")
    check_manifests(families, variants)
    json.dump(variants, open(a.variants, "w"), indent=1)
    json.dump(families, open(a.families, "w"), indent=1)
    print(f"{len(families)} families, {len(variants)} variants, rungs "
          f"{'; '.join(f['name'] + ' ' + ','.join(r.rsplit('-', 1)[1] for r in f['rungs']) for f in families)}, "
          f"training list {a.train_photos}")


if __name__ == "__main__":
    main()
