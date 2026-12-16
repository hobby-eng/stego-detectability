"""Declare the study finalists, including standard J-UNIWARD, and their training rungs."""
import argparse
import hashlib
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I leaves the script's folder out
from screen_variants import tag, writer_rule  # noqa: E402

LADDER = (0.01, 0.02, 0.05, 0.1, 0.2)
STAGE1 = (0.2,)
STAGE2 = (0.02, 0.05, 0.1)
NULL_LOAD = 0.02
TRAIN_PHOTOS = 10000
# Standard J-UNIWARD competes as an ordinary finalist (protocol 3.9); "reference" (the standard method as a
# reference only) and "judges" (a reduced set of networks for it) are retired roles (AUD-017-API002).
STANDARD = "juniward|full"
RETIRED_KEYS = ("reference", "judges")


def subdivide(lo, hi):
    """The loads that split one interval of the registered ladder (protocol 3.5, section 9.3): the
    geometric mean, or two points on a log scale when the ends differ more than four times, to three
    significant figures."""
    k = 2 if hi / lo > 4 else 1
    return [float(f"{lo * (hi / lo) ** (j / (k + 1)):.3g}") for j in range(1, k + 1)]


# Every load a bracket may add: the subdivisions of the original ladder's adjacent intervals. A tested
# intermediate point closes its interval, so no subdivision of a subdivision is registered.
SUBDIVISIONS = frozenset(x for lo, hi in zip(LADDER, LADDER[1:]) for x in subdivide(lo, hi))


def parse_load(value):
    rate = float(value)
    if not math.isfinite(rate) or not LADDER[0] <= rate <= LADDER[-1]:
        raise ValueError("coded loads must be between the registered ladder endpoints 0.01 and 0.2")
    return rate


def parse_extra(value):
    """An intermediate rung: one of the registered subdivisions (AUD-017-API003)."""
    rate = parse_load(value)
    if rate not in SUBDIVISIONS:
        raise ValueError(f"{value} is not a registered subdivision of the ladder "
                         f"({', '.join(str(x) for x in sorted(SUBDIVISIONS))})")
    return rate


def requested_rungs(dev, name):
    """The intermediate rungs a development record (admit-dev.json) requests for one family: its own
    "add_rungs", for the whole cohort and for each band decided on its own, which admit.bracket draws
    from all the analysed rungs, so that a tested intermediate rung that does not pass closes its
    interval (AUD-017-API003). A rung that an earlier record requested keeps that record's digest in the
    family's "added_rungs"."""
    scopes = [dev.get("families") or {}, *((r or {}).get("families") or {} for r in (dev.get("band_results") or {}).values())]
    requested = set()
    for families in scopes:
        add = (families.get(name) or {}).get("add_rungs") or []
        if not isinstance(add, list) or any(type(x) is not float for x in add):
            raise ValueError(f"add_rungs of {name} must be a list of loads")
        requested.update(add)
    return requested & SUBDIVISIONS


def check_added_rungs(family, loads):
    """Every intermediate rung of a family names the development record that requested it: "added_rungs"
    holds one {"load", "requested_by": SHA-256 of that admit-dev.json} per rung beyond the ladder, and
    nothing else (AUD-017-API003). bracket.py writes them. This checks their form; the record itself is
    in the results archive of the round that requested the rung (science_index.py lists admit-dev.json),
    where a reader can compare the digest and the record's "add_rungs"."""
    added = family.get("added_rungs", [])
    extra = sorted(set(loads) - set(LADDER))
    if (not isinstance(added, list)
            or any(not isinstance(e, dict) or set(e) != {"load", "requested_by"} or type(e["load"]) is not float
                   or not re.fullmatch(r"[0-9a-f]{64}", str(e["requested_by"])) for e in added)
            or sorted(e["load"] for e in added) != extra):
        raise ValueError(f"{family.get('name')}: every intermediate rung {extra} needs one added_rungs entry naming "
                         f"the development record that requested it")


