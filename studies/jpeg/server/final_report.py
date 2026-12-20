"""The run's report (protocol 3.5, sections 9.3 and 9.4), on the laptop from the downloaded work folder.

Reads what the stages wrote: admit-dev.json and admit-confirm.json (when the test was opened), the
score files, stego.jsonl, the census, the training runs' results, the null tests and the learning curve.
Writes final-report.md and final-report.json next to them. Nothing is decided here: every number comes
from the frozen choices of admit.py; the extra tables are descriptive.

Sections: the admission by mode and band (rung, content bits on a typical photo of the band, every
judge's E, U widened by the coverage factor, the bound with the margin, TPR, FPR, AUC, photos, devices,
fine-tune epochs; failed and inconclusive rungs kept), the development bracket of every finalist, the
denominators (assigned, accepted, fitted, passed, scored) per variant and part, the comparison of
finalists on half A (difference of the share caught at 1 % false alarms, paired by photo, bootstrap
over devices; 2 pp is the practical threshold; descriptive), P_E with a threshold tuned on the test
itself (labelled) and AUC, false alarms on clean test photos by size band and by source, the report
groups of protocol section 5.3 for every judge at each confirmed rung (E, TPR, FPR, photos, physical
devices, indicative mark; the processed and diagnostic photos outside the cohort among them), the null
tests, the learning curve, coverage and power, the targeted tests and the data volume.

  python3 -I final_report.py --work results/real-stego --expected-package PACK_IDENTITY [--expected-seal SEAL]

The package identity and, for a confirmation, the development seal are the values recorded at deployment
and sealing (EXPECTED_PACK_IDENTITY and EXPECTED_DEV_SEAL by default), not values read from the folder.
"""
import argparse
import hashlib
import json
import os
import statistics
import sys
from collections import OrderedDict

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from merge_shards import writer_identity  # noqa: E402
from base import bootstrap, part_of, pe_auc, representatives, reported_photos, threshold_at  # noqa: E402
from logs import (  # noqa: E402
    jsonl_records, read_bytes, read_json, read_rows, read_text, score_rows, write_json, write_text)
from report import (  # noqa: E402
    COHORT, INDICATIVE_DEVICES, INDICATIVE_PHOTOS, coded_progressive, group_cells, group_members, size_band)
from science_index import require_report_archive  # noqa: E402

# One definition each of the 1 % false-alarm level and the window side in blocks (AUD-020-ARC003).
from admit import FA, OPEN_ENDPOINT, open_endpoint  # noqa: E402
from windows import SIDE  # noqa: E402

PRACTICAL = 0.02  # the practical threshold of the descriptive finalist comparison: 2 pp (protocol 3.9)
# The published sets the volume table is compared with, in the protocol's own words (section 9.3).
PUBLISHED_SETS = ("BOSSbase 1.01 and BOWS2, 10,000 grey 512 x 512 images each", "ALASKA2",
                  "ImageNet-based sets of up to 5 million images", "LSSD of about 2 million images")


# The report runs on a laptop over a hundred score files and half a million writer's records: it holds a
# few score files at a time (two are compared at once) and, of a writer's record, only what it reads.
KEEP_MODELS = 4
STEGO_KEYS = ("path", "variant", "status", "band", "recovered")


def load_json(path):
    return read_json(path) if os.path.exists(path) else None


def sealed_digest(work):
    """The SHA-256 of the development seal (seal.py writes dev-seal.json), or None without one."""
    path = os.path.join(work, "dev-seal.json")
    return hashlib.sha256(read_bytes(path)).hexdigest() if os.path.exists(path) else None


def compact(record):
    """What the report reads of a writer's record: its path, variant, status and band, and of its
    statistics the count of non-zero AC coefficients. Statistics without that count are kept whole, and
    absent or empty ones stay so, so that every reader meets what it met in the full record."""
    out = {key: record[key] for key in STEGO_KEYS if key in record}
    if "output_written" in record:
        out["output_written"] = record["output_written"]
    else:
        out["output_written"] = (record.get("status") in ("ok", "invalid", "invalid-structure", "readback-failed")
                                 and record.get("reason") != "the written photo did not read back correctly; nothing was saved")
    if "stats" in record:
        stats = record["stats"]
        out["stats"] = {"nonzero_ac": stats["nonzero_ac"], "bits": stats.get("bits")} if stats and "nonzero_ac" in stats else stats
    return out


class Run:
    def __init__(self, work):
        self.work = work
        self.census = {}
        for r in read_rows(os.path.join(work, "census.csv")):
            r["part"] = part_of(r["split"], r["device"])
            self.census[r["path"]] = r
        # The admission's cohort (base.representatives): one photo per scene and part.
        self.cohort = representatives(os.path.join(work, "census.csv"), os.path.join(work, "scenes.json"))
        # The processed and diagnostic test photos the confirmation scores beside the cohort
        # (base.reported_photos), and the report groups of every test photo (report.group_members): read by
        # the group table alone, never by the admission's tables (AUD-021-FUN011).
        self.reported = reported_photos(os.path.join(work, "census.csv"), os.path.join(work, "scenes.json"))
        self.report_groups = group_members(list(self.census.values()))
        records = {}
        for record, _ in jsonl_records(os.path.join(work, "stego.jsonl"), strict=True):
            key = record["path"], record["variant"]
            if key in records and writer_identity(records[key]) != writer_identity(record):
                raise ValueError(f"conflicting writer records for {key}")
            records[key] = record
        self.stego = [compact(record) for record in records.values()]
        self.families = {f["name"]: f for f in read_json(os.path.join(work, "families.json"))}
        self.dev = load_json(os.path.join(work, "admit-dev.json"))
        conf = load_json(os.path.join(work, "admit-confirm.json"))
        # A confirmation counts only for the seal it was made for: one of an earlier seal in a reused
        # folder is not reported (AUD-005-FUN001).
        self.conf_seal = (conf or {}).get("seal")
        self.conf_stale = bool(conf) and self.conf_seal != sealed_digest(work)
        self.conf = None if self.conf_stale else conf
        self.cache = OrderedDict()  # the score files read last, at most KEEP_MODELS of them
        self.seen = {}  # every score file as it was when first read: (size, time of change)
        self.assigned = assignments(self)

    def unchanged(self, run):
        """The path of a run's score file, once it is seen to be as it was at its first use. The report
        is of one state of the folder and uses a file more than once, from the disk or from memory: a
        file that changed in between stops the report, at whichever use it shows."""
        path = os.path.join(self.work, "scores", run + ".jsonl")
        state = (os.path.getsize(path), os.stat(path).st_mtime_ns) if os.path.exists(path) else None
        if self.seen.setdefault(run, state) != state:
            sys.exit(f"final_report: {path} changed while the report was being made; make it again on a folder "
                     f"that nothing writes to")
        return path

    def stream(self, run):
        """A run's score lines without the per-window lists (pooled scores only), one at a time; nothing
        is kept."""
        for r in score_rows(self.unchanged(run)):
            yield {k: v for k, v in r.items() if k not in ("scores", "grid", "plane")}

    def scores(self, run):
        """A run's score lines as a list, from the few files held in memory or read again. Room is made
        before a file is read, so that never more than KEEP_MODELS are held, the one being read
        included."""
        if run in self.cache:
            self.unchanged(run)
            self.cache.move_to_end(run)
        else:
            while len(self.cache) >= max(1, KEEP_MODELS):
                self.cache.popitem(last=False)
            self.cache[run] = list(self.stream(run))
        return self.cache[run]

    def result(self, run):
        return load_json(os.path.join(self.work, "runs", run, "results.json")) or {}

    def pool(self, family, judge):
        return ((self.dev or {}).get("pooling", {}).get(f"{family}|{judge}") or {}).get("pool")


