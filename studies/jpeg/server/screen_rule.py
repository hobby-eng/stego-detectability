"""The screening's finalist rule (protocol section 4.4) on the rows of a screening summary, in plain Python:
screen.py applies it when it writes the summary, and main_variants.py applies it again to every summary a
declaration names, so that a summary is a decision only when its finalists follow from its own rows
(AUD-020-API002). No other module of the study keeps a copy of this rule."""
import copy

# Decision values are shares of photo counts, compared at this resolution so that floating-point rounding
# never decides a boundary or a place (protocol amendments of 18 December 2026). base.py takes both names
# from here, since this module runs without numpy (AUD-020-FUN005, AUD-020-FUN006).
RESOLUTION = 1e-12


def at_resolution(value):
    """A share, or a difference of shares, as a decision reads it: rounded to the resolution, so that the
    rounding error of a sum or a subtraction never decides a comparison (AUD-021-FUN004)."""
    return round(float(value), 12)


TIE_PP = 0.01  # finalists less than 1 pp of P_E apart are ordered by the count shift
# Two values that differ by 1 pp up to the resolution differ by exactly 1 pp, which is no tie (AUD-020-FUN006).
TIE_TOLERANCE = RESOLUTION
RANKING_FIELDS = ("mode1_ranking", "mode1_finalists", "jmipod_next", "mode1_jmipod_ranking",
                  "mode1_third_finalist", "mode2_ranking", "mode2_finalist")


def places_of(values):
    """1-based places by ascending value; equal values get the mean of the places they span."""
    ordered = sorted(values, key=lambda k: values[k])
    out, i = {}, 0
    while i < len(ordered):
        j = i
        while j + 1 < len(ordered) and values[ordered[j + 1]] == values[ordered[i]]:
            j += 1
        for k in ordered[i:j + 1]:
            out[k] = (i + j) / 2 + 1
        i = j + 1
    return out


def mean(values):
    return sum(values) / len(values)


def finalists(rows, candidates, cnn=None):
    """Section 4.4. With the convolutional ranking `cnn` ({variant name: {"caught5": ...}} at load
    0.05): every candidate gets a place by mean DCTR P_E at loads 0.05 and 0.1 (higher is better) and
    a place by the share the network caught at 0.05 (lower is better); the smallest sum of places wins,
    an equal sum goes to the smaller class-spread count shift. Without it: the best by mean P_E, and
    among candidates less than 1 pp below the best the smaller shift. Means and shares are taken at the
    resolution, so that equal means share a place whatever order their terms were added in."""
    score = {}
    for profile in candidates:
        cells = [r for r in rows if r["profile"] == profile and r["load"] in (0.05, 0.1) and r.get("map")]
        if len(cells) == 2:
            score[profile] = (at_resolution(mean([c["map"]["pe"] for c in cells])),
                              at_resolution(mean([c["shift_rms"] for c in cells])))
    if cnn is not None:
        caught = {}
        for profile in score:
            names = [r["name"] for r in rows if r["profile"] == profile and r["load"] == 0.05]
            if names and names[0] in cnn:
                caught[profile] = at_resolution(cnn[names[0]]["caught5"])
        if caught.keys() != score.keys():
            raise ValueError(f"missing CNN scores for {sorted(score.keys() - caught.keys())}")
        # Equal values share a place so neither input order nor name decides.
        pe_place = places_of({p: -score[p][0] for p in score})
        cnn_place = places_of(caught)
        places = {p: pe_place[p] + cnn_place[p] for p in score}
        order = sorted(score, key=lambda p: (places[p], score[p][1], p))
        return [dict(profile=p, pe=score[p][0], shift_rms=score[p][1], cnn_caught5=caught.get(p),
                     places=places[p]) for p in order]
    chosen, left = [], dict(score)
    while left:
        top = max(v[0] for v in left.values())
        near = [p for p, v in left.items() if top - v[0] < TIE_PP - TIE_TOLERANCE]
        best = min(near, key=lambda p: left[p][1])
        chosen.append(dict(profile=best, pe=left[best][0], shift_rms=left[best][1]))
        del left[best]
    return chosen


def followup_profiles(mode1_finalists):
    """The J-MiPOD follow-up's profiles: the Mode 1 finalists' base profiles (a σ variant's base: σ is
    J-UNIWARD's own constant, protocol 3.9), in order, each once."""
    return list(dict.fromkeys(",".join(x for x in p.split(",") if not x.startswith("sigma=")) for p in mode1_finalists))


