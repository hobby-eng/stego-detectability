#!/usr/bin/env bash
# Runs one stage script on a pod with a bounded number of attempts, and keeps its state where the
# observer on the laptop reads it (AUD-006-BLD003): /workspace/status/NAME.json.
#   cd /workspace/real-stego-pack && [VAR=value...] nohup bash run_stage.sh NAME ARCHIVE SCRIPT > /workspace/NAME.log 2>&1 &
# ARCHIVE is the stage's result archive (screen, full, confirm) or - for none. The stage script runs with
# STOP_WHEN_DONE=0; this runner holds the pod for the download and stops it, as the script would. A
# failed stage stops the machine too, also with STOP_WHEN_DONE=0, unless STOP_IF_FAILED=0.
# Exit codes of a stage script: 0 (and any of DONE_CODES; for a confirmation half 8: its part done, the
# other half decides) done; 2 needs a look by hand (a seal or record that does not hold, a
# census or code that changed, packages that do not install): no retry; a code in WAIT_CODES (7: another
# pod is deciding) waits RETRY_MINUTES
# and runs again, for at most PENDING_HOURS (12) in all; anything else (a step stopped by its watchdog,
# an incomplete stage, a kill) is tried again after RETRY_MINUTES (10), STAGE_TRIES (3) times in all. The
# attempts are counted on the volume, so a runner started again goes on with the same budget; remove
# /workspace/status/NAME.attempts to give a stage a new one.
set -uo pipefail
cd "$(dirname "$0")"
source ./provider.sh || { echo "run_stage.sh: provider.sh is missing beside it" >&2; exit 2; }  # RunPod or Vast.ai: the ID and the stop
require_local_stage || exit 2
NAME=${1:?usage: run_stage.sh NAME ARCHIVE SCRIPT} ARCHIVE=${2:?} SCRIPT=${3:?}
# The same names watch_judge.py reads (AUD-023-API004).
[[ $NAME =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$ ]] ||
  { echo "invalid stage name: letters, digits, dots, hyphens and underscores, at most 64 characters" >&2; exit 2; }