def judge_scores(run, model, variant, pool, part, band=None, photos=None):
    """(clean, stego) lists of (score, device, path) of the cohort of `part`, or of `photos` ({path: census
    row}) when given: the photos that have a clean and a stego score, in one order, as the admission reads
    them."""
    chosen = run.cohort.get(part, {}) if photos is None else photos
    rows = [r for r in run.scores(model) if r["part"] == part and r["path"] in chosen and (band is None or r["band"] == band)]
    clean = {r["path"]: r for r in rows if r["variant"] == "original"}
    stego = {r["path"]: r for r in rows if r["variant"] == variant}
    both = sorted(set(clean) & set(stego))
    return ([(clean[p][pool], clean[p]["device"], p) for p in both], [(stego[p][pool], stego[p]["device"], p) for p in both])


def b_clean_photos(run, model):
    """The half-B cohort photos with a clean score of `model`: what its threshold is taken from."""
    chosen = run.cohort.get("B", {})
    return sorted({r["path"] for r in run.scores(model) if r["part"] == "B" and r["path"] in chosen and r["variant"] == "original"})


def b_threshold(run, model, pool):
    chosen = run.cohort.get("B", {})
    clean = [r[pool] for r in run.scores(model) if r["part"] == "B" and r["variant"] == "original" and r["path"] in chosen]
    return threshold_at(clean, FA) if clean else None


def typical_bits(run, variant, load, band=None):
    """Median recorded coded bits among the eligible, successful test cases in this scope."""
    cases = run.cohort.get("test", {})
    bits = [r["stats"]["bits"] for r in run.stego
            if r["variant"] == variant and r["path"] in cases and r.get("status") == "ok"
            and (band is None or cases[r["path"]]["band"] == band) and (r.get("stats") or {}).get("bits") is not None]
    return int(statistics.median(bits)) if bits else None


def refusals(run, variant, part, band=None):
    assigned = (run.assigned or {}).get((variant, part), set())
    cohort = run.cohort.get(part, {})
    included = {path for path in assigned & cohort.keys() if band is None or cohort[path]["band"] == band}
    refused = {r["path"] for r in run.stego if r["variant"] == variant and r["status"] == "refused-capacity"}
    return len(refused & included) / len(included) if included else None


def scope(run):
    """The declared scope of every conclusion (AUD-002-FUN001): the devices of the primary test cohort,
    one row each, with their source set, make and model, photos, JPEG quality bands, sizes and the
    coding conditions. A conclusion speaks for photos these devices produce under these conditions;
    for any other camera, setting, processing or source it is unknown."""
    devices = {}
    for path, r in run.census.items():
        if r["part"] != "test" or (r.get("group") or "primary") != "primary":
            continue
        d = devices.setdefault(r["device"], dict(set=set(), make=r.get("make", "?"), model=r.get("model", "?"),
                                                 photos=0, progressive=0, cohort=0, cohort_progressive=0, bands=set(), mp=[],
                                                 quality=set()))
        d["set"].add(r.get("set", "?"))
        d["photos"] += 1
        progressive = coded_progressive(r)
        d["progressive"] += progressive
        d["cohort"] += path in run.cohort.get("test", {})
        d["cohort_progressive"] += progressive and path in run.cohort.get("test", {})
        d["bands"].add(r["band"])
        d["quality"].add(r.get("quality", "?"))
        d["mp"].append(float(r.get("megapixels") or 0))
    # The coding is counted from the census, not assumed (AUD-004-DOC001): over the primary test photos and,
    # apart, over the cohort the decisions are made on (one photo per scene; AUD-005).
    progressive, photos = sum(d["progressive"] for d in devices.values()), sum(d["photos"] for d in devices.values())
    in_cohort, cohort = sum(d["cohort_progressive"] for d in devices.values()), sum(d["cohort"] for d in devices.values())
    if not progressive:
        coding = "baseline (not progressive) JPEG"
    else:
        kinds = "progressive JPEG" if progressive == photos else "baseline JPEG, and progressive JPEG"
        coding = (f"{kinds} for {progressive} of the {photos} primary test photos and {in_cohort} of the {cohort} photos of the "
                  "decision cohort (the devices' columns 'progressive')")
    lines = ["## Scope of the conclusions", "",
             "Admission estimates apply to assigned representatives of the listed devices whose original and "
             f"stego JPEGs have paired scores after successful writing and bit-exact readback. The scope covers "
             f"{coding} in the listed quality bands and sizes. "
             "Assigned cases with missing scores are counted separately in the support table and in the "
             "missingness sensitivity bound. The exact bound treats the cohort's photos as independent, each with its own probability "
             "of being flagged; the device bootstrap, the larger of the two deciding, also carries the variation "
             "between these devices.", "",
             "Cohort sizes (one photo per scene): " + ", ".join(f"{part} {len(run.cohort.get(part, {}))}" for part in ("A", "B", "test")) + ".", "",
             "| device | source set | make | model | photos | progressive | in the cohort | progressive in the cohort | quality (IJG) | "
             "bands | megapixels |", "|" + " --- |" * 11]
    for key, d in sorted(devices.items()):
        lines.append(f"| {key} | {', '.join(sorted(d['set']))} | {d['make']} | {d['model']} | {d['photos']} | {d['progressive']} | {d['cohort']} | "
                     f"{d['cohort_progressive']} | "
                     f"{', '.join(sorted(d['quality']))} | {', '.join(sorted(d['bands']))} | "
                     f"{min(d['mp']):.1f}-{max(d['mp']):.1f} |")
    table = {k: dict(v, set=sorted(v["set"]), bands=sorted(v["bands"]), quality=sorted(v["quality"]),
                     mp=[min(v["mp"]), max(v["mp"])]) for k, v in devices.items()}
    return table, lines + [""]


