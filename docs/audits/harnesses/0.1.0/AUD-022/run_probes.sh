#!/usr/bin/env bash
# AUD-022: run the reproductions of the audit's new findings and of the reopened AUD-020 and AUD-021 findings.
#
#   bash docs/audits/harnesses/0.1.0/AUD-022/run_probes.sh PYTHON
#
# Run from the repository root with PYTHON, the study's environment. The probes run on a copy of HEAD's
# studies/jpeg extracted into a temporary folder, from a copy of the probes folder, so nothing is written in
# the repository. Each line says whether a defect still reproduces; the exit code is 1 while any does, 0 when
# none does, 2 when the copy cannot be made, 3 when a probe did not run to its end, which says nothing of its
# defect (AUD-023-ARC002). GUARD_PROBE=1 adds the heat guard's cgroup probe (AUD-022-FUN002),
# which needs a systemd user session and deliberately has the kernel kill a 300 MiB allocation inside a
# 150 MiB service (the desktop may report that an application was stopped for memory). CARGO_PROBE=1 adds the
# corners-line probe (AUD-022-API001), which builds sca_dctr with `cargo +1.99.1` offline. Takes about three
# minutes and writes about 400 MB in the temporary folder.
set -euo pipefail
py=$(command -v "$1")
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d "${TMPDIR:-/tmp}/aud022-probes.XXXXXX") || exit 2
trap 'rm -rf -- "$tmp"' EXIT
export CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
while IFS= read -r name; do unset "$name"; done < <(env | sed -n 's/^\(REHEARSAL_[A-Z_]*\)=.*/\1/p')
mkdir -p "$tmp/tree" "$tmp/old"
git archive HEAD studies/jpeg TODO.md README.md | tar -x -C "$tmp/tree" || exit 2
git archive 2ee3832 studies/jpeg/server/guard.sh | tar -x -C "$tmp/old" || exit 2
cp -r "$here/probes" "$tmp/probes"
T=$tmp/tree S=$tmp/tree/studies/jpeg/server P=$tmp/probes
found=0 broken=0

# did_not_run ID TEXT CODE OUTPUT: a probe that says nothing of its defect, with the end of what it said.
did_not_run() {
  printf 'DID NOT RUN     %-15s %s (exit %s)\n' "$1" "$2" "$3"
  tail -n 3 <<< "$4" | cut -c1-200 | sed 's/^/                  /'
  broken=1
}
# check [-c CODES] ID TEXT PATTERN COMMAND...: runs COMMAND, which must end with one of CODES (0), then reports
# the defect as reproduced when its output matches the extended regular expression PATTERN.
check() {
  local codes=0 id text pattern out code=0 match=0
  if [ "$1" = -c ]; then codes=$2; shift 2; fi
  id=$1 text=$2 pattern=$3
  shift 3
  out=$("$@" 2>&1) || code=$?
  if [[ " $codes " != *" $code "* ]]; then
    did_not_run "$id" "$text" "$code" "$out"
    return 0
  fi
  grep -E -q -- "$pattern" <<< "$out" || match=$?
  case $match in
    0) printf 'reproduced      %-15s %s\n' "$id" "$text"; found=1 ;;
    1) printf 'not reproduced  %-15s %s\n' "$id" "$text" ;;
    *) did_not_run "$id" "$text" "grep $match" "$out" ;;
  esac
}
# check_text ID TEXT PATTERN FILE...: the defect is a text in FILES, all of which must be there.
check_text() {
  local id=$1 text=$2 pattern=$3
  shift 3
  check -c "0 1" "$id" "$text" "$pattern" grep -h -E -- "$pattern" "$@"
}
in_dir() { (cd "$1" && shift && "$@"); }
# The probe stops at the first reply fetch_results.sh refuses, with its exit code 1: that is an answer too.
pod_replies() {
  local code=0
  bash "$P/pod-replies/run.sh" "$T" > "$tmp/pod-replies.log" 2>&1 || code=$?
  cat "$tmp/pod-replies.log"
  [ "$code" = 0 ] || { [ "$code" = 1 ] && grep -q 'download not acknowledged' "$tmp/pod-replies.log"; }
}

check AUD-022-FUN001 "a Mode 2 null row without an outcome blocks every declaration" \
  'standard\): exit 1' in_dir "$P/null-row" "$py" -IB run_probe.py "$S"
check AUD-022-FUN003 "sealed records are replaced after the opening and the recording" \
  'null-net record replaced: True' in_dir "$P/sealed-writers" "$py" -IB run_probe.py "$S"
check AUD-022-FUN004 "the seal leaves a curve run's partition unchecked" \
  'seal built' in_dir "$P/seal-partition" "$py" -IB run_probe.py "$S"
check AUD-022-FUN005 "a test-only device's exclusion counts under training" \
  "'parts': \{'train': 1\}" in_dir "$P/eligibility-part" "$py" -IB probe.py "$S"
check AUD-022-FUN006 "a stale digest-less photo stops the receipt step" \
  'old file still there: True' in_dir "$P/stale-photo" "$py" -IB probe_stale_imagine.py "$T"
check AUD-022-BLD001 "a case that ended within its limit is recorded as overdue" \
  'end_overdue -> \[7\]' "$py" -IB "$P/overdue/overdue_probe.py" "$T/studies/jpeg/tools/stego-next/validation"
check AUD-020-FUN015 "an unclassified evidence error exits with the failed-test code" \
  'a writer receipt without stats: exit 1' in_dir "$P/null-exit" "$py" -IB run_probe.py "$S"
