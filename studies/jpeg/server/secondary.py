"""The secondary and diagnostic window modes of protocol 3.5, section 9.1, from the judges' full-grid
window scores (score_grid.py, dctr_judge.py: one score per window of the grid, in grid order).

- Mode 2, selection from the observed file (secondary): for every observed file, clean or stego, its
  own change-probability map under the hypothesis declared in advance (load 0.05, the finalist's
  writer; dctr_judge.py writes the sums per window into scores/S-FAMILY.jsonl) picks its SELECT
  windows with the largest sums; the file's score is the largest judge score among them. Thresholds
  from half B's clean files the same way; E = TPR - FPR with the admission's bootstrap bound.
- Mode 3, privileged diagnostic: the grid window holding the most actual changes of each stego file
  and the same window of its clean original; AUC and P_E of these pairs. Labelled as privileged, not
  part of the conclusions and not an upper bound. Needs the change lists (on the volume).

For the models frozen on development (admit-dev.json): with --part A every finalist and rung; with
--part test (the confirmation, --open-test) the confirmed winners' rungs. Writes secondary-PART.json
and .md.
  python3 -I secondary.py --work /workspace/real-stego --part A
  python3 -I secondary.py --work /workspace/real-stego --part test --open-test
"""
import argparse
import hashlib
import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from admit import excess  # noqa: E402
from base import pe_auc, representatives  # noqa: E402
from logs import development_frozen, jsonl_records, read_json, records_lock, score_rows, write_json, write_text  # noqa: E402

SELECT = 2  # windows picked by the observed file's own map, like the two map windows of training
SIDE = 64


def rows_of(work, name, selection=False):
    path = os.path.join(work, "scores", name + ".jsonl")
    if not selection:
        return list(score_rows(path))
    unique = {}
    for row, _ in jsonl_records(path, strict=True):
        key = row["path"], row["variant"]
        if key in unique and unique[key] != row:
            raise ValueError(f"{name}: conflicting selection maps for {key}")
        unique[key] = row
    return list(unique.values())


