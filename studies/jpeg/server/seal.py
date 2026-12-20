"""The seal of the development analysis (protocol 3.5, section 9.3; AUD-003): everything the
confirmation reads is frozen with the record, not admit-dev.json alone.

admit-dev.json names the winners, their rungs and the models chosen for them, but the confirmation
also reads the families and variants, the census and the scene groups, the chosen models' checkpoints
and ensembles, the null-test judgement, the stego log and the development rows of the score files
whose thresholds it uses. A change of any of them after the record would change what is confirmed
while the recorded hash still matched. The seal lists them all:

  files    the SHA-256 of every file read whole (null for an optional file that was absent, which must
           stay absent);
  scores   per score file, the number and the SHA-256 of its development rows: every valid line
           outside the test part, byte for byte and in order. The confirmation appends test rows
           to these files, which leaves the development rows as they were;
  plan     what the confirmation scores: "gpu|RUN|VARIANTS" and "cpu|FAMILY|LOADS" lines, from
           admit-dev.json and families.json.

The SHA-256 of dev-seal.json (not of admit-dev.json) is recorded and written to
/workspace/RECORDED-dev. confirm_stage.sh checks the seal on every start, before anything of the test
is read, and admit.py --stage confirm checks it again.

  python3 -I seal.py write --work /workspace/real-stego
      after admit.py --stage dev: writes dev-seal.json and prints its SHA-256
  python3 -I seal.py check --work /workspace/real-stego [--recorded /workspace/RECORDED-dev]
      prints "seal:SHA-256" and the plan lines; exit 2 and what differs when the seal does not hold
"""
import argparse
import hashlib
import json
import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from base import partition_settings
from logs import jsonl_records, read_json, read_text, records_lock, write_sealed_json  # noqa: E402
from main_variants import LADDER
from pathlib import Path

NAME = "dev-seal.json"
JUDGES = ("D", "E")


def digest_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


TRAINING_FILES = ("best.pt", "last.pt", "results.json", "inputs.json.gz", "half_a_scores.npz")


def training_receipt(folder):
    with open(os.path.join(folder, "checkpoints.sha256")) as stream:
        entries = [line.rstrip("\n").split("  ", 1) for line in stream]
    if len(entries) != len(TRAINING_FILES) or sorted(fields[-1] for fields in entries) != sorted(TRAINING_FILES):
        raise ValueError(f"{folder}: incomplete training receipt")
    for expected, filename in entries:
        if digest_of(os.path.join(folder, filename)) != expected:
            raise ValueError(f"{folder}: {filename} differs from its training receipt")


def development_rows(path, allow_torn_tail=False, *, allow_test=False):
    """Identify the development rows by their original bytes and order."""
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    digest, rows = hashlib.sha256(), 0
    for row, line in jsonl_records(path, strict=True, allow_torn_tail=allow_torn_tail):
        if row.get("part") == "test":
            if not allow_test:
                raise ValueError(f"{path}: held-out score exists before the test opening")
            continue
        if not line.endswith(b"\n"):
            raise ValueError(f"{path}: incomplete development record framing")
        digest.update(line)
        rows += 1
    return [rows, digest.hexdigest()]


