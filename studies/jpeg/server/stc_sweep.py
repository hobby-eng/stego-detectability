"""The archived STC parameter sweep of protocol 3.5, section 4.5, from the screening run that wrote the sweep
variants from the archived research writer: for each swept MODEL|PROFILE and each height (10, 12, 13) and
segment (128 or 1,024 bits, or the whole layer): the coder's changes and distortion against the
optimal simulator's at the same multiplier (the coder's loss), the embedding time, and the screening's
DCTR P_E (map windows) at loads 0.05 and 0.1, each against the screening setting (height 10, 128-bit
segments) of the same model, profile and load, on the photos both wrote.

The rule fixed in advance. A setting is judged only on complete evidence, for every swept MODEL|PROFILE:
every load the sweep declares for it (screen-sweep.json), loads 0.05 and 0.1 among them, has the
setting's and the screening setting's rows in the screening summary; the setting wrote at least 95 %
of the photos the screening setting wrote, with the coder's statistics and times; and the DCTR P_E of
both is there at 0.05 and at 0.1. A setting with anything missing is not judged and cannot be chosen
(AUD-003: a missing P_E used to count as passing). Among the judged settings whose mean P_E at 0.05
and 0.1 is not lower than the screening setting's by more than 1 pp for every swept profile, and
whose mean embedding time is at most --max-time-factor (3) times the screening setting's on the same
photos (the main stage writes about 500,000 payloads; a larger factor needs a decision of its own, by its
cost), the one with the largest mean gain in distortion loss over the screening setting is chosen,
when that gain is more than 0.5 pp; otherwise the screening setting stays (fewer changes do not by
themselves mean less detectable, and the program's present format uses it). When no setting could be
judged the outcome is inconclusive and the screening setting stays. The current study always uses the pinned product setting. A rehearsal on three 2.5 MP photos (rehearsal/stcsweep) gave distortion losses of
about 18 % at 10/128, 12 % at 12/1024 and 11 % at 13/1024, at about 3 and 5 times the embedding time.

The declared list is the one the screening run itself was given: cpu_stage.sh copies it into the work
folder (declared/screen-sweep.json), and the results archive carries it. Without that copy (a work
folder of an earlier pack) the list beside this script is read; --declared names another file. The
report states which list was read and its SHA-256.

  python3 -I stc_sweep.py --work /workspace/real-stego/screening [--declared screen-sweep.json] [--out stc-sweep]
"""
import argparse
import hashlib
import json
import math
import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from logs import read_bytes, read_json, read_jsonl, write_json, write_text  # noqa: E402

BASE = (10, "128")
PE_SLACK, LOSS_SLACK, SUPPORT = 0.01, 0.005, 0.95
PE_LOADS = (0.05, 0.1)