case "$ARCHIVE" in screen|full|confirm|confirm-diagnostics|-) ;; *) echo "invalid archive name" >&2; exit 2 ;; esac
export VOLUME=${VOLUME:-/workspace}
export WORK=${WORK:-"$VOLUME/real-stego"}
STATUS=$VOLUME/status/$NAME.json
TRIES=${STAGE_TRIES:-3} WAIT=${RETRY_MINUTES:-10} WAIT_CODES=${WAIT_CODES:-7} DONE_CODES=${DONE_CODES:-0}
mkdir -p "$VOLUME/status"
say() { echo "$(date -u +%FT%TZ) run_stage $NAME: $*"; }
status() { # STATE REASON [EXIT]
  python3 -I -c 'import json, os, socket, sys, time
name, state, reason, code, attempt, tries, status = sys.argv[1:8]
record = dict(stage=name, state=state, reason=reason, last_exit=None if code == "" else int(code), attempt=int(attempt),
              tries=int(tries), updated=int(time.time()), generation=os.environ["STAGE_GENERATION"], peer_deadline=int(sys.argv[8]) or None, deadline=int(sys.argv[9]) or None, run_id=os.environ.get("STAGE_RUN_ID", ""),
              outcome=sys.argv[10] or None, archive=sys.argv[11], archive_sha256=sys.argv[12], archive_generation=sys.argv[13], work=os.environ["WORK"],
              host=socket.gethostname(), pod=os.environ.get("RUNPOD_POD_ID") or os.environ.get("CONTAINER_ID", ""))
open(status + ".part", "w").write(json.dumps(record) + "\n")
os.replace(status + ".part", status)' "$NAME" "$1" "$2" "${3:-}" "$attempt" "$TRIES" "$STATUS" "$((pending_since > 0 ? pending_since + pending_limit : 0))" "${deadline:-0}" "${outcome:-}" "$ARCHIVE" "${published:--}" "${published_generation:--}" 2> /dev/null ||
    say "the status file could not be written"
  say "$1: $2"
}
# Two lines per attempt in status/ledger.jsonl, when it began and when it ended, with the machine: the
# time each stage took, packed with the results (pack_results.sh).
ledger() { # EVENT [EXIT]
  local gpus
  gpus=$(timeout -k 5 20 nvidia-smi --query-gpu=name --format=csv,noheader 2> /dev/null | paste -sd, -)
  printf '{"stage":"%s","event":"%s","attempt":%d,"time":%d,"exit":%s,"host":"%s","machine":"%s","provider":"%s","vcpu":%d,"gpus":"%s"}\n' \
    "$NAME" "$1" "$attempt" "$(date +%s)" "${2:-null}" "$(hostname)" "$(machine_id)" "$(provider)" "$(nproc)" "$gpus" \
    >> "$VOLUME/status/ledger.jsonl" 2> /dev/null || say "the ledger could not be written"
}
# One runner per named stage. The lock inode stays in place across restarts. A busy lock is reported
# (AUD-020-BLD002).
budget=$VOLUME/status/$NAME.attempts
exec 8>>"$budget.lock" || exit 2
flock -n -E 7 8 || {
  rc=$?
  [ "$rc" != 7 ] ||
    say "ANOTHER RUNNER OF THIS STAGE, or a process that one of its attempts left, holds $budget.lock: nothing was started; let it end or stop it, then start this runner again"
  exit "$rc"
}
save_budget() {
  printf '%s %s %s %s\n' "$attempt" "$pending_since" "$terminal" "$retry_at" > "$budget.part" &&
    mv -f "$budget.part" "$budget" || { say "cannot persist retry budget"; exit 2; }
}
attempt=0 pending_since=0 terminal=0 retry_at=0 pending_limit=0
export STAGE_GENERATION
STAGE_GENERATION=$(cat /proc/sys/kernel/random/uuid)
preflight_exit() {
  local code=$?
  [ "$code" = 0 ] && return
  attempt=0 pending_since=0
  status failed "stage preflight failed, see $NAME.log" "$code"
  if [ "${STOP_IF_FAILED:-1}" = 1 ] && [ "$(provider)" != none ]; then
    if [ "$(provider)" = vast ]; then
      timeout -k 10 "${MANIFEST_MINUTES:-90}m" bash -c 'source ./provider.sh && manifest "$1" "$2"' _ "$VOLUME"         "after stage $NAME (failed) instance $(machine_id) generation $STAGE_GENERATION archive - -" >/dev/null ||
        say "could not record the recovery manifest; retain the source disk"
    fi
    stop_machine ||
      status stop_failed "preflight failed and the machine could not stop; check $(console)" "$code"
  fi
}
trap preflight_exit EXIT
# unlisted_entries: what this package folder holds besides the files its manifest lists, the manifest and
# PACK-IDENTITY, the folders of the listed files and the declared build outputs, the cargo target folders
# (the CPU stage checks their binaries against its own record). Python's bytecode caches are removed
# first: an interpreter would read a planted one in place of a listed module. Prints what it found and
# fails when there is something, or when the manifest does not read.
unlisted_entries() {
  python3 -I -c 'import os, re, shutil, stat, sys
builds = {"stego-core/target", "stego-next/target"}
listed, folders = set(), set()
with open("PACK-FILES.sha256", encoding="utf-8") as stream:
    for line in stream:
        found = re.fullmatch(r"[0-9a-f]{64}  \./([^\n]+)\n", line)
        if not found or os.path.normpath(found.group(1)) != found.group(1) or found.group(1).startswith(".."):
            sys.exit("PACK-FILES.sha256 holds a line that is not a digest and a ./ path")
        listed.add(found.group(1))
for path in listed:
    while (path := os.path.dirname(path)):
        folders.add(path)
extra = []
for root, dirs, files in os.walk("."):
    here = os.path.normpath(root)
    keep = []
    for name in dirs:
        rel = name if here == "." else here + "/" + name
        if os.path.islink(os.path.join(root, name)):
            extra.append(rel)
        elif rel in folders:
            keep.append(name)
        elif name == "__pycache__":
            shutil.rmtree(os.path.join(root, name))
        elif rel not in builds:
            extra.append(rel + "/")
    dirs[:] = keep
    for name in files:
        rel = name if here == "." else here + "/" + name
        if not ((rel in listed or rel in ("PACK-FILES.sha256", "PACK-IDENTITY"))
                and stat.S_ISREG(os.lstat(os.path.join(root, name)).st_mode)):
            extra.append(rel)
extra.sort()
print(" ".join(ascii(e) for e in extra[:20]) + (f" and {len(extra) - 20} more" if len(extra) > 20 else ""))
sys.exit(3 if extra else 0)'
}
# The deployment package (AUD-013-BLD003, AUD-020-BLD001): with EXPECTED_PACK_IDENTITY set, in a folder with
# an identity file, or on a provider's machine, the stage starts only from a verified package: its identity
# file and its manifest name EXPECTED_PACK_IDENTITY, every listed file has its digest, and the folder holds
# nothing else (unlisted_entries).
if [ -n "${EXPECTED_PACK_IDENTITY:-}" ] || [ -f PACK-IDENTITY ] || [ "$(provider)" != none ]; then
  [ -n "${EXPECTED_PACK_IDENTITY:-}" ] ||
    { say "a deployment package (or a provider's machine) needs EXPECTED_PACK_IDENTITY, the package's independently recorded identity"; exit 2; }
  [ -f PACK-IDENTITY ] && [ -f PACK-FILES.sha256 ] ||
    { say "EXPECTED_PACK_IDENTITY is set, but this folder has no PACK-IDENTITY and PACK-FILES.sha256: it is not a verified deployment package"; exit 2; }
  [ "$(cat PACK-IDENTITY)" = "$EXPECTED_PACK_IDENTITY" ] &&
    [ "$(sha256sum PACK-FILES.sha256 | cut -c1-64)" = "$EXPECTED_PACK_IDENTITY" ] &&
    sha256sum --quiet --strict -c PACK-FILES.sha256 || { say "deployment package differs from EXPECTED_PACK_IDENTITY"; exit 2; }
  unlisted=$(unlisted_entries) ||
    { say "THE DEPLOYMENT PACKAGE HOLDS WHAT ITS MANIFEST DOES NOT LIST: ${unlisted:-the manifest does not read}; nothing was started"; exit 2; }