def admission(run):
    """The confirmation's decisions with the extra columns; the development bracket of every finalist."""
    out, lines = [], ["## Admitted payload (confirmation on the test)", "",
                      # What the word states and what it does not (AUD-001-FUN010): the bound is a statistical
                      # statement about the trained judges; the reserve m is a heuristic added on top.
                      "What an admission states. For each of the four trained judges (B, C, D, E) two upper bounds of the "
                      "excess detection on the test cohort (the share of stego photos flagged minus the share of clean "
                      "photos flagged) are computed. The first, `U (widened)`, is at the judge's threshold calibrated on "
                      "half B for a nominal 1 % false-alarm rate; the false-alarm rate observed on the test is in the "
                      "column FPR and must stay between 0.5 and 2 %. The second is an additional guard at exactly 1 % "
                      "false alarms on the test photos' own ROC, with ties at the threshold randomized. Each is the larger "
                      "of the device bootstrap and the exact bound, widened by the coverage factor. `bound with m` is the "
                      "larger of the two plus the reserve m, and it must stay within the tolerance of 2 percentage points "
                      "for every judge; the conditions of support and validity named beside a judge, and the development's "
                      "controls (positive control, null test, power), must hold as well. The first bound, U, is a "
                      "statistical statement about these judges on the devices and conditions of the scope above, at the "
                      "level alpha shown with each decision and under the sampling assumptions stated there; the ROC "
                      "calculation, whose threshold is set on the same clean test photos, is an additional guard that can "
                      "only refuse, not a second claim of exact coverage. The reserve m is neither: it is a heuristic "
                      "allowance for a judge trained on "
                      "more photos, measured on one finalist with judge B (two seeds, the mean of rungs 0.05 and 0.1, "
                      "2,500 to 10,000 training photos) and added to every finalist, judge, rung and quality band, for "
                      "none of which it is an upper bound of what more training could gain. An admission says nothing "
                      "about other detectors, architectures or features, and is no claim that the payload cannot be "
                      "detected.", ""]
    factor = (run.dev or {}).get("coverage", {}).get("factor", 1.0)
    if run.conf_stale:
        lines += [f"The confirmation in this folder was made for another development seal ({run.conf_seal or 'none recorded'}); "
                  "it is not reported. Only the development results below.", ""]
    elif not run.conf:
        lines += ["The test has not been opened: only the development results below.", ""]
    elif run.conf.get("nothing_to_confirm"):
        from seal import empty_plan

        lines += ["Nothing to confirm, so the conclusions stay inconclusive. From the development record, by mode "
                  "and scope:", ""] + [f"- {sentence}" for sentence in empty_plan(run.dev or {})] + [""]
    for key, d in ((run.conf or {}).get("decisions") or {}).items():
        mode, _, band = key.partition("|")
        band = None if band in ("", "all bands") else band
        winner = d.get("winner")
        lines += [f"### Mode {mode}, {band or 'all bands'}: {winner}; admitted rung {d.get('admitted')} "
                  f"(alpha {d.get('alpha')}){'; ' + d['note'] if d.get('note') else ''}", ""]
        if open_endpoint(d):
            lines += [OPEN_ENDPOINT, ""]
        if not d.get("steps"):
            continue
        lines += ["| rung | status | coded bits, typical photo | capacity refusals | judge | E | U (widened) | bound with m | "
                  "TPR | FPR | AUC | photos with both scores / assigned | devices | epochs |", "|" + " --- |" * 14]
        fam = run.families[winner]
        rungs = {v.rsplit("-", 1)[1]: v for v in fam["rungs"]}
        for step in d["steps"]:
            variant = rungs[str(step["load"])]
            bits, refused = typical_bits(run, variant, step["load"], band), refusals(run, variant, "test", band)
            for judge, j in step["judges"].items():
                auc = epochs = None
                if j.get("model"):
                    pool = run.pool(winner, judge)
                    clean, stego = judge_scores(run, j["model"], variant, pool, "test", band)
                    if clean and stego:
                        _, auc = pe_auc([s for s, _, _ in clean] + [s for s, _, _ in stego], [0] * len(clean) + [1] * len(stego))
                    res = run.result(j["model"])
                    epochs = f"{res.get('epochs_run')} ({res.get('stopped')})" if res else None
                widened = j["excess"] + factor * (j["upper"] - j["excess"]) if "upper" in j else None
                cells = [step["load"], step["status"], bits, f"{refused:.3f}" if refused is not None else "-", judge,
                         f"{j['excess']:.4f}" if "excess" in j else "-", f"{widened:.4f}" if widened is not None else "-",
                         f"{j['bound']:.4f}" if "bound" in j else "-", f"{j['tpr']:.4f}" if "tpr" in j else "-",
                         f"{j['fpr']:.4f}" if "fpr" in j else "-", f"{auc:.3f}" if auc is not None else "-",
                         f"{(j.get('support') or {}).get('matched', '-')} / {(j.get('support') or {}).get('eligible', '-')}",
                         j.get("devices", "-"),
                         epochs or "-"]
                lines.append("| " + " | ".join(str(c) for c in cells) + " |" + (f" {j.get('status')}: {j.get('reason', '; '.join(j.get('reasons', [])))}" if j.get("status") not in ("pass", None) else ""))
                out.append(dict(key=key, load=step["load"], judge=judge, auc=auc, bits=bits, refusals=refused, **{k: v for k, v in j.items() if k != "scores"}))
        lines.append("")
    lines += ["## Development (half A) of every finalist", ""]
    for name, fam in ((run.dev or {}).get("families") or {}).items():
        lines.append(f"- {name} (mode {fam['mode']}): last passing rung {fam['last_passing']}, proposed L* {fam['proposed']}, "
                     f"rungs added {fam['add_rungs'] or 'none'}, rung statuses "
                     + ", ".join(f"{r['load']} {r['status']}" for r in fam["rungs"])
                     + f"; monotonicity violations {fam['monotonicity_violations'] or 'none'}")
    lines += ["", f"Winners chosen on development: {(run.dev or {}).get('winners')}", ""]
    return out, lines


