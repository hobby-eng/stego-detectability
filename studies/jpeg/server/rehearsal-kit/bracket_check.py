"""What a bracket round must leave behind in a rehearsal's work folder (bracket.py declares the added
rungs, the CPU and GPU stages then run them on the new lists): the added rungs complete, and nothing of
the earlier work done again. An operator's check on a server rehearsal; the suites exercise its snapshot
and second-start modes on a synthetic folder (test_regressions.py, AUD-020-ARC005). A bracket round needs
a development record made with the registered thresholds: main_variants.py refuses a rehearsal's relaxed
record as a request (AUD-020-API003).

  python3 -I bracket_check.py snapshot WORK BEFORE.json
  python3 -I bracket_check.py check WORK BEFORE.json OLD_FAMILIES.json NEW_FAMILIES.json
  python3 -I bracket_check.py rerun WORK BEFORE.json      a second start of a finished stage did nothing

The snapshot holds every file's size, time of writing and SHA-256 (the screening's folder and the
scratch folder aside), and for the CPU judges' feature caches each array's SHA-256. Needs numpy.
"""
import hashlib
import json
import os
import sys

import numpy as np

# The server's modules sit one folder up, in the repository and in the pack (pack.sh).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from logs import read_json, read_text, write_json  # noqa: E402


SKIP = ("scratch", "screening", "pod-logs")
JUDGES = ("B1", "B2", "C")


def digest(path, limit=None):
    """SHA-256 of the file, or of its first `limit` bytes."""
    h, left = hashlib.sha256(), limit
    with open(path, "rb") as f:
        while left is None or left > 0:
            chunk = f.read(1 << 20 if left is None else min(1 << 20, left))
            if not chunk:
                break
            h.update(chunk)
            if left is not None:
                left -= len(chunk)
    return h.hexdigest()


def snapshot(work):
    files, arrays = {}, {}
    for top in sorted(os.listdir(work)):
        if top in SKIP:
            continue
        path = os.path.join(work, top)
        found = [path] if os.path.isfile(path) else [os.path.join(d, n) for d, _, names in os.walk(path) for n in names]
        for p in found:
            st, rel = os.stat(p), os.path.relpath(p, work)
            files[rel] = [st.st_size, st.st_mtime_ns, digest(p)]
            if rel.startswith("dctr/") and rel.endswith(".npz"):
                with np.load(p) as z:
                    arrays[rel] = {k: hashlib.sha256(np.ascontiguousarray(z[k]).tobytes()).hexdigest() for k in z.files}
    return dict(files=files, arrays=arrays)


def lines_after(path, skip):
    """The JSON lines of the file after its first `skip` bytes (None for a line that does not parse)."""
    out = []
    with open(path, "rb") as f:
        f.seek(skip)
        for line in f:
            try:
                out.append(json.loads(line))
            except ValueError:
                out.append(None)
    return out


def load_of(variant):
    return variant.rsplit("-", 1)[1]


def check_analysis(work, new, added_all, before, now, same, seen, problems, notes):
    # 6. The lists and the analysis: the census as it was, the new lists in the work folder, every
    #    rung judged, a new seal; the curve and the null test, worked out again, say what they said.
    if not same("census.csv"):
        problems.append("census.csv changed")
    if read_json(os.path.join(work, "families.json")) != list(new.values()):
        problems.append("the work folder's families.json is not the new list")
    names = {v["name"] for v in read_json(os.path.join(work, "variants.json"))}
    if not added_all <= names:
        problems.append(f"variants.json lacks {sorted(added_all - names)}")
    dev_path = os.path.join(work, "admit-dev.json")
    dev = read_json(dev_path) if os.path.exists(dev_path) else None
    if dev is None:
        problems.append("no admit-dev.json")
    else:
        # Every finalist, standard J-UNIWARD included, is admitted on its own rungs: the reference-only
        # role is retired (AUD-017-API002).
        for name, f in new.items():
            fam = dev["families"].get(name) or {}
            if [str(x) for x in fam.get("loads") or []] != [load_of(v) for v in f["rungs"]]:
                problems.append(f"admit-dev.json: {name} was judged on {fam.get('loads')}, not on its rungs")
            statuses = [r.get("status") for r in fam.get("rungs") or []]
            if len(statuses) != len(f["rungs"]) or None in statuses:
                problems.append(f"admit-dev.json: {name} has {len(statuses)} judged rungs of {len(f['rungs'])}")
            notes.append(f"{name}: statuses {statuses}, rungs to add now {fam.get('add_rungs')}")
    seen.update(("families.json", "variants.json", "admit-dev.json", "dev-seal.json"))
    if "dev-seal.json" not in now:
        problems.append("no dev-seal.json")
    elif "dev-seal.json" in before and now["dev-seal.json"][2] == before["dev-seal.json"][2]:
        problems.append("dev-seal.json is the earlier seal: the new rungs are not in it")
    else:
        notes.append(f"seal {before.get('dev-seal.json', [0, 0, 'none'])[2][:16]} -> {now['dev-seal.json'][2][:16]}")
    for p in sorted(before):
        if (p == "curve.json" or p.startswith("null-net-") and p.endswith(".json")) and not same(p):
            problems.append(f"{p}: worked out again, it says something else")