fi
child=
cleanup_stage_groups() {
  local signal=$1 record group
  [ -n "${STAGE_GROUPS:-}" ] || return 0
  for record in "$STAGE_GROUPS"/*; do
    [ -f "$record" ] || continue
    read -r group < "$record" || continue
    [[ $group =~ ^[1-9][0-9]+$ ]] || continue
    kill "-$signal" -- "-$group" 2>/dev/null || true
    # Each recorded group leads a session of its own (setsid). A command that moved into a process group of
    # its own inside that session, as coreutils timeout does, is reached by the session (AUD-020-BLD002).
    pkill "-$signal" -s "$group" 2>/dev/null || true
  done
}
groups_alive() {
  local record group
  [ -n "${STAGE_GROUPS:-}" ] || return 1
  for record in "$STAGE_GROUPS"/*; do
    [ -f "$record" ] || continue
    read -r group < "$record" || continue
    [[ $group =~ ^[1-9][0-9]+$ ]] || continue
    if kill -0 -- "-$group" 2>/dev/null || pgrep -s "$group" > /dev/null 2>&1; then return 0; fi
  done
  return 1
}
interrupted() {
  local code=$1
  trap - EXIT
  trap '' TERM INT HUP
  if [ -n "${STAGE_GROUPS:-}" ]; then
    rm -f "$STAGE_GROUPS/active"
    cleanup_stage_groups TERM
  fi
  if [ -n "$child" ]; then kill -TERM -- "-$child" 2>/dev/null || true; fi
  if [ -n "${STAGE_GROUPS:-}$child" ]; then
    sleep "${WATCH_LEFTOVER_GRACE:-5}"
    cleanup_stage_groups KILL
  fi
  if [ -n "$child" ]; then
    kill -KILL -- "-$child" 2>/dev/null || true
    wait "$child" 2>/dev/null || true
  fi
  outcome=failed
  if [ "${STOP_IF_FAILED:-1}" = 1 ] && [ "$(provider)" != none ]; then
    status failed "stage interrupted; requesting shutdown" "$code"
    stop_machine || status stop_failed "stage interrupted; provider shutdown failed" "$code"
  else
    status failed "stage interrupted" "$code"
  fi
  exit "$code"
}
trap 'interrupted 143' TERM
trap 'interrupted 130' INT
trap 'interrupted 129' HUP
if [ -e "$budget" ]; then
  read -r attempt pending_since terminal retry_at < "$budget" || { say "unreadable retry budget"; exit 2; }
  pending_since=${pending_since:-0} terminal=${terminal:-0} retry_at=${retry_at:-0}  # older files contain only attempts
fi
for number in "$attempt" "$pending_since" "$terminal" "$retry_at"; do
  [[ "$number" =~ ^[0-9]+$ ]] || { say "invalid retry budget in $budget"; exit 2; }
done
new_generation() { cat /proc/sys/kernel/random/uuid; }
export STAGE_GENERATION
STAGE_GENERATION=$(new_generation) || exit 2
pending_limit=$((${PENDING_HOURS:-12} * 3600))
state=failed reason= code=1 outcome=
# The training result survives failure of a later download/stop. Commit it before removing the
# attempt budget, so a restarted supervisor can finish without issuing another training command.
post=$VOLUME/status/$NAME.finalizing
logical_run=${STAGE_RUN_ID:-$(machine_id)}
case "${SCRIPT##*/}" in
  cpu_stage.sh|screen_gpu.sh|gpu_stage.sh|confirm_stage.sh)
    if [ -n "${PYTHON_WHEELHOUSE:-}" ]; then
      STAGE_PYTHON_LOCK_SHA256=$(sha256sum "$PYTHON_WHEELHOUSE/requirements.lock" | cut -d' ' -f1) || exit 2
      [ -n "$STAGE_PYTHON_LOCK_SHA256" ] || exit 2
      export STAGE_PYTHON_LOCK_SHA256
    fi
    args=(--work "$WORK")
    [ "${SCRIPT##*/}" != cpu_stage.sh ] || args+=(--initialize)
    if [ "${SCRIPT##*/}" = screen_gpu.sh ] && [ -z "${WORKERS:-}" ]; then
      available=$(cores) || exit 2
      export WORKERS=$((available > 8 ? 8 : available))
    fi
    identity=$(timeout -k 30 "${RECIPE_MINUTES:-90}m" python3 -I source_roster.py "${args[@]}" --stage-recipe "$SCRIPT") || { say "photo source inventory or stage recipe invalid"; exit 2; }
    # An old completion receipt cannot acknowledge work on a different photo inventory.
    logical_run="$logical_run:${identity%% *}:${STAGE:-main}:${CONTROL:-0}:${SHARD:-}"
    ;;
