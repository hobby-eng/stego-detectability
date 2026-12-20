"""Declare the study finalists, including standard J-UNIWARD, and their training rungs.

The finalists are those of the final screening summary (section 4.4): with --screening, the declaration
names the summary's SHA-256 in every family ("screening") and must hold exactly its finalists; the CPU
stage and the seal check that binding against the summary on the volume. An intermediate rung names
the development record that requested it ("added_rungs"); a copy of each such record is kept beside
the declarations as requests/SHA-256.json, so that every check can read the request it names."""
import argparse
import hashlib
import json
import math
import os
import re
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from logs import write_json  # noqa: E402
from screen_rule import ranking_problems  # noqa: E402
from screen_variants import plain_name, tag, writer_rule  # noqa: E402

LADDER = (0.01, 0.02, 0.05, 0.1, 0.2)
STAGE1 = (0.2,)
STAGE2 = (0.02, 0.05, 0.1)
NULL_LOAD = 0.02
TRAIN_PHOTOS = 10000
# Standard J-UNIWARD competes as an ordinary finalist (protocol 3.9); "reference" (the standard method as a
# reference only) and "judges" (a reduced set of networks for it) are retired roles (AUD-017-API002).
STANDARD = "juniward|full"
RETIRED_KEYS = ("reference", "judges")
# The null test of a Mode 2 finalist must pass at both loads (section 8.4) before it is declared.
NULL_LOADS = (0.02, 0.05)
REQUESTS = "requests"


def subdivide(lo, hi):
    """The loads that split one interval of the registered ladder (protocol 3.5, section 9.3): the
    geometric mean, or two points on a log scale when the ends differ more than four times, to three
    significant figures."""
    k = 2 if hi / lo > 4 else 1
    return [float(f"{lo * (hi / lo) ** (j / (k + 1)):.3g}") for j in range(1, k + 1)]


# Every load a bracket may add: the subdivisions of the original ladder's adjacent intervals. A tested
# intermediate point closes its interval, so no subdivision of a subdivision is registered.
SUBDIVISIONS = frozenset(x for lo, hi in zip(LADDER, LADDER[1:]) for x in subdivide(lo, hi))


