# Sourced by cpu_stage.sh, gpu_stage.sh, screen_gpu.sh and confirm_stage.sh: outer guards for a long
# Python run, which its own time check cannot give when a data loader, a worker pool or a read of the
# network volume blocks, and the time limit of the setup commands (setup, below).
#   watched LOG MAX_MINUTES STALL_MINUTES command...
# runs the command in its own process group with its output appended to LOG, and stops the whole
# group (data-loader workers included) when it runs longer than MAX_MINUTES or LOG has not grown for
# STALL_MINUTES. Returns the command's status, 124 after the time limit, 125 after a stall. However the
# command ends, whatever is left of its group (a worker it started and did not reap) is stopped too
# (AUD-002-BLD003); the command's own status is kept.
watched() { _watched "$@"; local s=$?; unwatch_group; return "$s"; }
_watched() {
  local log=$1 max=$2 stall=$3 pid start now age status
  shift 3
  [ "$BASHPID" = "$$" ] || arm_cancel
  # A background job of a script is not a group leader, so setsid runs the command itself (no fork)
  # and its process ID is the new group's ID.
  launch_watched "$@" >> "$log" 2>&1 &
  pid=$!
  WATCHED_GROUP=$pid
  start=$(date +%s)
  status=
  while kill -0 "$pid" 2> /dev/null; do
    sleep "${WATCH_POLL:-30}"
    now=$(date +%s)
    age=$((now - $(stat -c %Y "$log" 2> /dev/null || echo "$now")))
    if [ $((now - start)) -gt $((max * 60)) ]; then
      echo "$(date -u +%FT%TZ) TIME LIMIT of $max minutes reached: stopping $1" | tee -a "$log"
      status=124
    elif [ "$age" -gt $((stall * 60)) ]; then
      echo "$(date -u +%FT%TZ) NO PROGRESS for $stall minutes in $log: stopping $1" | tee -a "$log"
      status=125
    fi
    if [ -n "$status" ]; then
      kill -TERM -- "-$pid" 2> /dev/null
      sleep "${WATCH_GRACE:-30}"
      kill -KILL -- "-$pid" 2> /dev/null
      wait "$pid" 2> /dev/null
      return "$status"
    fi
  done
  wait "$pid"
  status=$?
  # The leader has ended; stop any of its group still running (TERM, then KILL after a short grace).
  if kill -0 -- "-$pid" 2> /dev/null; then
    kill -TERM -- "-$pid" 2> /dev/null
    sleep "${WATCH_LEFTOVER_GRACE:-5}"
    kill -KILL -- "-$pid" 2> /dev/null
  fi
  return "$status"
}

# watched_progress FILE STALE_SECONDS command...: for a command that rewrites FILE while it is healthy
# (make_stego.py --progress: a thread of its own writes it every half minute). The command runs in its
# own process group, and the whole group is killed when FILE has not been written for STALE_SECONDS:
# the command is alive but wedged, whatever its shell and its children look like (AUD-001-BLD003).
# Returns the command's status, or 125 after a stall. FILE is removed before the start and at the end;
# until the command writes it for the first time, its start counts.
watched_progress() { _watched_progress "$@"; local s=$?; unwatch_group; return "$s"; }
_watched_progress() {
  local file=$1 stale=$2 pid start now seen status
  shift 2
  [ "$BASHPID" = "$$" ] || arm_cancel
  rm -f "$file"
  launch_watched "$@" &
  pid=$!
  WATCHED_GROUP=$pid
  start=$(date +%s)
  while kill -0 "$pid" 2> /dev/null; do
    sleep "${PROGRESS_POLL:-10}"
    kill -0 "$pid" 2> /dev/null || break
    now=$(date +%s)
    seen=$(stat -c %Y "$file" 2> /dev/null || echo "$start")
    if [ $((now - seen)) -gt "$stale" ]; then
      echo "$(date -u +%FT%TZ) NO PROGRESS: $file was not written for $stale s; stopping $1 and what it started"
      # KILL, not TERM: a stopped or blocked process answers nothing else.
      kill -KILL -- "-$pid" 2> /dev/null
      wait "$pid" 2> /dev/null
      rm -f "$file"
      return 125
    fi
  done
  wait "$pid"
  status=$?
  if kill -0 -- "-$pid" 2> /dev/null; then
    kill -TERM -- "-$pid" 2> /dev/null
    sleep "${WATCH_LEFTOVER_GRACE:-5}"
    kill -KILL -- "-$pid" 2> /dev/null
  fi
  rm -f "$file"
  return "$status"
}

