#!/bin/bash
# AUD-022: each of AUD-021's 26 decision-rule mutations, applied alone to a copy of studies/jpeg/server,
# must make test_decision_rules.py fail (AUD-021-ARC001's required verification).
#
#   bash docs/audits/harnesses/0.1.0/AUD-022/each_mutation.sh PYTHON
#
# Run from the repository root with PYTHON, the study's environment. Prints one line per mutation with
# the suite's summary; exits 1 when a mutation leaves the suite passing or does not apply, 2 when the
# temporary folder cannot be made. About three minutes.
set -euo pipefail
py=$1
here=$(cd "$(dirname "$0")" && pwd)
mutate="$here/../AUD-021/mutate_decision_rule.py"
work=$(mktemp -d "${TMPDIR:-/tmp}/aud022-mutation.XXXXXX") || exit 2
trap 'rm -rf -- "$work"' EXIT
export CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
while IFS= read -r name; do unset "$name"; done < <(env | sed -n 's/^\(REHEARSAL_[A-Z_]*\)=.*/\1/p')
ids=$("$py" -I -c "import importlib.util as u, sys; s = u.spec_from_file_location('m', sys.argv[1]); m = u.module_from_spec(s); s.loader.exec_module(m); print(' '.join(m.MUTATIONS))" "$mutate")
survived=0 count=0
for id in $ids; do
  count=$((count + 1))
  rm -rf "$work/server"
  cp -r studies/jpeg/server "$work/server"
  find "$work/server" -name __pycache__ -prune -exec rm -rf {} +
  if ! "$py" -I "$mutate" "$work/server" "$id" > /dev/null; then
    echo "$id: does not apply"; survived=1; continue
  fi
  code=0
  (cd "$work/server/rehearsal-kit" && "$py" -IB test_decision_rules.py) > "$work/$id.log" 2>&1 || code=$?
  echo "$id: exit $code ($(grep -E '^(Ran|OK|FAILED)' "$work/$id.log" | paste -sd' ' -))"
  [ "$code" != 0 ] || survived=1
done
echo "$count mutations"
exit "$survived"
