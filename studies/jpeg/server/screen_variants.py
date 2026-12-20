"""Declare the JPEG screening variants and their coded loads.

  python3 -I screen_variants.py > screen-variants.json
  python3 -I screen_variants.py --model jmipod --mode1 "P1;P2" > screen-jmipod.json   (the summary's jmipod_next)
  python3 -I screen_variants.py --check screen-variants.json [--followup screen-jmipod.json --summary summary.json]

--check regenerates the lists and compares them with the files exactly: the screening list with the
generator's default, the J-MiPOD follow-up with the list for the Mode 1 finalists' base profiles of the
summary that named them (AUD-021-API001). Exit 2 when a list differs."""
import argparse
import json
import os
import re
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)

LOADS = (0.02, 0.05, 0.1, 0.2)
SCREEN_PHOTOS = 2000
NULL_LOADS = {0.02: SCREEN_PHOTOS, 0.05: SCREEN_PHOTOS}  # load: photos (protocol 3.4: both on every screening photo)


def mode1_profiles():
    out = ["keep2", "keep2,loop=8"]
    for rule in ("frozen1", "grow1"):
        out += [rule, f"{rule},loop=8", f"{rule},comp=2"]
    for rule in ("hfz6", "hfz8", "hfz10", "full"):
        out += [rule, f"{rule},loop=8", f"{rule},mul0=4"]
    out += ["shrink1", "shrink1,loop=8"]
    return out


MODE2_PROFILES = ["grow1,coder=binary", "grow1,coder=binary,loop=8", "grow1,coder=binary,mul12=1.5,loop=8"]
# The σ check, fixed before any screening result (protocol 3.9).
SIGMA_PROFILES = ("frozen1", "grow1,loop=8", "full")
SIGMA_EXPONENTS = (-8, -4)
SIGMA_LOADS = (0.05, 0.1)


NAME = re.compile(r"[A-Za-z0-9_.=,+-]+")


def plain_name(value, what="name"):
    """A variant, family or profile name that is one plain path component: letters, digits and _.=,+-,
    neither "." nor containing "..", so that no name places a claim, a stego file or a score outside the
    work tree (AUD-020-SEC007)."""
    if not isinstance(value, str) or not NAME.fullmatch(value) or ".." in value or value == ".":
        raise ValueError(f"{what} {value!r} is not a plain name (letters, digits and _.=,+-, no '..')")
    return value


def tag(profile):
    """A file-system-safe name of a profile: `grow1,coder=binary,loop=8` -> `grow1_binary_loop8`."""
    parts = profile.split(",")
    return "_".join([parts[0]] + [p.split("=")[1] if p.startswith("coder=") else p.replace("=", "") for p in parts[1:]])


def writer_rule(profile):
    """The writer's rule of a profile. Mode 1 (ternary) splits the record between the two STC layers by
    the rule the reader computes without the sender, half the bits in each (protocol 3.5, section 4.2;
    measured on 10 photos, 4 profiles and 4 loads: at most 0.2 % more changes and distortion than the
    sender's optimal split, within noise); mode 2 is binary and has one layer."""
    return profile if "coder=binary" in profile or "split=" in profile else profile + ",split=half"


def variant(mode, model, profile, load):
    prefix = "s1" if mode == 1 else "s2"
    if model != "juniward":
        prefix += model[:2]
    return dict(name=f"{prefix}-{tag(profile)}-{load}", writer="stego-core", model=model, rule=writer_rule(profile), bytes=f"rate:{load}",
                splits=["train"], family="screen", max_photos={"screen": SCREEN_PHOTOS}, mode=mode, profile=profile,
                load=load)


def generated(model="juniward", mode1="", mode2=None):
    """The variants of one screening list: by default every profile of section 4.4 with the σ check;
    with `mode1` ("P1;P2") only those Mode 1 profiles, and no Mode 2 profile unless `mode2` names them."""
    chosen = bool(mode1)
    mode1 = mode1.split(";") if chosen else mode1_profiles()
    if mode2 is None:
        mode2 = [] if chosen else MODE2_PROFILES
    else:
        mode2 = [p for p in mode2.split(";") if p]
    variants = [variant(1, model, p, load) for p in mode1 for load in LOADS]
    if model == "juniward" and not chosen:
        for p in SIGMA_PROFILES:
            for e in SIGMA_EXPONENTS:
                for load in SIGMA_LOADS:
                    v = variant(1, model, f"{p},sigma={e}", load)
                    v.update(sigma_of=p, sigma=e)
                    variants.append(v)
    variants += [variant(2, model, p, load) for p in mode2 for load in LOADS]
    for profile in mode2:
        for load, photos in NULL_LOADS.items():
            twin = variant(2, model, profile, load)
            hidden = variant(2, model, profile + ",hidden=max", load)
            hidden.update(name="n" + hidden["name"], seed_of=twin["name"], max_photos={"screen": photos},
                          null_of=twin["name"])
            variants.append(hidden)
    names = [v["name"] for v in variants]
    if len(names) != len(set(names)):
        raise ValueError("variant names collide")
    for name in names:
        plain_name(name, "variant name")
    return variants


def list_problems(screening, followup=None, summary=None):
    """Why the screening list (and the J-MiPOD follow-up of the summary's Mode 1 finalists) differ from
    what the generator writes, or []."""
    problems = []
    with open(screening) as stream:
        if json.load(stream) != generated():
            problems.append(f"{screening} differs from the generator's screening list")
    if followup:
        if not summary:
            return problems + [f"{followup} needs the summary whose Mode 1 finalists it follows (--summary)"]
        from screen_rule import followup_profiles

        with open(summary) as stream:
            finalists = json.load(stream).get("mode1_finalists")
        if not isinstance(finalists, list) or len(finalists) != 2:
            return problems + [f"{summary} names no two Mode 1 finalists for a J-MiPOD follow-up"]
        with open(followup) as stream:
            if json.load(stream) != generated("jmipod", ";".join(followup_profiles(finalists))):
                problems.append(f"{followup} is not the J-MiPOD follow-up of the Mode 1 finalists {finalists}")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="juniward")
    ap.add_argument("--mode1", default="", help="semicolon-separated mode-1 profiles (default: all of section 4.4)")
    ap.add_argument("--mode2", default=None, help="semicolon-separated mode-2 profiles (default: all; '' for none)")
    ap.add_argument("--check", default="", help="a screening list to compare with the generator's")
    ap.add_argument("--followup", default="", help="with --check: the J-MiPOD follow-up list to compare")
    ap.add_argument("--summary", default="", help="with --followup: the summary that named the Mode 1 finalists")
    a = ap.parse_args()
    if a.check:
        try:
            problems = list_problems(a.check, a.followup, a.summary)
        except (OSError, ValueError) as error:
            problems = [str(error)]
        if problems:
            ap.error("; ".join(problems))
        return
    json.dump(generated(a.model, a.mode1, a.mode2), sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
