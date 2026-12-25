"""Figures for the paper from a downloaded result folder (protocol 3.9, section 0): each a PNG, the CSV
of its plotted points and an index entry with the SHA-256 of its sources. ROC curves are exploratory;
admission uses only the fixed threshold from half B. A run first withdraws the stage's index
(index-STAGE.json) and writes the new one last, whole, so that an index is there only when every file it
names is of its run (AUD-023-BLD004); it replaces its own files by name and touches no other file in the
folder (AUD-023-FUN001).

  python3 -I figures.py --work RESULTS [--stage dev|confirm] [--out RESULTS/figures] \
      --expected-package PACK_IDENTITY [--expected-seal SEAL]
"""
import argparse
import csv
import os
import sys

import numpy as np

sys.path.append(os.path.dirname(os.path.abspath(__file__)))  # after the libraries: -I leaves the folder out, and a file planted here never shadows one (AUD-020-BLD001)
from final_report import Run, denominators, judge_scores  # noqa: E402
from logs import read_json, read_rows, write_json  # noqa: E402
from science_index import sha256  # noqa: E402

# One definition each: the 1 % false-alarm level and the tolerances (AUD-020-DOC004, AUD-022-API002).
from admit import FA, REGISTERED_TOLERANCE, REHEARSAL_TOLERANCE  # noqa: E402
JUDGES = ("B", "C", "D", "E")
GROUPS = ("quality", "device")  # the group tables, by-GROUP-STAGE.csv
# Categorical slots in fixed order (the validated reference palette, light mode); text in ink, not hue.
SLOTS = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948")
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"


class Out:
    def __init__(self, folder):
        self.folder = folder
        self.index = []
        os.makedirs(folder, exist_ok=True)

    def withdraw(self, *names):
        """Remove this program's own files of an earlier run, by their exact names."""
        for name in names:
            path = os.path.join(self.folder, name)
            if os.path.exists(path):
                os.remove(path)

    def digests(self, work):
        """Each entry's sources with their SHA-256, from the results or this folder; every file is read once,
        in blocks (AUD-023-ARC001)."""
        known = {}
        for name in sorted({s for entry in self.index for s in entry["sources"]}):
            path = next((p for p in (os.path.join(work, name), os.path.join(self.folder, name)) if os.path.exists(p)), None)
            if path is not None:
                known[name] = sha256(path)
        for entry in self.index:
            entry["sources"] = {s: known[s] for s in entry["sources"] if s in known}

    def save(self, name, header, rows, fig, sources, note=""):
        """name.csv (the drawn points), name.png and its index entry."""
        with open(os.path.join(self.folder, name + ".csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        if fig is not None:
            fig.savefig(os.path.join(self.folder, name + ".png"), dpi=200, bbox_inches="tight", facecolor="white")
            import matplotlib.pyplot as plt

            plt.close(fig)
        self.index.append(dict(name=name, csv=name + ".csv", png=name + ".png" if fig is not None else None,
                               sources=sorted(set(sources)), note=note))


def axes(title, xlabel, ylabel, width=6.4, height=4.2):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(width, height))
    ax.set_title(title, color=INK, fontsize=11, loc="left")
    ax.set_xlabel(xlabel, color=MUTED)
    ax.set_ylabel(ylabel, color=MUTED)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=MUTED)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    return fig, ax


def legend(ax, **kw):
    if ax.get_legend_handles_labels()[0]:
        ax.legend(frameon=False, labelcolor=INK, fontsize=8, **kw)


def steps(run, stage):
    """[(scope, family, load, variant, {judge: record})] of the stage's admission records; scope is "all"
    or the quality band a decision was made for on its own (AUD-009-FUN003)."""
    out = []
    if stage == "dev":
        scopes = [("all", (run.dev or {}).get("families") or {})]
        scopes += [(band, r.get("families") or {}) for band, r in ((run.dev or {}).get("band_results") or {}).items()]
        for scope, fams in scopes:
            for family, fam in fams.items():
                for r in fam.get("rungs", []):
                    out.append((scope, family, r["load"], r["variant"], r.get("judges") or {}))
    else:
        for key, d in ((run.conf or {}).get("decisions") or {}).items():
            band = key.split("|", 1)[1] if "|" in key else "all bands"
            scope = "all" if band == "all bands" else band
            for s in d.get("steps", []):
                out.append((scope, d["winner"], s["load"], f"{d['winner']}-{s['load']}", s.get("judges") or {}))
    return out