# setup LOG command...: a setup command of a stage script (a package install, a system package, a build
# of the tools). pip's --timeout is per connection and its --retries per request, so nothing bounds
# the whole time of such a command, and the watchers of the long runs and the hold at the end of a
# stage do not cover this phase (AUD-001-BLD003). All the setup commands of one run of a stage script
# share SETUP_MINUTES (120) of elapsed time: the time of these commands and of the pauses between
# their tries, which are run through setup too, and none of the work the script does between them (a
# late install after hours of writing or training has what the earlier ones left). The command runs
# in its own process group with its output appended to LOG. When the shared time is spent, the whole
# group is stopped (TERM, then KILL), LOG
# says so and 124 is returned; a command that would start after that is not started and returns 124
# too. Otherwise the command's own status is returned, and what is left of its group is stopped. A
# command may return 124 of its own (timeout), so a caller that must know whether the time is spent
# looks at SETUP_LEFT, which is 0 or less from then on, after every setup call that did not succeed.
# Called in the script's own shell, never in a subshell: the time left is kept in SETUP_LEFT (seconds).
SETUP_LEFT=$((${SETUP_MINUTES:-120} * 60))
setup() { _setup "$@"; local s=$?; unwatch_group; return "$s"; }
_setup() {
  local log=$1 pid began=$SECONDS status
  shift
  [ "$BASHPID" = "$$" ] || arm_cancel
  if [ "$SETUP_LEFT" -le 0 ]; then
    echo "$(date -u +%FT%TZ) SETUP TIME of ${SETUP_MINUTES:-120} minutes is spent: $1 is not started" | tee -a "$log"
    return 124
  fi
  launch_watched "$@" >> "$log" 2>&1 &
  pid=$!
  WATCHED_GROUP=$pid
  while kill -0 "$pid" 2> /dev/null; do
    sleep "${SETUP_POLL:-2}"
    if [ $((SECONDS - began)) -ge "$SETUP_LEFT" ] && kill -0 "$pid" 2> /dev/null; then
      echo "$(date -u +%FT%TZ) SETUP TIME of ${SETUP_MINUTES:-120} minutes is spent: stopping $1 and what it started" | tee -a "$log"
      kill -TERM -- "-$pid" 2> /dev/null
      sleep "${WATCH_GRACE:-30}"
      kill -KILL -- "-$pid" 2> /dev/null
      wait "$pid" 2> /dev/null
      SETUP_LEFT=0
      return 124
    fi
  done
  wait "$pid"
  status=$?
  if kill -0 -- "-$pid" 2> /dev/null; then
    kill -TERM -- "-$pid" 2> /dev/null
    sleep "${WATCH_LEFTOVER_GRACE:-5}"
    kill -KILL -- "-$pid" 2> /dev/null
  fi
  SETUP_LEFT=$((SETUP_LEFT - (SECONDS - began)))
  return "$status"
}

# supervised LOG PROGRESS IDLE_MINUTES MAX_MINUTES command...: like watched, but the proof that the command
# works is PROGRESS, which it rewrites for every finished unit of work (workdone.py; PROGRESS_FILE names it
# to the command), not its log: a command that only prints is stopped too (AUD-006-BLD002). The whole
# group is stopped (TERM, then KILL) after MAX_MINUTES (124) or IDLE_MINUTES without a unit done (125;
# until the first unit, the command's start counts).
supervised() { _supervised "$@"; local s=$?; unwatch_group; return "$s"; }
_supervised() {
  local log=$1 file=$2 idle=$3 max=$4 pid start now seen status unit=${SUPERVISE_UNIT:-60}  # seconds per "minute": probes only
  shift 4
  [ "$BASHPID" = "$$" ] || arm_cancel
  [ -z "${STAGE_GENERATION:-}" ] || file="$(dirname "$file")/$STAGE_GENERATION/${file##*/}"
  mkdir -p "$(dirname "$file")"
  rm -f "$file"
  PROGRESS_FILE=$file launch_watched "$@" >> "$log" 2>&1 &
  pid=$!
  WATCHED_GROUP=$pid
  start=$(date +%s)
  status=
  while kill -0 "$pid" 2> /dev/null; do
    sleep "${WATCH_POLL:-30}"
    now=$(date +%s)
    seen=$(stat -c %Y "$file" 2> /dev/null || echo "$start")
    if [ $((now - start)) -gt $((max * unit)) ]; then
      echo "$(date -u +%FT%TZ) TIME LIMIT of $max minutes reached: stopping $1" | tee -a "$log"
      status=124
    elif [ $((now - seen)) -gt $((idle * unit)) ]; then
      echo "$(date -u +%FT%TZ) NO WORK DONE for $idle minutes (last: $(cat "$file" 2> /dev/null || echo none)): stopping $1" | tee -a "$log"
      status=125
    fi
    if [ -n "$status" ]; then
      kill -TERM -- "-$pid" 2> /dev/null
      sleep "${WATCH_GRACE:-30}"
      kill -KILL -- "-$pid" 2> /dev/null
      wait "$pid" 2> /dev/null
      return "$status"
    fi
  done
  wait "$pid"
  status=$?
  if kill -0 -- "-$pid" 2> /dev/null; then
    kill -TERM -- "-$pid" 2> /dev/null
    sleep "${WATCH_LEFTOVER_GRACE:-5}"
    kill -KILL -- "-$pid" 2> /dev/null
  fi
  return "$status"
}