check AUD-020-FUN016 "a null-test failure and a power shortfall publish one reason" \
  'distinguishable: False' in_dir "$P/public-reasons" "$py" -IB probe.py "$S"
check AUD-020-DOC005 "the comparison's coverage columns use three bases" \
  '\| 60; 60 \| 40; 39 \| 0\.000; 0\.025 \|' in_dir "$P/comparison-bases" "$py" -IB probe.py "$S" "$tmp/comparison"
check AUD-020-FUN007 "an OSError in a later variant turns the earlier valid result into an error" \
  'pv-full-0\.05 error exception' "$py" -IB "$P/group-oserror/probe_group_oserror.py" "$S" "$tmp/group-oserror"
check AUD-020-BLD001 "train.py imports a jpeglib.py planted beside it" \
  'PLANTED jpeglib\.py RAN' bash "$P/train-shadow/probe_train_shadow.sh" "$py" "$S" "$tmp/train-shadow"
check AUD-020-BLD002 "a timeout's process group outlives a stopped attempt and holds the runner lock" \
  'runner lock: HELD' bash "$P/timeout-group/probe_timeout_group.sh" "$S" "$tmp/timeout-group"
if "$py" -IB "$P/jpeg-walker/probe_jpeg_walker.py" "$T" "$tmp/jpeg" > "$tmp/jpeg.log" 2>&1; then
  check AUD-020-SEC002 "a stuffed zero hides a 20,000 x 20,000 frame from the frame check" \
    '15-stuffed-zero-hides-a-20000x20000.*"frame_problem": null' cat "$tmp/jpeg.log"
  check AUD-021-SEC001 "a stuffed zero hides a lossless SOF3 frame from the frame check" \
    '15-stuffed-zero-hides-a-lossless-sof3.*"frame_problem": null' cat "$tmp/jpeg.log"
else
  did_not_run "AUD-020-SEC002, AUD-021-SEC001" "a stuffed zero hides a frame from the frame check" "$?" "$(cat "$tmp/jpeg.log")"
fi
check AUD-020-SEC009 "a control archive member is inflated past its declared size before it is refused" \
  'zip: BadZipFile' bash -c "'$py' -IB '$P/control-archives/make_sources.py' '$tmp/control' 400 && '$py' -IB '$P/control-archives/read_sources.py' '$T' '$tmp/control' zip"
check AUD-021-FUN009 "the census takes an RGB-coded JPEG that carries a JFIF APP0" \
  'rgb-full-jfif\.jpg +census split=train' "$py" -IB "$P/census-rgb/probe_census_rgb.py" "$T" "$tmp/census-rgb"
check AUD-021-SEC002 "a line the pod writes to standard error appears as a fetch_loop line" \
  '^2026-12-20T09:00:00Z fetch_loop gpu/full: downloaded' bash "$P/pod-stderr/run.sh" "$T"
check AUD-021-SEC003 "the pod's manifest reply is kept and copied without a size bound" \
  '^10485[0-9]{4} records/42\.info' pod_replies
check_text AUD-020-DOC001 "TODO.md names an agent and CHANGES.md the owner as sources" \
  'Codex|owner.s computer or decision' "$T/TODO.md" "$T/studies/jpeg/CHANGES.md"
check_text AUD-020-DOC002 "two texts still say the change lists may be deleted" \
  'change lists are not|deleted after feature' "$S/cpu_stage.sh" "$S/RUNPOD.md"
check_text AUD-020-ARC003 "report.py still copies the calibration-sufficiency rule" \
  '^MIN_B_PHOTOS, MIN_B_DEVICES = 1000, 30' "$S/report.py"
check_text AUD-021-DOC003 "the amendment states the zero-width coverage rule wrongly" \
  'zero width counts as a ratio of 10;' "$T/studies/jpeg/PROTOCOL.md"
check_text AUD-022-DOC002 "StcError::Infeasible promises that no assignment exists" \
  'No assignment of the changeable elements produces the message' "$T/studies/jpeg/tools/stego-next/src/stc.rs"
check_text AUD-022-DOC003 "the repository README calls AUD-017 the latest prelaunch audit" \
  'latest prelaunch audit' "$T/README.md"
if [ "${GUARD_PROBE:-0}" = 1 ]; then
  check AUD-022-FUN002 "a guarded command escapes its caller's 150 MiB memory limit" \
    'allocated and touched 300 MiB' bash "$P/guard-limits/probe_caller_limits.sh" "$py" "$S/guard.sh" "$tmp/old/studies/jpeg/server/guard.sh" "$tmp/guard"
else
  echo "skipped         AUD-022-FUN002  (set GUARD_PROBE=1)"
fi
if [ "${CARGO_PROBE:-0}" = 1 ]; then
  cargo +1.99.1 build --offline --locked --release --example sca_dctr --quiet \
    --manifest-path "$T/studies/jpeg/tools/stego-next/Cargo.toml" --target-dir "$tmp/build" || exit 2
  mkdir -p "$tmp/corners"
  check AUD-022-API001 "a long corners line aborts sca_dctr under a memory limit" \
    '^long: exit 134' bash "$P/corners-line/longline.sh" "$tmp/build/release/examples/sca_dctr" "$tmp/corners"
else
  echo "skipped         AUD-022-API001  (set CARGO_PROBE=1)"
fi
[ "$broken" = 0 ] || exit 3
exit "$found"