def bracket(loads, statuses):
    """The last passing rung below the first one that does not pass, and the rungs to add between them
    (one: the geometric mean; two, splitting on a log scale, when they differ more than four times).
    admit.py writes a development record's add_rungs with it, and requested_rungs recomputes them."""
    first_bad = next((i for i, s in enumerate(statuses) if s != "pass"), None)
    if first_bad is None:
        return len(loads) - 1, []
    if first_bad == 0:
        return None, []
    lo, hi = float(loads[first_bad - 1]), float(loads[first_bad])
    if lo not in LADDER or hi not in LADDER:
        return first_bad - 1, []
    return first_bad - 1, subdivide(lo, hi)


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
    "add_rungs", for the whole cohort and for each band decided on its own, which admit.py draws with
    bracket from all the analysed rungs, so that a tested intermediate rung that does not pass closes its
    interval (AUD-017-API003). A rung that an earlier record requested keeps that record's digest in the
    family's "added_rungs". The record's add_rungs must be what bracket gives for its own rung statuses,
    and a record of relaxed thresholds requests nothing (AUD-020-API003)."""
    if dev.get("rehearsal_relaxed"):
        raise ValueError("a development record of relaxed thresholds (a rehearsal) requests no rung")
    scopes = [dev.get("families") or {}, *((r or {}).get("families") or {} for r in (dev.get("band_results") or {}).values())]
    requested = set()
    for families in scopes:
        fam = families.get(name) or {}
        add = fam.get("add_rungs") or []
        if not isinstance(add, list) or any(type(x) is not float for x in add):
            raise ValueError(f"add_rungs of {name} must be a list of loads")
        if fam:
            rungs = fam.get("rungs")
            try:
                loads = [float(r["load"]) for r in rungs]
                statuses = [r["status"] for r in rungs]
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"the record's rungs of {name} cannot be read ({error!r})") from error
            if bracket(loads, statuses)[1] != add:
                raise ValueError(f"add_rungs {add} of {name} is not what the record's own rung statuses request")
        requested.update(add)
    return requested & SUBDIVISIONS


def load_requests(folder):
    """The development records kept in `folder`/requests, by SHA-256: each file is named by the digest
    of its bytes. {} when the folder has none."""
    records = {}
    directory = os.path.join(folder, REQUESTS)
    if not os.path.isdir(directory):
        return records
    for name in sorted(os.listdir(directory)):
        with open(os.path.join(directory, name), "rb") as stream:
            raw = stream.read()
        digest = hashlib.sha256(raw).hexdigest()
        if name != f"{digest}.json":
            raise ValueError(f"{REQUESTS}/{name} is not named by the SHA-256 of its bytes ({digest})")
        record = json.loads(raw)
        if not isinstance(record, dict):
            raise ValueError(f"{REQUESTS}/{name} is not a development record")
        records[digest] = record
    return records


def check_request_origin(requests, work):
    """Every kept development record comes from this work folder (AUD-018-API002): it is the
    folder's current admit-dev.json, which the development stage before a bracket round wrote, or a
    record that an earlier round's CPU stage already accepted and kept in WORK/requests. A record
    from another run, or one made up, is refused before anything is written for its rung."""
    known = set(load_requests(work))
    current = os.path.join(work, "admit-dev.json")
    if os.path.isfile(current):
        with open(current, "rb") as stream:
            known.add(hashlib.sha256(stream.read()).hexdigest())
    foreign = sorted(set(requests) - known)
    if foreign:
        raise ValueError(f"the development records {', '.join(foreign)} come from no development analysis of {work}")


def check_added_rungs(family, loads, requests):
    """Every intermediate rung of a family names the development record that requested it: "added_rungs"
    holds one {"load", "requested_by": SHA-256 of that admit-dev.json} per rung beyond the ladder, and
    nothing else (AUD-017-API003). bracket.py writes them. The record must be among `requests` (the
    records kept beside the declarations, load_requests) and must request that load for that family,
    for the whole cohort or in a band (AUD-018-API002)."""
    added = family.get("added_rungs", [])
    extra = sorted(set(loads) - set(LADDER))
    if (not isinstance(added, list)
            or any(not isinstance(e, dict) or set(e) != {"load", "requested_by"} or type(e["load"]) is not float
                   or not re.fullmatch(r"[0-9a-f]{64}", str(e["requested_by"])) for e in added)
            or sorted(e["load"] for e in added) != extra):
        raise ValueError(f"{family.get('name')}: every intermediate rung {extra} needs one added_rungs entry naming "
                         f"the development record that requested it")
    for entry in added:
        record = requests.get(entry["requested_by"])
        if record is None:
            raise ValueError(f"{family['name']}: rung {entry['load']} names the development record "
                             f"{entry['requested_by']}, which is not among the kept requests")
        try:
            requested = requested_rungs(record, family["name"])
        except (AttributeError, TypeError, ValueError) as error:
            raise ValueError(f"{family['name']}: unreadable record {entry['requested_by']} ({error!r})") from error
        if entry["load"] not in requested:
            raise ValueError(f"{family['name']}: the development record {entry['requested_by']} requests no rung "
                             f"{entry['load']}")


def screened_finalists(summary):
    """The finalists of a final screening summary (section 4.4), as MODEL|PROFILE: its two Mode 1
    J-UNIWARD finalists, its J-MiPOD finalist, its Mode 2 finalist when that profile's null test passed
    at both 0.02 and 0.05 (section 8.4; a null row without an outcome, one the screening could not
    support, does not pass), and standard J-UNIWARD. A summary without its J-MiPOD
    finalist, or whose finalists break the rule, is not final and raises ValueError."""
    try:
        mode1, third, mode2 = summary["mode1_finalists"], summary["mode1_third_finalist"], summary["mode2_finalist"]
        nulls = summary["null_test"]
        if not (isinstance(mode1, list) and all(isinstance(p, str) and p for p in mode1) and isinstance(nulls, list)
                and all(isinstance(x, (str, type(None))) for x in (third, mode2))):
            raise TypeError("unexpected field types")
    except (KeyError, TypeError) as error:
        raise ValueError(f"not a screening summary ({error!r})") from error
    for profile in [*mode1, *(p for p in (third, mode2) if p)]:
        plain_name(profile.removeprefix("jmipod "), "screening profile")
    # The rule's own shape (section 4.4): two Mode 1 finalists among the variants other than keep2 and
    # full (a σ variant of full competes), the J-MiPOD finalist one of their base profiles, and a Mode 2
    # finalist of the binary coder. A summary that breaks it is not a final screening decision.
    if len(mode1) != 2 or len(set(mode1)) != 2:
        raise ValueError(f"the screening summary names {len(set(mode1))} distinct Mode 1 finalists, not two: "
                         "it is not the final screening decision")
    for profile in mode1:
        base = profile.split(",")[0]
        if base == "keep2" or (base == "full" and "sigma=" not in profile) or "coder=binary" in profile.split(","):
            raise ValueError(f"Mode 1 finalist {profile!r} is a profile the finalist rule leaves out")
    if not third:
        raise ValueError("the screening summary names no J-MiPOD finalist yet: finish the J-MiPOD follow-up first")
    model, _, jmipod = third.partition(" ")
    bases = {",".join(x for x in p.split(",") if not x.startswith("sigma=")) for p in mode1}
    if model != "jmipod" or jmipod not in bases:
        raise ValueError(f"the third finalist {third!r} is not J-MiPOD on a Mode 1 finalist's profile ({sorted(bases)})")
    if mode2 is not None and "coder=binary" not in mode2.split(","):
        raise ValueError(f"the Mode 2 finalist {mode2!r} is not a binary-coder profile")
    # The outcome, not only its shape: the finalists must be those the rule gives for the summary's own
    # rows (screen_rule.ranking_problems), the rows a screening run measured (AUD-020-API002).
    problems = ranking_problems(summary)
    if problems:
        raise ValueError("the screening summary's finalists do not follow from its rows: " + "; ".join(problems))
    finalists = {f"juniward|{p}" for p in mode1} | {f"jmipod|{jmipod}", STANDARD}
    if mode2:
        rows = [r for r in nulls if isinstance(r, dict) and r.get("profile") == mode2]
        if (sorted(r.get("load") for r in rows) != sorted(NULL_LOADS)
                or any("passes" in r and type(r["passes"]) is not bool for r in rows)):
            raise ValueError(f"the null test of {mode2!r} needs exactly one row at each of {NULL_LOADS}, "
                             "each outcome true or false")
        # A row without an outcome is a null test the screening could not support (too few pairs, devices
        # or photos in a fold, section 8.4): it does not pass, so Mode 2 goes no further and the other
        # finalists stand (AUD-022-FUN001).
        if all(r.get("passes") is True for r in rows):
            finalists.add(f"juniward|{mode2}")
    return finalists


def check_screening(families, screening):
    """Every family names the SHA-256 of the screening summary `screening` (its bytes), and the
    families are exactly its finalists (AUD-018-API003)."""
    digest = hashlib.sha256(screening).hexdigest()
    unbound = sorted(f["name"] for f in families if f.get("screening") != digest)
    if unbound:
        raise ValueError(f"families {', '.join(unbound)} do not name the screening summary {digest}: "
                         f"generate them with --screening from that summary")
    try:
        expected = screened_finalists(json.loads(screening))
    except json.JSONDecodeError as error:
        raise ValueError(f"the screening summary is not JSON ({error})") from error
    declared = {f"{f['model']}|{f['profile']}" for f in families}
    if declared != expected:
        raise ValueError(f"the finalists differ from the screening decision: declared without being chosen "
                         f"{sorted(declared - expected)}, chosen without being declared {sorted(expected - declared)}")


def check_manifests(families, variants, requests=None, screening=None):
    """The finalist declarations and their variants. `requests`: the kept development records
    (load_requests), required when a family has intermediate rungs. `screening`: the bytes of the final
    screening summary, when the caller holds it (check_screening): the CPU stage and the seal always
    do, and every family must then name it."""
    names = {v["name"]: v for v in variants}
    if not families or len(names) != len(variants) or len({f["name"] for f in families}) != len(families):
        raise ValueError("expected finalists and distinct variant names")
    for name in [*names, *(f["name"] for f in families)]:
        plain_name(name, "variant or family name")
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
        if family.get("added_rungs") and requests is None:
            raise ValueError(f"{name}: intermediate rungs need the development records that requested them")
        check_added_rungs(family, loads, requests or {})
        if "screening" in family and not re.fullmatch(r"[0-9a-f]{64}", str(family["screening"])):
            raise ValueError(f"{name}: the screening digest must be a SHA-256")
        for key, load in zip(rungs, loads, strict=True):
            # Every key of a rung is the generator's: an added key (a hidden share, another rung's seeds)
            # would change what the writer does for it (AUD-020-API001).
            if names[key] != rung_variant(name, model, profile, mode, load, next(iter(caps))):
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
    if len({f.get("screening") for f in families}) != 1:
        raise ValueError("the families name different screening summaries, or only some name one")
    if screening is not None:
        check_screening(families, screening)


def rung_variant(family, model, profile, mode, load, train_photos):
    """The variant of one rung of a finalist, exactly as declared."""
    return dict(name=f"{family}-{load}", writer="stego-core", model=model, rule=writer_rule(profile), bytes=f"rate:{load}",
                splits=["train", "test"], family=family, mode=mode, load=load, max_photos={"train": train_photos})


def curve_records_missing(work, families):
    """The B1 records at the learning-curve loads that a Mode 1 finalist still lacks."""
    return [f"B1-{f['name']}-{load}" for f in families if f["mode"] == 1 for load in ("0.05", "0.1")
            if not os.path.isfile(os.path.join(work, "runs", f"B1-{f['name']}-{load}", "results.json"))]


def curve_family(work, families):
    """The Mode 1 family least detected on A by B1 at both learning-curve loads, chosen among every Mode 1
    finalist; None while any of them lacks either record, never another family in its place
    (AUD-021-FUN005). A record that cannot be read raises ValueError, whatever is wrong with it."""
    if curve_records_missing(work, families):
        return None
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


def arguments():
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
                    "earlier record requested keep its digest from there, with that record from the requests/ "
                    "folder beside it, and the families keep their screening digest (bracket.py passes it)")
    ap.add_argument("--work", default="", help="with --check: the run's work folder, whose development analyses "
                    "(admit-dev.json and the kept requests/) must include every kept request (the CPU stage passes it)")
    ap.add_argument("--screening", default="", help="the final screening summary (screening/screen/summary.json): "
                    "the declaration must hold exactly its finalists and names its SHA-256; with --check, the "
                    "summary to check the declaration against")
    ap.add_argument("--train-photos", type=int, default=TRAIN_PHOTOS,
                    help="size of the common training list")
    ap.add_argument("--reference", default="", choices=("", "juniward|full"),
                    help="compare the standard finalist with the others on A, using B1, D and E at 0.05 and 0.1")
    ap.add_argument("--variants", required=True)
    ap.add_argument("--families", required=True)
    return ap, ap.parse_args()


def check_files(ap, a, screening):
    """--check: the declaration files, their kept requests, the summary and the work folder given."""
    try:
        requests = load_requests(os.path.dirname(os.path.abspath(a.families)))
        with open(a.families) as families, open(a.variants) as variants:
            check_manifests(json.load(families), json.load(variants), requests, screening)
        if a.work:
            check_request_origin(requests, a.work)
    except (OSError, ValueError, KeyError, TypeError) as error:
        ap.error(str(error))


def rung_inputs(ap, a):
    """(rungs of every finalist, rungs by family, development record or None, its digest, its bytes)."""
    try:
        common = set(LADDER) | {parse_extra(x) for x in a.extra_rungs.split(",") if x}
        own = {}
        for spec in a.extra:
            fam, loads = spec.split("=", 1)
            own.setdefault(fam, set()).update(parse_extra(x) for x in loads.split(",") if x)
    except ValueError as error:
        ap.error(str(error))
    if common == set(LADDER) and not own:
        return common, own, None, None, b""
    if not a.dev:
        ap.error("intermediate rungs need the development record that requests them (--dev)")
    try:
        with open(a.dev, "rb") as stream:
            raw = stream.read()
        dev = json.loads(raw)
        if not isinstance(dev, dict):
            raise ValueError("expected a development record (a JSON object)")
    except (OSError, ValueError) as error:
        ap.error(f"--dev {a.dev}: {error}")
    return common, own, dev, hashlib.sha256(raw).hexdigest(), raw


def earlier_round(ap, a, screening):
    """(added rungs of the run's families by load, their kept requests, the screening digest to name)."""
    earlier, kept, inherited = {}, {}, set()
    try:
        if a.families_in:
            with open(a.families_in) as stream:
                previous = json.load(stream)
            earlier = {f["name"]: {e["load"]: e for e in f.get("added_rungs", [])} for f in previous}
            inherited = {f.get("screening") for f in previous}
            kept = load_requests(os.path.dirname(os.path.abspath(a.families_in)))
    except (OSError, ValueError, KeyError, TypeError) as error:
        ap.error(f"--families-in {a.families_in}: {error!r}")
    if len(inherited) > 1:
        ap.error(f"--families-in {a.families_in}: the families name different screening summaries")
    named = next(iter(inherited), None)  # the summary the run's families name, if any
    bound = hashlib.sha256(screening).hexdigest() if screening is not None else named
    if named not in (None, bound):
        ap.error(f"--screening {a.screening} is not the summary that {a.families_in} names")
    return earlier, kept, bound


def declare(ap, a, rungs_in, earlier, bound):
    """The variants and families of the finalists, standard J-UNIWARD included."""
    common, own, dev, dev_sha256, _ = rungs_in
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
            variants.append(rung_variant(name, model, profile, mode, load, a.train_photos))
        family = dict(name=name, model=model, profile=profile, mode=mode,
                      stage1=[vname(x) for x in STAGE1], stage2=[vname(x) for x in STAGE2],
                      rungs=[vname(x) for x in rungs], test=[vname(x) for x in rungs])
        if bound:
            family["screening"] = bound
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
    return variants, families


def keep_requests(a, families, dev_sha256, raw):
    """Copy every record the families name beside them, as requests/SHA-256.json: the new record from
    --dev, the earlier ones from beside --families-in."""
    folder = os.path.join(os.path.dirname(os.path.abspath(a.families)), REQUESTS)
    for digest in sorted({e["requested_by"] for f in families for e in f.get("added_rungs", [])}):
        os.makedirs(folder, exist_ok=True)
        if digest == dev_sha256:
            data = raw
        else:
            with open(os.path.join(os.path.dirname(os.path.abspath(a.families_in)), REQUESTS, f"{digest}.json"), "rb") as stream:
                data = stream.read()
        with open(os.path.join(folder, f"{digest}.json.part"), "wb") as stream:
            stream.write(data)
        os.replace(os.path.join(folder, f"{digest}.json.part"), os.path.join(folder, f"{digest}.json"))


def main():
    ap, a = arguments()
    screening = None
    if a.screening:
        try:
            with open(a.screening, "rb") as stream:
                screening = stream.read()
        except OSError as error:
            ap.error(f"--screening {a.screening}: {error}")
    if a.check:
        check_files(ap, a, screening)
        return
    if not a.finalist or a.train_photos <= 0:
        ap.error("provide at least one finalist and a positive training count")
    rungs_in = rung_inputs(ap, a)
    earlier, kept, bound = earlier_round(ap, a, screening)
    variants, families = declare(ap, a, rungs_in, earlier, bound)
    # The records that requested the declared rungs: the new one and those the earlier families name.
    _, _, dev, dev_sha256, raw = rungs_in
    requests = dict(kept, **({dev_sha256: dev} if dev_sha256 else {}))
    try:
        check_manifests(families, variants, requests, screening)
    except ValueError as error:
        sys.exit(str(error))
    keep_requests(a, families, dev_sha256, raw)
    # Each declaration file whole or not at all (AUD-021-FUN007).
    write_json(a.variants, variants, indent=1)
    write_json(a.families, families, indent=1)
    print(f"{len(families)} families, {len(variants)} variants, rungs "
          f"{'; '.join(f['name'] + ' ' + ','.join(r.rsplit('-', 1)[1] for r in f['rungs']) for f in families)}, "
          f"training list {a.train_photos}")


if __name__ == "__main__":
    main()