def judge(declared, rows, stats, max_time_factor):
    """The sweep's cells and the rule's outcome. `declared`: the sweep's variants (screen-sweep.json);
    `rows`: the screening summary's rows; `stats`: {variant: {photo: the writer's statistics}} of the
    records written without error. Returns the result that main() writes."""
    by_name = {r["name"]: r for r in rows}
    # What the sweep declares: {(model, profile): {setting: {load: variant name}}}.
    plan = {}
    for v in declared:
        if v.get("sweep_of"):
            cell = plan.setdefault((v["model"], v["sweep_of"]), {}).setdefault((v["height"], str(v["segment"])), {})
            if v["load"] in cell:
                sys.exit(f"the sweep declares two variants for {v['model']}|{v['sweep_of']} {v['height']}/{v['segment']} at {v['load']}")
            cell[v["load"]] = v["name"]
    if not plan:
        sys.exit("the declared list holds no sweep variants from the archived research writer")

    def base_row(model, profile, load):
        """The screening variant of this model, profile and load: the one row, or None."""
        found = [r for r in rows if r.get("model") == model and r.get("profile") == profile and r.get("load") == load
                 and not r.get("sweep_of") and not r.get("null_of")]
        return found[0] if len(found) == 1 else None

    cells, settings = {}, {}
    for (model, profile), per_setting in sorted(plan.items()):
        for setting, per_load in sorted(per_setting.items()):
            reasons, loads = [], {}
            for wanted in PE_LOADS:
                if wanted not in per_load:
                    reasons.append(f"the sweep declares no variant at load {wanted}")
            for load, name in sorted(per_load.items()):
                row, base = by_name.get(name), base_row(model, profile, load)
                if row is None or base is None:
                    reasons.append(f"load {load}: no screening row of " + ("the setting" if row is None else "the screening setting"))
                    continue
                mine, theirs = stats.get(name, {}), stats.get(base["name"], {})
                common = sorted(set(mine) & set(theirs))
                support = len(common) / len(theirs) if theirs else 0.0
                if support < SUPPORT:
                    reasons.append(f"load {load}: the setting wrote {len(common)} of the screening setting's {len(theirs)} photos")
                    continue
                s, b = [mine[q] for q in common], [theirs[q] for q in common]
                cell = dict(
                    photos=len(common), base_photos=len(theirs),
                    change_loss=float(sum(x["changes"] for x in s) / sum(x["expected_changes"] for x in s) - 1),
                    distortion_loss=float(sum(x["distortion"] for x in s) / sum(x["expected_distortion"] for x in s) - 1),
                    base_distortion_loss=float(sum(x["distortion"] for x in b) / sum(x["expected_distortion"] for x in b) - 1),
                    embed_seconds=float(np.mean([x["embed_s"] for x in s])),
                    base_embed_seconds=float(np.mean([x["embed_s"] for x in b])),
                    dctr_pe=(row.get("map") or {}).get("pe"), base_dctr_pe=(base.get("map") or {}).get("pe"))
                loads[str(load)] = cell
                if load in PE_LOADS and (cell["dctr_pe"] is None or cell["base_dctr_pe"] is None):
                    reasons.append(f"load {load}: no DCTR P_E of " + ("the setting" if cell["dctr_pe"] is None else "the screening setting"))
            entry = dict(model=model, profile=profile, height=setting[0], segment=setting[1], loads=loads, reasons=reasons)
            if not reasons:
                entry.update(
                    mean_pe=float(np.mean([loads[str(x)]["dctr_pe"] for x in PE_LOADS])),
                    base_mean_pe=float(np.mean([loads[str(x)]["base_dctr_pe"] for x in PE_LOADS])),
                    mean_gain=float(np.mean([c["base_distortion_loss"] - c["distortion_loss"] for c in loads.values()])),
                    mean_embed_seconds=float(np.mean([c["embed_seconds"] for c in loads.values()])),
                    base_mean_embed_seconds=float(np.mean([c["base_embed_seconds"] for c in loads.values()])))
            cells[f"{model}|{profile}|h{setting[0]}s{setting[1]}"] = entry
            settings.setdefault(setting, []).append(entry)
    pairs = sorted(plan)
    verdicts = {}
    for setting, entries in sorted(settings.items()):
        reasons = [f"{e['model']}|{e['profile']}: {r}" for e in entries for r in e["reasons"]]
        missing = [f"{m}|{p}" for m, p in pairs if not any(e["model"] == m and e["profile"] == p for e in entries)]
        reasons += [f"{pair}: the sweep does not declare this setting" for pair in missing]
        verdict = dict(height=setting[0], segment=setting[1], judged=not reasons, reasons=reasons)
        if not reasons:
            pe_ok = all(e["mean_pe"] >= e["base_mean_pe"] - PE_SLACK for e in entries)
            time_ok = all(e["mean_embed_seconds"] <= max_time_factor * e["base_mean_embed_seconds"] for e in entries)
            verdict.update(pe_ok=pe_ok, time_ok=time_ok, qualifies=pe_ok and time_ok,
                           mean_gain=float(np.mean([e["mean_gain"] for e in entries])))
        verdicts[f"h{setting[0]}s{setting[1]}"] = verdict
    judged = [v for v in verdicts.values() if v["judged"]]
    eligible = [v for v in judged if v["qualifies"]]
    best = max(eligible, key=lambda v: (v["mean_gain"], -v["height"], v["segment"])) if eligible else None
    if best is not None and best["mean_gain"] > LOSS_SLACK:
        chosen, outcome = (best["height"], best["segment"]), (
            f"height {best['height']}, segment {best['segment']}: its distortion loss is lower than the screening "
            f"setting's by {best['mean_gain']:.2%} on average")
    elif not judged:
        chosen, outcome = BASE, "INCONCLUSIVE: no setting could be judged (the evidence is incomplete); the screening setting stays"
    else:
        chosen, outcome = BASE, ("the screening setting stays: no judged setting passes the P_E and time rules and gains more than "
                                 f"{LOSS_SLACK:.1%} in distortion loss")
    return dict(cells=cells, settings=verdicts, pairs=[f"{m}|{p}" for m, p in pairs], base=list(BASE),
                chosen=dict(height=chosen[0], segment=chosen[1]), decided=bool(judged),
                not_judged=sorted(k for k, v in verdicts.items() if not v["judged"]), outcome=outcome,
                rule=f"complete evidence at every declared load; P_E at 0.05 and 0.1 not lower than the screening setting's by "
                     f"more than {PE_SLACK}; embedding time at most {max_time_factor} times its; the largest gain in distortion "
                     f"loss, when more than {LOSS_SLACK}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True, help="the screening work folder (stego.jsonl, screen/summary.json)")
    ap.add_argument("--declared", default="",
                    help="the sweep's variant list (default: declared/screen-sweep.json of the work folder, the "
                         "run's own copy; without it, screen-sweep.json beside this script)")
    ap.add_argument("--out", default="stc-sweep")
    ap.add_argument("--max-time-factor", type=float, default=3.0)
    a = ap.parse_args()
    own = os.path.join(a.work, "declared", "screen-sweep.json")
    beside = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screen-sweep.json")
    if a.declared:
        source = "the file given with --declared"
    elif os.path.isfile(own):
        a.declared, source = own, "declared/screen-sweep.json of the work folder (the run's own copy)"
    else:
        a.declared, source = beside, "screen-sweep.json beside the script (the work folder holds no copy)"
    if not os.path.isfile(a.declared):
        sys.exit(f"no declared sweep list ({source}): without it a missing variant cannot be told from one never planned")
    raw = read_bytes(a.declared)
    declared = json.loads(raw)
    list_read = dict(source=source, sha256=hashlib.sha256(raw).hexdigest())
    rows = read_json(os.path.join(a.work, "screen", "summary.json"))["rows"]
    names = {v["name"] for v in declared if v.get("sweep_of")} | {r["name"] for r in rows}
    stats = {}
    for rec in read_jsonl(os.path.join(a.work, "stego.jsonl")):
        st = rec.get("stats") or {}
        if rec.get("variant") in names and rec.get("status") == "ok" and (st.get("expected_distortion") or 0) > 0 and math.isfinite(st["expected_distortion"]) and st.get("expected_changes") \
                and st.get("embed_s") is not None:
            stats.setdefault(rec["variant"], {})[rec["path"]] = st
    result = judge(declared, rows, stats, a.max_time_factor)
    result["declared"] = list_read
    write_json(os.path.join(a.work, a.out + ".json"), result, indent=1)
    lines = ["# STC parameter sweep (protocol 4.5)", "", f"Swept: {', '.join(result['pairs'])}.",
             f"Declared list: {list_read['source']}, SHA-256 {list_read['sha256']}.", "",
             "| variant | height | segment | gain in distortion loss | DCTR P_E (0.05, 0.1): setting / screening setting | per load: photos, "
             "change loss / distortion loss / embed s | judged |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for c in result["cells"].values():
        per = "; ".join(f"{k}: {v['photos']} of {v['base_photos']}, {v['change_loss']:+.2%} / {v['distortion_loss']:+.2%} / "
                        f"{v['embed_seconds']:.1f}" for k, v in c["loads"].items())
        judged = "yes" if not c["reasons"] else "no: " + "; ".join(c["reasons"])
        gain = f"{c['mean_gain']:+.2%}" if "mean_gain" in c else "-"
        pe = f"{c['mean_pe']:.4f} / {c['base_mean_pe']:.4f}" if "mean_pe" in c else "-"
        lines.append(f"| {c['model']} / {c['profile']} | {c['height']} | {c['segment']} | {gain} | {pe} | {per or '-'} | {judged} |")
    chosen = result["chosen"]
    lines += ["", f"Outcome: {result['outcome']}.", f"Rule: {result['rule']}."]
    if result["not_judged"]:
        lines.append(f"Not judged (incomplete evidence): {', '.join(result['not_judged'])}.")
    lines += ["", f"Archived comparison choice: height {chosen['height']}, segment {chosen['segment']}."]
    if (chosen["height"], chosen["segment"]) == BASE:
        lines.append("The current product uses this STC setting.")
    else:
        lines.append("This archived setting is outside the current product profile.")
    write_text(os.path.join(a.work, a.out + ".md"), "\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
