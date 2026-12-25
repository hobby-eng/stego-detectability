# Sourced by cpu_stage.sh, gpu_stage.sh, screen_gpu.sh and confirm_stage.sh: outer guards for a long
# Python run, which its own time check cannot give when a data loader, a worker pool or a read of the
# network volume blocks, and the time limit of the setup commands (setup, below).
#   watched LOG MAX_MINUTES STALL_MINUTES command...
# runs the command in its own process group with its output appended to LOG, and stops the whole
# group (data-loader workers included) when it runs longer than MAX_MINUTES or LOG has not grown for
# STALL_MINUTES, counted from the start of this run when LOG is older (AUD-023-FUN008). Returns the
# command's status, 124 after the time limit, 125 after a stall. A command that has ended by the time it is
# looked at keeps its own status, however late that is (AUD-023-FUN007). However the
# command ends, whatever is left of its group (a worker it started and did not reap) is stopped too
# (AUD-002-BLD003); the command's own status is kept.
watched() { _watched "$@"; local s=$?; unwatch_group; return "$s"; }
_watched() {
  local log=$1 max=$2 stall=$3 pid start now seen age status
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
    kill -0 "$pid" 2> /dev/null || break
    now=$(date +%s)
    seen=$(stat -c %Y "$log" 2> /dev/null || echo "$start")
    age=$((now - (seen > start ? seen : start)))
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
    kill -0 "$pid" 2> /dev/null || break  # it ended by itself: its own status counts (AUD-023-FUN007)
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

# timed SECONDS command...: a timed step of a stage. The command runs in a process group of its own,
# registered with the runner (launch_watched), with the caller's output; after SECONDS the whole group is
# stopped (TERM, then KILL after WATCH_GRACE) and 124 returned, and whatever is left of the group when the
# command ends is stopped too, so that no part of a timed step outlives it (AUD-020-BLD002). Otherwise the
# command's own status is returned.
timed() { _timed "$@"; local s=$?; unwatch_group; return "$s"; }
_timed() {
  local limit=$1 pid began=$SECONDS status
  shift
  [ "$BASHPID" = "$$" ] || arm_cancel
  launch_watched "$@" &
  pid=$!
  WATCHED_GROUP=$pid
  while kill -0 "$pid" 2> /dev/null; do
    sleep 1
    if [ $((SECONDS - began)) -ge "$limit" ] && kill -0 "$pid" 2> /dev/null; then
      echo "$(date -u +%FT%TZ) TIME LIMIT of $limit s reached: stopping $1 and what it started" >&2
      kill -TERM -- "-$pid" 2> /dev/null
      sleep "${WATCH_GRACE:-30}"
      kill -KILL -- "-$pid" 2> /dev/null
      wait "$pid" 2> /dev/null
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
  return "$status"
}

# lock_work KIND [shared IDENTITY MEMBER]: the lock of the work folder, held until the stage ends and by what
# it starts: $WORK/.stage.lock on fd 4, exclusive, or shared by the members of one stage: the pods of one
# sharded CPU stage (KIND development, IDENTITY its STAGE and shard count, MEMBER its shard index) and the
# two halves of a confirmation (KIND confirmation, MEMBER its PART). A shared holder also holds its stage's
# lock ($WORK/.stage-KIND.IDENTITY.lock, fd 3) and its member's, exclusive ($WORK/.stage-member.KIND.IDENTITY.
# MEMBER.lock, fd 10: fd 7 carries the runner's own lock, run_stage.sh), and makes sure that no other stage
# holds its own: development and confirmation never
# share the folder, nor do two different stages or two holders of one member (two first pods, two GPU
# halves). A stage started again in the same process tree (the confirmation's publication) keeps the locks
# it inherits. A busy folder is reported; returns 2 then (AUD-020-FUN018).
lock_work() {
  local kind=$1 mode=-x identity= member= own= mine= file
  if [ "${2:-}" = shared ]; then
    mode=-s identity=$(printf '%s' "${3:-}" | tr -c 'A-Za-z0-9_-' '_') member=$(printf '%s' "${4:-}" | tr -c 'A-Za-z0-9_-' '_')
    [ -n "$identity" ] && [ -n "$member" ] || { echo "lock_work: a shared lock needs the stage and the member" >&2; return 2; }
    own="$WORK/.stage-$kind.$identity.lock" mine="$WORK/.stage-member.$kind.$identity.$member.lock"
  fi
  [ -d "$WORK" ] || { echo "$(date -u +%FT%TZ) no work folder $WORK" >&2; return 2; }
  if ! [[ /proc/self/fd/4 -ef "$WORK/.stage.lock" ]]; then exec 4>> "$WORK/.stage.lock" || return 2; fi
  if flock -n "$mode" 4; then
    [ "$mode" = -s ] || return 0
    if ! [[ /proc/self/fd/3 -ef "$own" ]]; then exec 3>> "$own" || return 2; fi
    if ! [[ /proc/self/fd/10 -ef "$mine" ]]; then exec 10>> "$mine" || return 2; fi
    # Its own stage's lock first, then the others free: of two stages that start together, at least the later
    # check sees the other's lock.
    if flock -n -s 3 && flock -n -x 10; then
      for file in "$WORK"/.stage-*.lock; do
        [ -e "$file" ] && [ "$file" != "$own" ] || continue
        case ${file##*/} in .stage-member.*) continue ;; esac
        flock -n -x "$file" true || { own=; break; }
      done
      [ -z "$own" ] || return 0
    fi
  fi
  echo "$(date -u +%FT%TZ) THE WORK FOLDER $WORK IS IN USE by another stage (it holds $WORK/.stage.lock or a lock beside it, .stage-*.lock): wait for it to end, or stop it, then start this stage again" >&2
  return 2
}

# development_open [WHAT]: whether the development work of $WORK may still change. It may not once the test is
# opened ($WORK/test-opened), the confirmation decided ($WORK/confirm.decided) or the development seal
# recorded ($VOLUME/RECORDED-dev). A development stage checks this at its start and again, under its lock on
# the work folder, just before a step that deletes or replaces development results (WHAT), which it then does
# not start. Says why and returns 1 when the work is closed (AUD-020-FUN018).
development_open() {
  local why=
  if [ -e "$WORK/test-opened" ]; then
    why="the test has been opened ($WORK/test-opened)"
  elif [ -e "$WORK/confirm.decided" ]; then
    why="the confirmation is decided ($WORK/confirm.decided)"
  elif [ -e "${VOLUME:-/workspace}/RECORDED-dev" ]; then
    why="the development seal is recorded (${VOLUME:-/workspace}/RECORDED-dev)"
  fi
  [ -n "$why" ] || return 0
  echo "$(date -u +%FT%TZ) DEVELOPMENT WORK IS CLOSED for $WORK: $why${1:+; $1 is not done}" >&2
  return 1
}

# optional FILE: whether the stage reads FILE, an optional input of its package folder: when it is there and,
# in a deployment package (one with PACK-FILES.sha256), listed in the package's manifest. A file there that
# the manifest does not list was added after packing and stops the stage (exit 2; AUD-020-BLD001).
optional() {
  [ -e "$1" ] || [ -L "$1" ] || return 1
  [ -f PACK-FILES.sha256 ] || return 0
  awk -v path="./$1" 'substr($0, 67) == path { found = 1 } END { exit !found }' PACK-FILES.sha256 && return 0
  echo "$(date -u +%FT%TZ) $1 is in the package folder but not in its manifest (PACK-FILES.sha256): it was added after packing; remove it, or use a package that holds it" >&2
  exit 2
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
  write_marker "$file" "$now" || { echo "$(date -u +%FT%TZ) the scripts' fingerprint could not be recorded in $file"; return 1; }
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

# write_marker FILE TEXT: FILE holds TEXT, written beside it and renamed into place. A marker that cannot be
# written is a failure the caller reports before it reports any success (AUD-023-BLD002). Pods of one volume
# may write the same marker at once: each writes a file of its own beside it, and none when it already holds TEXT.
write_marker() {
  local part=$1.${HOSTNAME:-pod}.$BASHPID.part
  [ "$(cat "$1" 2> /dev/null)" != "$2" ] || return 0
  { printf '%s\n' "$2" > "$part" && mv -fT "$part" "$1" && [ "$(cat "$1")" = "$2" ]; } || { rm -f "$part"; return 1; }
}

# Install the selected, fully hashed wheel set into an isolated environment on this runner. The environment
# lasts as long as the stage's shell: it goes when that shell exits (an EXIT trap, so a stage script sets no
# EXIT trap of its own), one that a killed stage left behind goes at the next start, and a stage started again
# by itself (the confirmation's publication) uses the one it inherits (AUD-020-BLD003). The commands that make
# and check it run under setup, within SETUP_MINUTES like every other setup command, with their output in
# $WORK/python-env.log (AUD-023-BLD001).
locked_python() {
  if [ -z "${PYTHON_WHEELHOUSE:-}" ] || [ ! -r "$PYTHON_WHEELHOUSE/requirements.lock" ]; then
    echo "Set PYTHON_WHEELHOUSE to the approved wheel directory with requirements.lock" >&2
    return 2
  fi
  local env lock selected old owner log=${WORK:-${TMPDIR:-/tmp}}/python-env.log bare=() pip
  lock="$PYTHON_WHEELHOUSE/requirements.lock"
  selected=$(sha256sum "$lock" | cut -d' ' -f1) || return 2
  [ "$selected" = "${STAGE_PYTHON_LOCK_SHA256:-$selected}" ] || {
    echo "the wheel lock changed after stage preflight" >&2
    return 2
  }
  # A stage that started itself again (exec, as the confirmation's publication does) is the child of the process
  # that made the environment, and takes it over.
  env=${STEGO_PYTHON_ENV:-}
  owner=${env##*/stego-python.}
  if [ -n "$env" ] && [ "${owner%%.*}" = "$PPID" ] && [ "${STEGO_PYTHON_LOCK_SHA256:-}" = "$selected" ] && [ -x "$env/bin/python" ] &&
      [ "$(sha256sum "$env/requirements.lock" 2> /dev/null | cut -d' ' -f1)" = "$selected" ]; then
    trap 'rm -rf -- "$STEGO_PYTHON_ENV"' EXIT
    case ":$PATH:" in *":$env/bin:"*) ;; *) export PATH="$env/bin:$PATH" ;; esac
    return 0
  fi
  # The environments of stages that are gone; their folder names the stage's process.
  for old in "${TMPDIR:-/tmp}"/stego-python.*; do
    [ -d "$old" ] && [ -O "$old" ] || continue
    owner=${old##*/stego-python.}
    owner=${owner%%.*}
    [[ $owner =~ ^[0-9]+$ ]] && ! kill -0 "$owner" 2> /dev/null && rm -rf -- "$old"
  done
  env=$(mktemp -d "${TMPDIR:-/tmp}/stego-python.$$.XXXXXX") || return 2
  export STEGO_PYTHON_ENV=$env
  trap 'rm -rf -- "$STEGO_PYTHON_ENV"' EXIT
  # An image without the python3-venv package, such as the one VAST.md pins, has no ensurepip: there the
  # system's own pip installs into an environment made without one.
  pip=("$env/bin/python" -I -m pip)
  if ! python3 -I -c 'import ensurepip' 2> /dev/null; then
    bare=(--without-pip) pip=(python3 -I -m pip --python "$env/bin/python")
  fi
  cp "$lock" "$env/requirements.lock" &&
    [ "$(sha256sum "$env/requirements.lock" | cut -d' ' -f1)" = "$selected" ] &&
    setup "$log" python3 -I -m venv ${bare[@]+"${bare[@]}"} "$env" &&
    setup "$log" "${pip[@]}" install --disable-pip-version-check --no-cache-dir --only-binary=:all: \
      --no-index --require-hashes --find-links "$PYTHON_WHEELHOUSE" -r "$env/requirements.lock" &&
    setup "$log" "${pip[@]}" check &&
    # Pillow before 13.0.0 overflows a heap buffer in its JPEG draft path (PYSEC-2026-4332): a wheel set
    # that installs one is refused before any stage opens a photo with it (AUD-021-SEC001).
    setup "$log" "$env/bin/python" -I -c 'import re, sys, PIL; sys.exit(tuple(int(x) for x in re.findall(r"\d+", PIL.__version__)[:3]) < (13, 0, 0))' ||
    {
      [ "$SETUP_LEFT" -gt 0 ] || echo "the setup time of ${SETUP_MINUTES:-120} minutes is spent" >&2
      echo "the Python environment could not be made: a package failed to install, a check failed or the wheel set's Pillow is older than 13.0.0; see $log" >&2
      rm -rf -- "$env"
      return 2
    }
  export PATH="$env/bin:$PATH"
  export STEGO_PYTHON_LOCK_SHA256
  STEGO_PYTHON_LOCK_SHA256=$selected
}