def check_writer_windows(work, before, now, old, added, added_all, same, kept, problems):
    # 3. The stego log: earlier records kept, the new ones about the added rungs, each photo once, and
    #    the photos of the family's other rungs.
    more = kept("stego.jsonl")
    if more is None:
        problems.append("stego.jsonl: the earlier records are not kept as they were")
    else:
        wrong = [r for r in more if not r or r.get("variant") not in added_all]
        if wrong:
            problems.append(f"stego.jsonl: {len(wrong)} new records are not about an added rung, e.g. {str(wrong[0])[:200]}")
    records = [r for r in lines_after(os.path.join(work, "stego.jsonl"), 0) if r]
    pairs = [(r["path"], r["variant"]) for r in records]
    if len(pairs) != len(set(pairs)):
        problems.append(f"stego.jsonl: {len(pairs) - len(set(pairs))} photo and variant pairs are recorded twice")
    photos = {}
    for r in records:
        photos.setdefault(r["variant"], set()).add(r["path"])
    for name, vs in added.items():
        for v in vs:
            if photos.get(v) != photos.get(old[name]["rungs"][0]):
                problems.append(f"{v}: {len(photos.get(v) or ())} photos written, the family's other rungs have {len(photos.get(old[name]['rungs'][0]) or ())}")
    for p in ("capacity.jsonl", "lost.jsonl"):
        if p in before and kept(p) is None:
            problems.append(f"{p}: the earlier lines are not kept as they were")

    # 4. Windows, change lists and variant identities: the earlier files as they were, the added
    #    rungs' files there.
    for p in before:
        if p in ("windows/done.txt", "windows/done.jsonl"):
            if kept(p) is None:
                problems.append(f"{p}: the earlier lines are not kept as they were")
        elif p.startswith(("windows/", "changes/", "variant-ids/")) and not same(p):
            problems.append(f"{p} changed or is gone")
    for v in sorted(added_all):
        if f"windows/{v}.csv" not in now:
            problems.append(f"windows/{v}.csv is missing")
        if f"variant-ids/{v}" not in now:
            problems.append(f"variant-ids/{v} is missing")


