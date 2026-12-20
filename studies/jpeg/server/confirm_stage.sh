#!/usr/bin/env bash
# The confirmation of protocol 3.5 (section 9.3): the test is opened once, for the winners frozen on
# development only. Runs after gpu_stage.sh has written admit-dev.json and its seal (dev-seal.json: the
# hashes of everything the confirmation reads, seal.py) and that seal has been recorded: on the laptop,
# after fetch_results.sh, `sha256sum dev-seal.json` goes into the protocol record and the same hash
# into /workspace/RECORDED-dev (the go-ahead). Without that file, with another hash, or with any
# sealed input changed since, nothing here reads the test.
#   cd /workspace/real-stego-pack && nohup bash confirm_stage.sh > /workspace/confirm_stage.log 2>&1 &
# Steps:
# 1. the seal is checked and the sealed plan read: per mode winner (with its power reached), the models
#    frozen for its rungs up to L* (judges B and C: train.py runs; D and E: the ensembles of each rung);
# 2. judges B and C score the test on the full grid (score_grid.py --open-test; GPU);
# 3. judges D and E score it (dctr_judge.py score --open-test, only those rungs; CPU);
# 4. the targeted tests score it (targeted.py --open-test; CPU);
# 5. admit.py --stage confirm --open-test: the rungs from the bottom up, per band;
# 6. results-confirm.tar, the download (fetch_results.sh IP PORT confirm), then the pod stops.
# PART=gpu runs steps 1-2 only, PART=cpu steps 1 and 3-4 (a CPU pod); either runs 5-6 once every score
# file is there. Everything resumes after a stop. Settings: JOBS (CPU processes), SCORE_BATCH,
# SCORE_HOURS, STALL_MINUTES, STOP_WHEN_DONE, HOLD_HOURS, as in gpu_stage.sh.
set -uo pipefail
cd "$(dirname "$0")"
source ./watch.sh
source ./provider.sh
require_local_stage || exit 2
PACK=$(pwd)
export VOLUME=${VOLUME:-/workspace}
WORK=${WORK:-"$VOLUME/real-stego"}
# The work folder is locked for the whole confirmation, shared only by its two halves (PART=gpu and PART=cpu),
# one of each, and never with a development stage; the publication, started again below, keeps the lock
# (AUD-020-FUN018).
case ${PART:-all} in gpu | cpu) lock_work confirmation shared confirmation "$PART" ;; *) lock_work confirmation ;; esac || exit 2
locked_python || exit 2
python3 -I source_roster.py --work "$WORK" || exit 2
PHOTOS=${PHOTOS:-"$VOLUME/photos"}
python3 -I source_roster.py --work "$WORK" --photos "$PHOTOS" || exit 2
PART=${PART:-all}
JOBS=${JOBS:-$(cores)}  # the machine's share of the host (provider.sh), not nproc
LAB=$PACK/stego-core/target/release/stego-lab
SCA=$PACK/stego-next/target/release/examples/sca_dctr
say() { echo "$(date -u +%FT%TZ) $*"; }
runs() {
  local output
  output=$("$1" 2>&1) || true
  [[ "$output" == *"usage:"* || "$output" == *"Usage:"* ]]
}
finish() {
  say "$1"
  local status=${2:-0} want= export_name=confirm generation=
  [ "$status" = 0 ] || export_name=confirm-diagnostics
  # Only the holder of the claim publishes (AUD-006-BLD004): a run whose lease was taken over packs nothing.
  [ -z "${claim:-}" ] || fenced
  # A failed pack leaves no receipt (pack_results.sh), so there is nothing to wait for (AUD-004-BLD002). A
  # pack that outlasts its time is stopped with everything it started (watch.sh, timed; AUD-020-BLD002).
  if timed "$((${PACK_HOURS:-4} * 3600))" env CONFIRM_OWNER="${claim_token:-}" WORK="$WORK" bash pack_results.sh "$export_name"; then
    [ "$status" != 0 ] || want=$(cut -d' ' -f1 "${VOLUME:-/workspace}/results-confirm.tar.sha256" 2> /dev/null)
    # The completion record binds this seal's decision to the archive that holds it (AUD-004-BLD003).
    if [ "$status" = 0 ]; then
      fenced
      if [[ "$want" =~ ^[a-f0-9]{64}$ ]] && python3 -I confirmation.py --work "$WORK" decision 2> /dev/null &&
          printf '%s %s\n' "$seal" "$want" > "$WORK/confirm.complete.part" &&
          mv -f "$WORK/confirm.complete.part" "$WORK/confirm.complete" &&
          cp "$WORK/confirm.complete" "${VOLUME:-/workspace}/results-confirm.complete.part" &&
          mv -f "${VOLUME:-/workspace}/results-confirm.complete.part" "${VOLUME:-/workspace}/results-confirm.complete"; then
        say "completion recorded for $seal"
      else
        say "final receipt, decision or completion record is missing"
        status=1
      fi
    fi
  else
    say "RESULTS NOT PACKED: see the line above; the files stay on the volume"
    [ "$status" != 0 ] || status=1
  fi
  # The decision is over (AUD-004-BLD003): its claim goes before the pod waits or stops.
  release_claim
  if [ "${STOP_WHEN_DONE:-1}" = 1 ] && [ "$(provider)" != none ]; then
    generation=$(cat "${VOLUME:-/workspace}/results-confirm.tar.generation" 2> /dev/null)
    if [[ "$want" =~ ^[a-f0-9]{64}$ && "$generation" =~ ^[a-f0-9-]{36}$ ]]; then
      want="$want $generation"
      local until=$(($(date +%s) + ${HOLD_HOURS:-3} * 3600))
      say "waiting for the download (fetch_results.sh IP PORT confirm) up to ${HOLD_HOURS:-3} h"
      state "waiting for the download of results-confirm.tar (fetch_results.sh IP PORT confirm)" "$until"
      while [ "$(cat "${VOLUME:-/workspace}/DOWNLOADED-confirm" 2> /dev/null)" != "$want" ] && [ "$(date +%s)" -lt "$until" ]; do sleep 60; done
      [ "$(cat "${VOLUME:-/workspace}/DOWNLOADED-confirm" 2> /dev/null)" = "$want" ] && say "downloaded and checked, stopping the pod" ||
        say "NOT DOWNLOADED within ${HOLD_HOURS:-3} h: stopping the pod anyway; every file stays on the volume"
    else
      say "NOTHING TO DOWNLOAD: no archive was packed; stopping the pod, every file stays on the volume"
    fi
    stop_machine || echo "COULD NOT STOP THE POD: stop it in $(console)"
  elif [ "${STOP_WHEN_DONE:-1}" = 1 ]; then
    say "no RunPod pod or Vast.ai instance is named here, so the machine is not stopped automatically: download with fetch_results.sh, then stop it"
  fi
  exit "$status"
}
# Re-entering the bounded publisher keeps the existing local lock description.
if ! [[ /proc/self/fd/9 -ef /tmp/confirm_stage.lock ]]; then
  exec 9>> /tmp/confirm_stage.lock || exit 2