def tolerance_of(run):
    """The tolerance the development record was decided with: the registered one, or a rehearsal's for a
    relaxed record, never the reporting machine's rehearsal switch (AUD-022-API002)."""
    return REHEARSAL_TOLERANCE if (run.dev or {}).get("rehearsal_relaxed") else REGISTERED_TOLERANCE


def tag(scope):
    """The scope in a file name: nothing for all photos, the band otherwise."""
    return "" if scope == "all" else "-q" + scope.replace("<", "lt")


def roc(clean, stego):
    """(fpr, tpr) at every threshold, scores > t flagged, from (0, 0) up to (1, 1)."""
    c, s = np.asarray(clean, float), np.asarray(stego, float)
    ts = np.unique(np.concatenate([c, s]))[::-1]
    fpr = [float((c > t).mean()) for t in ts] + [1.0]
    tpr = [float((s > t).mean()) for t in ts] + [1.0]
    return fpr, tpr


def roc_figures(run, stage, part, out):
    by = {}
    for scope, family, load, variant, judges in steps(run, stage):
        for j, rec in judges.items():
            by.setdefault((scope, family, j), []).append((load, variant, rec))
    for (scope, family, j), items in sorted(by.items()):
        pool = run.pool(family, j)
        band = None if scope == "all" else scope
        fig, ax = axes(f"ROC, {family}, judge {j} ({'half A' if part == 'A' else 'test'}"
                       f"{'' if band is None else ', JPEG quality ' + band}, pooling {pool})",
                       "false-alarm rate (log)", "detection rate")
        rows, sources = [], []
        for slot, (load, variant, rec) in enumerate(sorted(items, key=lambda x: float(x[0]))):
            if not rec.get("model") or not pool:
                continue
            clean, stego = judge_scores(run, rec["model"], variant, pool, part, band)
            if not clean:
                continue
            sources.append(f"scores/{rec['model']}.jsonl")
            fpr, tpr = roc([c[0] for c in clean], [s[0] for s in stego])
            rows += [[scope, family, j, part, load, rec["model"], f, t] for f, t in zip(fpr, tpr)]
            ax.plot(np.maximum(fpr, 1e-4), tpr, color=SLOTS[slot % 8], linewidth=1.6,
                    label=f"load {load} ({len(clean)} pairs)")
        ax.set_xscale("log")
        ax.set_xlim(1e-3, 1)
        ax.set_ylim(0, 1.01)
        ax.axvline(FA, color=MUTED, linewidth=0.8, linestyle="--")
        ax.text(FA, 1.0, " 1 %", color=MUTED, fontsize=8, va="top")
        legend(ax, loc="lower right")
        out.save(f"roc-{family}-{j}-{part}{tag(scope)}", ["scope", "family", "judge", "part", "load", "model", "fpr", "tpr"], rows, fig,
                 sorted(set(sources) | {"admit-dev.json", "census.csv", "scenes.json"} | ({"admit-confirm.json"} if stage == "confirm" else set())),
                 "exploratory curve; the admission uses the fixed threshold from half B")