def rank(summary, cnn):
    """The finalist rule of section 4.4 on the summary's rows, with the network ranking `cnn` when
    given (the rank-sum rule), else by DCTR alone; fills the summary's ranking fields."""
    # The STC parameter sweep's variants share their profile with the screening variant they vary;
    # stc_sweep.py compares them, the finalist rule never sees them.
    out = [r for r in summary["rows"] if not r.get("sweep_of")]
    summary["cnn_ranking"] = bool(cnn)
    mode1 = sorted({r["profile"] for r in out if r["mode"] == 1 and r["model"] == "juniward"
                    and (r["profile"].split(",")[0] not in ("keep2", "full") or r.get("sigma_of") == "full")})
    ranked1 = finalists([r for r in out if r["model"] == "juniward"], mode1, cnn)
    summary["mode1_ranking"] = ranked1
    summary["mode1_finalists"] = [c["profile"] for c in ranked1[:2]]
    jmipod = followup_profiles(summary["mode1_finalists"])
    summary["jmipod_next"] = ("python3 -I screen_variants.py --model jmipod --mode1 \""
                              + ";".join(jmipod) + "\" > screen-jmipod.json") if ranked1 else None
    jm = [r for r in out if r["model"] == "jmipod" and r["mode"] == 1]
    summary["mode1_jmipod_ranking"] = finalists(jm, sorted({r["profile"] for r in jm}))
    summary["mode1_third_finalist"] = (f"jmipod {summary['mode1_jmipod_ranking'][0]['profile']}"
                                       if summary["mode1_jmipod_ranking"] else None)
    ju = [r for r in out if r["model"] == "juniward"]
    mode2 = sorted({r["profile"] for r in ju if r["mode"] == 2})
    ranked2 = finalists(ju, mode2)
    summary["mode2_ranking"] = ranked2
    summary["mode2_finalist"] = ranked2[0]["profile"] if ranked2 else None
    # The σ check (protocol 3.9): each base profile beside its σ variants, as measured; the ranking
    # above already treats a σ variant as a candidate like any other.
    sigma = []
    for r in out:
        base = r.get("sigma_of")
        if base:
            for e, row in ((r["sigma"], r), (-6, next((x for x in out if x["profile"] == base and x["load"] == r["load"]
                                                      and x["model"] == "juniward" and not x.get("sigma_of")), None))):
                if row and not any(s["profile"] == base and s["sigma"] == e and s["load"] == r["load"] for s in sigma):
                    sigma.append(dict(profile=base, sigma=e, load=r["load"], name=row["name"],
                                      pe=(row.get("map") or {}).get("pe"), pe_ci=(row.get("map") or {}).get("pe_ci"),
                                      cnn_caught5=(cnn or {}).get(row["name"], {}).get("caught5"),
                                      refused_share=row.get("refused_share"), changes=row.get("writer_changes_median")))
    summary["sigma_check"] = sorted(sigma, key=lambda s: (s["profile"], s["load"], s["sigma"]))


def ranking_problems(summary):
    """Why the summary's finalists do not follow from its rows under the rule, or []: the ranking is
    recomputed from the rows, with the network's recorded shares when the summary used the network (they
    were checked against the network's own ranking when screen.py wrote the summary)."""
    if not isinstance(summary.get("rows"), list) or not summary["rows"]:
        return ["the summary has no rows: it is not a summary written by screen.py"]
    cnn = None
    if summary.get("cnn_ranking"):
        cnn = {}
        for entry in summary.get("mode1_ranking") or []:
            names = [r["name"] for r in summary["rows"] if r.get("profile") == entry.get("profile") and r.get("load") == 0.05
                     and r.get("model") == "juniward" and not r.get("sweep_of")]
            if names:
                cnn[names[0]] = {"caught5": entry.get("cnn_caught5")}
    again = copy.deepcopy({k: v for k, v in summary.items() if k == "rows"})
    try:
        rank(again, cnn)
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        return [f"the rule cannot be applied to the summary's rows ({error!r})"]
    return [f"{field} differs from the rule applied to the summary's rows" for field in RANKING_FIELDS
            if summary.get(field) != again[field]]
