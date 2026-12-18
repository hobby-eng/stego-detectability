#!/bin/bash
# AUD-021: do the shipped regression suites notice a change of the registered decision rules?
#
#   CUDA_VISIBLE_DEVICES= bash docs/audits/harnesses/0.1.0/AUD-021/decision_mutants.sh PYTHON
#
# Run from the repository root; PYTHON is the study's environment (numpy, scipy, Pillow, jpeglib, torch).
# Copies studies/jpeg/server to a temporary folder, applies the 26 mutations of mutate_decision_rule.py
# (each changes one rule of PROTOCOL.md sections 4.4, 5.3, 8.1, 8.4, 9.2 or 9.3), and runs
# test_study_rules.py and test_regressions.py on the copy. Exit code 1 when both suites still pass with
# every rule changed (no shipped test observes the rules), 0 when a suite fails, 2 when a mutation does
# not apply. Takes about four minutes.
set -u
py=$1
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/aud021-mutants.XXXXXX") || exit 2
cp -r studies/jpeg/server "$work/server" || exit 2
"$py" -I "$here/mutate_decision_rule.py" "$work/server" || exit 2
caught=0
for suite in test_study_rules.py test_regressions.py; do
  (cd "$work/server/rehearsal-kit" && "$py" -I "$suite") > "$work/$suite.log" 2>&1
  code=$?
  echo "$suite with all 26 mutations: exit $code ($(grep -E '^(Ran|OK|FAILED)' "$work/$suite.log" | paste -sd' '))"
  [ "$code" = 0 ] || caught=1
done
echo "temporary folder: $work"
[ "$caught" = 1 ] && exit 0
exit 1