# state WHAT [UNTIL_EPOCH]: what the stage does now, for the observer (RUNPOD.md): $WORK/progress/stage.json,
# whole, with the time, and for a wait (a peer pod, a download) its deadline.
state() {
  [ -n "${WORK:-}" ] || return 0
  local dir="$WORK/progress${STAGE_GENERATION:+/$STAGE_GENERATION}"
  mkdir -p "$dir" 2> /dev/null &&
    python3 -I -c 'import json,sys,time; print(json.dumps(dict(what=sys.argv[1], at=int(time.time()), until=int(sys.argv[2]) if sys.argv[2] else None)))' \
      "$1" "${2:-}" > "$dir/stage.json.part.$$" && mv "$dir/stage.json.part.$$" "$dir/stage.json"
  return 0
}

# A stage stopped from outside (TERM, INT, HUP) stops the command in work too: that command runs in a
# process group of its own, which a signal to the stage does not reach (AUD-002-BLD003). The stage's
# background jobs (a worker per GPU, a heartbeat) get TERM and are waited for; bash resets traps in a
# background job, so a worker arms its own on its first watched command.
WATCHED_GROUP=
launch_watched() {
  if [ -z "${STAGE_GROUPS:-}" ]; then
    exec setsid "$@"
  fi
  exec setsid bash -c '
    set -eu
    groups=$1
    shift
    printf "%s\n" "$$" > "$groups/$$"
    [ -f "$groups/active" ] || exit 143
    exec "$@"
  ' _ "$STAGE_GROUPS" "$@"
}
unwatch_group() {
  if [ -n "${STAGE_GROUPS:-}" ] && [ -n "$WATCHED_GROUP" ]; then rm -f "$STAGE_GROUPS/$WATCHED_GROUP"; fi
  WATCHED_GROUP=
}
cancel_watched() {
  local job
  for job in $(jobs -p); do kill -TERM "$job" 2> /dev/null; done
  if [ -n "$WATCHED_GROUP" ]; then
    kill -TERM -- "-$WATCHED_GROUP" 2> /dev/null
    sleep "${WATCH_LEFTOVER_GRACE:-5}"
    kill -KILL -- "-$WATCHED_GROUP" 2> /dev/null
  fi
  wait
  unwatch_group
  trap - "$1"
  kill "-$1" "$BASHPID"
}
arm_cancel() {
  local sig
  for sig in TERM INT HUP; do
    # shellcheck disable=SC2064 # the signal's name is meant to be fixed now
    trap "cancel_watched $sig" "$sig"
  done
}
arm_cancel