esac
hold_until=0 published=- published_generation=-
if [ -f "$post" ]; then
  mapfile -t saved < "$post" || exit 2
  [[ "${#saved[@]}" = 4 || "${#saved[@]}" = 6 || "${#saved[@]}" = 7 ]] || { say "invalid finalization record"; exit 2; }
  archive_valid=1
  if [ "$ARCHIVE" != - ] && [ "${saved[1]}" != 8 ]; then
    archive_valid=0
    if [ "${saved[4]:-}" = "$ARCHIVE" ] && archive_current "$VOLUME" "$ARCHIVE" "${saved[5]:-}" "${saved[6]:-}"; then
      archive_valid=1
    fi
  fi
  if [ "${saved[3]}" = "$logical_run" ] && [ "$archive_valid" = 1 ]; then
    attempt=${saved[0]} code=${saved[1]} hold_until=${saved[2]}
    for number in "$attempt" "$code" "$hold_until"; do [[ "$number" =~ ^[0-9]+$ ]] || exit 2; done
    published=${saved[5]:--}
    published_generation=${saved[6]:--}
    state=done reason="resuming finalization of the completed stage (exit $code)"
  fi
fi
while [ "$state" != done ]; do
  if [ "$terminal" != 0 ] || [ "$attempt" -ge "$TRIES" ]; then
    reason="attempt budget closed ($attempt of $TRIES, last code $terminal); explicit reset required"
    break
  fi
  if [ "$pending_since" -gt 0 ] && [ $(($(date +%s) - pending_since)) -ge "$pending_limit" ]; then
    reason="peer wait expired after ${PENDING_HOURS:-12} h"
    break
  fi
  remaining=$((retry_at - $(date +%s)))
  if [ "$remaining" -gt 0 ]; then sleep "$remaining" 8>&-; continue; fi
  retry_at=0
  attempt=$((attempt + 1))
  save_budget
  STAGE_GENERATION=$(new_generation) || exit 2
  if [ "$(provider)" = vast ]; then rm -f "$VOLUME/.transfer/MANIFEST.info" || exit 2; fi
  status running "attempt $attempt of $TRIES: $SCRIPT"
  export STAGE_GROUPS="$VOLUME/status/$NAME.$STAGE_GENERATION.groups"
  mkdir "$STAGE_GROUPS" && touch "$STAGE_GROUPS/active" || exit 2
  export STAGE_EXPORT_RECEIPT="$VOLUME/status/$NAME.$STAGE_GENERATION.export"
  ledger began
  STOP_WHEN_DONE=0 setsid bash -c '
    set -eu
    groups=$1
    shift
    printf "%s\n" "$$" > "$groups/$$"
    [ -f "$groups/active" ] || exit 143
    exec bash "$@"
  ' _ "$STAGE_GROUPS" "$SCRIPT" 7<&8 8>&- 5>&- &
  child=$!
  wait "$child"
  code=$?
  # Nothing of this attempt outlives it: no group starts any more, and the stage's own group and every group
  # it registered get TERM, a grace and KILL before their records go, so that no leftover keeps the runner's
  # lock or works on (AUD-002-BLD003, AUD-020-BLD002).
  rm -f "$STAGE_GROUPS/active"
  if groups_alive; then
    cleanup_stage_groups TERM
    sleep "${WATCH_LEFTOVER_GRACE:-5}"
    cleanup_stage_groups KILL
  fi
  child=
  rm -f "${STAGE_GROUPS:?}"/*
  rmdir "$STAGE_GROUPS" 2>/dev/null || true
  ledger ended "$code"
  if [[ " $DONE_CODES " == *" $code "* ]]; then
    state=done reason="the stage ended successfully (exit $code)"
    hold_until=$(($(date +%s) + ${HOLD_HOURS:-3} * 3600))
    published=- published_generation=-
    if [ "$ARCHIVE" != - ] && [ "$code" != 8 ]; then
      if ! read -r exported published published_generation < "$STAGE_EXPORT_RECEIPT" ||
          [ "$exported" != "$ARCHIVE" ] || ! archive_current "$VOLUME" "$ARCHIVE" "$published" "$published_generation"; then
        state=failed code=3 reason="completed stage has no matching publication receipt"
        break
      fi
    fi
    printf '%s\n' "$attempt" "$code" "$hold_until" "$logical_run" "$ARCHIVE" "$published" "$published_generation" > "$post.part" &&
      mv -f "$post.part" "$post" || exit 2
    rm -f "$budget" || exit 2
    break
  elif [ "$code" = 2 ]; then
    reason="exit 2: look at the end of $VOLUME/$NAME.log by hand"
    break
  elif [[ " $WAIT_CODES " == *" $code "* ]]; then
    attempt=$((attempt - 1))
    [ "$pending_since" -gt 0 ] || pending_since=$(date +%s)
    remaining=$((pending_since + pending_limit - $(date +%s)))
    [ "$remaining" -gt 0 ] || { reason="peer wait expired"; break; }
    retry_at=$(($(date +%s) + (WAIT * 60 < remaining ? WAIT * 60 : remaining)))
    save_budget
    status waiting "exit $code: waiting for another pod or the other half" "$code"
    continue
  elif [ "$attempt" -ge "$TRIES" ]; then
    reason="exit $code on attempt $attempt of $TRIES: attempts used up; see $VOLUME/$NAME.log"
    break
  fi
  retry_at=$(($(date +%s) + WAIT * 60))
  save_budget
  status retrying "exit $code on attempt $attempt of $TRIES; next attempt in $WAIT minutes" "$code"
done
if [ "$state" = done ]; then rm -f "$budget" || exit 2; fi
if [ "$state" = failed ]; then
  [ "$terminal" != 0 ] || terminal=${code:-1}
  save_budget
fi
outcome=$state
status "$state" "$reason" "${code:-}"
# Whether this machine stops now: after a done stage unless STOP_WHEN_DONE=0, and after a failed one
# unless STOP_IF_FAILED=0, since nothing else will start on it (the next stage of a chain runs only
# after a done one). Only a driver that stops the machine itself sets STOP_IF_FAILED=0.
stopping=0
if [ "$state" = done ]; then
  [ "${STOP_WHEN_DONE:-1}" = 1 ] && stopping=1
else
  [ "${STOP_IF_FAILED:-1}" = 1 ] && stopping=1
fi
[ "$(provider)" = none ] && stopping=0
if [ "$stopping" = 1 ] && [ "$(provider)" = vast ]; then
  # A stopped Vast instance may not get its GPUs back; its disk can then still be copied to another one
  # and checked against this manifest (vast_transfer.sh). It comes before the download, so that
  # fetch_results.sh takes its digests to the laptop with the results.
  deadline=$(($(date +%s) + ${MANIFEST_MINUTES:-90} * 60)) status stopping "$reason; the SHA-256 manifest of $VOLUME before the shutdown" "${code:-}"
  archive_hash=$published
  manifest_generation=$STAGE_GENERATION
  [ "$published_generation" = - ] || manifest_generation=$published_generation
  timeout -k 10 "${MANIFEST_MINUTES:-90}m" bash -c 'source ./provider.sh && manifest "$1" "$2"' _ "$VOLUME" "after stage $NAME ($state) instance $(machine_id) generation $manifest_generation archive $ARCHIVE $archive_hash" > /dev/null 2>&1 ||
    say "NO MANIFEST of $VOLUME: vast_transfer.sh makes one if this instance starts again"
fi
# The download, then the stop (the disk keeps every file either way).
if [ "$state" = done ] && [ "${code:-}" != 8 ] && [ "$ARCHIVE" != - ] && [ -f "$VOLUME/results-$ARCHIVE.tar.sha256" ]; then
  want=$published
  until=$hold_until
  deadline=$until status downloading "$reason; waiting for the download of results-$ARCHIVE.tar up to ${HOLD_HOURS:-3} h" "${code:-}"
  want="$want $published_generation"
  while [ "$(cat "$VOLUME/DOWNLOADED-$ARCHIVE" 2> /dev/null)" != "$want" ] && [ "$(date +%s)" -lt "$until" ]; do sleep "${DOWNLOAD_POLL_SECONDS:-60}"; done
  [ "$(cat "$VOLUME/DOWNLOADED-$ARCHIVE" 2> /dev/null)" = "$want" ] && say "downloaded and checked" || say "NOT DOWNLOADED within ${HOLD_HOURS:-3} h"
fi
if [ "$stopping" = 1 ]; then
  deadline=$(($(date +%s) + 400)) status stopping "$reason; requesting the shutdown of this $(provider) machine" "${code:-}"
  # The request only: the laptop's observer confirms the stop from the provider's record (watch_pods.sh).
  trap - EXIT
  if { exec 6>>"$VOLUME/status/$NAME.stop.log"; } 2>/dev/null; then :; else exec 6>&2; fi
  if ! stop_machine >&6 2>&1; then
    status stop_failed "$reason; COULD NOT STOP THE POD: stop it in $(console) (the stop's output: $VOLUME/status/$NAME.stop.log)" "${code:-}"
    exit 1
  fi
else
  status "$state" "$reason" "${code:-}"
fi
if [ "$state" = done ]; then
  # A successful stop command only accepts the request. A still-reachable pod may need a
  # second stop. Keep the completed work for this logical run until it can no longer restart.
  if [ "$stopping" != 1 ]; then rm -f "$post" || exit 2; fi
fi
trap - EXIT
[ "$state" = done ]