def development_inputs(work, *, allow_test=False, allow_torn_tail=False):
    """Fingerprint the inputs used to calculate the development decision."""
    folder = Path(work)
    paths = (
        "census.csv", "scenes.json", "families.json", "variants.json", "curve.json",
        "stego.jsonl", "runs/control.json", "screening/screen/summary.json",
        "screening/screen/pair_scores.npz",
    )
    extra = ("null-net-*.json", "scores/*.jsonl.recipe", "scores/*.jsonl.model",
             "runs/*/results.json", "runs/*-null/best.pt", "requests/*.json")
    files = {name: digest_of(folder / name) if (folder / name).is_file() else None for name in paths}
    for pattern in extra:
        files.update({str(p.relative_to(folder)): digest_of(p) for p in folder.glob(pattern) if p.is_file()})
    # screen_rule.py holds the decision resolution that admit.py and base.py read.
    sources = {name: digest_of(Path(__file__).with_name(name))
               for name in ("admit.py", "base.py", "logs.py", "null_net.py", "main_variants.py", "screen_rule.py")}
    scores = {}
    for path in sorted((folder / "scores").glob("*.jsonl")):
        count, digest = development_rows(path, allow_torn_tail=allow_torn_tail, allow_test=allow_test)
        if count:
            scores[path.name] = [count, digest]
    for run in (folder / "runs").glob("*/results.json"):
        if run.parent.name.startswith(("B1-", "B2-", "C-")):
            receipt = run.with_name("checkpoints.sha256")
            files[str(receipt.relative_to(folder))] = digest_of(receipt)
    targeted = folder / "targeted" / "scores.jsonl"
    if targeted.is_file():
        scores["targeted/scores.jsonl"] = development_rows(targeted, allow_torn_tail=allow_torn_tail, allow_test=allow_test)
    relaxed = os.environ.get("REHEARSAL_ADMIT_RELAXED") == "1"
    photos = int(os.environ.get("REHEARSAL_CURVE_MIN_PHOTOS", "100"))
    share = float(os.environ.get("REHEARSAL_CURVE_MIN_SHARE", "0.9"))
    if not relaxed and (photos, share) != (100, 0.9):
        raise ValueError("learning-curve overrides require a marked rehearsal")
    return dict(files=files, sources=sources, scores=scores, partition=partition_settings(),
                relaxed=relaxed, curve_min_photos=1 if relaxed else photos,
                curve_min_share=0.0 if relaxed else share)


def planned_comparisons(dev, families):
    """Powered development proposals, with their assigned quality scope and frozen models."""
    by_name = {f["name"]: f for f in families}
    scopes = [(None, dev["winners"], dev["families"])]
    scopes += [(band, r["winners"], r["families"]) for band, r in dev.get("band_results", {}).items()]
    for band, winners, local in scopes:
        for winner in winners.values():
            if winner is None:
                continue
            fam = local[winner]
            if not fam.get("power", {}).get("reached") or fam.get("proposed") is None:
                continue
            last = fam["loads"].index(fam["proposed"])
            for load, variant in zip(fam["loads"][:last+1], by_name[winner]["rungs"]):
                chosen = dev["families"][winner]["chosen_models"].get(str(load), {})
                yield band, winner, str(load), variant, chosen


def empty_plan(dev):
    """Why a development record proposes nothing to confirm: one sentence per mode and scope (all bands
    and every band decided on its own), from the record's own rung statuses, reasons and power
    (AUD-021-FUN013)."""
    out = []
    scopes = [("all bands", dev.get("winners") or {}, dev.get("families") or {})]
    scopes += [(f"band {band}", r.get("winners") or {}, r.get("families") or {})
               for band, r in (dev.get("band_results") or {}).items()]
    for scope, winners, local in scopes:
        for mode, winner in sorted(winners.items()):
            if winner is not None:
                fam = local.get(winner) or {}
                power = fam.get("power") or {}
                if not power.get("reached"):
                    out.append(f"Mode {mode}, {scope}: {winner} proposes rung {fam.get('proposed')}, but its power target "
                               f"is not reached (projected half-width {power.get('worst_projected')}, target {power.get('target')}).")
                continue
            why = []
            for name, fam in sorted(local.items()):
                if str(fam.get("mode")) != str(mode):
                    continue
                first = next((r for r in fam.get("rungs") or [] if r.get("status") != "pass"), None)
                if fam.get("last_passing") is not None and fam.get("proposed") is None:
                    # The rung passes, but its bound is 1.5 pp or more: L* moves one rung down, below the
                    # ladder (section 9.3); what fails above it is not why nothing is proposed.
                    why.append(f"{name}: rung {fam['last_passing']} passes, but its bound is within 0.5 pp of the "
                               "tolerance, so L* moves below the lowest rung")
                elif first is None:
                    why.append(f"{name}: every rung passes, but L* moves below the lowest rung")
                elif first.get("status") == "fail":
                    why.append(f"{name}: rung {first.get('load')} fails")
                else:
                    reasons = "; ".join(first.get("reasons") or []) or "a judge is inconclusive"
                    why.append(f"{name}: rung {first.get('load')} is held back ({reasons})")
            out.append(f"Mode {mode}, {scope}: no rung is proposed: " + ("; ".join(why) or "no finalist") + ".")
    return out or ["No finalist was analysed on development."]


