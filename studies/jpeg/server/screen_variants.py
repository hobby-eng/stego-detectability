"""Declare the JPEG screening variants and their coded loads."""
import argparse
import json
import sys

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="juniward")
    ap.add_argument("--mode1", default="", help="semicolon-separated mode-1 profiles (default: all of section 4.4)")
    ap.add_argument("--mode2", default=None, help="semicolon-separated mode-2 profiles (default: all; '' for none)")
    a = ap.parse_args()
    mode1 = a.mode1.split(";") if a.mode1 else mode1_profiles()
    if a.mode2 is None:
        mode2 = [] if a.mode1 else MODE2_PROFILES
    else:
        mode2 = [p for p in a.mode2.split(";") if p]
    variants = [variant(1, a.model, p, load) for p in mode1 for load in LOADS]
    if a.model == "juniward" and not a.mode1:
        for p in SIGMA_PROFILES:
            for e in SIGMA_EXPONENTS:
                for load in SIGMA_LOADS:
                    v = variant(1, a.model, f"{p},sigma={e}", load)
                    v.update(sigma_of=p, sigma=e)
                    variants.append(v)
    variants += [variant(2, a.model, p, load) for p in mode2 for load in LOADS]
    for profile in mode2:
        for load, photos in NULL_LOADS.items():
            twin = variant(2, a.model, profile, load)
            hidden = variant(2, a.model, profile + ",hidden=max", load)
            hidden.update(name="n" + hidden["name"], seed_of=twin["name"], max_photos={"screen": photos},
                          null_of=twin["name"])
            variants.append(hidden)
    names = [v["name"] for v in variants]
    assert len(names) == len(set(names)), "variant names collide"
    json.dump(variants, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