def excess_figures(run, stage, out):
    by = {}
    for scope, family, load, variant, judges in steps(run, stage):
        for j, rec in judges.items():
            by.setdefault((scope, family), []).append((j, float(load), rec))
    record = run.dev if stage == "dev" else run.conf
    factor = (record or {}).get("coverage", {}).get("factor") if stage == "dev" else (record or {}).get("coverage_factor")
    margin = (record or {}).get("margin")  # a record in development, a number in the confirmation
    margin = margin.get("margin") if isinstance(margin, dict) else margin
    shapes = {"pass": "o", "fail": "X"}
    for (scope, family), items in sorted(by.items()):
        fig, ax = axes(f"Detection excess at 1 % false alarms, {family} ({stage}"
                       f"{'' if scope == 'all' else ', JPEG quality ' + scope})", "load (bits per non-zero AC, log)",
                       "E = TPR - FPR; bar to the decision bound")
        rows = []
        for slot, j in enumerate(JUDGES):
            pts = sorted(((load, rec) for jj, load, rec in items if jj == j), key=lambda p: p[0])
            if not pts:
                continue
            shift = 1 + 0.02 * (slot - 1.5)  # the judges side by side at each load
            xs = [p[0] * shift for p in pts]
            ex = [p[1].get("excess") for p in pts]
            up = [p[1].get("bound") for p in pts]  # what admission compares with the tolerance
            ax.plot(xs, ex, color=SLOTS[slot], linewidth=1.2, label=f"judge {j}")
            for x, e, u, (load, rec) in zip(xs, ex, up, pts):
                if e is None:
                    continue
                if u is not None:
                    ax.plot([x, x], [e, u], color=SLOTS[slot], linewidth=2, alpha=0.5)
                ax.scatter([x], [e], color=SLOTS[slot], marker=shapes.get(rec.get("status"), "^"), s=36, zorder=3,
                           edgecolors="white", linewidths=1)
                rows.append([scope, family, stage, j, load, rec.get("model"), rec.get("tpr"), rec.get("fpr"), e,
                             rec.get("upper"), rec.get("roc_excess"), rec.get("roc_upper"), factor, margin, u,
                             rec.get("status"), rec.get("stego_photos"), rec.get("clean_photos"), rec.get("devices")])
        ax.set_xscale("log")
        loads = sorted({load for _, load, _ in items})
        ax.set_xticks(loads, [f"{x:g}" for x in loads])
        ax.minorticks_off()
        tolerance = tolerance_of(run)
        ax.axhline(tolerance, color=MUTED, linewidth=0.8, linestyle="--")
        ax.text(0.01, tolerance, f"tolerance {tolerance * 100:g} pp", color=MUTED, fontsize=8, va="bottom",
                transform=ax.get_yaxis_transform())
        for status, m in (("pass", "o"), ("fail", "X"), ("other status", "^")):
            ax.scatter([], [], color=MUTED, marker=m, s=30, label=status)
        legend(ax, loc="upper left", bbox_to_anchor=(1.02, 1))
        out.save(f"excess-{family}-{stage}{tag(scope)}",
                 ["scope", "family", "stage", "judge", "load", "model", "tpr", "fpr", "excess", "statistical_upper",
                  "roc_excess", "roc_upper", "coverage_factor", "learning_margin", "decision_bound", "status",
                  "stego_photos", "clean_photos", "devices"],
                 rows, fig, ["admit-dev.json" if stage == "dev" else "admit-confirm.json"],
                 "o pass, X fail, triangle another status. Bars run to the decision bound: the larger of the "
                 "fixed-threshold and ROC upper bounds, widened by the coverage factor, plus the learning margin "
                 f"(admit.decide); the dashed line is the {tolerance_of(run) * 100:g} pp tolerance")


def training_figures(run, out):
    chains = {}
    folder = os.path.join(run.work, "runs")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        res = run.result(name)
        if res.get("history"):
            chains.setdefault(name.rsplit("-", 1)[0], []).append((name, res))
    for chain, runs in sorted(chains.items()):
        for part, chunk in enumerate([runs[i:i + 8] for i in range(0, len(runs), 8)], 1):
            fig, ax = axes(f"Validation P_E per epoch, {chain}" + (f" ({part})" if len(runs) > 8 else ""),
                           "epoch", "P_E on the epoch-choice pairs (lower: better detector)")
            rows = []
            for slot, (name, res) in enumerate(chunk):
                h = res["history"]
                ax.plot([e["epoch"] for e in h], [e["val_pe"] for e in h], color=SLOTS[slot], linewidth=1.6,
                        marker="o", markersize=3, label=f"{name[len(chain) + 1:]} (best {res.get('best_epoch')})")
                rows += [[name, e["epoch"], e.get("loss"), e.get("val_pe"), e.get("val_auc"), e.get("val_tpr1"),
                          e.get("lr"), e.get("minutes"), e.get("peak_gb")] for e in h]
            ax.set_ylim(0, 0.55)
            from matplotlib.ticker import MaxNLocator

            ax.xaxis.set_major_locator(MaxNLocator(integer=True))
            legend(ax, loc="upper right")
            suffix = f"-{part}" if len(runs) > 8 else ""
            out.save(f"training-{chain}{suffix}", ["run", "epoch", "loss", "val_pe", "val_auc", "val_tpr1", "lr",
                                                   "minutes", "peak_gb"], rows, fig,
                     [f"runs/{name}/results.json" for name, _ in chunk],
                     "loss is the training loss; validation losses were not recorded")