def plan(dev, families):
    gpu, cpu = {}, {}
    for _, winner, load, variant, chosen in planned_comparisons(dev, families):
        for judge, run in chosen.items():
            if run and judge in ("B", "C"):
                gpu.setdefault(run, set()).add(variant)
        cpu.setdefault(winner, set()).add(load)
    return [f"gpu|{run}|{','.join(sorted(variants))}" for run, variants in sorted(gpu.items())] + \
           [f"cpu|{winner}|{','.join(sorted(loads, key=float))}" for winner, loads in sorted(cpu.items())]


def open_rungs(dev):
    """Pending intermediate rungs for every eligible finalist, overall and within each band: requested by
    a bracket, or analysed while scores of photos the cell has are still missing."""
    out = {}
    scopes = [dev["families"], *(r["families"] for r in dev.get("band_results", {}).values())]
    for name, family in (item for families in scopes for item in families.items()):
        waiting = set(family.get("add_rungs", []))
        for row in family.get("rungs", []):
            if not isinstance(row, dict) or float(row["load"]) in LADDER:
                continue
            judges = row.get("judges", {})
            # A judge without a bound waits for scores, unless its cell has none to wait for: no eligible
            # photo, or a scored rung with no photo matched (admit.judge_at's "final"; AUD-020-FUN003).
            if judges.keys() != {"B", "C", "D", "E"} or any(j.get("upper") is None and not j.get("final")
                                                            for j in judges.values()):
                waiting.add(row["load"])
        if waiting:
            out.setdefault(name, set()).update(waiting)
    return {name: sorted(rungs, key=float) for name, rungs in out.items()}


def inputs(families, lines):
    """What the confirmation reads: (files that must be there, optional files, score files)."""
    files = ["admit-dev.json", "families.json", "variants.json", "census.csv", "stego.jsonl"]
    files.append("scenes.json")
    optional = ["runs/control.json", "curve.json", "targeted/scores.jsonl.recipe", "secondary-A.json",
                "screening/screen/summary.json", "screening/screen/pair_scores.npz"]
    optional += [f"null-net-{f['name']}.json" for f in families if f.get("null_twin")]
    for family in (f["name"] for f in families if f.get("null_twin")):
        optional.extend(f"scores/B1-{family}-null.jsonl.{suffix}" for suffix in ("recipe", "model"))
        optional.append(f"runs/B1-{family}-null/best.pt")
    optional += [f"scores/B1-{f['name']}-null.jsonl" for f in families if f.get("null_twin")]
    scores, some = [], ["targeted/scores.jsonl"]
    for line in lines:
        kind, name, what = line.split("|")
        if kind == "gpu":
            files += [f"runs/{name}/best.pt", f"runs/{name}/results.json", f"scores/{name}.jsonl.recipe"]
            scores.append(f"scores/{name}.jsonl")
        else:
            for load in what.split(","):
                for judge in JUDGES:
                    files += [f"dctr/{name}/{judge}-{load}.pkl", f"dctr/{name}/{judge}-{load}.json"]
                    scores.append(f"scores/{judge}-{name}-{load}.jsonl")
                    files.append(f"scores/{judge}-{name}-{load}.jsonl.recipe")
            some.append(f"scores/S-{name}.jsonl")
            files.append(f"scores/S-{name}.jsonl.recipe")
    return files, optional, sorted(set(scores)), sorted(set(some))


