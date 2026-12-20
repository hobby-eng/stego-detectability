"""AUD-022: do the tests that the AUD-020/AUD-021 fixes added fail on the code before the fixes?

  python3 -I docs/audits/harnesses/0.1.0/AUD-022/tests_on_base.py PYTHON [BASE] [HEAD]

Run from the repository root. Extracts BASE's studies/jpeg (default 2ee3832, the commit the fixes start
from) into a temporary folder, overlays HEAD's rehearsal kit (default fc245a3) and HEAD's screen_rule.py,
which the kit's suite.py imports, and runs the six test modules there with PYTHON, the study's
environment. A test method is new when HEAD's module has it and BASE's has not.

Every new test must fail on BASE, except the twenty listed in PASS_ON_BASE: nineteen pin decision rules
that were already right before the fixes (AUD-021-ARC001) and one exercises bracket_check.py. The
script prints one line per new test and exits 1 when a new test outside that list passes on BASE (a
regression test that cannot see the defect it is for), when a listed one fails there, or when a module
does not run; 2 when the extraction fails."""
import ast
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = "studies/jpeg/server/rehearsal-kit"
MODULES = ["test_regressions", "test_study_rules", "test_decision_rules", "test_photo_sources", "test_report_groups",
           "test_operations"]
PASS_ON_BASE = {
    "test_regressions.ReportTests.test_the_bracket_checker_names_what_a_second_start_changed",
    "test_decision_rules.ConfirmationRuleTests.test_every_decision_takes_alpha_005_over_k_plus_1",
    "test_decision_rules.ConfirmationRuleTests.test_testing_stops_at_the_first_rung_that_does_not_pass",
    "test_decision_rules.FinalistRuleTests.test_with_the_network_the_smallest_sum_of_places_wins",
    "test_decision_rules.ProposalRuleTests.test_a_band_is_decided_on_its_own_from_1000_test_photos_and_30_devices",
    "test_decision_rules.ProposalRuleTests.test_falls_of_a_judges_excess_of_more_than_half_a_point_are_reported",
    "test_decision_rules.ProposalRuleTests.test_power_is_projected_from_bounds_at_the_confirmation_allocation",
    "test_decision_rules.ProposalRuleTests.test_the_winner_of_a_mode_has_the_largest_l_star_and_a_tie_goes_to_the_lower_bound",
    "test_decision_rules.RungRuleTests.test_a_judge_is_informative_from_half_of_the_stego_caught_at_one_percent",
    "test_decision_rules.RungRuleTests.test_coverage_below_95_percent_widens_bounds_by_the_largest_factor_a_cell_needs",
    "test_decision_rules.RungRuleTests.test_each_rung_takes_the_strongest_model_on_half_a_among_its_own_and_its_neighbours",
    "test_decision_rules.RungRuleTests.test_false_alarms_outside_05_to_2_percent_hold_a_passing_rung_back",
    "test_decision_rules.RungRuleTests.test_power_needs_every_judges_projected_half_width_at_most_one_point",
    "test_decision_rules.RungRuleTests.test_the_pooling_catches_most_on_half_a_and_a_tie_goes_to_the_lower_p_e",
    "test_decision_rules.SplitAndScheduleRuleTests.test_rung_fine_tunes_keep_the_registered_schedule",
    "test_decision_rules.SplitAndScheduleRuleTests.test_test_devices_are_20_percent_of_keys_by_hash_and_csafe_units_9_and_10",
    "test_decision_rules.ThresholdRuleTests.test_a_seeded_excess_meets_its_closed_form_bounds",
    "test_decision_rules.ThresholdRuleTests.test_the_average_bounds_are_mattner_tasto_cells_and_clopper_pearson_elsewhere",
    "test_decision_rules.ThresholdRuleTests.test_the_exact_bound_takes_half_the_alpha_for_each_rate",
    "test_decision_rules.ThresholdRuleTests.test_the_threshold_is_the_floor_001n_plus_first_largest_clean_score",
}


def methods(commit, module):
    """Class.method names of the test methods a module defines at a commit (none when it is missing)."""
    shown = subprocess.run(["git", "show", f"{commit}:{KIT}/{module}.py"], capture_output=True, text=True)
    if shown.returncode:
        return set()
    names = set()
    for node in ast.walk(ast.parse(shown.stdout)):
        if isinstance(node, ast.ClassDef):
            names.update(f"{node.name}.{f.name}" for f in node.body
                         if isinstance(f, ast.FunctionDef) and f.name.startswith("test"))
    return names


def outcomes(log):
    """Class.method -> ok, FAIL or ERROR from a verbose unittest log."""
    result, current = {}, None
    for line in log.splitlines():
        started = re.match(r"^(test\w+) \((?:[\w.]+\.)?(\w+)\.(test\w+)\)", line)
        if started:
            current = f"{started.group(2)}.{started.group(3)}"
        ended = re.search(r" \.\.\. (ok|FAIL|ERROR|skipped.*)$", line)
        if ended and current:
            result.setdefault(current, ended.group(1))
            current = None
        reported = re.match(r"^(FAIL|ERROR): test\w+ \((?:[\w.]+\.)?(\w+)\.(test\w+)\)", line)
        if reported:
            result[f"{reported.group(2)}.{reported.group(3)}"] = reported.group(1)
    return result


def main():
    python = sys.argv[1]
    base = sys.argv[2] if len(sys.argv) > 2 else "2ee3832"
    head = sys.argv[3] if len(sys.argv) > 3 else "fc245a3"
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    for name in [k for k in env if k.startswith("REHEARSAL_")]:
        del env[name]
    bad = 0
    with tempfile.TemporaryDirectory(prefix="aud022-base-") as tree:
        for commit, paths in ((base, ["studies/jpeg"]), (head, [KIT, "studies/jpeg/server/screen_rule.py"])):
            archive = subprocess.run(["git", "archive", commit, *paths], capture_output=True)
            unpacked = subprocess.run(["tar", "-x", "-C", tree], input=archive.stdout)
            if archive.returncode or unpacked.returncode:
                print(f"cannot extract {paths} of {commit}")
                return 2
        counts = []
        for module in MODULES:
            done = subprocess.run([python, "-IB", f"{module}.py", "-v"], cwd=Path(tree) / KIT, env=env,
                                  capture_output=True, text=True)
            seen = outcomes(done.stdout + done.stderr)
            new = sorted(methods(head, module) - methods(base, module))
            if not seen:
                print(f"{module}: did not run (exit {done.returncode})")
                bad = 1
            failed = 0
            for test in new:
                state = seen.get(test, "no result")
                key = f"{module}.{test}"
                expected = "ok" if key in PASS_ON_BASE else "FAIL or ERROR"
                good = (state == "ok") if key in PASS_ON_BASE else state in ("FAIL", "ERROR")
                failed += state in ("FAIL", "ERROR")
                print(f"{'ok  ' if good else 'BAD '} {key}: {state} on {base} (expected {expected})")
                bad |= not good
            counts.append(f"{module} {len(new)} new, {failed} fail on {base}")
    print("; ".join(counts))
    return bad


if __name__ == "__main__":
    sys.exit(main())