def curve_figure(run, out):
    c = run.side_curve
    if not c or not c.get("caught_at_1pct"):
        return
    sizes = sorted(int(s) for s in c["caught_at_1pct"])
    ys = [c["caught_at_1pct"][str(s)] for s in sizes]
    fig, ax = axes(f"Learning curve, {c['family']}: caught at 1 % against training photos", "training photos (log 2)",
                   "share caught at 1 % false alarms (half A)")
    ax.plot(sizes, ys, color=SLOTS[0], linewidth=2, marker="o", markersize=6)
    ax.set_xscale("log", base=2)
    ax.set_xticks(sizes, [str(s) for s in sizes])
    ax.set_ylim(0, max(0.05, max(ys) * 1.2))
    ax.text(0.02, 0.95, f"gain per doubling {c.get('gain_per_doubling')}, 95 % {c.get('gain_95')}, margin {c.get('margin')}",
            transform=ax.transAxes, color=MUTED, fontsize=8, va="top")
    out.save(f"curve-{c['family']}", ["family", "training_photos", "caught_at_1pct"], [[c["family"], s, y] for s, y in zip(sizes, ys)],
             fig, ["curve.json"], "a heuristic margin; the windows of one photo are dependent")


def null_figures(run, out):
    for name in sorted(os.listdir(run.work)):
        if not (name.startswith("null-net-") and name.endswith(".json")):
            continue
        n = read_json(os.path.join(run.work, name))
        if n.get("pool") is None:  # a failed test without scores to draw (its reason is in the report)
            continue
        path = os.path.join(run.work, "scores", f"B1-{n['family']}-null.jsonl")
        if not os.path.exists(path):
            continue
        cohort = run.cohort.get("B", {})
        from admit import null_sources
        from logs import score_rows

        if n.get("sources") != null_sources(run.work, n["family"]):
            continue
        matched = set(n["paths_B"]) & cohort.keys()
        rows = [r for r in score_rows(path) if r.get("part") == "B" and r["path"] in matched
                and r["variant"] in (n["coin"], n["twin"])]
        fig, ax = axes(f"Null test, {n['family']}: decoy alone against decoy with hidden record (half B)",
                       f"network score ({n['pool']} pooling)", "photos")
        out_rows = []
        for slot, (variant, label) in enumerate(((n["coin"], "decoy alone"), (n["twin"], "decoy with hidden record"))):
            xs = [r[n["pool"]] for r in rows if r["variant"] == variant]
            out_rows += [[n["family"], variant, label, r["path"], r["device"], r[n["pool"]]] for r in rows if r["variant"] == variant]
            if xs:
                ax.hist(xs, bins=30, range=(0, 1), histtype="step", linewidth=1.8, color=SLOTS[slot], label=f"{label} ({len(xs)})")
        ax.text(0.02, 0.95, f"folded P_E {n['folded_B']:.3f}, 95 % [{n['folded_B_95'][0]:.3f}, {n['folded_B_95'][1]:.3f}]; "
                f"{'passes' if n['passes'] else 'FAILS'}", transform=ax.transAxes, color=MUTED, fontsize=8, va="top")
        legend(ax, loc="upper right")
        out.save(f"null-{n['family']}", ["family", "variant", "label", "path", "device", "score"], out_rows, fig,
                 [name, f"scores/B1-{n['family']}-null.jsonl"], "the tested distinction; formal deniability is a separate question")


def flow_figures(run, stage, out):
    table, _ = denominators(run)
    kinds = (("passed", "passed the checks"), ("invalid", "written, a check failed"), ("refused_capacity", "refused: capacity"),
             ("refused_format", "refused: format"), ("refused_coding", "refused: coding"),
             ("pre_save_readback_failed", "read-back failed before save"), ("errors", "writer error"), ("missing", "no record"))
    for part in sorted({k.split("|", 1)[1] for k in table}):
        names = sorted(k.split("|", 1)[0] for k in table if k.endswith("|" + part))
        rows = []
        for v in names:
            t = table[f"{v}|{part}"]
            rows.append([v, part, t["assigned"]] + [t["written"] - t["passed"] if k == "invalid" else t[k] for k, _ in kinds])
        fig, ax = axes(f"What happened to the assigned photos, part {part}", "photos", "", width=7.2,
                       height=max(2.5, 0.28 * len(names) + 1.2))
        left = np.zeros(len(names))
        for slot, (k, label) in enumerate(kinds):
            vals = np.array([r[3 + slot] or 0 for r in rows], float)
            ax.barh(names, vals, left=left, color=SLOTS[slot], edgecolor="white", linewidth=1, label=label, height=0.7)
            left += vals
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
        legend(ax, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3)
        out.save(f"flow-{part}-{stage}", ["variant", "part", "assigned"] + [k for k, _ in kinds], rows, fig,
                 ["census.csv", "variants.json", "stego.jsonl"], "assigned from the census and variants.json")