def result_digest(path):
    with open(path) as stream:
        result = json.load(stream)
    if not isinstance(result, dict) or not isinstance(result.get("history", []), list):
        raise ValueError(f"{path}: invalid training history")
    result.pop("elapsed_seconds", None)
    for epoch in result.get("history", []):
        if not isinstance(epoch, dict):
            raise ValueError(f"{path}: invalid epoch")
        epoch.pop("minutes", None)
    return hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def check_targeted_calibration(work, allow_torn_tail=False):
    """Require the frozen clean-B diagnostic inputs before authorizing test scoring."""
    from base import representatives

    path = os.path.join(work, "photo-digests.json")
    with open(path) as source:
        corpus = json.load(source)
    census = representatives(os.path.join(work, "census.csv"), os.path.join(work, "scenes.json")).get("B", {})
    found = set()
    for row, _ in jsonl_records(os.path.join(work, "targeted", "scores.jsonl"), strict=True, allow_torn_tail=allow_torn_tail):
        if row.get("part") != "B" or row.get("variant") != "original":
            continue
        photo = row["path"]
        if (photo not in census or row.get("input_sha256") != corpus.get(photo)
                or row.get("device") != census[photo]["device"] or row.get("band") != census[photo]["band"]):
            raise ValueError(f"targeted calibration identity differs for {photo}")
        if photo in found:
            raise ValueError(f"targeted calibration has repeated rows for {photo}")
        found.add(photo)
    if found != census.keys():
        raise ValueError("complete the targeted clean-B diagnostics before sealing")


DECISION = "decision-20000.json"
DECISIONS = ("keep-10000", "expand-20000")


def read_decision(path, gain):
    """The recorded decision on expanding the training list: a JSON object whose "gain" is the
    development record's margin.gain and whose "decision" is keep-10000 or expand-20000."""
    try:
        with open(path) as stream:
            decision = json.load(stream)
    except FileNotFoundError:
        raise ValueError(f"the whole-photo gain {gain} is over 1 pp: record the decision on 20,000 photos in "
                         f"{DECISION} ({{\"gain\": {gain}, \"decision\": \"keep-10000\" or \"expand-20000\"}}) "
                         "before the seal") from None
    if (not isinstance(decision, dict) or decision.get("gain") != gain or decision.get("decision") not in DECISIONS):
        raise ValueError(f"{DECISION} does not record a decision ({', '.join(DECISIONS)}) on the gain {gain}")
    return decision