def check(work, before_path, old_path, new_path):
    was = read_json(before_path)
    before, arrays_before = was["files"], was["arrays"]
    took = snapshot(work)
    now, arrays_now = took["files"], took["arrays"]
    old = {f["name"]: f for f in read_json(old_path)}
    new = {f["name"]: f for f in read_json(new_path)}
    added = {name: [v for v in f["rungs"] if v not in old[name]["rungs"]] for name, f in new.items()}
    added_all = {v for vs in added.values() for v in vs}
    problems, notes, seen = [], [], set()

    def same(p):
        seen.add(p)
        return p in now and now[p][2] == before[p][2]

    def untouched(p):
        return same(p) and now[p][1] == before[p][1]

    def kept(p):
        """The file still begins with what it held; returns its new lines, or None."""
        seen.add(p)
        size, _, sha = before[p]
        if p not in now or now[p][0] < size or digest(os.path.join(work, p), size) != sha:
            return None
        return lines_after(os.path.join(work, p), size)

    if not added_all:
        problems.append("the new lists add no rung")
    for name, f in new.items():
        loads = [float(load_of(v)) for v in f["rungs"]]
        if loads != sorted(loads):
            problems.append(f"{name}: the rungs are not in the order of their loads: {f['rungs']}")
        if not set(old[name]["rungs"]) <= set(f["rungs"]):
            problems.append(f"{name}: a rung of the run is gone from the new list")

    # 1. The networks: no earlier run trained again, and exactly the added rungs' fine-tunes are new.
    runs_before = {p.split("/")[1] for p in before if p.startswith("runs/") and p.count("/") > 1}
    runs_now = {p.split("/")[1] for p in now if p.startswith("runs/") and p.count("/") > 1}
    for p in before:
        if p.startswith("runs/") and p.count("/") > 1 and not untouched(p):
            problems.append(f"{p}: a file of an earlier run was written again or is gone")
        elif p.startswith("runs/") and p.count("/") == 1 and not same(p):
            problems.append(f"{p} changed")
        elif p.startswith("runs-") and p.endswith(".log") and not untouched(p):
            problems.append(f"{p}: the log of an earlier run was written again (the run was started again)")
    want_runs = {f"{j}-{name}-{load_of(v)}" for name, vs in added.items() for v in vs for j in JUDGES}
    if runs_now - runs_before != want_runs:
        problems.append(f"new runs: {sorted(runs_now - runs_before)}; expected {sorted(want_runs)}")
    for run in sorted(want_runs):
        for part in ("results.json", "best.pt"):
            if f"runs/{run}/{part}" not in now:
                problems.append(f"runs/{run}/{part} is missing")

    # 2. The whole-photo scores: earlier lines kept, new lines about the added rungs only; the markers
    #    of the added rungs' neighbours change (their models score the new rung too), no other marker.
    want_marks = set()
    for name, f in new.items():
        rungs = f["rungs"]
        for i, v in enumerate(rungs):
            if v in added_all:
                continue
            if any(n in added_all for n in rungs[max(0, i - 1):i + 2]):
                want_marks |= {f"{j}-{name}-{load_of(v)}" for j in JUDGES}
    changed_marks, grown = set(), {}
    for p in sorted(before):
        if not p.startswith("scores/"):
            continue
        if p.endswith(".jsonl"):
            more = kept(p)
            if more is None:
                problems.append(f"{p}: the earlier scores are not kept as they were")
                continue
            wrong = [r for r in more if not r or r.get("variant") not in added_all]
            if wrong:
                problems.append(f"{p}: {len(wrong)} of {len(more)} new lines are not about an added rung, e.g. {str(wrong[0])[:200]}")
            if more:
                grown[p[len("scores/"):-len(".jsonl")]] = len(more)
        elif p.endswith(".done"):
            if not same(p):
                changed_marks.add(p[len("scores/"):-len(".done")])
        elif not same(p):
            problems.append(f"{p} changed")
    if changed_marks != want_marks:
        problems.append(f"score markers changed: {sorted(changed_marks)}; expected {sorted(want_marks)}")
    for run in sorted(want_runs):
        for end in (".jsonl", ".jsonl.model", ".done"):
            if f"scores/{run}{end}" not in now:
                problems.append(f"scores/{run}{end} is missing")
    for name, vs in added.items():
        for v in vs:
            for judge in ("D", "E"):
                if f"scores/{judge}-{name}-{load_of(v)}.jsonl" not in now:
                    problems.append(f"scores/{judge}-{name}-{load_of(v)}.jsonl is missing")

    check_writer_windows(work, before, now, old, added, added_all, same, kept, problems)

    # 5. Judges D and E: the earlier ensembles not trained again, the earlier features as they were,
    #    the added rungs' ensembles and features there, the score marker naming the new rung list.
    for p in before:
        if p.startswith("dctr/") and p.endswith((".pkl", ".json")) and not untouched(p):
            problems.append(f"{p}: an earlier ensemble or its record was written again or is gone")
    for p, keys in arrays_before.items():
        seen.add(p)
        lost = [k for k, sha in keys.items() if arrays_now.get(p, {}).get(k) != sha]
        if lost:
            problems.append(f"{p}: {len(lost)} earlier feature arrays changed or are gone, e.g. {lost[0]}")
    for name, f in new.items():
        mark = f"dctr/{name}/score.done"
        seen.add(mark)
        text = read_text(os.path.join(work, mark)).strip() if mark in now else None
        if text != ",".join(f["rungs"]):
            problems.append(f"{mark} names {text}, not the family's rungs")
        for v in added[name]:
            for judge in ("D", "E"):
                for end in (".pkl", ".json"):
                    if f"dctr/{name}/{judge}-{load_of(v)}{end}" not in now:
                        problems.append(f"dctr/{name}/{judge}-{load_of(v)}{end} is missing")
            for p, keys in arrays_now.items():
                if p.startswith(f"dctr/{name}/") and not any(k.startswith(load_of(v) + "|") for k in keys):
                    problems.append(f"{p}: no features of load {load_of(v)}")
    more = kept("targeted/scores.jsonl") if "targeted/scores.jsonl" in before else []
    if more is None:
        problems.append("targeted/scores.jsonl: the earlier lines are not kept as they were")
    elif [r for r in more if not r or r.get("variant") not in added_all]:
        problems.append("targeted/scores.jsonl: new lines that are not about an added rung")

    check_analysis(work, new, added_all, before, now, same, seen, problems, notes)

    rest = sorted(p for p in before if p not in seen and (p not in now or now[p][2] != before[p][2]))
    fresh = sorted(p for p in now if p not in before)
    kinds = {}
    for p in fresh:
        kinds[p.split("/")[0] if "/" in p else "(top)"] = kinds.get(p.split("/")[0] if "/" in p else "(top)", 0) + 1
    print(f"added rungs: {added}")
    print(f"new runs: {sorted(runs_now - runs_before)}")
    print(f"score files that grew (new lines): {grown}")
    print(f"score markers changed: {sorted(changed_marks)}")
    print(f"new files by folder: {kinds}")
    print(f"other files that changed: {rest}")
    for n in notes:
        print("note:", n)
    print(f"{len(problems)} problems")
    for p in problems[:60]:
        print("PROBLEM:", p)
    return 1 if problems else 0