JUDGES = ("B1", "B2", "C", "D", "E")


def assignments(run):
    """(variant, part) -> the photos the writer's own plan gives each variant (make_stego.allowed_photos and
    in_plan, not a copy of them; AUD-020-ARC003), or None for a folder without variants.json."""
    path = os.path.join(run.work, "variants.json")
    if not os.path.exists(path):
        return None
    from make_stego import allowed_photos, in_plan

    rows = read_rows(os.path.join(run.work, "census.csv"))
    variants = read_json(path)
    allowed = allowed_photos(rows, variants)
    out = {}
    for v in variants:
        for r in rows:
            if in_plan(r, v, allowed):
                out.setdefault((v["name"], run.census[r["path"]]["part"]), set()).add(r["path"])
    return out


def denominators(run):
    """Per variant and part, from what the census and variants.json assign, not from the records that
    exist: assigned, recorded, missing (no record), refused for the format or for capacity, writer
    errors, written, passed (ok: every check, extraction included), and per judge the photos with both
    a clean and a stego score in that judge's run of the variant (JUDGE-VARIANT.jsonl)."""
    expected = run.assigned
    records = {}
    for r in run.stego:
        # A failed read-back is recorded as an error, but the photo was written: a check failed.
        status = r.get("status", "?")
        if status == "error" and r.get("recovered") is False:
            status = "readback-failed"
        records[r["variant"], r["path"]] = (status, r["output_written"])
    paired = {}
    models = {}
    for variant, _ in set(records) | set(expected or {}):
        models[variant] = {judge: f"{judge}-{variant}" for judge in JUDGES}
    for family, definition in (run.dev or {}).get("families", {}).items():
        for row in definition.get("rungs", []):
            choices = definition.get("chosen_models", {}).get(str(row["load"]), {})
            active = models.setdefault(row["variant"], {})
            active.update({judge: model for judge, model in choices.items() if model})
    for variant, judges in models.items():
        for judge, model in judges.items():
            seen = {}
            for row in run.stream(model):
                part, path = row["part"], row["path"]
                if row["variant"] in ("original", variant) and path in run.cohort.get(part, {}):
                    seen.setdefault((part, path), set()).add(row["variant"])
            for (part, path), kinds in seen.items():
                if {"original", variant} <= kinds:
                    paired.setdefault((variant, part, judge), set()).add(path)
    keys = set(expected or {})
    for (variant, path) in records:
        keys.add((variant, run.census.get(path, {}).get("part", "?")))
    table = {}
    for variant, part in sorted(keys):
        recorded = {path: status for (v, path), status in records.items()
                    if v == variant and run.census.get(path, {}).get("part", "?") == part}
        assigned = None if expected is None else expected.get((variant, part), set())
        unassigned = None if assigned is None else len(recorded.keys() - assigned)
        if assigned is not None:
            recorded = {path: status for path, status in recorded.items() if path in assigned}
        statuses, before_save = {}, {}
        for status, written in recorded.values():
            statuses[status] = statuses.get(status, 0) + 1
            if not written:
                before_save[status] = before_save.get(status, 0) + 1
        unexpected = before_save.keys() - {"refused-format", "refused-writer", "refused-capacity",
                                           "refused-coding", "readback-failed", "error"}
        if unexpected:
            raise ValueError(f"{variant}/{part}: unrecognized outcomes before save: {unexpected}")
        table[(variant, part)] = dict(
            assigned=None if assigned is None else len(assigned), recorded=len(recorded),
            missing=None if assigned is None else len(assigned - set(recorded)),
            unassigned=unassigned,
            refused_format=before_save.get("refused-format", 0) + before_save.get("refused-writer", 0),
            refused_capacity=before_save.get("refused-capacity", 0),
            refused_coding=before_save.get("refused-coding", 0),
            pre_save_readback_failed=before_save.get("readback-failed", 0),
            errors=before_save.get("error", 0),
            written=sum(written for _, written in recorded.values()),
            passed=statuses.get("ok", 0), statuses=statuses,
            paired={j: len(paths if assigned is None else paths & assigned)
                    for j in models.get(variant, {}) if (paths := paired.get((variant, part, j)))})
    lines = ["## Denominators (section 9.4)", "",
             "Assigned comes from the census and variants.json, so a photo without any record counts as missing. "
             "A capacity refusal is neither detection nor evidence of invisibility; a writer error is neither "
             "a refusal nor a written photo. Written but not passed: a change, structure or read-back check failed. "
             "Paired: photos with both a clean and a stego score in that judge's run.", "",
             "| variant | part | assigned | recorded | missing | refused (format) | refused (capacity) "
             "| refused (coding) | read-back failed before save | errors before save | written "
             "| passed the checks | paired per judge |", "|" + " --- |" * 13]
    for (variant, part), t in sorted(table.items()):
        cell = [t["assigned"], t["recorded"], t["missing"], t["refused_format"], t["refused_capacity"],
                t["refused_coding"], t["pre_save_readback_failed"], t["errors"], t["written"], t["passed"]]
        outcomes = ("missing", "refused_format", "refused_capacity", "refused_coding",
                    "pre_save_readback_failed", "errors", "written")
        if t["assigned"] is not None and sum(t[k] for k in outcomes) != t["assigned"]:
            raise ValueError(f"{variant}/{part}: reported outcomes do not sum to assigned photos")
        judges = ", ".join(f"{j} {n}" for j, n in t["paired"].items()) or "-"
        lines.append(f"| {variant} | {part} | " + " | ".join("-" if c is None else str(c) for c in cell) + f" | {judges} |")
    if expected is None:
        lines += ["", "This folder has no variants.json: assigned and missing are unknown."]
    return {f"{v}|{p}": t for (v, p), t in table.items()}, lines + [""]


