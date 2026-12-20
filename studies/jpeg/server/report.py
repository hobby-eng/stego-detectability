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
- broken down by group (the primary cohort and the processed and diagnostic photos outside it), and the
  primary cohort by quality band, size band and whether the camera model was seen in training.
The report groups fixed in advance (protocol section 5.3) are defined here, for every report:
group_members and group_cells.
"""
import numpy as np

from base import PRIMARY, REPORTED_GROUPS, bootstrap, part_of, pe_auc, threshold_at
from parts import device_kind

FALSE_ALARMS = (0.01, 0.05)
MIN_B_PHOTOS, MIN_B_DEVICES = 1000, 30
# The report groups fixed in advance, protocol section 5.3: "same phone model, another unit (CSAFE); a model
# never seen in training; processed; quality 99–100; progressive coding where present. The 215 ALASKA and 10
# Unsplash paths contribute diagnostic results outside the primary cohort. The number of physical devices per
# group is published; where it is small, the result is marked indicative." The other unit, the unseen model,
# quality 99-100 and progressive coding are parts of the primary test cohort; the processed and diagnostic
# photos are the reported ones outside it (base.reported_photos). The whole cohort leads every table (COHORT).
COHORT = "primary cohort"
ANOTHER_UNIT = "same phone model, another unit (CSAFE)"
UNSEEN_MODEL = "model never seen in training"
TOP_QUALITY = "quality 99-100"
PROGRESSIVE = "progressive coding"
PROCESSED = "processed"
DIAGNOSTIC = "diagnostic (ALASKA, Unsplash)"
REPORT_GROUPS = (ANOTHER_UNIT, UNSEEN_MODEL, TOP_QUALITY, PROGRESSIVE, PROCESSED, DIAGNOSTIC)
OUTSIDE_COHORT = dict(zip(REPORTED_GROUPS, (PROCESSED, DIAGNOSTIC), strict=True))  # by census group
TOP_BAND = "99-100"  # the census's highest quality band (census.band)
# Section 9.3: "Cells below about 10 devices or 100 photos are descriptive only": a group with fewer physical
# devices, or fewer photos with both scores, is marked indicative.
INDICATIVE_DEVICES, INDICATIVE_PHOTOS = 10, 100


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


def summarize(rows, measures, primary_group=PRIMARY, on="test"):
    """Per measure: calibration on B, then per variant the comparison on part `on` (the test, opened
    once; or "A" for development) overall (primary group), against matched originals, by group (every
    group: the processed and diagnostic photos the confirmation scores beside the cohort as well), and the
    primary group by band, size and seen/unseen model. The clean false alarms are the primary group's."""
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
                # Only the group breakdown shows the photos outside the primary cohort (AUD-021-FUN011).
                shown = stego if key == "group" else [r for r in stego if r["group"] == primary_group]
                for k in sorted({fn(r) for r in shown}):
                    pool = [r for r in shown if fn(r) == k]
                    own = {r["path"] for r in pool}
                    clean = [r for r in covers if fn(r) == k and r["path"] in own]
                    paired = {r["path"] for r in clean}
                    res[f"by_{key}"][k] = compare(clean, [r for r in pool if r["path"] in paired], m, th)
            entry["variants"][v] = res
        # Actual false alarms of the primary group's clean test photos by size band and source set.
        entry["clean_false_alarms"] = clean_false_alarms([r for r in covers if r["group"] == primary_group], m, th)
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


def camera(row):
    """The camera model of a photo: its EXIF make and model, as the census records them."""
    return row.get("make", ""), row.get("model", "")


def trained_models(rows):
    """The camera models seen in training: those of the photos of the census's training part, halves A and B
    left out. A photo whose camera is not among them is of a model never seen in training (the targeted tests'
    seen_model, the report group UNSEEN_MODEL)."""
    return {camera(r) for r in rows if part_of(r["split"], r["device"]) == "train"}


def coded_progressive(row):
    """Whether the census found progressive coding in a photo (its column "progressive")."""
    return str(row.get("progressive", "")).lower() in ("true", "1", "yes")


def group_members(rows):
    """The report groups of every test photo of a census, {path: (group, ...)} in the order of REPORT_GROUPS:
    a primary photo's registered groups (none, one or several), a processed or diagnostic photo's own group.
    Same model, another unit: a CSAFE unit of the test (units 9 and 10, census.CSAFE_TEST_UNITS) whose model
    has a unit in the training part; its device key csafe:MODEL_UNIT names both (census.device_of)."""
    trained = trained_models(rows)
    training_units = {r["device"].rsplit("_", 1)[0] for r in rows
                      if r["device"].startswith("csafe:") and part_of(r["split"], r["device"]) == "train"}
    out = {}
    for r in rows:
        if part_of(r["split"], r["device"]) != "test":
            continue
        group = r.get("group") or PRIMARY
        if group != PRIMARY:
            out[r["path"]] = (OUTSIDE_COHORT[group],) if group in OUTSIDE_COHORT else ()
            continue
        member = {ANOTHER_UNIT: r["device"].startswith("csafe:") and r["device"].rsplit("_", 1)[0] in training_units,
                  UNSEEN_MODEL: camera(r) not in trained,
                  TOP_QUALITY: r.get("band") == TOP_BAND, PROGRESSIVE: coded_progressive(r)}
        out[r["path"]] = tuple(g for g in REPORT_GROUPS if member.get(g))
    return out


def group_cells(members, pairs, threshold):
    """One judge's group table (protocol sections 5.3 and 9.3): per group with a photo in `members` ({path:
    groups}, COHORT among the groups of the cohort's photos), in the order COHORT, REPORT_GROUPS, the E =
    TPR - FPR at `threshold` (the judge's, frozen on half B: a score above it is flagged), TPR and FPR of
    the group's photos with both scores (`pairs`: {path: (clean score, stego score, device)}); those photos
    and the photos assigned; their physical devices and model keys (parts.device_kind); and whether the
    result is indicative: fewer than INDICATIVE_DEVICES physical devices or INDICATIVE_PHOTOS photos. A
    group without photos with both scores has no E, TPR or FPR."""
    out = []
    for group in (COHORT, *REPORT_GROUPS):
        assigned = [p for p, names in members.items() if group in names]
        if not assigned:
            continue
        scored = [pairs[p] for p in assigned if p in pairs]
        devices = {device for _, _, device in scored}
        physical = sum(device_kind(d) == "physical unit" for d in devices)
        cell = dict(group=group, assigned=len(assigned), photos=len(scored), physical_devices=physical,
                    model_keys=len(devices) - physical,
                    indicative=physical < INDICATIVE_DEVICES or len(scored) < INDICATIVE_PHOTOS)
        if scored:
            tpr = sum(bool(stego > threshold) for _, stego, _ in scored) / len(scored)
            fpr = sum(bool(clean > threshold) for clean, _, _ in scored) / len(scored)
            cell.update(excess=tpr - fpr, tpr=tpr, fpr=fpr)
        out.append(cell)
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