def reference_figure(run, stage, out):
    """Finalist minus standard J-UNIWARD (reference.py): E difference with its 95 % interval per judge and load."""
    if stage != "dev":
        return
    path = os.path.join(run.work, "reference-dev.json")
    if not os.path.exists(path):
        return
    rows = read_json(path)["comparisons"]
    cells = sorted({(r["load"], r["judge"]) for r in rows}, key=lambda c: (float(c[0]), c[1]))
    finalists = sorted({r["finalist"] for r in rows})
    fig, ax = axes(f"Finalists minus standard J-UNIWARD, E at 1 % false alarms ({stage})", "load, judge",
                   "difference of E (negative: caught less)", width=7.2)
    for slot, fam in enumerate(finalists):
        shift = (slot - (len(finalists) - 1) / 2) * 0.12
        for r in rows:
            if r["finalist"] == fam:
                x = cells.index((r["load"], r["judge"])) + shift
                ax.plot([x, x], r["interval95"], color=SLOTS[slot % 8], linewidth=2, alpha=0.6)
                ax.scatter([x], [r["difference"]], color=SLOTS[slot % 8], s=30, zorder=3, edgecolors="white", linewidths=1)
        ax.scatter([], [], color=SLOTS[slot % 8], s=30, label=fam)
    ax.axhline(0, color=MUTED, linewidth=0.8)
    ax.set_xticks(range(len(cells)), [f"{load}\n{j}" for load, j in cells])
    legend(ax, loc="upper left", bbox_to_anchor=(1.02, 1))
    out.save(f"reference-{stage}", ["finalist", "load", "judge", "e_finalist", "e_reference", "difference", "low95", "high95",
                                    "photos", "devices"],
             [[r["finalist"], r["load"], r["judge"], r["e_finalist"], r["e_reference"], r["difference"], *r["interval95"],
               r["photos"], r["devices"]] for r in rows], fig, [os.path.basename(path)], "secondary; decides nothing")