def comparisons(run):
    """Finalists of one mode at the same rung, per judge, on half A: the difference of the share caught at
    1 % false alarms (each model's threshold from B's clean photos), paired by photo, with a bootstrap
    over devices. Descriptive."""
    out, lines = [], ["## Comparison of finalists (half A, descriptive)", "",
                      # One unit in the header and the rows (AUD-021-DOC004); every cell in the table or listed
                      # below it with its reason (AUD-020-DOC005).
                      f"Difference of the share caught at 1 % false alarms, paired by photo; practical threshold "
                      f"{PRACTICAL * 100:g} pp. For each finalist, on one base, its assigned photos of the half-A "
                      "cohort (one photo per scene): how many, how many of them have a stego score from the judge, "
                      "and how many of them the writer refused for capacity; a cell with fewer than 30 photos common "
                      "to both is listed below the table.", "",
                      "| mode | rung | judge | finalists | difference | 95 % interval | photos | devices | "
                      "cohort photos assigned (first; second) | of them scored (first; second) | "
                      "of them refused for capacity (first; second) |", "|" + " --- |" * 11]
    omitted = []
    cohort = run.cohort.get("A", {})
    refused_of = {}
    for r in run.stego:
        if r.get("status") == "refused-capacity":
            refused_of.setdefault(r["variant"], set()).add(r["path"])
    dev = run.dev or {}
    by_mode = {}
    for name, fam in (dev.get("families") or {}).items():
        by_mode.setdefault(fam["mode"], []).append(name)
    for mode, names in sorted(by_mode.items()):
        for i, f1 in enumerate(names):
            for f2 in names[i + 1:]:
                loads = [x for x in dev["families"][f1]["loads"] if x in dev["families"][f2]["loads"]]
                for load in loads:
                    for judge in ("B", "C", "D", "E"):
                        caught, coverage = [], []
                        for f in (f1, f2):
                            model = dev["families"][f]["chosen_models"].get(str(load), {}).get(judge)
                            pool = run.pool(f, judge)
                            variant = {v.rsplit("-", 1)[1]: v for v in run.families[f]["rungs"]}[str(load)]
                            t = b_threshold(run, model, pool) if model and pool else None
                            if t is None:
                                break
                            _, stego = judge_scores(run, model, variant, pool, "A")
                            caught.append({p: (s > t, d) for s, d, p in stego})
                            # One base for the three counts: the finalist's assigned photos of the half-A cohort
                            # (AUD-020-DOC005).
                            base = set((run.assigned or {}).get((variant, "A"), ())) & cohort.keys()
                            coverage.append((len(base), len(base & caught[-1].keys()),
                                             len(base & refused_of.get(variant, set()))))
                        if len(caught) < 2:
                            omitted.append(f"mode {mode}, rung {load}, judge {judge}, {f1} - {f2}: a model or its threshold is missing")
                            continue
                        common = sorted(set(caught[0]) & set(caught[1]))
                        if len(common) < 30:
                            omitted.append(f"mode {mode}, rung {load}, judge {judge}, {f1} - {f2}: {len(common)} common photos "
                                           f"(cohort photos assigned {coverage[0][0]}; {coverage[1][0]}, of them scored "
                                           f"{coverage[0][1]}; {coverage[1][1]}, refused for capacity {coverage[0][2]}; "
                                           f"{coverage[1][2]})")
                            continue
                        diff = np.array([float(caught[0][p][0]) - float(caught[1][p][0]) for p in common])
                        devices = np.array([caught[0][p][1] for p in common])
                        low, high = bootstrap(lambda idx: float(diff[idx].mean()), devices, rounds=10000, seed=31)
                        row = dict(mode=mode, load=load, judge=judge, first=f1, second=f2, difference=float(diff.mean()),
                                   ci=[low, high], photos=len(common), devices=int(np.unique(devices).size),
                                   assigned=[c[0] for c in coverage], scored=[c[1] for c in coverage],
                                   capacity_refusals=[c[2] for c in coverage])
                        out.append(row)
                        # In percentage points, as the practical threshold in the header (AUD-021-DOC004).
                        lines.append(f"| {mode} | {load} | {judge} | {f1} - {f2} | {100 * row['difference']:+.2f} pp | "
                                     f"{100 * low:+.2f}..{100 * high:+.2f} pp | {row['photos']} | {row['devices']} | "
                                     f"{coverage[0][0]}; {coverage[1][0]} | {coverage[0][1]}; {coverage[1][1]} | "
                                     f"{coverage[0][2]}; {coverage[1][2]} |")
    if omitted:
        lines += ["", "Cells left out of the comparison:", ""] + [f"- {cell}" for cell in omitted]
        out.append(dict(omitted=omitted))
    return out, lines + [""]


def descriptive(run):
    """P_E (threshold tuned on the test itself) and AUC, and false alarms on clean test photos by size
    band and by source at the frozen threshold, for every judge at each confirmed rung."""
    out, lines = [], ["## Descriptive measures on the test", "",
                      "P_E here uses a threshold tuned on the test itself (labelled as such); it decides nothing.", "",
                      "| mode | rung | judge | P_E (tuned on the test) | AUC | false alarms by size band | false alarms by source | "
                      "half-B photos by size band (the threshold's support) |",
                      "|" + " --- |" * 8]
    for key, d in ((run.conf or {}).get("decisions") or {}).items():
        if not d.get("steps"):
            continue
        _, scope = key.split("|", 1)
        band = None if scope == "all bands" else scope
        winner = d["winner"]
        rungs = {v.rsplit("-", 1)[1]: v for v in run.families[winner]["rungs"]}
        for step in d["steps"]:
            for judge, j in step["judges"].items():
                if not j.get("model"):
                    continue
                pool = run.pool(winner, judge)
                clean, stego = judge_scores(run, j["model"], rungs[str(step["load"])], pool, "test", band)
                t = b_threshold(run, j["model"], pool)
                if not clean or not stego or t is None:
                    continue
                pe, auc = pe_auc([s for s, _, _ in clean] + [s for s, _, _ in stego], [0] * len(clean) + [1] * len(stego))
                by_size, by_set = {}, {}
                for s, _, p in clean:
                    c = run.census[p]
                    for table, k in ((by_size, size_band(c.get("megapixels"))), (by_set, c.get("set", "?"))):
                        n, k_ = table.get(k, (0, 0))
                        table[k] = (n + 1, k_ + (s > t))
                fmt = lambda tab: "; ".join(f"{k} {a / n:.3f} ({n})" for k, (n, a) in sorted(tab.items()))  # noqa: E731
                # The calibration support of each size band: the half-B clean photos the threshold came from
                # (AUD-020-DOC006).
                calibration = {}
                for p in b_clean_photos(run, j["model"]):
                    k = size_band(run.census[p].get("megapixels"))
                    calibration[k] = calibration.get(k, 0) + 1
                out.append(dict(key=key, load=step["load"], judge=judge, pe_tuned_on_test=pe, auc=auc,
                                fpr_by_size={k: a / n for k, (n, a) in by_size.items()},
                                fpr_by_source={k: a / n for k, (n, a) in by_set.items()},
                                b_photos_by_size=calibration))
                lines.append(f"| {key.split('|')[0]} | {step['load']} | {judge} | {pe:.4f} | {auc:.4f} | {fmt(by_size)} | "
                             f"{fmt(by_set)} | {'; '.join(f'{k} {n}' for k, n in sorted(calibration.items()))} |")
    return out, lines + [""]


