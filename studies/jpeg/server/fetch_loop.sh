#!/usr/bin/env bash
# On the laptop: waits until stage STAGE (run_stage.sh NAME) offers archive ARCHIVE, then downloads,
# checks and acknowledges it with fetch_results.sh, retrying every RETRY_MINUTES (5) for MAX_HOURS (48). Every
# poll, transfer and pause ends by then: each gets the time left, no more (AUD-009-BLD006, AUD-023-FUN009).
#   nohup bash fetch_loop.sh STAGE ARCHIVE vast:ID > fetch.log 2>&1 &     (or STAGE ARCHIVE IP PORT)
# Exit 0: downloaded and acknowledged; 1: the stage failed or time ran out.
set -uo pipefail
here=$(dirname "$(readlink -f "$0")")
stage=${1:?usage: fetch_loop.sh STAGE ARCHIVE vast:ID | IP PORT} archive=${2:?}
# The same names watch_judge.py reads (AUD-023-API004).
[[ $stage =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$ ]] ||
  { echo "invalid stage name: letters, digits, dots, hyphens and underscores, at most 64 characters" >&2; exit 2; }
case "$archive" in screen|full|confirm|confirm-diagnostics) ;; *) echo "invalid archive name" >&2; exit 2 ;; esac
shift 2
target=("$@")
[ ${#target[@]} -ge 1 ] || { echo "no pod given" >&2; exit 2; }
wait=$((${RETRY_MINUTES:-5} * 60))
until=$(($(date +%s) + ${MAX_HOURS:-48} * 3600))
say() { echo "$(date -u +%FT%TZ) fetch_loop $stage/$archive: $*"; }
left() { echo $((until - $(date +%s))); }
# bounded SECONDS COMMAND...: the command for at most SECONDS, its forced end included, and never past the
# deadline; 124 without a start when no time is left.
bounded() {
  local have grace=30
  have=$(left)
  [ "$have" -le "$1" ] || have=$1
  shift
  [ "$have" -gt 1 ] || return 124
  if [ "$have" -le 10 ]; then grace=1; elif [ "$have" -le 90 ]; then grace=5; fi
  timeout -k "$grace" "$((have - grace))" "$@"
}
# pause REASON: until the next try; the loop ends here when the deadline comes before it.
pause() {
  if [ "$(left)" -le "$wait" ]; then
    say "$1; no time is left for another try"
    until=0
    return
  fi
  say "$1; trying again in $((wait / 60)) min"
  sleep "$wait"
}

# The stage's state on the pod and this archive's download there: "STATE yes" acknowledged, "STATE no"
# not yet, "STATE none" no archive published; nothing when the pod cannot be reached. A Vast stage that
# stops its machine waits for the archive's hash with its own generation: an acknowledgment of another
# generation is not this download's (AUD-009-BLD004). The reply is read up to 256 KiB, and only a known
# state is shown: "oversized" or "unknown" otherwise, never the pod's own text (AUD-021-SEC002, SEC003).
state() {
  local ip port key seconds
  if [[ ${target[0]} =~ ^vast:([0-9]+)$ ]]; then
    source "$here/vast_address.sh"
    seconds=$(left)
    [ "$seconds" -gt 0 ] || return 1
    read -r ip port < <(vast_address "${BASH_REMATCH[1]}" "$((seconds < 60 ? seconds : 60))") || return 1
    key=${KEY:-$HOME/.ssh/vast}
  else
    ip=${target[0]} port=${target[1]:?} key=${KEY:-$HOME/.ssh/runpod}
  fi
  bounded 65 ssh -p "$port" -i "$key" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o BatchMode=yes \
    "root@$ip" "printf '%s\\n' \"\$(cat /workspace/status/$stage.json)\" \"\$(cut -d' ' -f1 /workspace/results-$archive.tar.sha256 2> /dev/null)\" \"\$(cat /workspace/DOWNLOADED-$archive 2> /dev/null)\" \"\$(cat /workspace/results-$archive.tar.current 2> /dev/null)\" \"\$(cat /workspace/results-$archive.tar.generation 2> /dev/null)\"" 2> /dev/null | head -c 262145 |
    python3 -I -c '
import json, re, sys
LIMIT = 262144
STATES = {"running", "waiting", "retrying", "downloading", "stopping", "stop_failed", "done", "failed"}
reply = sys.stdin.buffer.read(LIMIT + 1)
if len(reply) > LIMIT:
    print("oversized none")
    sys.exit()
lines = reply.decode().split("\n")
status, receipt, ack, current, generation = json.loads(lines[0]), *(value.strip() for value in lines[1:5])
if status.get("state") not in STATES:
    print("unknown none")
    sys.exit()
if status.get("outcome") == "failed":
    print("failed no")
elif status.get("outcome") == "done":
    want = receipt + " " + generation
    if (status.get("archive_sha256") != receipt or status.get("archive") != sys.argv[1]
            or current != receipt or status.get("archive_generation") != generation
            or not re.fullmatch("[0-9a-f]{64}", receipt) or not re.fullmatch("[0-9a-f-]{36}|local", generation)):
        print(status["state"], "none" if status.get("archive_sha256") == "-" else "pending")
    else:
        print(status["state"], "yes" if ack == want else "no", receipt, generation)
else:
    print(status["state"], "pending")' "$archive" 2> /dev/null
}

fetch() { EXPECT_ARCHIVE_SHA="$expected_hash" EXPECT_ARCHIVE_GENERATION="$expected_generation" bounded "$(left)" bash "$here/fetch_results.sh" "${target[@]}" "$archive"; }

while [ "$(left)" -gt 0 ]; do
  now= archive_state= expected_hash= expected_generation=
  read -r now archive_state expected_hash expected_generation < <(state)
  # An acknowledgment counts once the stage has packed: during a rerun the earlier archive's still matches.
  if [ "$archive_state" = yes ] && [[ $now =~ ^(downloading|done|stopping|stop_failed)$ ]]; then
    say "already downloaded and acknowledged"; exit 0
  fi
  # A confirmation half that left the decision to the other half publishes nothing here.
  if [ "$now" = done ] && [ "$archive_state" = none ]; then say "the stage is done without an archive on this pod"; exit 0; fi
  case $now in
    # A stage done without a download (its hold ran out with the pod still up) is fetched too. Not
    # while stopping: a Vast instance writes its disk manifest then, and the download would fail.
    downloading | done)
      say "the archive is ready; downloading"
      if [ "$archive_state" = no ] && fetch; then
        say "downloaded, checked and acknowledged"
        exit 0
      fi
      pause "the download did not complete" ;;
    stop_failed | failed)
      # A done stage whose machine could not stop still holds its archive.
      if [ "$now" = stop_failed ] && [ "$archive_state" = no ]; then
        fetch && { say "downloaded, checked and acknowledged"; exit 0; }
        pause "the download did not complete"
      else
        say "the stage ended as $now: nothing to download; see /workspace/$stage.log on the pod"
        exit 1
      fi ;;
    "") pause "the pod cannot be reached" ;;
    *) pause "stage state: $now" ;;
  esac
done
say "NOT DOWNLOADED within ${MAX_HOURS:-48} h"
exit 1
