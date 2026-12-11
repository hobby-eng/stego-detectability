"""The shared report of evaluate.py (trained detectors) and targeted.py (training-free tests).

Rows are per photo and variant: path, variant ("original" for the clean photo), part ("A", "B" or
"test"), group (primary, edited, diagnostic), band, megapixels, device, seen_model, and one value per
measure (None where the measure does not apply: such rows are counted as unavailable and left out of
that measure). Protocol (EXPERIMENT-FOR-REVIEW, section 9):
- thresholds from the clean photos of half B only, at 1 % and 5 % false alarms; the 1 % point is
  primary point is inconclusive below 1,000 clean photos or 30 device groups; 5 % is descriptive;
- on the test: share caught at those thresholds and the actual false-alarm rate of the clean test
  photos; P_E (threshold tuned on the test itself, descriptive) and AUC, tie-correct; 95 % intervals
  by bootstrap over devices, all versions of an original together;
- against the whole pre-defined clean cohort of the group and against the stego photos' own
  originals ("matched");
- broken down by group, quality band, size band and whether the camera model was seen in training.
"""
import numpy as np

from base import bootstrap, pe_auc, threshold_at

FALSE_ALARMS = (0.01, 0.05)
MIN_B_PHOTOS, MIN_B_DEVICES = 1000, 30


def size_band(megapixels):
    mp = float(megapixels or 0)
    return "<8 MP" if mp < 8 else "8-16 MP" if mp < 16 else "16-30 MP" if mp < 30 else ">=30 MP"


def values(rows, measure):
    kept = [r for r in rows if r.get(measure) is not None]
    return kept, np.array([float(r[measure]) for r in kept])


def calibration(rows, measure):
    covers, scores = values([r for r in rows if r["part"] == "B" and r["variant"] == "original"], measure)
    devices = len({r["device"] for r in covers})
    enough = scores.size >= MIN_B_PHOTOS and devices >= MIN_B_DEVICES
    return dict(b_photos=int(scores.size), b_devices=devices, primary_false_alarm=0.01,
                primary_supported=bool(enough),
                thresholds={fa: float(threshold_at(scores, fa))
                            for fa in FALSE_ALARMS if scores.size and (fa != 0.01 or enough)})


def compare(covers, stego, measure, thresholds):
    """Caught share, false alarms, P_E and AUC of stego rows against cover rows, with intervals."""
    cov, cs = values(covers, measure)
    st, ss = values(stego, measure)
    out = dict(cover_photos=int(cs.size), stego_photos=int(ss.size),
               unavailable=len(covers) + len(stego) - int(cs.size) - int(ss.size))
    if not cs.size or not ss.size:
        return out
    scores = np.concatenate([cs, ss])
    labels = np.concatenate([np.zeros(cs.size), np.ones(ss.size)])
    groups = np.array([r["device"] for r in cov] + [r["device"] for r in st])
    out["pe"], out["auc"] = pe_auc(scores, labels)
    out["pe_95"] = bootstrap(lambda i: pe_auc(scores[i], labels[i])[0], groups)
    out["auc_95"] = bootstrap(lambda i: pe_auc(scores[i], labels[i])[1], groups)
    stego_devices = np.array([r["device"] for r in st])
    cover_devices = np.array([r["device"] for r in cov])
    for fa, t in thresholds.items():
        out[f"caught_at_{fa}"] = float((ss > t).mean())
        out[f"caught_at_{fa}_95"] = bootstrap(lambda i: float((ss[i] > t).mean()), stego_devices)
        out[f"false_alarms_at_{fa}"] = float((cs > t).mean())
        out[f"false_alarms_at_{fa}_95"] = bootstrap(lambda i: float((cs[i] > t).mean()), cover_devices)
    return out


def summarize(rows, measures, primary_group="primary", on="test"):
    """Per measure: calibration on B, then per variant the comparison on part `on` (the test, opened
    once; or "A" for development) overall (primary group), against matched originals, and by group,
    band, size and seen/unseen model."""
    test = [r for r in rows if r["part"] == on]
    variants = sorted({r["variant"] for r in test if r["variant"] != "original"})
    out = {}
    for m in measures:
        cal = calibration(rows, m)
        th = cal["thresholds"]
        entry = dict(calibration=cal, variants={})
        covers = [r for r in test if r["variant"] == "original"]
        cover_paths = {r["path"] for r in covers}
        for v in variants:
            stego = [r for r in test if r["variant"] == v]
            main = [r for r in stego if r["group"] == primary_group]
            own = {r["path"] for r in main}
            main = [r for r in main if r["path"] in cover_paths]
            primary = [r for r in covers if r["group"] == primary_group]
            res = compare(primary, [r for r in stego if r["group"] == primary_group], m, th)
            res["matched"] = compare([r for r in primary if r["path"] in own], main, m, th)
            for key, fn in (("group", lambda r: r["group"]), ("band", lambda r: r["band"]),
                            ("size", lambda r: size_band(r["megapixels"])),
                            ("model", lambda r: "seen model" if r.get("seen_model") else "unseen model")):
                res[f"by_{key}"] = {}
                for k in sorted({fn(r) for r in stego}):
                    pool = [r for r in stego if fn(r) == k]
                    own = {r["path"] for r in pool}
                    clean = [r for r in covers if fn(r) == k and r["path"] in own]
                    paired = {r["path"] for r in clean}
                    res[f"by_{key}"][k] = compare(clean, [r for r in pool if r["path"] in paired], m, th)
            entry["variants"][v] = res
        # Actual false alarms of the clean test photos by size band and source set.
        entry["clean_false_alarms"] = clean_false_alarms(covers, m, th)
        out[m] = entry
    return out