def group_tables(run, stage, part, out):
    """E per JPEG quality, an estimate marked "~" where the table is not the standard one (CSV and PNG at
    each family's last load), and per device (CSV), for every decision scope."""
    sources = {"admit-dev.json", "census.csv", "scenes.json"}
    if stage == "confirm":
        sources.add("admit-confirm.json")
    for scope, family, load, variant, judges in steps(run, stage):
        for j, rec in judges.items():
            pool, model = run.pool(family, j), rec.get("model")
            if not pool or not model or rec.get("threshold") is None:
                continue
            sources.add(f"scores/{model}.jsonl")
            clean, stego = judge_scores(run, model, variant, pool, part, None if scope == "all" else scope)
            for name in GROUPS:
                groups = {}
                for (score, device, path), flag in [(c, 0) for c in clean] + [(s, 1) for s in stego]:
                    c = run.census[path]
                    g = (c["quality"] if c.get("exact") == "True" else "~" + c["quality"]) if name == "quality" else device
                    groups.setdefault(g, ([], []))[flag].append(score > rec["threshold"])
                rows = [[scope, family, j, load, model, g, len(c), len(s), np.mean(s) if s else None, np.mean(c) if c else None,
                         (np.mean(s) - np.mean(c)) if c and s else None] for g, (c, s) in sorted(groups.items())]
                path = os.path.join(out.folder, f"by-{name}-{stage}.csv")
                new = not os.path.exists(path)
                with open(path, "a", newline="") as f:
                    w = csv.writer(f)
                    if new:
                        w.writerow(["scope", "family", "judge", "load", "model", name, "clean", "stego", "tpr", "fpr", "excess"])
                    w.writerows(rows)
    for name in GROUPS:
        path = os.path.join(out.folder, f"by-{name}-{stage}.csv")
        if os.path.exists(path):
            out.index.append(dict(name=f"by-{name}-{stage}", csv=os.path.basename(path), png=None,
                                  sources=sorted(sources),
                                  note="descriptive; small groups have wide uncertainty, the counts are in the table"))
    path = os.path.join(out.folder, f"by-quality-{stage}.csv")
    if not os.path.exists(path):
        return
    rows = read_rows(path)
    for scope, family in sorted({(r["scope"], r["family"]) for r in rows}):
        mine = [r for r in rows if r["scope"] == scope and r["family"] == family]
        last = max((r["load"] for r in mine), key=float)
        fig, ax = axes(f"E at 1 % false alarms by JPEG quality, {family}, load {last}"
                       f"{'' if scope == 'all' else ', band ' + scope}", "JPEG quality (standard tables only)", "E = TPR - FPR")
        plotted = []
        for slot, j in enumerate(JUDGES):
            # Only standard tables appear in the plot. The aggregate table also retains quality estimates.
            pts = sorted((int(r["quality"]), float(r["excess"]), int(r["stego"])) for r in mine
                         if r["load"] == last and r["judge"] == j and r["excess"] and not r["quality"].startswith("~"))
            if pts:
                plotted += [[scope, family, last, j, quality, excess, stego] for quality, excess, stego in pts]
                ax.plot([p[0] for p in pts], [p[1] for p in pts], color=SLOTS[slot], linewidth=1.4, marker="o",
                        markersize=4, label=f"judge {j}")
        ax.axhline(tolerance_of(run), color=MUTED, linewidth=0.8, linestyle="--")
        legend(ax, loc="upper left")
        out.save(f"quality-{family}-{stage}{tag(scope)}",
                 ["scope", "family", "load", "judge", "quality", "excess", "stego"], plotted, fig, sorted(sources),
                 f"standard JPEG tables; the table {os.path.basename(path)} also includes estimated qualities")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True, help="the downloaded result folder")
    ap.add_argument("--stage", choices=("dev", "confirm"), default="dev")
    ap.add_argument("--out", default="", help="default: WORK/figures")
    ap.add_argument("--local-preview", action="store_true", help="mark the output index as unverified")
    ap.add_argument("--expected-package", default=os.environ.get("EXPECTED_PACK_IDENTITY", ""),
                    help="the PACK-IDENTITY recorded at deployment (default: EXPECTED_PACK_IDENTITY)")
    ap.add_argument("--expected-seal", default=os.environ.get("EXPECTED_DEV_SEAL", ""),
                    help="the development seal SHA-256 recorded at sealing, for a confirmation (default: EXPECTED_DEV_SEAL)")
    a = ap.parse_args()
    if not a.local_preview:
        from science_index import require_report_archive

        require_report_archive(a.work, {"confirm"} if a.stage == "confirm" else {"full", "confirm"},
                               a.expected_package, a.expected_seal)
    run = Run(a.work)
    if a.stage == "confirm" and not run.conf:
        sys.exit("no admit-confirm.json for the current seal here")
    run.side_curve = read_json(os.path.join(a.work, "curve.json")) if os.path.exists(os.path.join(a.work, "curve.json")) else None
    out = Out(a.out or os.path.join(a.work, "figures"))
    # The index goes first; the group tables are appended to, so they start from none.
    out.withdraw(f"index-{a.stage}.json", *(f"by-{name}-{a.stage}.csv" for name in GROUPS))
    part = "A" if a.stage == "dev" else "test"
    roc_figures(run, a.stage, part, out)
    excess_figures(run, a.stage, out)
    group_tables(run, a.stage, part, out)
    reference_figure(run, a.stage, out)
    if a.stage == "dev":
        training_figures(run, out)
        curve_figure(run, out)
        null_figures(run, out)
    flow_figures(run, a.stage, out)
    out.digests(a.work)
    write_json(os.path.join(out.folder, f"index-{a.stage}.json"),
               dict(stage=a.stage, part=part, false_alarm=FA, tolerance=tolerance_of(run),
                    learning_margin=((run.dev or {}).get("margin") or {}).get("margin"), local_preview=a.local_preview,
                    rehearsal_relaxed=bool((run.dev or {}).get("rehearsal_relaxed")), figures=out.index), indent=1)
    print(f"figures: {len(out.index)} in {out.folder}")


if __name__ == "__main__":
    main()