fi
flock -n -E 7 9 || { rc=$?; say "another confirmation holds the local lock ($rc)"; exit "$rc"; }
publishing=false
if [ "${1:-}" = --publish ]; then publishing=true; fi
start_publication() {
  # The parent deadline covers shell, hash, filesystem operations and publishers. The timed steps of
  # this section (publication_step, the pack in finish) run in process groups of their own: the shell stops
  # the current one when the deadline stops it (watch.sh, cancel_watched), and the runner every one after
  # the attempt.
  exec timeout -k 30 "${PUBLISH_HOURS:-12}h" bash "$PACK/confirm_stage.sh" --publish
}
# publication_step LOG SECONDS command...: a step of the publication, appended to LOG, in a process group of
# its own that the runner knows; past SECONDS the whole group is stopped, not only its first process
# (watch.sh, timed; AUD-020-BLD002).
publication_step() {
  local log=$1 limit=$2
  shift 2
  timed "$limit" "$@" >> "$log" 2>&1
}
# The claim is a lease for compatibility with earlier packs. New writers instead hold an exclusive
# kernel lock on one permanent shared-volume inode from acquisition through the last mutation.
# Every publisher child inherits the open file description. A paused writer cannot lose its lock
# to a replacement and then publish late. Process or node death releases it when the last writer dies.
claim= claim_token=
owns_claim() { [ -n "$claim" ] && [ "$(cat "$claim" 2> /dev/null)" = "$claim_token" ]; }
release_claim() {
  [ -n "$claim" ] || return 0
  ! owns_claim || rm -f "$claim"
  claim=
  exec 8>&-
}
fenced() {
  owns_claim && return 0
  say "THE CLAIM OF THIS RUN WAS TAKEN OVER: publication stopped"
  exit 7
}
pending() {
  say "ANOTHER POD IS DECIDING the confirmation; this run is pending (exit 7)"
  exit 7
}
claim_decision() {
  local file=$WORK/confirm.claim token owner=$BASHPID old rc
  # Never unlink the lock inode, including during retries. flock returns 7 only on contention.
  exec 8>>"${VOLUME:-/workspace}/results-confirm.publish.lock" || exit 2
  flock -n -E 7 8 || { rc=$?; [ "$rc" != 7 ] || pending; say "shared publication lock failed ($rc)"; exit 2; }
  if [ -f "$file" ]; then
    old=$(cat "$file") || exit 2
    # New markers are diagnostic; the kernel lock proves their owner has gone. An older pack
    # renewed its marker periodically. Allow a previous live lease its documented grace period.
    if [[ "$old" != locked-v2:* ]] && [ $(($(date +%s) - $(stat -c %Y "$file"))) -lt $((${CLAIM_LEASE_MINUTES:-20} * 60)) ]; then
      pending
    fi
    mv "$file" "$file.expired.$owner" || exit 2
  fi
  # A dead legacy replacement may have left this behind. It has no role in the new protocol.
  rm -f "$file.takeover" || exit 2
  token="locked-v2:$(cat /proc/sys/kernel/random/uuid)" || exit 2
  printf '%s\n' "$token" > "$file.part.$owner" && mv "$file.part.$owner" "$file" || exit 2
  claim=$file claim_token=$token
  # Decided under the claim already: nothing to decide. The secondary window modes of this seal and the
  # archive recorded with the decision must be there; what is missing is made again and packed.
  if [ -e "$WORK/confirm.decided" ]; then
    python3 -I confirmation.py --work "$WORK" decision ||
      { say "The recorded confirmation conflicts with the current evidence. Retain both for review."; exit 2; }
    if archive_complete && secondary_done; then
      if [ -n "${STAGE_EXPORT_RECEIPT:-}" ]; then
        read -r pinned_seal pinned_hash < "$WORK/confirm.complete" && [ "$pinned_seal" = "$seal" ] &&
          read -r pinned_generation < "${VOLUME:-/workspace}/results-confirm.tar.generation" &&
          printf 'confirm %s %s\n' "$pinned_hash" "$pinned_generation" > "$STAGE_EXPORT_RECEIPT" || exit 2
      fi
      release_claim
      say "the confirmation of this seal is decided already ($WORK/admit-confirm.md); to decide again, remove $WORK/confirm.decided"
      exit 0
    fi
    rm -f "${VOLUME:-/workspace}/DOWNLOADED-confirm"
    if ! secondary_done && ! secondary_test; then
      finish "the confirmation of this seal is decided already, but its secondary window modes failed again: see $WORK/secondary-test.log" 6
    fi
    finish "the confirmation of this seal is decided already; its results are packed again" 0
  fi
  # Only the pod that decides drops the download acknowledgement of an earlier archive.
  rm -f "${VOLUME:-/workspace}/DOWNLOADED-confirm"
  # A result of an earlier seal in a reused folder is set aside before this one is made (AUD-005-FUN001).
  for f in admit-confirm.json admit-confirm.md secondary-test.json secondary-test.md; do
    [ ! -f "$WORK/$f" ] || mv "$WORK/$f" "$WORK/$f.superseded" || finish "$WORK/$f could not be set aside" 1
  done
}
# The secondary and diagnostic window modes (protocol 9.1) on the test: reported, they decide nothing.
# Their marker names the seal they were made for, so that a decision whose modes failed makes them again.
secondary_test() {
  publication_step "$WORK/secondary-test.log" $((4 * 3600)) python3 -I secondary.py --work "$WORK" --part test --open-test &&
    echo "$seal" > "$WORK/secondary-test.done"
}
# Made for this seal: its marker, and its files still there (AUD-006).
secondary_done() {
  [ "$(cat "$WORK/secondary-test.done" 2> /dev/null)" = "$seal" ] &&
    { grep -q '"nothing_to_confirm": true' "$WORK/admit-confirm.json" 2> /dev/null ||
      python3 -I confirmation.py --work "$WORK" secondary 2> /dev/null; }
}
# The archive of this seal's decision, as the completion record names it, is on the volume and whole.
archive_complete() {
  local v=${VOLUME:-/workspace} rec generation
  rec=$(cat "$WORK/confirm.complete" 2> /dev/null)
  generation=$(cat "$v/results-confirm.tar.generation" 2> /dev/null)
  [[ "$generation" =~ ^[0-9a-f-]{36}$ ]] || return 1
  [ "$(cat "$v/results-confirm.tar.current" 2> /dev/null)" = "${rec#* }" ] || return 1
  [ "${rec% *}" = "$seal" ] && [ "$(cat "$v/results-confirm.complete" 2>/dev/null)" = "$rec" ] && [ -f "$v/results-confirm.tar" ] &&
    [ "$(cut -d' ' -f1 "$v/results-confirm.tar.sha256" 2> /dev/null)" = "${rec#* }" ] &&
    [ "$(sha256sum "$v/results-confirm.tar" | cut -d' ' -f1)" = "${rec#* }" ]
}