def rerun(work, before_path):
    """A second start of a finished stage: no network, score file or ensemble written again, and the
    results the confirmation rests on as they were (the seal, the analysis, the lists, the logs of
    what was written, the curve and the null test). Other files that changed are named, not judged."""
    before, now = read_json(before_path)["files"], snapshot(work)["files"]
    aside = lambda p: p.endswith(".log") or p.startswith("MANIFEST-") or p.startswith(".results-")  # noqa: E731
    heavy = lambda p: (p.startswith("runs/") and p.count("/") > 1 or p.startswith("dctr/") and p.endswith(".pkl")  # noqa: E731
                       or p.startswith("scores/") and p.endswith(".jsonl"))
    kept = lambda p: (heavy(p) or p in ("dev-seal.json", "admit-dev.json", "families.json", "variants.json", "census.csv",  # noqa: E731
                                        "stego.jsonl", "capacity.jsonl", "curve.json", "targeted/scores.jsonl")
                      or p.startswith(("null-net-", "variant-ids/", "windows/", "changes/")) and not p.endswith(".log")
                      or p.startswith("scores/"))
    problems, notes = [], []
    for p, (_, written, sha) in sorted(before.items()):
        if aside(p):
            continue
        if p not in now or now[p][2] != sha:
            (problems if kept(p) else notes).append(f"{p} {'is gone' if p not in now else 'changed'}")
        elif heavy(p) and now[p][1] != written:
            problems.append(f"{p} was written again")
    fresh = sorted(p for p in now if p not in before and not aside(p))
    for p in fresh:
        (problems if kept(p) else notes).append(f"{p} is new")
    again = sorted(p for p in before if not aside(p) and p in now and now[p][2] == before[p][2] and now[p][1] != before[p][1])
    print(f"second start: {len(before)} files before, {len(now)} now; written again with the same content: {again}")
    for n in notes:
        print("note:", n)
    print(f"{len(problems)} problems")
    for p in problems[:60]:
        print("PROBLEM:", p)
    return 1 if problems else 0


def main():
    if sys.argv[1] == "rerun":
        return rerun(sys.argv[2], sys.argv[3])
    if sys.argv[1] == "snapshot":
        took = snapshot(sys.argv[2])
        write_json(sys.argv[3], took)
        print(f"snapshot: {len(took['files'])} files, {len(took['arrays'])} feature caches")
        return 0
    return check(*sys.argv[2:6])


if __name__ == "__main__":
    sys.exit(main())