def clean_false_alarms(covers, measure, thresholds):
    """Actual false-alarm rate of the clean test photos at the B thresholds, by size band and set."""
    res = {}
    for key, fn in (("size", lambda r: size_band(r["megapixels"])), ("set", lambda r: r.get("set", "?"))):
        res[key] = {}
        for k in sorted({fn(r) for r in covers}):
            cov, cs = values([r for r in covers if fn(r) == k], measure)
            if not cs.size:
                continue
            res[key][k] = dict(photos=int(cs.size), devices=len({r["device"] for r in cov}),
                               **{f"false_alarms_at_{fa}": float((cs > t).mean()) for fa, t in thresholds.items()})
    return res


def choose_pool(rows, pools, variants, fa=0.01):
    """The pooling chosen on half A (protocol section 9.2): the highest mean share of stego caught at
    1 % false alarms, the threshold set on A's clean photos, over `variants` (the loads 0.05 and 0.1);
    ties go to the lower mean P_E. A choice by P_E alone could prefer a pooling that catches less at
    1 %. Returns (pool, {pool: {caught, pe, false_alarm}})."""
    a = [r for r in rows if r["part"] == "A"]
    covers = [r for r in a if r["variant"] == "original"]
    scores = {}
    for p in pools:
        _, all_cs = values(covers, p)
        if not all_cs.size:
            continue
        t = threshold_at(all_cs, fa)
        caught, pes = [], []
        for v in variants:
            stego = [r for r in a if r["variant"] == v]
            own = {r["path"] for r in stego}
            _, cs = values([r for r in covers if r["path"] in own], p)
            _, ss = values(stego, p)
            if ss.size:
                caught.append(float((ss > t).mean()))
            if cs.size and ss.size:
                pes.append(pe_auc(np.concatenate([cs, ss]), np.concatenate([np.zeros(cs.size), np.ones(ss.size)]))[0])
        if caught:
            scores[p] = dict(caught=float(np.mean(caught)), pe=float(np.mean(pes)) if pes else 0.5, false_alarm=fa)
    if not scores:
        return pools[0], scores
    return max(scores, key=lambda p: (scores[p]["caught"], -scores[p]["pe"])), scores


def denominators(stego_records, scored_rows):
    """Per variant: records by status (stego.jsonl) and photos scored on the test."""
    out = {}
    for r in stego_records:
        d = out.setdefault(r["variant"], {})
        d[r.get("status", "?")] = d.get(r.get("status", "?"), 0) + 1
    for r in scored_rows:
        if r["part"] == "test" and r["variant"] != "original":
            d = out.setdefault(r["variant"], {})
            d["scored"] = d.get("scored", 0) + 1
    return out


def fmt(ci):
    return f"{ci[0]:.3f}–{ci[1]:.3f}"


def markdown(summary, measures, primary=None):
    lines = []
    for m in measures:
        e = summary[m]
        cal = e["calibration"]
        fa = cal["primary_false_alarm"]
        lines += [f"## {m}" + (" (primary pooling)" if m == primary else ""), "",
                  f"Thresholds from half B: {cal['b_photos']} clean photos, {cal['b_devices']} device groups; "
                  f"primary point {fa:.0%} false alarms "
                  + ("(supported)." if cal["primary_supported"] else "(insufficient calibration)."), "",
                  f"| variant | caught at {fa:.0%} (95 %) | false alarms on evaluation set | P_E (evaluation-tuned) | AUC | stego / clean | unavailable |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        for v, r in sorted(e["variants"].items()):
            if "pe" in r and f"caught_at_{fa}" not in r:
                lines.append(f"| {v} | no calibration in B | – | {r['pe']:.3f} ({fmt(r['pe_95'])}) | {r['auc']:.3f} | "
                             f"{r['stego_photos']} / {r['cover_photos']} | {r['unavailable']} |")
                continue
            if "pe" not in r:
                lines.append(f"| {v} | – | – | – | – | {r['stego_photos']} / {r['cover_photos']} | {r['unavailable']} |")
                continue
            lines.append(f"| {v} | {r[f'caught_at_{fa}']:.3f} ({fmt(r[f'caught_at_{fa}_95'])}) | "
                         f"{r[f'false_alarms_at_{fa}']:.3f} | {r['pe']:.3f} ({fmt(r['pe_95'])}) | {r['auc']:.3f} | "
                         f"{r['stego_photos']} / {r['cover_photos']} | {r['unavailable']} |")
        lines.append("")
    return "\n".join(lines) + "\n"