# 0-1. The recorded seal of the development analysis, every sealed input as it was (seal.py;
#      AUD-003), the same code as the GPU stage, and the sealed plan. Lines: "gpu|RUN|VARIANTS",
#      "cpu|FAMILY|LOADS"; a winner without the power target is not confirmed (admit.py marks it
#      inconclusive) and needs no test scores.
[ -f "$WORK/admit-dev.json" ] || { say "no admit-dev.json: the GPU stage has not finished"; exit 2; }
sealed=$(python3 -I seal.py check --work "$WORK" --resume-incomplete-append --recorded "${VOLUME:-/workspace}/RECORDED-dev") ||
  { say "THE TEST STAYS CLOSED: the record or the seal does not hold (the lines above name what differs)"; exit 2; }
seal=$(echo "$sealed" | sed -n 's/^seal://p')
plan=$(echo "$sealed" | grep -v '^seal:')
code_guard "$WORK/runs/code.fingerprint" || exit 2
say "development analysis recorded and sealed ($seal); opening the test (part: $PART)"
# Nothing to confirm is a result too: written for this seal, so that the report cannot take an earlier
# seal's admission for it (AUD-005-FUN001).
if [ -z "$plan" ] && ! "$publishing"; then start_publication; fi
[ -n "$plan" ] || {
  claim_decision
  # Both records are written whole (logs.replace_whole), never in place (AUD-022-FUN003).
  python3 -I -c 'import sys; sys.path.append("."); from logs import write_json
write_json(sys.argv[1], dict(seal=sys.argv[2], nothing_to_confirm=True, decisions={}, score_receipts={}), indent=1)' \
    "$WORK/admit-confirm.json" "$seal" &&
    python3 -I -c 'import json, sys; sys.path.append("."); from seal import empty_plan; from logs import write_text
scopes = "\n".join("- " + s for s in empty_plan(json.load(open(sys.argv[1]))))
write_text(sys.argv[3], f"Nothing to confirm (seal {sys.argv[2]}). From the development record, by mode and scope:\n\n{scopes}\n")' \
      "$WORK/admit-dev.json" "$seal" "$WORK/admit-confirm.md" &&
    fenced && python3 -I confirmation.py --work "$WORK" --write decision && echo "$seal" > "$WORK/secondary-test.done" ||
    finish "NOTHING TO CONFIRM could not be recorded" 1
  finish "NOTHING TO CONFIRM; the conclusions stay inconclusive: $(tail -n +3 "$WORK/admit-confirm.md" | tr '\n' ' ')" 0
}
echo "$plan" | sed 's/^/  plan: /'