def group_table(run):
    """The report groups fixed in advance (protocol section 5.3; report.group_members) for every judge at each
    rung of the confirmation, as `descriptive` walks it, within each decision's scope: per group E = TPR -
    FPR at the judge's threshold frozen on half B, TPR, FPR, the photos with both scores of those assigned,
    their physical devices and model keys, and the indicative mark (report.group_cells). The whole primary
    cohort leads, its E the admission's; its registered groups follow, then the processed and diagnostic
    photos outside it, which the confirmation scores and no decision reads (AUD-021-FUN011). Descriptive."""
    out, lines = [], ["## Report groups on the test (descriptive)", "",
                      "The groups fixed in advance (protocol section 5.3) for every judge at each rung of the confirmation: "
                      "E = TPR - FPR at the judge's threshold frozen on half B, on the photos with both a clean and a stego "
                      "score. The first row of a judge is the whole primary cohort, whose E the admission reads. Processed "
                      "and diagnostic photos are outside the primary cohort: scored with the confirmation, they decide "
                      "nothing. Model keys stand for a camera model, not a physical unit, and are not counted as physical "
                      f"devices (section 9.2). A group with fewer than {INDICATIVE_DEVICES} physical devices or "
                      f"{INDICATIVE_PHOTOS} photos is marked indicative (sections 5.3 and 9.3); a group without photos in "
                      "the scope is left out.", "",
                      "| mode | scope | rung | judge | group | E | TPR | FPR | photos with both scores / assigned | "
                      "physical devices | model keys | indicative |", "|" + " --- |" * 12]

    def number(x):
        return "-" if x is None else f"{x:.4f}"
    cohort = run.cohort.get("test", {})
    for key, d in ((run.conf or {}).get("decisions") or {}).items():
        if not d.get("steps"):
            continue
        mode, scope = key.split("|", 1)
        band = None if scope == "all bands" else scope
        photos = {p: r for p, r in {**cohort, **run.reported}.items() if band is None or r["band"] == band}
        members = {p: ((COHORT,) if p in cohort else ()) + run.report_groups.get(p, ()) for p in photos}
        rungs = {v.rsplit("-", 1)[1]: v for v in run.families[d["winner"]]["rungs"]}
        for step in d["steps"]:
            for judge, j in step["judges"].items():
                if not j.get("model"):
                    continue
                pool = run.pool(d["winner"], judge)
                t = b_threshold(run, j["model"], pool)
                if t is None:
                    continue
                clean, stego = judge_scores(run, j["model"], rungs[str(step["load"])], pool, "test", band, photos)
                pairs = {p: (c, s, device) for (c, device, p), (s, _, _) in zip(clean, stego, strict=True)}
                for cell in group_cells(members, pairs, t):
                    out.append(dict(key=key, load=step["load"], judge=judge, model=j["model"], threshold=float(t), **cell))
                    lines.append(f"| {mode} | {scope} | {step['load']} | {judge} | {cell['group']} | "
                                 f"{number(cell.get('excess'))} | {number(cell.get('tpr'))} | {number(cell.get('fpr'))} | "
                                 f"{cell['photos']} / {cell['assigned']} | {cell['physical_devices']} | {cell['model_keys']} | "
                                 f"{'indicative' if cell['indicative'] else ''} |")
    if not out:
        lines = lines[:2] + ["No rung of a confirmation was judged: no group to report."]
    return out, lines + [""]


