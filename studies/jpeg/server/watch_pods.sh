#!/usr/bin/env bash
# The observer on the laptop (AUD-006-BLD003): every POLL_MINUTES (5) it reads each pod's stage state
# (/workspace/status/*.json, written by run_stage.sh) and the progress of its steps
# (/workspace/real-stego/progress/*.json), and raises an alert, once per condition, when a stage has
# failed, when no work has been done for STALL_ALERT_MINUTES (30) outside a declared wait, when a wait
# is past its deadline, or when the pod cannot be reached for UNREACHABLE_MINUTES (15): a pod that is
# gone cannot report itself. An alert goes to the terminal and to ALERT_LOG; with a desktop session also
# to notify-send, and to ALERT_CMD when it is set (a command that gets the message as its argument).
#   bash watch_pods.sh PODS_FILE        (lines "NAME IP PORT"; key: ~/.ssh/runpod, or KEY=path)
# A Vast.ai instance is the line "NAME vast:ID -": its address is looked up at every poll, for it changes
# when the instance is stopped and started (key: ~/.ssh/vast, or KEY=path).
# A final UTC epoch column explicitly authorizes a Vast stop at that deadline.
# ONCE=1 polls once and exits.
# A pod's snapshot is read up to SNAPSHOT_LIMIT bytes; watch_judge.py shows its text only as visible
# characters (AUD-020-SEC008, AUD-021-SEC003). The notifiers read nothing from the pods list: it has a
# descriptor of its own (AUD-020-FUN019).
set -uo pipefail
SNAPSHOT_LIMIT=1048576
pods=${1:?usage: watch_pods.sh PODS_FILE}
log=${ALERT_LOG:-$(dirname "$(readlink -f "$pods")")/alerts.log}
declare -A seen_ok alerted first_seen transitioning
now() { date +%s; }
alert() { # KEY MESSAGE: once per KEY until it clears
  [ -n "${alerted[$1]:-}" ] && return 0
  local line
  line="$(date '+%F %T') ALERT $2"
  printf '\a%s\n' "$line"
  echo "$line" >> "$log"
  if command -v notify-send >/dev/null && { [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; }; then
    if ! timeout -k 2 "${NOTIFY_TIMEOUT_SECONDS:-5}" notify-send -u critical "steganalysis run" "$2" < /dev/null 2>/dev/null; then
      [ -n "${ALERT_CMD:-}" ] || return 0  # log retained, desktop delivery retried at next poll
    fi
  fi
  if [ -n "${ALERT_CMD:-}" ] && ! timeout -k 2 "${NOTIFY_TIMEOUT_SECONDS:-5}" "$ALERT_CMD" "$2" < /dev/null; then
    echo "notification delivery failed; retrying on next poll" >> "$log"
    return 0
  fi
  alerted[$1]=1
}
clear_alert() { unset "alerted[$1]"; }
poll() { # NAME IP PORT
  local name=$1 ip=$2 port=$3 expected=${4:-} expires=${6:-} out t judgement where="$2:$3" key=${KEY:-$HOME/.ssh/runpod}
  local attempt="$name|$ip|$port|$expected|${5:-}"
  if [[ $ip =~ ^vast:([0-9]+)$ ]]; then
    where=$ip key=${KEY:-$HOME/.ssh/vast}
    local id=${BASH_REMATCH[1]} state
    state=$(vast_state "$id")
    if [ -n "$expires" ] && [[ "$expires" =~ ^[0-9]{10}$ ]] && [ "$(now)" -ge "$expires" ] &&
       [[ "$state" != stopped && "$state" != exited ]]; then
      alert "$name:lifetime" "$name: paid lifetime expired; requesting Vast shutdown"
      local reply
      reply=$(timeout -k 5 60 vastai stop instance "$id" </dev/null 2>&1) &&
        grep -Fxq "stopping instance $id." <<< "$reply" ||
        alert "$name:lifetime-stop" "$name: Vast shutdown request failed; retrying"
      return
    fi
    # The provider's own record confirms a stop; a stopped instance is not "unreachable". One that should
    # have stopped and still runs keeps its stage in "stopping" past the deadline (watch_judge.py).
    if [ "$state" != running ] && [ "$state" != unknown ]; then
      if [[ "$state" = stopped || "$state" = exited ]]; then
        unset 'transitioning[$id]'
        clear_alert "$name:transition"
        if [ "${stage_outcome[$attempt]:-}" != done ]; then
          alert "$name:terminal-stage" "$name: instance $id stopped without an observed successful stage; inspect its retained status"
        fi
      else
        [ -n "${transitioning[$id]:-}" ] || transitioning[$id]=$(now)
        t=$(( ($(now) - transitioning[$id]) / 60 ))
        [ "$t" -lt "${UNREACHABLE_MINUTES:-15}" ] || alert "$name:transition" "$name: instance $id has waited $t minutes ($state)"
      fi
      seen_ok[$name]=$(now)
      clear_alert "$name:unreachable"
      echo "$(date '+%T') $name: instance $id is $state (provider's record)"
      return
    fi
    if [ "$state" = running ]; then unset 'transitioning[$id]'; clear_alert "$name:transition"; fi
    read -r ip port < <(vast_address "$id") || port=  # not found: unreachable, below
  fi
  local opts=(-i "$key" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 -o BatchMode=yes)
  [ -n "${first_seen[$name]:-}" ] || first_seen[$name]=$(now)
  if [ -z "$port" ] || ! out=$(set +o pipefail; timeout -k 2 "${SSH_POLL_SECONDS:-45}" ssh "${opts[@]}" -p "$port" "root@$ip" 'python3 -I -' 2>/dev/null <<'REMOTE' | head -c $((SNAPSHOT_LIMIT + 1))
import json, os, socket, time
from pathlib import Path
print(int(time.time()))
for path in Path("/workspace/status").glob("*.json"):
    data = json.loads(path.read_bytes())
    if data.get("host") != socket.gethostname():
        continue
    if os.environ.get("RUNPOD_POD_ID") and data.get("pod") != os.environ["RUNPOD_POD_ID"]:
        continue
    print("STATUS", json.dumps(data))
    generation = data.get("generation")
    if generation and data.get("state") in ("running", "waiting", "retrying"):
        folder = Path(data.get("work", "/workspace/real-stego")) / "progress" / generation
        for step in folder.glob("*.json"):
            try:
                with step.open() as stream:
                    print("PROGRESS", int(os.fstat(stream.fileno()).st_mtime), generation+"/"+step.name,
                          json.dumps(json.load(stream)))
            except FileNotFoundError:
                continue
REMOTE
  ) || [ -z "$out" ]; then
    [ -n "${seen_ok[$name]:-}" ] || seen_ok[$name]=$(now)
    t=$(( ($(now) - ${seen_ok[$name]}) / 60 ))
    [ "$t" -ge "${UNREACHABLE_MINUTES:-15}" ] && alert "$name:unreachable" "$name ($where) cannot be reached for $t minutes: the pod may be gone or stopped"
    echo "$(date '+%T') $name: not reached ($t min)"
    return
  fi
  seen_ok[$name]=$(now)
  clear_alert "$name:unreachable"
  if [ "${#out}" -gt "$SNAPSHOT_LIMIT" ]; then
    alert "$name:invalid" "$name returned a status snapshot larger than $SNAPSHOT_LIMIT bytes"
    return
  fi
  # The judgement (watch_judge.py); read in this shell, so that an alert is raised once.
  if ! judgement=$(python3 -I "$here/watch_judge.py" "$name" "${STALL_ALERT_MINUTES:-30}" \
      "$((($(now) - first_seen[$name]) / 60))" "$expected" "${5:-}" <<< "$out"); then
    alert "$name:invalid" "$name returned an unreadable status snapshot"
    return
  fi
  clear_alert "$name:invalid"
  stage_outcome[$attempt]=$(python3 -I -c 'import json,sys
rows = [json.loads(line[7:]) for line in sys.stdin if line.startswith("STATUS ")]
rows = [r for r in rows if (not sys.argv[1] or r["stage"] == sys.argv[1])
        and (not sys.argv[2] or r.get("run_id") == sys.argv[2])]
if rows:
    row = max(rows, key=lambda r: r.get("updated", 0))
    print(row.get("outcome") or row.get("state") or "")' "$expected" "${5:-}" <<< "$out")
  while IFS='|' read -r kind msg; do
    case $kind in
      ALERT) alert "$name:${msg%%:*}" "$name: ${msg#*: }" ;;
      CLEAR) clear_alert "$name:$msg" ;;
      *) echo "$(date '+%T') $name: $msg" ;;
    esac
  done <<< "$judgement"
}
here=$(dirname "$(readlink -f "$0")")
source "$here/vast_address.sh" || exit 2
declare -A stage_outcome
while :; do
  while read -r -u 3 name ip port expected runid expires; do
    [ -n "${name:-}" ] && [ "${name:0:1}" != "#" ] && poll "$name" "$ip" "$port" "${expected:-}" "${runid:-}" "${expires:-}" < /dev/null
  done 3< "$pods"
  [ "${ONCE:-0}" = 1 ] && exit 0
  sleep $((${POLL_MINUTES:-5} * 60))
done