def check_manifests(families, variants):
    names = {v["name"]: v for v in variants}
    if not families or len(names) != len(variants) or len({f["name"] for f in families}) != len(families):
        raise ValueError("expected finalists and distinct variant names")
    caps = set()
    for variant in variants:
        if variant.get("writer") != "stego-core" or not variant.get("bytes", "").startswith("rate:"):
            raise ValueError(f"{variant['name']}: expected a stego-core coded-rate variant")
        if parse_load(variant["bytes"].removeprefix("rate:")) != variant["load"]:
            raise ValueError(f"{variant['name']}: coded rate and load disagree")
        # One explicit, positive training cap, the same for every variant: the common training list
        # (AUD-017-API001). A missing or zero cap would select the whole training part.
        cap = variant.get("max_photos")
        if (not isinstance(cap, dict) or cap.keys() != {"train"} or type(cap["train"]) is not int
                or cap["train"] <= 0):
            raise ValueError(f"{variant['name']}: expected max_photos with one positive integer training cap")
        caps.add(cap["train"])
    if len(caps) != 1:
        raise ValueError(f"the variants' training caps differ: {sorted(caps)}")
    standard = [f for f in families if f"{f.get('model')}|{f.get('profile')}" == STANDARD]
    if len(standard) != 1 or standard[0].get("name") != family_name(*STANDARD.split("|")):
        raise ValueError(f"expected exactly one standard J-UNIWARD finalist {family_name(*STANDARD.split('|'))}")
    used = set()
    for family in families:
        retired = [key for key in RETIRED_KEYS if key in family]
        if retired:
            raise ValueError(f"{family.get('name')}: retired keys {retired}; every finalist competes with all judges")
        if family.get("compare_reference") not in (None, True) or (family.get("compare_reference")
                                                                    and family is not standard[0]):
            raise ValueError(f"{family.get('name')}: only the standard finalist may carry compare_reference")
        name, model, profile, mode = (family[k] for k in ("name", "model", "profile", "mode"))
        rungs = family["rungs"]
        if name != family_name(model, profile) or mode != (2 if "coder=binary" in profile else 1):
            raise ValueError(f"{name}: inconsistent finalist identity")
        loads = [names[key]["load"] for key in rungs]
        if loads != sorted(set(loads)) or not set(LADDER) <= set(loads):
            raise ValueError(f"{name}: missing, repeated or unordered registered rungs")
        if not set(loads) - set(LADDER) <= SUBDIVISIONS:
            raise ValueError(f"{name}: rungs {sorted(set(loads) - set(LADDER) - SUBDIVISIONS)} are not registered "
                             f"subdivisions of the ladder")
        check_added_rungs(family, loads)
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
    """The Mode 1 family least detected on A by B1 at both learning-curve loads. A record that cannot be
    read raises ValueError, whatever is wrong with it."""
    best = None
    for family in families:
        if family["mode"] != 1:
            continue
        name = family["name"]
        values = []
        for load in ("0.05", "0.1"):
            run = os.path.join(work, "runs", f"B1-{name}-{load}", "results.json")
            if not os.path.isfile(run):
                break
            try:
                with open(run) as stream:
                    value = json.load(stream)["val_tpr1"]
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise ValueError(f"{run}: unreadable validation record ({error!r})") from error
            if type(value) not in (int, float) or not 0 <= value <= 1:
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
    ap.add_argument("--extra-rungs", default="", help="comma-separated intermediate rungs of the bracket, every "
                    "finalist: registered subdivisions that --dev requests for each")
    ap.add_argument("--extra", action="append", default=[],
                    help="FAMILY=LOADS: intermediate rungs of one finalist's bracket (comma-separated), repeated: "
                    "registered subdivisions that --dev requests for it")
    ap.add_argument("--dev", default="", help="the development record (admit-dev.json) that requests the "
                    "intermediate rungs; required with --extra and --extra-rungs (bracket.py passes it)")
    ap.add_argument("--families-in", default="", help="the run's families.json: intermediate rungs that an "
                    "earlier record requested keep its digest from there (bracket.py passes it)")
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
        common = set(LADDER) | {parse_extra(x) for x in a.extra_rungs.split(",") if x}
        own = {}
        for spec in a.extra:
            fam, loads = spec.split("=", 1)
            own.setdefault(fam, set()).update(parse_extra(x) for x in loads.split(",") if x)
    except ValueError as error:
        ap.error(str(error))
    dev, dev_sha256, earlier = None, None, {}
    if common != set(LADDER) or own:
        if not a.dev:
            ap.error("intermediate rungs need the development record that requests them (--dev)")
        try:
            with open(a.dev, "rb") as stream:
                raw = stream.read()
            dev, dev_sha256 = json.loads(raw), hashlib.sha256(raw).hexdigest()
            if not isinstance(dev, dict):
                raise ValueError("expected a development record (a JSON object)")
        except (OSError, ValueError) as error:
            ap.error(f"--dev {a.dev}: {error}")
        try:
            if a.families_in:
                with open(a.families_in) as stream:
                    earlier = {f["name"]: {e["load"]: e for e in f.get("added_rungs", [])} for f in json.load(stream)}
        except (OSError, ValueError, KeyError, TypeError) as error:
            ap.error(f"--families-in {a.families_in}: {error!r}")
    variants, families = [], []
    for spec in dict.fromkeys([*a.finalist, "juniward|full"]):
        model, profile = spec.split("|", 1)
        name = family_name(model, profile)
        mode = 2 if "coder=binary" in profile else 1
        rungs = sorted(common | own.pop(name, set()))
        added = []
        if dev is not None:
            try:
                kept, requested = earlier.get(name, {}), requested_rungs(dev, name)
            except (AttributeError, TypeError, ValueError) as error:
                ap.error(f"--dev {a.dev}: malformed add_rungs of {name} ({error!r})")
            unrequested = sorted(x for x in set(rungs) - set(LADDER) if x not in kept and x not in requested)
            if unrequested:
                ap.error(f"{name}: {a.dev} requests no rung {', '.join(str(x) for x in unrequested)}, and no earlier "
                         f"record in --families-in did")
            added = [kept.get(x) or dict(load=x, requested_by=dev_sha256) for x in sorted(set(rungs) - set(LADDER))]

        def vname(load, name=name):
            return f"{name}-{load}"
        for load in rungs:
            variants.append(dict(name=vname(load), writer="stego-core", model=model, rule=writer_rule(profile), bytes=f"rate:{load}",
                                 splits=["train", "test"], family=name, mode=mode, load=load,
                                 max_photos={"train": a.train_photos}))
        family = dict(name=name, model=model, profile=profile, mode=mode,
                      stage1=[vname(x) for x in STAGE1], stage2=[vname(x) for x in STAGE2],
                      rungs=[vname(x) for x in rungs], test=[vname(x) for x in rungs])
        if added:
            family["added_rungs"] = added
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
    with open(a.variants, "w") as stream:
        json.dump(variants, stream, indent=1)
    with open(a.families, "w") as stream:
        json.dump(families, stream, indent=1)
    print(f"{len(families)} families, {len(variants)} variants, rungs "
          f"{'; '.join(f['name'] + ' ' + ','.join(r.rsplit('-', 1)[1] for r in f['rungs']) for f in families)}, "
          f"training list {a.train_photos}")


if __name__ == "__main__":
    main()