# 2. Judges B and C on the test (GPU).
if ! "$publishing" && [ "$PART" != cpu ]; then
  # ALLOW_CPU=1: a rehearsal in a container without a GPU; never on a paid pod.
  # The half that completes the scores needs scipy for the decision.
  python3 -I -c "import timm, jpeglib, scipy, sealwatch; from sealwatch.nn import SRNet" ||
    { say "the locked Python environment lacks detector dependencies"; exit 2; }
  configure_cuda || exit 2
  score_test() { # run|variants gpu
    local run variants
    IFS='|' read -r run variants <<< "$1"
    # Done for this seal: a new record of the development analysis scores the test anew.
    python3 -I confirmation.py --work "$WORK" gpu "$run" "$variants" 2> /dev/null && return 0
    python3 -I confirmation.py --work "$WORK" --prepare gpu "$run" "$variants" || return 3
    CUDA_VISIBLE_DEVICES=$2 supervised "$WORK/scores-test-$run.log" "$WORK/progress/scores-test-$run.json" "${IDLE_MINUTES:-60}" "$((${SCORE_HOURS:-8} * 60))" \
      python3 -I score_grid.py --work "$WORK" --photos "$PHOTOS" --census "$WORK/census.csv" --run "$WORK/runs/$run" \
      --variants "$variants" --parts test --stego-parts test --open-test --out "$WORK/scores/$run.jsonl" \
      --batch "${SCORE_BATCH:-16}" &&
      python3 -I confirmation.py --work "$WORK" --write gpu "$run" "$variants" ||
      say "TEST SCORING $run FAILED: see $WORK/scores-test-$run.log (a rerun resumes it)"
  }
  jobs=($(echo "$plan" | sed -n 's/^gpu|//p'))
  i=0
  pids=()
  declare -A share=()
  for job in "${jobs[@]}"; do share[$((i % GPUS))]="${share[$((i % GPUS))]:-} $job"; i=$((i + 1)); done
  for gpu in "${!CUDA_SLOTS[@]}"; do
    [ -n "${share[$gpu]:-}" ] || continue
    (for job in ${share[$gpu]}; do score_test "$job" "${CUDA_SLOTS[$gpu]}"; done) &
    pids+=($!)
  done
  [ ${#pids[@]} -gt 0 ] && wait "${pids[@]}"
fi

# 3-4. Judges D and E, and the targeted tests, on the test (CPU).
if ! "$publishing" && [ "$PART" != gpu ]; then
  "$LAB" --version | grep -q '^stego-lab ' && runs "$SCA" ||
    { say "the CPU stage's stego-lab and sca_dctr are not here or do not run on this pod: run PART=cpu on a CPU pod (the image cpu_stage.sh built them on)"; exit 2; }
  python3 -I -c "import torch, timm, jpeglib, sealwatch" || { say "Python packages missing, see /workspace/pip-confirm.log"; exit 2; }
  export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
  for line in $(echo "$plan" | sed -n 's/^cpu|//p'); do
    IFS='|' read -r f loads <<< "$line"
    python3 -I confirmation.py --work "$WORK" cpu "$f" "$loads" 2> /dev/null && continue
    python3 -I confirmation.py --work "$WORK" --prepare cpu "$f" "$loads" || exit 3
    say "judges D and E on the test, $f: rungs $loads"
    # Under the watchdog (watch.sh): in a process group of its own, which a stop of this stage stops too.
    supervised "$WORK/dctr-test.log" "$WORK/progress/dctr-test.json" "${IDLE_MINUTES:-60}" "$((${SCORE_HOURS:-24} * 60))" \
      python3 -I dctr_judge.py score --work "$WORK" --photos "$PHOTOS" --census "$WORK/census.csv" --family "$f" \
      --lab "$LAB" --sca-tool "$SCA" --jobs "$JOBS" --parts test --open-test --loads "$loads" \
      --max-failed-share 0 &&
      python3 -I confirmation.py --work "$WORK" --write cpu "$f" "$loads" ||
      say "D AND E TEST SCORING FAILED for $f: see $WORK/dctr-test.log (a rerun resumes it)"
  done
  if ! python3 -I confirmation.py --work "$WORK" targeted 2> /dev/null; then
    supervised "$WORK/targeted-test.log" "$WORK/progress/targeted-test.json" "${IDLE_MINUTES:-60}" "$((${SCORE_HOURS:-24} * 60))" \
      python3 -I targeted.py --work "$WORK" --photos "$PHOTOS" --census "$WORK/census.csv" --jobs "$JOBS" --open-test \
      && echo "$seal" > "$WORK/targeted/test.done" ||
      say "TARGETED TESTS ON THE TEST FAILED: see $WORK/targeted-test.log (a rerun resumes them)"
  fi
fi

# 5. The decision, once every score is there.
missing=$(echo "$plan" | while IFS='|' read -r kind name what; do
  case $kind in
    gpu) python3 -I confirmation.py --work "$WORK" gpu "$name" "$what" 2> /dev/null || echo -n "B/C:$name " ;;
    cpu) python3 -I confirmation.py --work "$WORK" cpu "$name" "$what" 2> /dev/null || echo -n "D/E:$name " ;;
  esac
done)
python3 -I confirmation.py --work "$WORK" targeted 2> /dev/null || missing="$missing targeted"
# Missing scores of this run's own part: it failed and is run again (exit 3). Missing only from the other
# half: this half is done and the other one decides when it ends (exit 8; run_stage.sh counts it done).
if [ -n "$missing" ]; then
  own=$missing
  [ "$PART" = gpu ] && own=$(echo "$missing" | tr ' ' '\n' | grep '^B/C:' | tr '\n' ' ')
  [ "$PART" = cpu ] && own=$(echo "$missing" | tr ' ' '\n' | grep -v '^B/C:' | tr '\n' ' ')
  if [ -z "${own// /}" ]; then
    say "test scores still missing: $missing; this half (PART=$PART) is done, the other half decides when it ends"
    exit 8
  fi
  say "test scores still missing: $missing; run the other PART or rerun this script"
  exit 3
fi
"$publishing" || start_publication
claim_decision
publication_step "$WORK/admit-confirm.log" "$((${ADMIT_MINUTES:-120} * 60))" python3 -I admit.py --work "$WORK" --stage confirm --open-test ||
  finish "ADMIT (confirmation) FAILED: see $WORK/admit-confirm.log" 4
# The decision stands once admit has written it; the secondary modes follow (secondary_test).
fenced
python3 -I confirmation.py --work "$WORK" --write decision || finish "the decision could not be recorded" 1
secondary_test || finish "CONFIRMATION DONE, BUT THE SECONDARY WINDOW MODES FAILED: see $WORK/secondary-test.log; rerun this script to make them (the decision stands)" 6
finish "CONFIRMATION DONE: $WORK/admit-confirm.md" 0
