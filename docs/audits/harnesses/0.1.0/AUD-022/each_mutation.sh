#!/bin/bash
# AUD-022: each of AUD-021's 26 decision-rule mutations, applied alone to a copy of studies/jpeg/server,
# must make test_decision_rules.py fail (AUD-021-ARC001's required verification).
#
#   bash docs/audits/harnesses/0.1.0/AUD-022/each_mutation.sh PYTHON
#
# Run from the repository root with PYTHON, the study's environment. Prints one line per mutation with
# the suite's summary; exits 1 when a mutation is not caught or does not apply, 2 when the temporary folder
# cannot be made or the suite does not pass on the unchanged copy. A mutation is caught when the suite runs
# as many tests as on the unchanged copy and an assertion fails: a suite that cannot start, runs fewer tests
# or ends in errors alone proves nothing (AUD-023-ARC003). About three minutes.
set -euo pipefail
py=$1
here=$(cd "$(dirname "$0")" && pwd)
mutate="$here/../AUD-021/mutate_decision_rule.py"
work=$(mktemp -d "${TMPDIR:-/tmp}/aud022-mutation.XXXXXX") || exit 2
trap 'rm -rf -- "$work"' EXIT
export CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
while IFS= read -r name; do unset "$name"; done < <(env | sed -n 's/^\(REHEARSAL_[A-Z_]*\)=.*/\1/p')
ids=$("$py" -I -c "import importlib.util as u, sys; s = u.spec_from_file_location('m', sys.argv[1]); m = u.module_from_spec(s); s.loader.exec_module(m); print(' '.join(m.MUTATIONS))" "$mutate")
fresh() {
  rm -rf "$work/server"
  cp -r studies/jpeg/server "$work/server"
  find "$work/server" -name __pycache__ -prune -exec rm -rf {} +
}
# suite LOG: runs the decision rules' tests on the copy; $code, $ran (tests run) and $failures describe the run.
suite() {
  code=0
  (cd "$work/server/rehearsal-kit" && "$py" -IB test_decision_rules.py) > "$1" 2>&1 || code=$?
  ran=$(sed -n 's/^Ran \([0-9]*\) tests\{0,1\} in .*/\1/p' "$1")
  failures=$(sed -n 's/^FAILED (failures=\([0-9]*\).*/\1/p' "$1")
  summary="exit $code ($(grep -E '^(Ran|OK|FAILED)' "$1" | paste -sd' ' -))"
}
fresh
suite "$work/baseline.log"
expected=$ran
[ "$code" = 0 ] && [ "${expected:-0}" -gt 0 ] || {
  echo "the suite does not pass on the unchanged copy: $summary" >&2
  tail -n 5 "$work/baseline.log" >&2
  exit 2
}
echo "unchanged: $summary"
survived=0 count=0
for id in $ids; do
  count=$((count + 1))
  fresh
  if ! "$py" -I "$mutate" "$work/server" "$id" > /dev/null; then
    echo "$id: does not apply"; survived=1; continue
  fi
  suite "$work/$id.log"
  if [ "$code" = 0 ]; then
    verdict="NOT CAUGHT" survived=1
  elif [ "$ran" != "$expected" ] || [ "${failures:-0}" = 0 ]; then
    verdict="NOT SHOWN, no failing assertion in a whole run" survived=1
  else
    verdict=caught
  fi
  echo "$id: $verdict, $summary"
done
echo "$count mutations"
exit "$survived"
