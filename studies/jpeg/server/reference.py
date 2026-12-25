"""Standard J-UNIWARD against each finalist at equal payload (protocol 3.9): E = TPR - FPR at 1 % false
alarms per judge (B1, D, E), each model's threshold from the clean photos of half B and its pooling
chosen on half A, on the photos both families wrote, with a device bootstrap 95 % interval of the
difference. Secondary: it decides nothing.
  python3 -I reference.py --work W --stage dev   (reference-STAGE.json, .md)
"""
import argparse
import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from admit import Scores, choose_pool  # noqa: E402
from base import bootstrap, representatives, threshold_at  # noqa: E402
from logs import jsonl_records, read_json, write_json, write_text  # noqa: E402
from merge_shards import writer_identity  # noqa: E402

LOADS = ("0.05", "0.1")
JUDGES = ("B1", "D", "E")
FA = 0.01


def paired(rows, variant, pool):
    """{path: (clean, stego, device)} of the photos with both scores."""
    clean = {r["path"]: r for r in rows if r["variant"] == "original"}
    return {r["path"]: (clean[r["path"]][pool], r[pool], r["device"]) for r in rows
            if r["variant"] == variant and r["path"] in clean}


def excess(pairs, paths, t):
    c = np.array([pairs[p][0] for p in paths])
    s = np.array([pairs[p][1] for p in paths])
    return float((s > t).mean() - (c > t).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--stage", choices=("dev",), required=True)
    a = ap.parse_args()
    families = read_json(os.path.join(a.work, "families.json"))
    refs = [f for f in families if f.get("compare_reference")]
    if not refs:
        sys.exit("no reference family in families.json")
    ref = refs[0]["name"]
    part = "A"
    assigned = set(representatives(os.path.join(a.work, "census.csv"), os.path.join(a.work, "scenes.json")).get(part, {}))
    writer = {}
    for record, _ in jsonl_records(os.path.join(a.work, "stego.jsonl"), strict=True):
        if record["path"] not in assigned:
            continue
        key = record["variant"], record["path"]
        if key in writer and writer_identity(writer[key]) != writer_identity(record):
            raise ValueError(f"conflicting writer records for {key}")
        writer[key] = record
    sc = Scores(a.work)
    rows, missing, support = [], [], {}
    pools = {(judge, f["name"]): choose_pool(sc, judge, f["name"], LOADS,
                                            [f"{f['name']}-{load}" for load in LOADS])[0]
             for f in families for judge in JUDGES}
    for fam in (f["name"] for f in families if f["name"] != ref):
        for load in LOADS:
            for judge in JUDGES:
                side = {}
                for name in (fam, ref):
                    model, variant = f"{judge}-{name}-{load}", f"{name}-{load}"
                    pool = pools[judge, name]
                    clean_b = [r[pool] for r in sc.rows(model, "B") or [] if r["variant"] == "original"] if pool else []
                    all_pairs = paired(sc.rows(model, part) or [], variant, pool) if pool else {}
                    pairs = {path: pair for path, pair in all_pairs.items() if path in assigned}
                    statuses = [writer.get((variant, path), {}).get("status", "missing") for path in assigned]
                    support[model] = dict(assigned=len(assigned), matched=len(pairs),
                                          coverage=len(pairs) / len(assigned) if assigned else None,
                                          refusals={s: statuses.count(s) for s in sorted(set(statuses)) if s.startswith("refused-")},
                                          missing=statuses.count("missing"))
                    if not (clean_b and pairs):
                        missing.append(model)
                        continue
                    side[name] = (model, pool, threshold_at(clean_b, FA), pairs)
                if len(side) < 2:
                    continue
                paths = sorted(set(side[fam][3]) & set(side[ref][3]))
                if not paths:
                    missing.append(f"common photos {fam} {ref} {load} {judge}")
                    continue
                devices = np.array([side[fam][3][p][2] for p in paths])

                def diff(i, paths=paths, side=side, fam=fam):
                    chosen = [paths[k] for k in i]
                    return excess(side[fam][3], chosen, side[fam][2]) - excess(side[ref][3], chosen, side[ref][2])
                low, high = bootstrap(diff, devices, rounds=2000, seed=20261124)
                e_f, e_r = excess(side[fam][3], paths, side[fam][2]), excess(side[ref][3], paths, side[ref][2])
                rows.append(dict(finalist=fam, reference=ref, load=load, judge=judge, part=part,
                                 models=[side[fam][0], side[ref][0]], pools=[side[fam][1], side[ref][1]],
                                 thresholds=[side[fam][2], side[ref][2]], photos=len(paths),
                                 devices=int(np.unique(devices).size), e_finalist=e_f, e_reference=e_r,
                                 difference=e_f - e_r, interval95=[low, high]))
    out = dict(stage=a.stage, part=part, false_alarm=FA, judges=list(JUDGES), loads=list(LOADS), comparisons=rows,
               support=support, missing=sorted(set(missing)))
    lines = [f"# Standard J-UNIWARD ({ref}) against the finalists, {'half A' if part == 'A' else 'the test'}", "",
             "E = TPR - FPR at 1 % false alarms (threshold from half B); difference finalist minus reference, "
             "device bootstrap 95 % with the thresholds and poolings held fixed, so their own uncertainty is left out; "
             "on half A the pooling is chosen on the same photos, which favours both sides alike. Negative: the "
             "finalist is caught less. Secondary: it decides nothing.", "",
             "| finalist | load | judge | E finalist | E reference | difference [95 %] | photos | devices |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        lines.append(f"| {r['finalist']} | {r['load']} | {r['judge']} | {r['e_finalist']:.3f} | {r['e_reference']:.3f} | "
                     f"{r['difference']:+.3f} [{r['interval95'][0]:+.3f}, {r['interval95'][1]:+.3f}] | {r['photos']} | {r['devices']} |")
    lines += ["", "| Method and detector | Assigned | Matched | Capacity refusals | Other refusals | Missing writer records |",
              "| --- | --- | --- | --- | --- | --- |"]
    for model, n in sorted(support.items()):
        capacity = n["refusals"].get("refused-capacity", 0)
        other = sum(n["refusals"].values()) - capacity
        lines.append(f"| {model} | {n['assigned']} | {n['matched']} | {capacity} | {other} | {n['missing']} |")
    if missing:
        lines += ["", "Missing scores: " + ", ".join(sorted(set(missing)))]
    name = f"reference-{a.stage}"
    # The JSON goes first and comes last: the stage takes the comparison by it (AUD-023-BLD003).
    if os.path.exists(earlier := os.path.join(a.work, name + ".json")):
        os.remove(earlier)
    write_text(os.path.join(a.work, name + ".md"), "\n".join(lines) + "\n")
    write_json(os.path.join(a.work, name + ".json"), out, indent=1, default=float)
    print("\n".join(lines), flush=True)
    sys.exit(0 if rows and not missing else 3)


if __name__ == "__main__":
    main()