def change_counts(work, variant, path, rows, cols, places, receipts):
    """Actual changes per grid window of one stego file (its luminance plane of rows x cols blocks),
    or None without its change list."""
    from seal import digest_of

    rel = os.path.join("changes", variant, path + ".npz")
    f = os.path.join(work, rel)
    expected = receipts.get((path, variant), {}).get(rel)
    if not expected or not os.path.isfile(f) or digest_of(f) != expected:
        return None
    with np.load(f) as stored:
        index = stored["index"]
    block = index // 64
    br, bc = block // cols, block % cols
    counts = np.zeros((rows, cols), np.int64)
    np.add.at(counts, (br[br < rows], bc[br < rows]), 1)
    return [int(counts[r:r + SIDE, c:c + SIDE].sum()) for r, c in places]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--part", choices=("A", "test"), required=True)
    ap.add_argument("--open-test", action="store_true")
    ap.add_argument("--seed", type=int, default=20261113, help="bootstrap seed for development diagnostics")
    ap.add_argument("--census", default="", help="default: WORK/census.csv")
    a = ap.parse_args()
    if a.part == "test" and not a.open_test:
        sys.exit("the test is opened once: --open-test only in the confirmation")
    from confirmation import check_jobs
    from seal import check, digest_of

    dev_path = os.path.join(a.work, "admit-dev.json")
    dev = read_json(dev_path)
    source = digest_of(dev_path)
    decision_sha256 = None
    expected_census = os.path.join(a.work, "census.csv")
    if a.census and not os.path.samefile(a.census, expected_census):
        ap.error("diagnostics must use the census from the study work directory")
    families = {f["name"]: f for f in read_json(os.path.join(a.work, "families.json"))}
    rng = np.random.default_rng(a.seed)
    receipts = {(row["path"], row["variant"]): row.get("files_sha256", {})
                for row, _ in jsonl_records(os.path.join(a.work, "stego.jsonl"), strict=True)
                if row.get("status") == "ok"}
    # The admission's cohort (base.representatives): one photo per scene and part. The modes read its photos
    # alone, as the admission does: the processed and diagnostic test photos that the confirmation scores
    # beside it (base.reported_photos) are left out (AUD-021-FUN011).
    cohort = representatives(a.census or os.path.join(a.work, "census.csv"), os.path.join(a.work, "scenes.json"))
    # What is reported: on half A every finalist and rung; on the test what the confirmation judged,
    # decision by decision (AUD-003): the winner, the band and the rungs of that decision's steps. A band
    # decided on its own has its own horizon, whatever the whole family's proposal was.
    cells = [(name, None, dev["families"][name]["loads"]) for name in dev["families"]]
    if a.part == "test":
        recorded = os.path.join(os.environ.get("VOLUME", "/workspace"), "RECORDED-dev")
        problems, source, plan = check(a.work, recorded)
        if a.seed != 20261113:
            ap.error("test diagnostics use the registered seed 20261113")
        if problems or (problems := check_jobs(a.work, plan)):
            sys.exit("confirmation evidence differs: " + "; ".join(problems))
        decision = os.path.join(a.work, "admit-confirm.json")
        conf = read_json(decision)
        decision_sha256 = digest_of(decision)
        if conf.get("seal") != source:
            sys.exit("confirmation decision is for another seal")
        cells = []
        for key, d in conf["decisions"].items():
            if d.get("winner") and d.get("steps"):
                band = key.split("|", 1)[1]
                cells.append((d["winner"], None if band == "all bands" else band, [str(x["load"]) for x in d["steps"]]))
    out, lines = [], [f"# Secondary and diagnostic window modes, part {a.part}", "",
                      f"Mode 2: the {SELECT} windows chosen by each observed file's own map at the declared load "
                      "0.05; mode 3 (privileged diagnostic): the window with the most actual changes. The cohort's "
                      "photos (one per scene), clean and stego of the same photos.", "",
                      "| finalist | band | rung | judge | model | mode 2: E [U], FPR | mode 3: AUC, P_E (pairs) |", "|" + " --- |" * 7]
    for name, band, loads in cells:
        fam = dev["families"][name]
        rungs = dict(zip([str(x) for x in fam["loads"]], families[name]["rungs"]))
        sel = {(r["path"], r["variant"]): r for r in rows_of(a.work, f"S-{name}", selection=True)}
        for load in loads:
            variant = rungs[str(load)]
            for judge, model in (fam["chosen_models"].get(str(load)) or {}).items():
                if not model:
                    continue
                rows = rows_of(a.work, model)
                picked, picked_b = {}, []
                pairs, mismatched = [], 0
                clean_by_path = {r["path"]: r for r in rows if r["variant"] == "original" and r["part"] == a.part}
                for r in rows:
                    if r["variant"] not in ("original", variant) or r["path"] not in cohort.get(r["part"], {}):
                        continue
                    if r["part"] == "B":
                        if r["variant"] != "original":
                            continue
                    elif r["part"] != a.part or (band and r["band"] != band):
                        continue
                    s_ = sel.get((r["path"], r["variant"]))
                    if (s_ and r.get("input_sha256") and s_.get("input_sha256") == r["input_sha256"]
                            and s_.get("grid") == r.get("grid") and len(s_.get("sums", ())) == len(r["scores"])):
                        top_k = np.argsort(s_["sums"])[::-1][:SELECT]
                        value = (max(r["scores"][i] for i in top_k), r["device"])
                        if r["part"] == "B":
                            picked_b.append(value)
                        else:
                            picked[(r["path"], r["variant"])] = value
                    else:
                        mismatched += 1
                    if r["part"] == a.part and r["variant"] == variant and r["path"] in clean_by_path \
                            and clean_by_path[r["path"]].get("grid") == r.get("grid")                             and len(clean_by_path[r["path"]]["scores"]) == len(r["scores"]):
                        pairs.append((r, clean_by_path[r["path"]]))
                # Clean and stego of the same photos, as in the admission.
                both = sorted(path for path, v in picked if v == variant and (path, "original") in picked)
                mode2 = None
                if both and picked_b:
                    mode2 = excess([picked[(path, "original")] for path in both], [picked[(path, variant)] for path in both],
                                   picked_b, 0.05, rng, rounds=2000)
                mode3 = None
                if pairs:
                    cs, ss = [], []
                    for r, c in pairs:
                        if not r.get("plane") or not r.get("grid"):
                            continue
                        counts = change_counts(a.work, variant, r["path"], r["plane"][0], r["plane"][1], r["grid"], receipts)
                        if counts is None:
                            continue
                        i = int(np.argmax(counts))
                        cs.append(c["scores"][i])
                        ss.append(r["scores"][i])
                    if cs:
                        pe, auc = pe_auc(cs + ss, [0] * len(cs) + [1] * len(ss))
                        mode3 = dict(auc=auc, pe=pe, pairs=len(cs))
                out.append(dict(family=name, band=band, load=load, judge=judge, model=model, mode2=mode2, mode3=mode3,
                                selection_mismatches=mismatched))
                m2 = f"{mode2['excess']:.4f} [{mode2['upper']:.4f}], {mode2['fpr']:.4f}" if mode2 else "-"
                m3 = f"{mode3['auc']:.3f}, {mode3['pe']:.3f} ({mode3['pairs']})" if mode3 else "- (no change lists or grid)"
                lines.append(f"| {name} | {band or 'all'} | {load} | {judge} | {model} | {m2} | {m3} |")
    # Part A is a development record the seal binds, replaced only while the test is closed; part test
    # belongs to the confirmation. Each is written whole (AUD-022-FUN003).
    markdown = os.path.join(a.work, f"secondary-{a.part}.md")
    text = "\n".join(lines) + "\n"
    record = dict(source=source, decision_sha256=decision_sha256, seed=a.seed,
                  markdown_sha256=hashlib.sha256(text.encode()).hexdigest(), rows=out)
    json_path = os.path.join(a.work, f"secondary-{a.part}.json")
    if a.part == "A":
        with records_lock(a.work):
            if frozen := development_frozen(a.work):
                sys.exit(f"secondary-A is not replaced: {frozen}")
            write_text(markdown, text)
            write_json(json_path, record, indent=1, default=float)
    else:
        write_text(markdown, text)
        write_json(json_path, record, indent=1, default=float)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