# cnn_complete DIR: the network screening's two files are there and read as what screen_cnn.py writes
# (a ranking alone, or a file cut short, is not a finished screening; AUD-004-BLD006): every candidate
# scored, and the pilot's measured speed, batch and, on a GPU, memory.
cnn_complete() {
  (cd "$1" && [ -s best.pt ] && [ -s last.pt ] &&
    grep -Eq '^[[:xdigit:]]{64}  best[.]pt$' checkpoints.sha256 &&
    grep -Eq '^[[:xdigit:]]{64}  last[.]pt$' checkpoints.sha256 &&
    grep -Eq '^[[:xdigit:]]{64}  cnn_ranking[.]json$' checkpoints.sha256 &&
    grep -Eq '^[[:xdigit:]]{64}  pilot[.]json$' checkpoints.sha256 &&
    grep -Eq '^[[:xdigit:]]{64}  inputs[.]json[.]gz$' checkpoints.sha256 &&
    sha256sum --quiet -c checkpoints.sha256) || return 1
  python3 -I -c 'import json, sys
r, p = (json.load(open(f)) for f in sys.argv[1:])
names, ranking = r.get("candidates") or [], r.get("ranking") or {}
scored = bool(names) and all(isinstance(ranking.get(n), dict) and ranking[n].get("pairs", 0) > 0
                             and ranking[n].get("pe") is not None for n in names)
measured = (p.get("model") and p.get("batch_pairs", 0) > 0 and p.get("epochs", 0) > 0
            and p.get("minutes_per_epoch", 0) > 0 and p.get("train_pairs_per_second", 0) > 0
            and (p.get("peak_gb") is not None or p.get("device") == "cpu"))
sys.exit(0 if scored and measured else 1)' "$1/cnn_ranking.json" "$1/pilot.json" 2> /dev/null
}

# code_guard FILE: results on the volume are reused by the presence of their files, so a stage must not
# mix the results of two versions of the scripts. The first run records the scripts' fingerprint in
# FILE; a later run of other scripts stops, unless ALLOW_CODE_CHANGE=1 (a deliberate fix of a step
# whose results are not on the volume yet).
code_guard() {
  local file=$1 now
  now=$(ls ./*.py ./*.sh | LC_ALL=C sort | xargs -d '\n' sha256sum | sha256sum | cut -c1-16)
  if [ -f "$file" ] && [ "$(cat "$file")" != "$now" ]; then
    if [ "${ALLOW_CODE_CHANGE:-0}" != 1 ]; then
      echo "$(date -u +%FT%TZ) CODE CHANGED since this stage began ($(cat "$file"), now $now): use the old pack, or rerun with ALLOW_CODE_CHANGE=1 if the change only touches steps not yet done"
      return 1
    fi
    echo "$(date -u +%FT%TZ) code changed since this stage began; going on (ALLOW_CODE_CHANGE=1)"
  fi
  echo "$now" > "$file"
}


# Preserve the parent CUDA mask before assigning a single visible device to each worker.
configure_cuda() {
  local selectors
  selectors=$(python3 -I source_roster.py --cuda-slots) || return 2
  read -r -a CUDA_SLOTS <<< "$selectors"
  [ "${#CUDA_SLOTS[@]}" -gt 0 ] || return 2
  if [ "${CUDA_SLOTS[0]}" = cpu ]; then CUDA_SLOTS=(''); fi
  GPUS=${#CUDA_SLOTS[@]}
}

# Install the selected, fully hashed wheel set into an isolated environment on this runner.
locked_python() {
  if [ -z "${PYTHON_WHEELHOUSE:-}" ] || [ ! -r "$PYTHON_WHEELHOUSE/requirements.lock" ]; then
    echo "Set PYTHON_WHEELHOUSE to the approved wheel directory with requirements.lock" >&2
    return 2
  fi
  local env lock selected
  lock="$PYTHON_WHEELHOUSE/requirements.lock"
  selected=$(sha256sum "$lock" | cut -d' ' -f1) || return 2
  [ "$selected" = "${STAGE_PYTHON_LOCK_SHA256:-$selected}" ] || {
    echo "the wheel lock changed after stage preflight" >&2
    return 2
  }
  env=$(mktemp -d "${TMPDIR:-/tmp}/stego-python.XXXXXX") || return 2
  cp "$lock" "$env/requirements.lock" &&
    [ "$(sha256sum "$env/requirements.lock" | cut -d' ' -f1)" = "$selected" ] &&
    python3 -m venv "$env" &&
    "$env/bin/python" -m pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: \
      --no-index --require-hashes --find-links "$PYTHON_WHEELHOUSE" -r "$env/requirements.lock" &&
    "$env/bin/python" -m pip check || { rm -rf -- "$env"; return 2; }
  export PATH="$env/bin:$PATH"
  export STEGO_PYTHON_LOCK_SHA256
  STEGO_PYTHON_LOCK_SHA256=$selected
}