def build(work, version=3, allow_torn_tail=False):
    """The seal of the work folder as it is now; raises OSError or ValueError when a file is missing or
    does not read."""
    def at(rel):
        return os.path.join(work, rel)
    if version != 3:
        raise ValueError(f"unknown seal version {version}")
    with open(at("admit-dev.json")) as stream:
        dev = json.load(stream)
    with open(at("families.json")) as stream:
        families = json.load(stream)
    allow_test = os.path.isfile(at("test-opened"))
    current = development_inputs(work, allow_test=allow_test, allow_torn_tail=allow_torn_tail)
    if type(dev.get("analysis_seed")) is not int or dev.get("analysis_inputs") != current:
        raise ValueError("development inputs differ from the analysis; recompute admit-dev before sealing")
    lines = plan(dev, families)
    files, optional, scores, some = inputs(families, lines)
    # The decision on a 20,000-photo training list (protocol section 8.1): when the whole-photo gain asks
    # for it, no seal without the record of that decision, which names the gain it answers
    # (AUD-021-FUN004).
    margin = dev.get("margin") or {}
    if margin.get("decide_20000"):
        read_decision(at(DECISION), margin.get("gain"))
        files.append(DECISION)
    for rel in current["files"]:
        if rel.startswith("runs/") and rel.endswith("/checkpoints.sha256"):
            training_receipt(os.path.dirname(at(rel)))
            files.append(rel)
    for line in lines:
        kind, name, jobs = line.split("|")
        if kind == "gpu":
            training_receipt(at(f"runs/{name}"))
            run_models = [(name, f"runs/{name}/best.pt")]
        else:
            run_models = [(f"{judge}-{name}-{load}", f"dctr/{name}/{judge}-{load}.pkl")
                          for judge in JUDGES for load in jobs.split(",")]
        for run, model in run_models:
            digest = digest_of(at(model))
            if kind == "cpu":
                with open(at(model.removesuffix(".pkl") + ".json")) as stream:
                    if json.load(stream).get("checkpoint_sha256") != digest:
                        raise ValueError(f"{run}: ensemble differs from its training receipt")
            identity = f"scores/{run}.jsonl.model"
            with open(at(identity)) as stream:
                if stream.read().strip() != digest:
                    raise ValueError(f"{run}: development scores identify a different model")
            files.append(identity)
    # The training size of judges D and E the work folder recorded (AUD-021-FUN012).
    if os.path.isfile(at("dctr/train-photos")):
        files.append("dctr/train-photos")
    # Every training run the analysis read cut its parts as the census did: the planned models', the
    # learning curve's and the null networks' (AUD-020-FUN008, AUD-022-FUN004). The external control's runs
    # train on its registered BOSSbase/BOWS2 split, not on the census, and record no partition.
    if not os.path.isfile(at("census-partition.json")):
        raise ValueError("census-partition.json is missing: the census's partition settings are not recorded")
    with open(at("census-partition.json")) as stream:
        census_partition = json.load(stream)
    files.append("census-partition.json")
    for rel in sorted({*current["files"], *files}):
        if rel.startswith("runs/") and rel.endswith("/results.json") and not rel.startswith("runs/control-"):
            with open(at(rel)) as stream:
                if json.load(stream).get("partition", {}) != census_partition:
                    raise ValueError(f"{rel} was trained with other partition settings than the census")
    seal = dict(version=version, rehearsal_relaxed=bool(dev.get("rehearsal_relaxed")), plan=lines, files={}, scores={},
                partition=dict(settings=partition_settings(), rules=digest_of(os.path.join(os.path.dirname(__file__), "base.py"))))
    for rel in dict.fromkeys(files):
        if rel.startswith("runs/") and rel.endswith("/results.json"):
            seal["files"][rel] = result_digest(at(rel))
        else:
            seal["files"][rel] = digest_of(at(rel))
    if lines:
        from main_variants import check_manifests, load_requests

        # The finalists must be the screening's and every added rung its request's (AUD-018-API002/API003).
        if not os.path.isfile(at("screening/screen/summary.json")):
            raise ValueError("the screening summary the finalists come from is missing (screening/screen/summary.json)")
        with open(at("variants.json")) as stream, open(at("screening/screen/summary.json"), "rb") as summary:
            check_manifests(families, json.load(stream), load_requests(work), summary.read())
        check_targeted_calibration(work, allow_torn_tail)
        seal["files"]["photo-digests.json"] = digest_of(at("photo-digests.json"))
    for identity in ("source-roster.sha256", "photo-digests.json"):
        if os.path.isfile(at(identity)):
            seal["files"][identity] = digest_of(at(identity))
    for rel in optional:
        seal["files"][rel] = digest_of(at(rel)) if os.path.exists(at(rel)) else None
    for rel in scores:
        seal["scores"][rel] = development_rows(at(rel), allow_torn_tail, allow_test=allow_test)
    for rel in some:
        seal["scores"][rel] = (development_rows(at(rel), allow_torn_tail, allow_test=allow_test)
                               if os.path.exists(at(rel)) else None)
    return seal


def check(work, recorded=None, allow_torn_tail=False, *, require_closed=True):
    """What keeps the confirmation closed: an empty list when the seal holds (and, with `recorded`, when
    that file holds the seal's SHA-256). Returns (problems, the seal's SHA-256, its plan)."""
    path = os.path.join(work, NAME)
    try:
        sealed = read_json(path)
        own = digest_of(path)
    except (OSError, ValueError):
        return [f"no readable {NAME}: the GPU stage has not sealed its development analysis"], None, []
    problems = []
    if recorded is not None:
        try:
            said = read_text(recorded).split()[0]
        except (OSError, IndexError):
            said = ""
        if said != own:
            problems.append(f"NOT RECORDED: {recorded} must hold the SHA-256 of {NAME} ({own}) as the protocol record states")
    opened = Path(work) / "test-opened"
    if opened.exists():
        try:
            opened_digest = opened.read_text().strip()
        except OSError as error:
            return problems + [f"cannot verify test opening: {error}"], own, sealed.get("plan", [])
        if opened_digest != own:
            return problems + ["test opening refers to a different development seal"], own, sealed.get("plan", [])
    try:
        now = build(work, sealed.get("version"), allow_torn_tail and opened.is_file())
    except (OSError, ValueError, KeyError) as error:
        return problems + [f"a sealed input is missing or does not read: {error}"], own, sealed.get("plan", [])
    for key in ("version", "rehearsal_relaxed", "plan", "partition"):
        if sealed.get(key) != now[key]:
            problems.append(f"the {key} is not the sealed one")
    try:
        pending = open_rungs(read_json(os.path.join(work, "admit-dev.json")))
    except (OSError, ValueError, KeyError) as error:
        pending = {"admit-dev.json": [f"unreadable: {error}"]}
    if require_closed:
        for name, rungs in sorted(pending.items()):
            problems.append(f"THE BRACKET IS OPEN: {name} still asks for the rungs {rungs}; run the bracket round before the confirmation")
    for kind in ("files", "scores"):
        for rel in sorted(set(sealed.get(kind, {})) | set(now[kind])):
            if sealed.get(kind, {}).get(rel) != now[kind].get(rel):
                problems.append(f"{rel} is not as sealed" + (" (its development rows changed)" if kind == "scores" else ""))
    return problems, own, sealed.get("plan", [])


