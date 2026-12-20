"""Apply decision-rule mutations to a scratch copy of studies/jpeg/server (AUD-021, audit-only).

Each mutation changes one registered rule of PROTOCOL.md sections 4.4, 5.3, 8.1, 8.4, 9.2 or 9.3 so
that the study would decide differently. A mutation whose code the later fixes moved lists two forms: the
text of the audited commit (4c1d0aa) and that of the later code; the form whose old text occurs exactly
once is applied. The script refuses to run when no form, or more than one, applies, so a mutation that
does not apply is reported instead of silently skipped.

  python -I mutate_decision_rule.py SERVER_COPY [ID ...]   (all mutations when no ID is given)
"""
import sys
from pathlib import Path

MUTATIONS = {
    # 9.3: L* moves one rung down when its bound is within 0.5 pp of the tolerance (overall scope; the
    # guard is dropped: the bound is compared with the tolerance itself).
    "M01-guard-overall": [("admit.py", "            if bound > TOLERANCE - GUARD:", "            if bound > TOLERANCE:"),
                          ("admit.py", "            if reaches(bound, TOLERANCE - GUARD):",
                           "            if reaches(bound, TOLERANCE):")],
    # 9.3: the same guard in a band decided on its own.
    "M02-guard-band": [("admit.py", 'for j in steps[last]["judges"].values()) > TOLERANCE - GUARD:',
                        'for j in steps[last]["judges"].values()) > TOLERANCE:'),
                       ("admit.py", 'for j in steps[last]["judges"].values()), TOLERANCE - GUARD):',
                        'for j in steps[last]["judges"].values()), TOLERANCE):')],
    # 9.3: compare the widened bound plus margin with 2 pp (tolerance moved to 3 pp).
    "M03-tolerance": [("admit.py", 'j["status"] = "fail" if j["bound"] > TOLERANCE else',
                       'j["status"] = "fail" if j["bound"] > TOLERANCE + 0.01 else'),
                      ("admit.py", 'j["status"] = "fail" if over(j["bound"], TOLERANCE) else',
                       'j["status"] = "fail" if over(j["bound"], TOLERANCE + 0.01) else')],
    # 9.3: m = 2 max(d, 0) while gains diminish (halved).
    "M04-margin-2d": ("admit.py", '            m, note = 2 * d, "gains diminish"\n',
                      '            m, note = d, "gains diminish"\n'),
    # 9.3: m = d (r + r^2) when gains do not diminish (replaced by 2d).
    "M05-margin-accelerating": ("admit.py", 'm, note = d * (r + r * r), "gains do not diminish"',
                                'm, note = 2 * d, "gains do not diminish"'),
    # 9.2: the (floor(0.01 n) + 1)-th largest clean B score (one more false alarm allowed).
    "M06-threshold-rank": ("base.py", "    above = int(math.floor(false_alarm * len(s) + 1e-9))\n",
                           "    above = min(len(s) - 1, int(math.floor(false_alarm * len(s) + 1e-9)) + 1)\n"),
    # 9.3: the exact bound at half the allocated alpha for TPR and for FPR.
    "M07-exact-bound-alpha": ("admit.py",
                              "return average_bound(caught, stego, alpha / 2) - average_bound(flagged, clean, alpha / 2, upper=False)",
                              "return average_bound(caught, stego, alpha) - average_bound(flagged, clean, alpha, upper=False)"),
    # 9.3: testing stops at the first failure or inconclusive result.
    "M08-stop-at-inconclusive": ("admit.py", '                if status != "pass":\n                    break\n',
                                 '                if status == "fail":\n                    break\n'),
    # 9.3: confirmation alpha 0.05 / (k + 1).
    "M09-band-alpha": ("admit.py", "alpha = 0.05 / (k + 1) if k else 0.05", "alpha = 0.05"),
    # 8.1: the finalist with the largest proposed L* wins (reversed).
    "M10-winner-largest": ("admit.py", '            key = (float(fam["proposed"]), -bound)\n',
                           '            key = (-float(fam["proposed"]), -bound)\n'),
    # 8.1: informative needs at least 50 % caught at 1 % false alarms.
    "M11-informative-50": ("admit.py", "informative=bool(tpr1 >= 0.5 and auc >= 0.75 and hi < 0.45)",
                           "informative=bool(tpr1 >= 0.1 and auc >= 0.75 and hi < 0.45)"),
    # 9.3: widen every bound where coverage is below 0.95.
    "M12-coverage-095": ("admit.py", '                if cell["coverage"] < 0.95:\n',
                         '                if cell["coverage"] < 0.5:\n'),
    # 9.3: the projected half-width must be at most 1 pp.
    "M13-power-target": ("admit.py", "worst <= POWER_TARGET)", "worst <= 1.0)"),
    # 9.3: the observed clean-test FPR must lie in the 0.5-2 % corridor.
    "M14-corridor": ("admit.py", "CORRIDOR = (0.005, 0.02)", "CORRIDOR = (0.0, 1.0)"),
    # 9.3 per-band rule: a separate band needs 1,000 test representatives and 30 device groups.
    "M15-band-eligibility": ("admit.py", "photos[b] >= BAND_PHOTOS and len(devices[b]) >= BAND_DEVICES",
                             "photos[b] >= 1 and len(devices[b]) >= 1"),
    # 9.2: the pooling with the largest share caught on A (reversed: the smallest).
    "M16-pooling-choice": ("admit.py", "            if best is None or key > best[0]:\n                best = (key, pool)\n",
                           "            if best is None or key < best[0]:\n                best = (key, pool)\n"),
    # 8.1: the strongest model on A among the rung and its neighbours (reversed: the weakest).
    "M17-model-choice": ("admit.py", "if c is not None and (best is None or c > best[0]):",
                         "if c is not None and (best is None or c < best[0]):"),
    # 9.3: report falls of E of more than 0.5 pp between adjacent rungs.
    "M18-monotonicity-report": ("admit.py", "e1 < e0 - 0.005", "e1 < e0 - 0.5"),
    # 9.3 bracket: the geometric mean between the last passing and the first non-passing rung
    # (main_variants.bracket, which admit.py imports).
    "M19-bracket-adds-nothing": [("admit.py", "    return first_bad - 1, subdivide(lo, hi)\n", "    return first_bad - 1, []\n"),
                                 ("main_variants.py", "    return first_bad - 1, subdivide(lo, hi)\n",
                                  "    return first_bad - 1, []\n")],
    # 4.4: the smallest sum of ranks wins (reversed; screen_rule.finalists, which screen.py imports).
    "M20-finalist-rank-sum": [("screen.py", "order = sorted(score, key=lambda p: (places[p], score[p][1], p))",
                               "order = sorted(score, key=lambda p: (-places[p], score[p][1], p))"),
                              ("screen_rule.py", "order = sorted(score, key=lambda p: (places[p], score[p][1], p))",
                               "order = sorted(score, key=lambda p: (-places[p], score[p][1], p))")],
    # 4.4: without the network, P_E less than 1 pp below the best is a tie broken by the smaller shift (5 pp instead).
    "M21-dctr-tie-window": [("screen.py", "near = [p for p, v in left.items() if v[0] >= top - TIE_PP]",
                             "near = [p for p, v in left.items() if v[0] >= top - 5 * TIE_PP]"),
                            ("screen_rule.py", "near = [p for p, v in left.items() if top - v[0] < TIE_PP - TIE_TOLERANCE]",
                             "near = [p for p, v in left.items() if top - v[0] < 5 * TIE_PP - TIE_TOLERANCE]")],
    # 8.4: the network null test passes when the lower bound of the folded error is at least 0.45 (null_net.judgement).
    "M22-null-network-lower": ("null_net.py", "passes=bool(low >= CRITERION), sources=sources,",
                               "passes=bool(high >= CRITERION), sources=sources,"),
    # 8.4: the classical null test needs a chi-square p of at least 0.01 (null_net.classical_passes, the verdict
    # screen.py writes and admit.py checks).
    "M23-null-chi2-p": [("screen.py", "p is not None and p >= 0.01)", "p is not None and p >= 0.0)"),
                        ("null_net.py", "p is not None and p >= 0.01)", "p is not None and p >= 0.0)")],
    # 5.3: 20 % of device keys go to the test (30 %).
    "M24-test-share": ("census.py", "TEST_SHARE = 0.2\n", "TEST_SHARE = 0.3\n"),
    # 5.3: CSAFE units 9 and 10 go to the test (unit 8 as well).
    "M25-csafe-units": ("census.py", 'CSAFE_TEST_UNITS = {"9", "10"}', 'CSAFE_TEST_UNITS = {"8", "9", "10"}'),
    # 8.1 fine-tune schedule: patience 3, halve after 2, at most 15 epochs (patience 5 here).
    "M26-finetune-patience": ("gpu_stage.sh", '--epochs "${RUNG_EPOCHS:-15}" --patience 3 --plateau 2 "${model[@]}" "${sub[@]}"',
                              '--epochs "${RUNG_EPOCHS:-15}" --patience 5 --plateau 2 "${model[@]}" "${sub[@]}"'),
}


def main():
    root = Path(sys.argv[1])
    chosen = sys.argv[2:] or list(MUTATIONS)
    for key in chosen:
        forms = MUTATIONS[key] if isinstance(MUTATIONS[key], list) else [MUTATIONS[key]]
        found = [(name, old, new) for name, old, new in forms
                 if (root / name).is_file() and (root / name).read_text().count(old) == 1]
        if len(found) != 1:
            sys.exit(f"{key}: {len(found)} of its {len(forms)} forms apply; nothing applied")
        name, old, new = found[0]
        path = root / name
        path.write_text(path.read_text().replace(old, new))
        print(f"applied {key} to {name}")


if __name__ == "__main__":
    main()
