"""Checks a downloaded result folder against the frozen plan (protocol 3.9, section 0): every expected
artifact with its SHA-256 from the manifest, the failed runs and each rung's admission status. A folder
missing anything is INCOMPLETE even when every hash matches. Writes science-index.json.

  python3 -I science_index.py --work RESULTS [--archive screen|full|confirm] [--protocol FILE] [--no-control]
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

JUDGES_TRAINED = ("B1", "B2", "C")
JUDGES_SCORED = ("B1", "B2", "C", "D", "E")
CURVE_SIZES = (5000, 2500)
CURVE_LOADS = ("0.05", "0.1")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest_entries(text, root=None):
    entries = {}
    for line in text.splitlines():
        digest, raw = line.split("  ", 1)
        relative = Path(raw)
        name = relative.as_posix()
        if (relative.is_absolute() or name == "." or ".." in relative.parts
                or (root is not None and (root / relative).resolve() != root / relative)
                or name in entries or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)):
            raise ValueError(f"invalid manifest entry: {raw}")
        entries[name] = digest
    return entries


def result_members(stream, scope):
    """Check paths, types and exact membership before extracting or publishing a result."""
    files = {}
    for member in stream:
        relative = Path(member.name)
        name = relative.as_posix()
        if (relative.is_absolute() or ".." in relative.parts or name == "."
                or not member.isreg() or name in files):
            raise ValueError(f"invalid result archive member: {member.name}")
        files[name] = member
    manifest = f"MANIFEST-{scope}.sha256"
    if manifest not in files:
        raise ValueError(f"missing {manifest}")
    with stream.extractfile(files.pop(manifest)) as handle:
        payload = handle.read()
    entries = manifest_entries(payload.decode())
    if not entries or files.keys() != entries.keys():
        raise ValueError("result archive members do not match its manifest")
    return manifest, payload, files, entries


def unpack_archive(archive, destination, scope):
    """Extract the packer's regular files into a fresh result folder."""
    root = Path(destination).resolve()
    with tarfile.open(archive, "r:") as stream:
        manifest, payload, files, _ = result_members(stream, scope)
        for name, member in files.items():
            dest = root / name
            if dest.resolve() != dest:
                raise ValueError(f"invalid extraction path: {name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with stream.extractfile(member) as source, dest.open("xb") as target:
                shutil.copyfileobj(source, target, length=1 << 20)
        with (root / manifest).open("xb") as target:
            target.write(payload)


def verify_tar(archive, scope, current_manifest):
    with tarfile.open(archive, "r:") as stream:
        _, payload, files, entries = result_members(stream, scope)
        if payload != Path(current_manifest).read_bytes():
            raise ValueError("the manifest changed during publication")
        for name, member in files.items():
            with stream.extractfile(member) as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != entries[name]:
                    raise ValueError(f"archive bytes differ from the manifest for {name}")


def archive_manifest(root, scope):
    root = Path(root).resolve()
    manifest = root / f"MANIFEST-{scope}.sha256"
    if manifest.resolve() != manifest:
        raise ValueError("the archive manifest must be a regular file")
    return manifest, manifest_entries(manifest.read_text(), root)


def package_inputs(scope, path, identity, archive_entries):
    """Bind data that declares the archive's expected artifact set to the deployment manifest."""
    payload = Path(path).read_bytes()
    if hashlib.sha256(payload).hexdigest() != identity:
        raise ValueError("the independent package manifest differs from PACK-IDENTITY")
    package = manifest_entries(payload.decode())
    copies = {"pod-logs/PROTOCOL.md": "PROTOCOL.md",
              "screening/declared/screen-variants.json": "screen-variants.json",
              "pod-logs/stego-core-COMMIT": "stego-core/COMMIT"}
    if "screen-jmipod.json" in package or scope != "screen":
        copies["screening/declared/screen-jmipod.json"] = "screen-jmipod.json"
    if scope != "screen":
        copies.update({"families.json": "families.json", "variants.json": "variants.json"})
    problems = [f"{archive} does not match the packaged {original}"
                for archive, original in copies.items()
                if original not in package or archive_entries.get(archive) != package[original]]
    if "screen-jmipod.json" not in package and "screening/declared/screen-jmipod.json" in archive_entries:
        problems.append("the archive uses a follow-up absent from the deployment package")
    return problems


def require_report_archive(work, scopes):
    """Require a verified index for the current bytes and the requested study stage."""
    root = Path(work).resolve()
    with (root / "science-index.json").open() as stream:
        index = json.load(stream)
    scope = index.get("scope")
    if scope not in scopes or index.get("complete") is not True or index.get("verified") is not True:
        raise ValueError("a complete, independently verified archive for this stage is required")
    manifest, entries = archive_manifest(root, scope)
    if index.get("manifest_sha256") != sha256(manifest):
        raise ValueError("the archive manifest changed since verification")
    for relative, digest in entries.items():
        path = root / relative
        if not path.is_file() or sha256(path) != digest:
            raise ValueError(f"archive member changed since verification: {relative}")
    prefixes = ("admit-", "reference-", "null-net-", "secondary-")
    inputs = [p for p in root.iterdir() if p.suffix in (".json", ".md")
              and (p.name.startswith(prefixes) or p.name == "curve.json")]
    for folder in ("runs", "scores", "dctr", "targeted"):
        inputs += [p for p in (root / folder).rglob("*") if p.is_file() and p.suffix in (".json", ".jsonl", ".md")]
    if any(p.relative_to(root).as_posix() not in entries for p in inputs):
        raise ValueError("the report folder contains scientific inputs outside the verified archive")
    return index


def load(path):
    return json.load(open(path)) if os.path.exists(path) else None


def screening(work, scope, manifests, b_model, screen_cnn):
    """The screening's records, kept in every later archive (AUD-009-BLD002): the summary with every
    ensemble score and its photos, the network's checkpoints, receipt, exact lists, ranking and per-pair
    scores, its pinned start, and the writer's records; the follow-up's from the main stage on."""
    out = [("screening", f"screening/{p}") for p in (
        "screen/summary.json", "screen/summary.md", "screen/pair_scores.npz", "stego.jsonl", "declared/screen-variants.json")]
    # The CPU screening packs a "screen" archive before the network runs; every later one has the network.
    if screen_cnn:
        out += [("screening", f"screening/{p}") for p in (
            "cnn/best.pt", "cnn/last.pt", "cnn/checkpoints.sha256", "cnn/inputs.json.gz", "cnn/cnn_ranking.json",
            "cnn/pilot.json", f"init/{b_model}-in3.json")]
        declared = load(os.path.join(work, "screening/declared/screen-variants.json")) or []
        candidates = [v["name"] for v in declared if v["mode"] == 1 and v["model"] == "juniward" and v["load"] == 0.05]
        out += [("screening", f"screening/cnn/scores/{name}.npz") for name in candidates]
    if scope != "screen":  # The main stage also retains the J-MiPOD follow-up.
        out += [("screening", f"screening/{p}") for p in ("declared/screen-jmipod.json",)]
    return out


def pinned_states(work, listed):
    """Initial states directly named by a training result or a screening pin."""
    out = set()
    for entry in listed:
        path = entry["path"]
        if not entry["present"]:
            continue
        if "/init/" in "/" + path and path.endswith(".json"):
            record, folder = load(os.path.join(work, path)), os.path.dirname(path)
            if not (record or {}).get("state"):
                out.add(("start weights", path + "#state"))
        elif path.startswith("runs/") and path.endswith("/results.json"):
            result = load(os.path.join(work, path)) or {}
            record = result.get("start")
            folder = "init"
            ancestors = result.get("init_chain") or []
            initial = (result.get("args") or {}).get("init")
            if initial:
                expected_parent = os.path.basename(os.path.dirname(initial))
                if not ancestors or ancestors[-1]["run"] != expected_parent or not record:
                    raise ValueError(f"{path}: missing or incorrect fine-tuning lineage")
            for parent in ancestors:
                run = parent["run"]
                if run != os.path.basename(run):
                    raise ValueError(f"{path}: invalid parent run name")
                parent_file = os.path.join("runs", run, "best.pt")
                parent_path = os.path.join(work, parent_file)
                if os.path.isfile(parent_path) and sha256(parent_path) != parent["best_sha256"]:
                    raise ValueError(f"{path}: initialization checkpoint differs from {parent_file}")
                out.add(("start weights", parent_file))
        elif path == "screening/cnn/cnn_ranking.json":
            record = ((load(os.path.join(work, path)) or {}).get("training") or {}).get("start")
            folder = "screening/init"
        else:
            continue
        state = (record or {}).get("state")
        if (record or {}).get("backbone_sha256") and (not state or not record.get("state_sha256")):
            raise ValueError(f"{path}: missing initialized weights or their digest")
        if state:
            if state != os.path.basename(state):
                raise ValueError(f"{path}: invalid initial state path")
            destination = os.path.join(folder, state)
            expected = record.get("state_sha256")
            saved = os.path.join(work, destination)
            if expected and os.path.isfile(saved) and sha256(saved) != expected:
                raise ValueError(f"{destination}: initial weights differ from the record")
            out.add(("start weights", destination))
    return sorted(out)


def null_folds(work):
    """The null folds whose photos and devices pair_scores.npz must name (AUD-009-FUN002)."""
    import zipfile

    summary = load(os.path.join(work, "screening/screen/summary.json")) or {}
    path = os.path.join(work, "screening/screen/pair_scores.npz")
    try:
        names = set(zipfile.ZipFile(path).namelist())
    except (OSError, zipfile.BadZipFile):
        names = set()
    missing = []
    for r in summary.get("null_test") or []:
        for k, size in enumerate(r.get("folds") or []):
            for what in ("paths", "devices"):
                if size and f"{r['hidden']}#{k}|{what}.npy" not in names:
                    missing.append(f"screening/screen/pair_scores.npz:{r['hidden']}#{k}|{what}")
    return missing


def expected(work, scope, control, manifests=(), b_model="efficientnet_b4", screen_cnn=True):
    """[(class, path)] that the plan calls for, relative to `work`, for an archive of `scope` (screen,
    full or confirm)."""
    out = [("provenance", p) for p in ("archive-scope.json", "pod-logs/PACK-IDENTITY", "pod-logs/stego-core-COMMIT",
                                       f"pod-logs/environment-{'confirm' if scope == 'confirm' else scope}.txt",
                                       "pod-logs/status/ledger.jsonl", "pod-logs/fetch-report.json",
                                       "source-roster.sha256", "photo-digests.json", "pod-logs/PROTOCOL.md")]
    out += [("inputs", p) for p in ("census.csv", "scenes.json", "photos-all.jsonl", "photos-used.jsonl",
                                    "census.exposed")]
    out += screening(work, scope, manifests, b_model, screen_cnn)
    if scope == "screen":
        return out
    out += [("inputs", p) for p in ("variants.json", "families.json", "stego.jsonl")]
    out += [("analysis", p) for p in ("admit-dev.json", "admit-dev.md", "dev-seal.json", "secondary-A.json",
                                      "secondary-A.md", "curve.json", "targeted/summary-dev.json")]
    families = load(os.path.join(work, "families.json")) or []
    if families:
        out.append(("start weights", f"init/{b_model}-in3.json"))
    from seal import TRAINING_FILES
    model = (*TRAINING_FILES, "checkpoints.sha256")
    if any(f.get("reference") or f.get("compare_reference") for f in families):
        out += [("reference", f"reference-dev.{extension}") for extension in ("json", "md")]
    for f in families:
        loads = [v.rsplit("-", 1)[1] for v in f["rungs"]]
        for j in f.get("judges") or JUDGES_TRAINED:
            for stage in ("stage1", "stage2"):
                out += [("models", f"runs/{j}-{f['name']}-{stage}/{m}") for m in model]
            for load_ in loads:
                out += [("models", f"runs/{j}-{f['name']}-{load_}/{m}") for m in model]
        for j in ([*f["judges"], "D", "E"] if f.get("judges") else JUDGES_SCORED):
            for load_ in loads:  # the classical judges (dctr_judge.py) write no .done
                out += [("scores", f"scores/{j}-{f['name']}-{load_}{e}") for e in (".jsonl", ".done")[: 2 if j[0] in "BC" else 1]]
                if j in ("D", "E"):
                    out += [("models", f"dctr/{f['name']}/{j}-{load_}{suffix}") for suffix in (".json", ".pkl")]
        if f.get("null_twin"):
            out += [("null test", f"runs/B1-{f['name']}-null/{m}") for m in model]
            out += [("null test", f"scores/B1-{f['name']}-null.jsonl"), ("null test", f"null-net-{f['name']}.json")]
    from main_variants import curve_family

    curve = curve_family(work, families)
    if curve:
        for seed in ("B1", "B2"):
            for size in CURVE_SIZES:
                for load_ in CURVE_LOADS:
                    out += [("learning curve", f"runs/{seed}-{curve}-{size}-{load_}/{m}") for m in model]
                    out += [("learning curve", f"scores/{seed}-{curve}-{size}-{load_}{e}") for e in (".jsonl", ".done")]
    if control:
        out.append(("external control", "runs/control.json"))
        out += [("external control", f"control-provenance/{p}") for p in (
            "sources.json", "arrays-index.json", "arrays-qts.json", "ensembles.json",
            "fetch.done", "prepare.done", "features.done")]
        for qf in (75, 95):
            for m in ("efficientnet_b4", "srnet-jin"):
                out += [("external control", f"runs/control-{m}-q{qf}/{x}")
                        for x in ("results.json", "best.pt", "last.pt", "checkpoints.sha256", "test_scores.npz")]
            out += [("external control", f"control-provenance/ensemble-scores-q{qf}-{x}.npz") for x in ("dctr", "gfr")]
    if scope == "confirm":
        out += [("confirmation", p) for p in ("admit-confirm.json", "admit-confirm.md", "confirm.decided")]
        # "Nothing to confirm" (confirm_stage.sh) opens no test and writes no test analyses.
        if not (load(os.path.join(work, "admit-confirm.json")) or {}).get("nothing_to_confirm"):
            out += [("confirmation", p) for p in ("secondary-test.json", "secondary-test.md", "targeted/summary.json")]
        seal = load(os.path.join(work, "dev-seal.json")) or {}
        for line in seal.get("plan", []):
            kind, name, jobs = line.split("|")
            if kind == "gpu":
                out += [("confirmation", f"scores/{name}.test-done"), ("confirmation", f"scores/{name}.jsonl")]
            else:
                out.append(("confirmation", f"dctr/{name}/test.done"))
                out += [("confirmation", f"scores/{judge}-{name}-{load}.jsonl")
                        for load in jobs.split(",") for judge in ("D", "E")]
    return out


def unfinished(work, listed):
    """Records that are there but say they are not complete: a reference comparison with a missing
    pair or none at all (the stages' own rule, AUD-009-BLD001)."""
    out = []
    for e in listed:
        if e["present"] and e["path"] == "curve.json":
            from main_variants import curve_family

            families = load(os.path.join(work, "families.json")) or []
            if (load(os.path.join(work, e["path"])) or {}).get("family") != curve_family(work, families):
                out.append("curve.json does not name the family selected from the required B1 validation runs")
        if e["present"] and e["path"] == "reference-dev.json":
            report = load(os.path.join(work, e["path"])) or {}
            families = load(os.path.join(work, "families.json")) or []
            references = [f["name"] for f in families if f.get("reference") or f.get("compare_reference")]
            expected = {(f["name"], ref, load_, judge) for ref in references for f in families
                        if not f.get("reference") and f["name"] != ref
                        for load_ in ("0.05", "0.1") for judge in ("B1", "D", "E")}
            rows = report.get("comparisons") or []
            actual = {(row.get("finalist"), row.get("reference"), str(row.get("load")), row.get("judge"))
                      for row in rows if row.get("part") == "A" and row.get("photos", 0) > 0}
            if (len(references) != 1 or not expected or len(rows) != len(expected)
                    or actual != expected or report.get("missing")):
                out.append(f"{e['path']} does not cover the declared matched comparisons on half A")
    return out


def check_evidence(work, scope, listed):
    problems = []
    for entry in listed:
        if entry["present"] and entry["path"].endswith("/checkpoints.sha256"):
            path = os.path.join(work, entry["path"])
            if entry["path"].startswith(("runs/B1-", "runs/B2-", "runs/C-")):
                from seal import training_receipt

                try:
                    training_receipt(os.path.dirname(path))
                except (OSError, ValueError) as error:
                    problems.append(str(error))
                continue
            items = dict(line.split()[::-1] for line in open(path) if line.strip())
            for name in ("best.pt", "last.pt"):
                checkpoint = os.path.join(os.path.dirname(path), name)
                if not os.path.isfile(checkpoint) or items.get(name) != sha256(checkpoint):
                    problems.append(f"{entry['path']} does not identify {name}")
    if scope == "screen":
        return problems
    from confirmation import check_jobs
    from seal import check

    sealed, digest, plan = check(work, require_closed=scope == "confirm")
    problems.extend(sealed)
    if scope == "confirm" and not sealed and plan:
        opened = os.path.join(work, "test-opened")
        if not os.path.isfile(opened) or open(opened).read().strip() != digest:
            problems.append("the test-opened receipt does not match the development seal")
        problems.extend(check_jobs(work, plan))
    return problems


def dev_scope_problems(work, scope, entries):
    if scope == "confirm":
        return []
    if {"test-opened", "confirm.complete", "confirm.decided", "admit-confirm.json", "secondary-test.json"} & entries.keys():
        return ["a development archive contains confirmation evidence"]
    from logs import jsonl_records

    for name in entries:
        if name.endswith(".jsonl") and (name.startswith("scores/") or name == "targeted/scores.jsonl"):
            if any(row.get("part") == "test" for row, _ in jsonl_records(Path(work) / name, strict=True)):
                return [f"development archive contains test scores in {name}"]
    return []


def outcomes(work):
    """The admission's status of every rung and judge, and the confirmation's decisions, as recorded."""
    dev = load(os.path.join(work, "admit-dev.json")) or {}
    rungs = {}
    for name, fam in (dev.get("families") or {}).items():
        for r in fam.get("rungs", []):
            rungs[r["variant"]] = dict(status=r.get("status"), reasons=r.get("reasons"),
                                       judges={j: v.get("status") for j, v in (r.get("judges") or {}).items()})
    conf = load(os.path.join(work, "admit-confirm.json")) or {}
    return dict(rungs=rungs, winners=dev.get("winners"), confirmation=conf.get("decisions"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-tar", help="verify the archive bytes against the current work manifest before publication")
    ap.add_argument("--unpack", help="extract a result tarball into --work without following links")
    ap.add_argument("--check-transfer", action="store_true", help="verify only the received archive's file hashes")
    ap.add_argument("--work", required=True, help="the unpacked result folder (fetch_results.sh)")
    ap.add_argument("--protocol", default="", help="the protocol file the run followed, to record its SHA-256")
    ap.add_argument("--confirm", action="store_true", help="a confirmation folder (the same as --archive confirm)")
    ap.add_argument("--control", action=argparse.BooleanOptionalAction, default=False)
    ap.add_argument("--screen-role", choices=("cpu", "gpu"), default="gpu")
    ap.add_argument("--expected-package", default="", help="independently recorded PACK-IDENTITY")
    ap.add_argument("--package-manifest", help="local PACK-FILES.sha256 from the deployment package")
    ap.add_argument("--expected-seal", default="", help="externally recorded development seal SHA-256")
    ap.add_argument("--no-verify", dest="verify", action="store_false", help="skip the check against the manifest")
    ap.add_argument("--archive", default="", help="whose MANIFEST-NAME.sha256 to check, when there are several")
    ap.add_argument("--out", default="", help="default: WORK/science-index.json")
    ap.add_argument("--b-model", default="efficientnet_b4", help="judge B's network (a rehearsal trains a smaller one)")
    a = ap.parse_args()
    w = a.work
    if a.unpack or a.check_transfer or a.check_tar:
        if a.archive not in ("screen", "full", "confirm", "confirm-diagnostics"):
            ap.error("archive extraction or transfer verification needs an explicit archive role")
        if a.check_tar:
            verify_tar(a.check_tar, a.archive, Path(w) / f"MANIFEST-{a.archive}.sha256")
            return
        if a.unpack:
            unpack_archive(a.unpack, w, a.archive)
        _, entries = archive_manifest(w, a.archive)
        if not entries:
            raise ValueError("the result manifest is empty")
        for name, digest in entries.items():
            if sha256(Path(w) / name) != digest:
                raise ValueError(f"transfer checksum differs for {name}")
        return
    problems = []
    manifests = {}
    found = sorted(glob.glob(os.path.join(w, f"MANIFEST-{a.archive or '*'}.sha256")))
    if len(found) > 1:
        problems.append(f"{len(found)} manifests here: name the archive with --archive")
        found = []
    manifest_sha = None
    for m in found:
        name = os.path.basename(m)[len("MANIFEST-"):-len(".sha256")]
        try:
            manifest, manifests = archive_manifest(w, name)
            manifest_sha = sha256(manifest)
        except (OSError, ValueError) as error:
            problems.append(f"cannot verify archive manifest: {error}")
    if not manifests:
        problems.append("no single MANIFEST-NAME.sha256: not one unpacked result archive")
    differs = []
    if a.verify:
        for name, digest in sorted(manifests.items()):
            path = os.path.join(w, name)
            if not os.path.exists(path) or sha256(path) != digest:
                differs.append(name)
    # The archive's own name sets what it must hold: screen, full or confirm.
    names = [os.path.basename(m)[len("MANIFEST-"):-len(".sha256")] for m in found]
    scope = "confirm" if a.confirm else (names[0] if names else a.archive or "full")
    if scope not in ("screen", "full", "confirm"):
        problems.append(f"unknown archive {scope}: expected screen, full or confirm")
        scope = "full"
    screen_cnn = scope != "screen" or a.screen_role == "gpu"
    listed = []
    def entry(cls, rel):
        path = os.path.join(w, rel)
        present = os.path.isfile(path) and os.path.getsize(path) > 0 and (not manifests or os.path.normpath(rel) in manifests)
        return dict(path=rel, cls=cls, present=present, sha256=manifests.get(os.path.normpath(rel)) if present else None)

    for cls, rel in expected(w, scope, a.control and scope != "screen", list(manifests), a.b_model, screen_cnn):
        listed.append(entry(cls, rel))
    listed += [entry(cls, rel) for cls, rel in pinned_states(w, listed)]
    missing = [e["path"] for e in listed if not e["present"]] + null_folds(w)
    problems += unfinished(w, listed)
    problems += dev_scope_problems(w, scope, manifests)
    problems += check_evidence(w, scope, listed)
    declared = load(os.path.join(w, "archive-scope.json"))
    if not declared or declared.get("scope") != scope or declared.get("screen_cnn") is not screen_cnn or declared.get("control") is not a.control:
        problems.append("the archived stage role is missing or invalid")
    package_file = os.path.join(w, "pod-logs", "PACK-IDENTITY")
    if a.verify:
        if not a.expected_package or not os.path.isfile(package_file) or open(package_file).read().strip() != a.expected_package:
            problems.append("the producer's package differs from the independently recorded PACK-IDENTITY")
        if not a.package_manifest:
            problems.append("the local deployment package manifest is required")
        else:
            try:
                problems += package_inputs(scope, a.package_manifest, a.expected_package, manifests)
            except (OSError, ValueError) as error:
                problems.append(str(error))
    failed = sorted(os.path.basename(p)[: -len(".failed")] for p in glob.glob(os.path.join(w, "runs", "*.failed")))
    seal = os.path.join(w, "dev-seal.json")
    conf = load(os.path.join(w, "admit-confirm.json"))
    if scope == "confirm" and a.verify:
        if not a.expected_seal or not os.path.isfile(seal) or sha256(seal) != a.expected_seal:
            problems.append("the development seal does not match the independently recorded digest")
    if scope == "confirm" and conf and os.path.isfile(seal):
        from confirmation import check_decision, check_secondary, check_targeted
        try:
            check_decision(w)
            if not conf.get("nothing_to_confirm"):
                check_targeted(w)
                check_secondary(w)
        except (OSError, ValueError, KeyError, TypeError) as error:
            problems.append(f"confirmation decision is unverified: {error}")
    if any((load(os.path.join(w, f)) or {}).get("rehearsal_relaxed") for f in ("admit-dev.json", "admit-confirm.json")):
        problems.append("the admission thresholds were relaxed: a rehearsal, not a result")
    if a.control and scope != "screen":
        from control import prepared_identity, production_cohort

        control = load(os.path.join(w, "runs", "control.json")) or {}
        arrays = load(os.path.join(w, "control-provenance", "arrays-index.json")) or {}
        if (control.get("complete") is not True or control.get("rehearsal") is not False
                or control.get("cohort_counts") != {"train": 14000, "select": 1000, "test": 5000}
                or not production_cohort(arrays) or control.get("prepared_identity") != prepared_identity(arrays)):
            problems.append("the control results do not match the registered production cohort")
    protocol = os.path.join(w, "pod-logs", "PROTOCOL.md")
    protocol_digest = sha256(protocol) if os.path.isfile(protocol) else None
    if a.protocol and (not os.path.isfile(a.protocol) or sha256(a.protocol) != protocol_digest):
        problems.append("the requested protocol differs from the archived protocol")
    identity = dict(
        protocol=dict(path="PROTOCOL.md", sha256=protocol_digest) if protocol_digest else None,
        pack=open(os.path.join(w, "pod-logs/PACK-IDENTITY")).read().strip() if os.path.exists(os.path.join(w, "pod-logs/PACK-IDENTITY")) else None,
        stego_core_commit=open(os.path.join(w, "pod-logs/stego-core-COMMIT")).read().strip()
        if os.path.exists(os.path.join(w, "pod-logs/stego-core-COMMIT")) else None,
        start_weights={os.path.basename(p): load(p) for p in sorted(glob.glob(os.path.join(w, "init", "*.json")))},
        # Set on this machine for this check; on a production run there are none.
        analysis_overrides={k: os.environ[k] for k in ("REHEARSAL_VAL_DEVICES", "REHEARSAL_VAL_HALVES", "REHEARSAL_TRAIN_PHOTOS")
                            if k in os.environ})
    complete = not (missing or failed or differs or problems)
    index = dict(work=os.path.abspath(w), scope=scope, complete=complete, verified=a.verify and complete,
                 seal=sha256(seal) if os.path.isfile(seal) else None, identity=identity, manifest_files=len(manifests),
                 manifest_sha256=manifest_sha,
                 manifest_differs=differs, missing=missing, failed_runs=failed, problems=problems,
                 outcomes=outcomes(w), artifacts=listed)
    out = a.out or os.path.join(w, "science-index.json")
    with open(out + ".part", "w") as f:
        json.dump(index, f, indent=1)
    os.replace(out + ".part", out)
    by_class = {}
    for e in listed:
        c = by_class.setdefault(e["cls"], [0, 0])
        c[0] += e["present"]
        c[1] += 1
    for cls, (have, want) in by_class.items():
        print(f"{cls}: {have} of {want}")
    for label, items in (("differ from the manifest", differs), ("missing", missing), ("failed runs", failed),
                         ("problems", problems)):
        if items:
            print(f"{label} ({len(items)}): " + ", ".join(items[:20]) + (" ..." if len(items) > 20 else ""))
    print("COMPLETE" if complete else "INCOMPLETE", flush=True)
    sys.exit(0 if complete else 1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, tarfile.TarError) as error:
        sys.exit(f"Archive verification failed: {error}")