def recorded_plan(work, *, opening=False):
    recorded = os.path.join(os.environ.get("VOLUME", "/workspace"), "RECORDED-dev")
    problems, digest, lines = check(work, recorded, allow_torn_tail=True)
    if problems:
        raise ValueError("; ".join(problems))
    if lines:
        path = os.path.join(work, "test-opened")
        if opening:
            import tempfile

            # Under the records lock: no development record is replaced while the test opens (AUD-021-FUN006).
            with records_lock(work), tempfile.NamedTemporaryFile(dir=work, prefix="test-opened.", suffix=".part",
                                                                  mode="w") as pending:
                pending.write(digest + "\n")
                pending.flush()
                try:
                    os.link(pending.name, path)
                except FileExistsError:
                    pass
        if os.path.exists(path) and read_text(path).strip() != digest:
            raise ValueError("this test was opened under another development seal")
    return {(kind, name): jobs.split(",") for kind, name, jobs in (line.split("|") for line in lines)}


def test_scopes(work, kind, name=None):
    """Return each permitted variant's bands. A null band denotes its overall comparison."""
    recorded_plan(work)
    dev = read_json(os.path.join(work, "admit-dev.json"))
    families = read_json(os.path.join(work, "families.json"))
    scopes = {}
    for band, winner, _, variant, chosen in planned_comparisons(dev, families):
        if ((kind == "gpu" and name in (chosen.get("B"), chosen.get("C")))
                or (kind == "cpu" and (name is None or winner == name))):
            scopes.setdefault(variant, set()).add(band)
    return scopes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("write", "check"))
    ap.add_argument("--work", required=True)
    ap.add_argument("--recorded", default=None, help="check: the file that must hold the seal's SHA-256")
    ap.add_argument("--resume-incomplete-append", action="store_true", help="check the seal before recovering a torn last test append")
    a = ap.parse_args()
    path = os.path.join(a.work, NAME)
    if a.step == "write":
        if os.path.exists(os.path.join(a.work, "test-opened")):
            sys.exit("seal: the test has been opened; a new seal cannot be written")
        try:
            seal = build(a.work)
        except (OSError, ValueError, KeyError) as error:
            sys.exit(f"seal: NOT SEALED, an input of the confirmation is missing or does not read: {error}")
        # The test may have been opened, or the seal recorded, while the seal was built: checked again
        # under the records lock just before the replacement (AUD-022-FUN003).
        write_sealed_json(a.work, path, seal, indent=1, sort_keys=True)
        print(f"seal: {len(seal['files'])} files, {len(seal['scores'])} score files, {len(seal['plan'])} plan lines")
        print(digest_of(path))
        return
    problems, own, lines = check(a.work, a.recorded, allow_torn_tail=a.resume_incomplete_append)
    if problems:
        for p in problems:
            print("seal: " + p, file=sys.stderr)
        sys.exit(2)
    print("seal:" + own)
    for line in lines:
        print(line)


if __name__ == "__main__":
    main()