def training(run):
    """What each judge was trained on, per finalist and rung, so that the report does not read as if all
    judges had the same training set: the networks' runs (results.json: the photos of the pairs the
    optimizer used up to the chosen checkpoint, the photos with training windows, the census assignment,
    the window pairs used and available, the clean negatives used; AUD-017-FUN005) and the ensembles of
    judges D and E (their records: photos trained on, photos the census's list assigned, window pairs,
    the stored features' precision)."""
    out, lines = [], ["## Training support of the judges", "",
                      "Judges B and C train on the common training list; judges D and E on the first photos of the same "
                      "list, as many as the column `assigned` says (10,000 by default from the common list unless the run was started "
                      "with another number). A photo the writer refused stays missing in every list. For the networks, "
                      "`photos trained on` counts the photos whose pairs the optimizer used up to the chosen checkpoint, "
                      "`usable` the photos with training windows and `window pairs` the pairs used of those available.", "",
                      "| finalist | load | judge | photos trained on | usable | assigned | window pairs | clean negatives | features |",
                      "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, fam in sorted(run.families.items()):
        for variant in fam["rungs"]:
            load = variant.rsplit("-", 1)[1]
            rows = []
            for head in ("B1", "B2", "C"):
                res = run.result(f"{head}-{name}-{load}")
                if res:
                    photos, pairs = res.get("photos") or {}, res.get("pairs") or {}
                    # A rung's run trains on the variant's whole training assignment (census and
                    # variants.json); a learning-curve run records its own list (assigned_photos).
                    assigned = res.get("assigned_photos")
                    if assigned is None and run.assigned is not None:
                        assigned = len(run.assigned.get((variant, "train"), ()))
                    rows.append(dict(judge=head, photos=photos.get("train"), usable=photos.get("usable"),
                                     assigned=assigned, pairs=pairs.get("train"),
                                     pairs_used=pairs.get("trained"), negatives=photos.get("negatives"), features=None))
            for judge in ("D", "E"):
                rec = load_json(os.path.join(run.work, "dctr", name, f"{judge}-{load}.json"))
                if rec:
                    rows.append(dict(judge=judge, photos=rec.get("photos"), usable=None, assigned=rec.get("assigned"),
                                     pairs=rec.get("pairs"), pairs_used=None, negatives=None,
                                     features=rec.get("precision")))
            for r in rows:
                out.append(dict(r, finalist=name, load=load))
                cells = [r[k] if r[k] is not None else "-" for k in ("photos", "usable", "assigned", "pairs", "negatives")]
                if r["pairs_used"] is not None:
                    cells[3] = f"{r['pairs_used']} of {cells[3]}"
                lines.append(f"| {name} | {load} | {r['judge']} | {' | '.join(map(str, cells))} | {r['features'] or '-'} |")
    return out, lines + [""]


def bound_diagnostic(work, name, source):
    record = load_json(os.path.join(work, name + ".json"))
    if not isinstance(record, dict) or record.get("source") != source:
        return None, None
    markdown = os.path.join(work, name + ".md")
    if not os.path.isfile(markdown):
        return None, None
    with open(markdown, "rb") as stream:
        raw = stream.read()
    if hashlib.sha256(raw).hexdigest() != record.get("markdown_sha256"):
        return None, None
    return raw.decode(), record


def side_results(run):
    """The null tests, learning curve, coverage, power, secondary and targeted tests and the external
    control, in the Markdown and, as recorded, in the JSON."""
    out = dict(null_net={}, curve=None, secondary={}, targeted=None, control=None, reference={})
    lines = ["## Null tests, learning curve, coverage and power", ""]
    for name in sorted(os.listdir(run.work)):
        if name.startswith("null-net-") and name.endswith(".json"):
            n = load_json(os.path.join(run.work, name))
            out["null_net"][n["family"]] = n
            if n.get("folded_B") is None:  # a failed test without a measurement (null_net.py)
                lines.append(f"- Null test, network ({n['family']}): FAILS, {n.get('reason')}")
                continue
            lines.append(f"- Null test, network ({n['family']}): folded P_E on half B {n['folded_B']:.3f} "
                         f"[{n['folded_B_95'][0]:.3f}, {n['folded_B_95'][1]:.3f}], AUC {n['auc_B']:.3f}, "
                         f"{n['pairs_B']} pairs, {n['devices_B']} devices: {'passes' if n['passes'] else 'FAILS'}")
    curve = out["curve"] = load_json(os.path.join(run.work, "curve.json"))
    if curve:
        lines.append(f"- Learning curve (windows, diagnostic): {json.dumps({k: v for k, v in curve.items() if not isinstance(v, (list, dict))})}")
    dev = run.dev or {}
    if dev:
        lines.append(f"- Learning-curve margin on whole photos (admission): {json.dumps(dev.get('margin'))}")
        cv = dev.get("coverage", {})
        lines.append(f"- Coverage of the upper bound (double bootstrap): widening factor {cv.get('factor')}; cells "
                     + ", ".join(f"{c['family']} {c['judge']} {c['load']} {c['coverage']:.3f}" for c in cv.get("cells", [])))
        for name, fam in (dev.get("families") or {}).items():
            p = fam.get("power") or {}
            lines.append(f"- Power, {name} at {p.get('load')}: worst projected half-width {p.get('worst_projected')} "
                         f"(target {p.get('target')}): {'reached' if p.get('reached') else 'not reached'}")
    if run.dev:
        from seal import digest_of

        dev_source = digest_of(os.path.join(run.work, "admit-dev.json"))
        diagnostics = [("A", "secondary-A", dev_source)]
        if run.conf:
            diagnostics.append(("test", "secondary-test", run.conf_seal))
        for part, name, source in diagnostics:
            rendered, data = bound_diagnostic(run.work, name, source)
            if rendered is not None:
                lines += ["", rendered.replace("# Secondary", "## Secondary", 1)]
                out["secondary"][part] = data["rows"]
        if run.conf:
            rendered, data = bound_diagnostic(run.work, "targeted/summary", run.conf_seal)
            if rendered is not None:
                lines += ["", "## Targeted tests (training-free)", "", rendered]
                out["targeted"] = data["result"]
    for stage in ("dev",):  # standard J-UNIWARD against the finalists (protocol 3.9)
        f = os.path.join(run.work, f"reference-{stage}.md")
        if os.path.exists(f):
            lines += ["", read_text(f).replace("# Standard", "## Standard", 1)]
            out["reference"][stage] = load_json(f[:-3] + ".json")
    out["control"] = load_json(os.path.join(run.work, "runs", "control.json"))
    control = os.path.join(run.work, "runs", "control.md")
    if os.path.exists(control):
        lines += ["", read_text(control).replace("# Control", "## Control", 1)]
    return out, lines + [""]


def eligibility_section(run):
    """The census's eligibility and exclusions (AUD-021-DOC001): parts.eligibility over every census row."""
    from parts import eligibility

    table = eligibility(list(run.census.values()))
    lines = ["## Eligibility and exclusions (census)", "",
             "| reason | photos | devices | sets | parts of their devices |", "| --- | --- | --- | --- | --- |"]
    for reason, e in table["exclusions"].items():
        lines.append(f"| {reason} | {e['photos']} | {e['devices']} | "
                     f"{'; '.join(f'{k} {n}' for k, n in sorted(e['sets'].items()))} | "
                     f"{'; '.join(f'{k} {n}' for k, n in sorted(e['parts'].items()))} |")
    groups = table["quarantine_groups"]
    lines += ["", f"Scene quarantine: {sum(g['photos'] for g in groups)} photos in {len(groups)} groups"
              + (" (photos, devices, parts: " + "; ".join(f"{g['photos']}, {g['devices']}, "
                                                          + ", ".join(f"{k} {n}" for k, n in sorted(g['parts'].items()))
                                                          for g in groups) + ")" if groups else "") + ".", "",
              "| part | quality band | group | photos | physical units | model keys |", "| --- | --- | --- | --- | --- | --- |"]
    for c in table["eligible"]:
        lines.append(f"| {c['part']} | {c['band']} | {c['group']} | {c['photos']} | {c['physical_units']} | {c['model_keys']} |")
    return table, lines + [""]


def volume(run):
    """Photos, devices, megapixels and 512 x 512 windows of the full grid per part (primary cohort)."""
    def windows(n):
        return 0 if n < SIDE else len(range(0, n - SIDE + 1, SIDE)) + ((n - SIDE) % SIDE != 0)
    parts = {}
    train = {r["path"] for r in run.stego if r.get("status") == "ok" and run.census.get(r["path"], {}).get("part") == "train"}
    for path, r in run.census.items():
        part = r["part"]
        if (part == "train" and path not in train) or (part != "train" and path not in run.cohort.get(part, {})):
            continue
        if (r.get("group") or "primary") != "primary" or part not in ("train", "A", "B", "test"):
            continue
        p = parts.setdefault(part, dict(photos=0, devices=set(), megapixels=0.0, windows=0))
        p["photos"] += 1
        p["devices"].add(r["device"])
        p["megapixels"] += float(r.get("megapixels") or 0)
        if r.get("width") and r.get("height"):
            p["windows"] += windows(int(r["height"]) // 8) * windows(int(r["width"]) // 8)
    # Scenes: groups of near-identical photos (scenes.py) count once; a photo outside every group is a
    # scene of its own (AUD-021-DOC002).
    scene_of = {}
    scenes_path = os.path.join(run.work, "scenes.json")
    if os.path.isfile(scenes_path):
        for i, group in enumerate(read_json(scenes_path).get("groups") or []):
            for path in group:
                scene_of[path] = i
    counted = {part: set() for part in parts}
    for path, r in run.census.items():
        if r["part"] in counted and (path in run.cohort.get(r["part"], {}) or (r["part"] == "train" and path in train)):
            if (r.get("group") or "primary") == "primary":
                counted[r["part"]].add(scene_of.get(path, path))
    for part, p in parts.items():
        p["scenes"] = len(counted[part])
    lines = ["## Data volume (for the comparison with published sets in the paper)", "",
             "| part | photos | devices | scenes | megapixels | 512 x 512 windows (full grid) |", "| --- | --- | --- | --- | --- | --- |"]
    for part, p in parts.items():
        lines.append(f"| {part} | {p['photos']} | {len(p['devices'])} | {p['scenes']} | {p['megapixels']:.0f} | {p['windows']} |")
    lines += ["", "Published sets, as the protocol cites them (section 9.3): " + "; ".join(PUBLISHED_SETS) + ". "
              "Windows of one photo are dependent and the scenes are fewer than in sets of millions of small "
              "images; the paper gives the pixels, devices and scene diversity of each set from its source.", ""]
    return {k: dict(v, devices=len(v["devices"])) for k, v in parts.items()}, lines


def decision_reason(decision):
    """A coded reason for a confirmation decision, so that a public summary says why nothing was admitted
    (AUD-020-FUN016): admitted; no-proposal (nothing proposed on development); null-test-fails (Mode 2 is not
    confirmed); power-not-reached (inconclusive); first-rung-fails; first-rung-inconclusive; or not-admitted."""
    if decision.get("admitted") is not None:
        return "admitted"
    if decision.get("winner") is None:
        return "no-proposal"
    if isinstance(decision.get("null_test"), dict) and not decision["null_test"].get("passes"):
        return "null-test-fails"
    if isinstance(decision.get("power"), dict) and not decision["power"].get("reached"):
        return "power-not-reached"
    first = (decision.get("steps") or [{}])[0].get("status")
    return {"fail": "first-rung-fails", "inconclusive": "first-rung-inconclusive"}.get(first, "not-admitted")


def public_summary(work, out, expected_package, expected_seal):
    """Publish the numerical confirmation outcomes without any per-file or host records."""
    index = require_report_archive(work, {"confirm"}, expected_package, expected_seal)
    from seal import digest_of, empty_plan

    decision_path = os.path.join(work, "admit-confirm.json")
    expected = next((row["sha256"] for row in index["artifacts"] if row["path"] == "admit-confirm.json"), None)
    with open(decision_path, "rb") as handle:
        raw = handle.read()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("the confirmation decision differs from the verified archive")
    result = json.loads(raw)
    if not index.get("seal") or result.get("seal") != index["seal"] or digest_of(os.path.join(work, "dev-seal.json")) != index["seal"]:
        raise ValueError("the confirmation decision does not match the verified seal")
    if result.get("rehearsal_relaxed"):
        raise ValueError("a rehearsal has no scientific confirmation to publish")
    decisions = {}
    for key, value in result["decisions"].items():
        decisions[key] = {k: value[k] for k in ("winner", "alpha", "proposed", "admitted", "note") if k in value}
        decisions[key]["steps"] = [{k: step[k] for k in ("load", "status") if k in step} for step in value.get("steps", ())]
        decisions[key]["reason"] = decision_reason(value)
    with open(out, "x") as handle:
        json.dump(dict(estimand="Matched JPEG pairs from the declared study population",
                       nothing_to_confirm=bool(result.get("nothing_to_confirm")),
                       reasons=empty_plan(read_json(os.path.join(work, "admit-dev.json"))) if result.get("nothing_to_confirm") else [],
                       decisions=decisions), handle, indent=2, allow_nan=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True, help="the downloaded work folder (results-full or results-confirm)")
    ap.add_argument("--public-summary", metavar="FILE", help="write only aggregate decisions from a verified archive")
    ap.add_argument("--local-preview", action="store_true", help="label a local unverified report as a preview")
    ap.add_argument("--expected-package", default=os.environ.get("EXPECTED_PACK_IDENTITY", ""),
                    help="the PACK-IDENTITY recorded at deployment (default: EXPECTED_PACK_IDENTITY)")
    ap.add_argument("--expected-seal", default=os.environ.get("EXPECTED_DEV_SEAL", ""),
                    help="the development seal SHA-256 recorded at sealing, for a confirmation (default: EXPECTED_DEV_SEAL)")
    a = ap.parse_args()
    if a.public_summary:
        public_summary(a.work, a.public_summary, a.expected_package, a.expected_seal)
        return
    if not a.local_preview:
        scopes = {"confirm"} if os.path.isfile(os.path.join(a.work, "admit-confirm.json")) else {"full", "confirm"}
        require_report_archive(a.work, scopes, a.expected_package, a.expected_seal)
    run = Run(a.work)
    if not run.dev:
        sys.exit("no admit-dev.json in this folder: the GPU stage has not finished")
    res, lines = {}, ["# Steganography detectability run: report", ""]
    res["local_preview"] = a.local_preview
    if a.local_preview:
        lines += ["**LOCAL PREVIEW. Archive completeness and integrity have not been verified.**", ""]
    res["rehearsal_relaxed"] = bool(run.dev.get("rehearsal_relaxed") or (run.conf or {}).get("rehearsal_relaxed"))
    if res["rehearsal_relaxed"]:
        lines += ["**REHEARSAL OUTPUT: the admission thresholds were relaxed (REHEARSAL_ADMIT_RELAXED=1). "
                  "Nothing below is a result.**", ""]
    for name, fn in (("scope", scope), ("admission", admission), ("denominators", denominators), ("comparisons", comparisons),
                     ("descriptive", descriptive), ("report_groups", group_table)):
        res[name], part = fn(run)
        lines += part
    res["training"], part = training(run)
    lines += part
    res["side"], part = side_results(run)
    lines += part
    res["volume"], part = volume(run)
    lines += part
    res["eligibility"], part = eligibility_section(run)
    lines += part
    write_json(os.path.join(a.work, "final-report.json"), res, indent=1, default=str)
    write_text(os.path.join(a.work, "final-report.md"), "\n".join(lines) + "\n")
    print(f"final_report: {os.path.join(a.work, 'final-report.md')}")


if __name__ == "__main__":
    main()
