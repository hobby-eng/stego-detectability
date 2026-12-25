#!/usr/bin/env bash
# Run the command within the workspace temperature budget:
#   [CPU_HOT=90 CPU_COOL=85 ACPI_HOT=90 ACPI_COOL=85] guard.sh command [argument...]
# The command starts once the CPU and the ACPI zone are at or below their COOL values, is paused while either
# reaches its HOT value and goes on once both are cool again; the guard ends with the command's status, after a
# line with the peaks and the number of pauses.
# Sensors (AUD-021-FUN008): the CPU's thermal zones (types TCPU, TCPU_PCI and x86_pkg_temp) and the ACPI zone
# (acpitz), named at the start. A machine without a readable CPU zone is refused (exit 2) unless CPU_SENSOR
# names the files of its CPU sensor in millidegrees, such as a temp*_input of the hwmon coretemp or k10temp,
# which the refusal lists. A zone that does not read at the start is left out and named; every sensor that
# does is watched to the end, and one of them that stops reading counts as hot until it reads again, whatever
# the others say (AUD-023-FUN005). Readings are compared in millidegrees and shown in whole degrees.
# Containment (AUD-020-FUN017, AUD-022-FUN002): the command runs in a cgroup of its own. By default that is a
# child of the guard's own cgroup, wherever the guard may make one and move a process into it: the command then
# stays under the limits of the cgroup it was started in (a memory limit, a freeze of the caller's unit) and
# adds the thermal pause. Only where it may not does the command run in a transient systemd user scope beside
# the caller, which gets the lowest memory and swap limits of the guard's cgroup and its ancestors; a freeze of
# the caller does not reach it, and the guard says so at the start. The command's cgroup is frozen while hot
# (cgroup.freeze), so that what the command starts in another session (setsid) pauses too, and everything left
# in it is stopped (TERM, then KILL) when the command ends or the guard is stopped. Without either cgroup the
# guard says so at the start and pauses and stops the command's process group only.
set -uo pipefail
CPU_HOT=${CPU_HOT:-90} CPU_COOL=${CPU_COOL:-85} ACPI_HOT=${ACPI_HOT:-90} ACPI_COOL=${ACPI_COOL:-85}
cpu_files=() cpu_names=() acpi_files=() acpi_names=()
# reading FILE...: the highest temperature the files hold, in millidegrees C; "unreadable" when one of them
# does not read as a number, 0 without a file.
reading() {
  local f t best=
  for f in "$@"; do
    { read -r t < "$f"; } 2> /dev/null && [[ $t =~ ^-?[0-9]+$ ]] || { echo unreadable; return; }
    if [ -z "$best" ] || [ "$t" -gt "$best" ]; then best=$t; fi
  done
  echo "${best:-0}"
}
for z in /sys/class/thermal/thermal_zone*; do
  [ -e "$z/temp" ] || continue
  type=$(cat "$z/type" 2> /dev/null)
  case $type in TCPU | TCPU_PCI | x86_pkg_temp | acpitz) ;; *) continue ;; esac
  if [ "$(reading "$z/temp")" = unreadable ]; then
    echo "guard: the sensor $type (${z##*/}) does not read, so it is not watched" >&2
    continue
  fi
  case $type in
    acpitz) acpi_files+=("$z/temp"); acpi_names+=("$type (${z##*/})") ;;
    *) cpu_files+=("$z/temp"); cpu_names+=("$type (${z##*/})") ;;
  esac
done
if [ -n "${CPU_SENSOR:-}" ]; then
  read -r -a cpu_files <<< "$CPU_SENSOR"
  cpu_names=(${cpu_files[@]+"${cpu_files[@]}"})
fi
# sensors: "CPU ACPI" as reading gives them; the ACPI zone is 0 when the machine has none.
sensors() {
  echo "$(reading ${cpu_files[@]+"${cpu_files[@]}"}) $(reading ${acpi_files[@]+"${acpi_files[@]}"})"
}
blind() { [ "$cpu" = unreadable ] || [ "$acpi" = unreadable ]; }
hot() { blind || [ "$cpu" -ge $((CPU_HOT * 1000)) ] || [ "$acpi" -ge $((ACPI_HOT * 1000)) ]; }
cool() { ! blind && [ "$cpu" -le $((CPU_COOL * 1000)) ] && [ "$acpi" -le $((ACPI_COOL * 1000)) ]; }
if [ ${#cpu_files[@]} = 0 ]; then
  found=
  for h in /sys/class/hwmon/hwmon*; do
    case "$(cat "$h/name" 2> /dev/null)" in
      coretemp | k10temp | zenpower) for f in "$h"/temp*_input; do [ ! -r "$f" ] || found="$found $f"; done ;;
    esac
  done
  echo "guard: no CPU temperature sensor (no readable thermal zone of type TCPU, TCPU_PCI or x86_pkg_temp), so the command is not run; name the CPU sensor's files in CPU_SENSOR${found:+ (CPU sensors of this machine:$found)}" >&2
  exit 2
fi
read -r cpu acpi < <(sensors)
if [ "$cpu" = unreadable ]; then
  echo "guard: the CPU sensor ${cpu_names[*]} does not read as a temperature, so the command is not run" >&2
  exit 2
fi
if [ "$acpi" = unreadable ]; then shown=unreadable; else shown="$((acpi / 1000)) C"; fi
echo "guard: CPU ${cpu_names[*]}: $((cpu / 1000)) C; ACPI ${acpi_names[*]:-none}: $shown" >&2
# The kernel kills this job first if memory runs out, never the session that started it.
echo 1000 > /proc/$$/oom_score_adj 2> /dev/null
cool || echo "guard: waiting until the CPU is at most $CPU_COOL C and the ACPI zone at most $ACPI_COOL C" >&2
until cool; do sleep 5; read -r cpu acpi < <(sensors); done

# The command's cgroup: a child of this process's cgroup when the guard may make one there and move a process
# into it, so that the caller's limits and freezer hold for the command (AUD-022-FUN002); else a transient
# systemd user scope that can be frozen, with the caller's memory and swap limits copied onto it, and that
# passes the command's arguments unchanged (systemd-run expands "$" unless told not to).
own=$(sed -n 's/^0:://p' /proc/self/cgroup 2> /dev/null)
mode=group cg= made= unit= marker= pid= expand=() limits=()
if [ -n "$own" ] && [ "$own" != / ] && [ -w "/sys/fs/cgroup$own/cgroup.procs" ] &&
    [ -e "/sys/fs/cgroup$own/cgroup.freeze" ] && mkdir "/sys/fs/cgroup$own/guard.$$" 2> /dev/null; then
  if sh -c 'echo "$$" > "$1/cgroup.procs"' _ "/sys/fs/cgroup$own/guard.$$" 2> /dev/null; then
    mode=subtree made=/sys/fs/cgroup$own/guard.$$
  else
    rmdir "/sys/fs/cgroup$own/guard.$$" 2> /dev/null
  fi
fi
# lowest FILE: the lowest number FILE holds in this process's cgroup and its ancestors; nothing without one.
lowest() {
  local path=$own best= value
  while [ -n "$path" ] && [ "$path" != / ]; do
    if { read -r value < "/sys/fs/cgroup$path/$1"; } 2> /dev/null && [[ $value =~ ^[0-9]+$ ]] &&
        { [ -z "$best" ] || [ "$value" -lt "$best" ]; }; then
      best=$value
    fi
    path=${path%/*}
  done
  echo "$best"
}
if [ "$mode" = group ] && command -v systemd-run > /dev/null; then
  ! systemd-run --help 2> /dev/null | grep -q -- --expand-environment || expand=(--expand-environment=no)
  if systemd-run --user --scope --quiet --collect "${expand[@]}" -p Delegate=yes -- sh -c \
      'test "$1" = "\$x" && test -w "/sys/fs/cgroup$(sed -n "s/^0:://p" /proc/self/cgroup)/cgroup.freeze"' _ '$x' > /dev/null 2>&1; then
    mode=scope unit=guard-$$-$RANDOM$RANDOM
    memory=$(lowest memory.max) swap=$(lowest memory.swap.max)
    [ -z "$memory" ] || limits+=(-p "MemoryMax=$memory")
    [ -z "$swap" ] || limits+=(-p "MemorySwapMax=$swap")
    echo "guard: the command runs in a systemd user scope beside its caller${limits[*]:+, with the limits of the caller copied (${limits[*]})}: a freeze of the caller does not pause it" >&2
  fi
fi
[ "$mode" != group ] || echo "guard: no cgroup of its own for the command (no systemd user scope, no delegated cgroup v2 subtree): only its process group is paused and stopped, not what it starts in another session (setsid)" >&2
# The command's first step in a cgroup: it moves into the child cgroup (subtree), names its cgroup in the
# marker, which tells the guard that it runs there, and becomes the command.
enter='[ -z "$1" ] || echo "$$" > "$1/cgroup.procs" || exit 1
own=$(sed -n "s/^0:://p" /proc/self/cgroup) && [ -n "$own" ] && printf "%s\n" "$own" > "$2" || exit 1
shift 2
exec "$@"'
# pause and resume succeed only when the kernel took the request.
pause() {
  if [ -n "$cg" ]; then { echo 1 > "$cg/cgroup.freeze"; } 2> /dev/null; else kill -STOP -- "-$pid" 2> /dev/null; fi
}
resume() {
  if [ -n "$cg" ]; then { echo 0 > "$cg/cgroup.freeze"; } 2> /dev/null; else kill -CONT -- "-$pid" 2> /dev/null; fi
}
# running: whether anything of the command is left.
running() {
  if [ -n "$cg" ]; then grep -qx 'populated 1' "$cg/cgroup.events" 2> /dev/null; else kill -0 -- "-$pid" 2> /dev/null; fi
}
# signal_all SIGNAL: every process in the command's cgroup and its child cgroups, or in its process group.
signal_all() {
  local procs p
  if [ -z "$cg" ]; then kill "-$1" -- "-$pid" 2> /dev/null; return 0; fi
  while IFS= read -r procs; do
    while read -r p; do kill "-$1" "$p" 2> /dev/null; done < "$procs"
  done < <(find "$cg" -name cgroup.procs 2> /dev/null)
}
# stop_all: what is left of the command is thawed or continued, so that it can act on TERM, gets TERM and up
# to 5 s to end, then KILL (AUD-002-BLD003).
stop_all() {
  [ -n "$pid" ] || return 0
  if [ -n "$cg" ]; then
    find "$cg" -name cgroup.freeze -exec sh -c 'for f; do echo 0 > "$f"; done' _ {} + 2> /dev/null
  else
    kill -CONT -- "-$pid" 2> /dev/null
  fi
  running || return 0
  signal_all TERM
  for _ in $(seq 50); do running || return 0; sleep 0.1; done
  if [ -n "$cg" ] && [ -w "$cg/cgroup.kill" ]; then echo 1 > "$cg/cgroup.kill"; else signal_all KILL; fi 2> /dev/null
  for _ in $(seq 50); do running || return 0; sleep 0.1; done
}
cleanup() {
  [ -z "$marker" ] || rm -f "$marker"
  # The child cgroup this guard made goes once it is empty; systemd removes a scope by itself.
  [ -z "$made" ] || find "$made" -depth -type d -exec rmdir {} + 2> /dev/null
  return 0
}
# Stopped from outside, the guard stops its command and what it started too.
stop_command() {
  [ -n "$pid" ] || pid=${!:-}
  stop_all
  cleanup
  trap - "$1"
  kill "-$1" $$
}
for sig in TERM INT HUP; do
  # shellcheck disable=SC2064 # the signal's name is meant to be fixed now
  trap "stop_command $sig" "$sig"
done
trap cleanup EXIT
[ "$mode" = group ] || marker=$(mktemp "${TMPDIR:-/tmp}/guard.XXXXXX") || exit 2
set -m
case $mode in
  scope) systemd-run --user --scope --quiet --collect "${expand[@]}" -p Delegate=yes "${limits[@]}" --unit="$unit" -- bash -c "$enter" _ "" "$marker" "$@" & ;;
  subtree) bash -c "$enter" _ "$made" "$marker" "$@" & ;;
  *) "$@" & ;;
esac
pid=$!
if [ "$mode" != group ]; then
  while [ ! -s "$marker" ] && kill -0 "$pid" 2> /dev/null; do sleep 0.05; done
  path=$(cat "$marker" 2> /dev/null)
  if [ -z "$path" ]; then
    wait "$pid"
    echo "guard: the command could not be started in a cgroup of its own (status $?), so it did not run" >&2
    exit 2
  fi
  if { [ "$mode" = scope ] && [[ $path != */"$unit.scope" ]]; } || { [ "$mode" = subtree ] && [ "$path" != "$own/guard.$$" ]; }; then
    echo "guard: the command runs in the cgroup $path, not in its own: it is stopped" >&2
    stop_all
    exit 2
  fi
  cg=/sys/fs/cgroup$path
fi
# step ACTION: pause or resume; the state changes only when the request was taken. While the command is alive a
# refused request is said once and tried again at the next reading (AUD-023-FUN006).
refused=0
step() {
  if "$1"; then refused=0; return 0; fi
  if running && [ "$refused" = 0 ]; then
    echo "guard: the command could not be ${1}d (CPU $cpu, ACPI $acpi millidegrees C): trying again every 2 s" >&2
    refused=1
  fi
  return 1
}
paused=0 stops=0 peak=$cpu apeak=$acpi warned=0
while kill -0 "$pid" 2> /dev/null; do
  read -r cpu acpi < <(sensors)
  if blind; then
    [ "$warned" = 1 ] || echo "guard: a temperature sensor does not read (CPU $cpu, ACPI $acpi): the command stays paused until it does" >&2
    warned=1
  else
    warned=0
  fi
  [ "$cpu" = unreadable ] || [ "$cpu" -le "$peak" ] || peak=$cpu
  [ "$acpi" = unreadable ] || [ "$acpi" -le "$apeak" ] || apeak=$acpi
  if [ "$paused" = 0 ] && hot; then
    ! step pause || paused=1 stops=$((stops + 1))
  elif [ "$paused" = 1 ] && cool; then
    ! step resume || paused=0
  fi
  sleep 2
done
wait "$pid"
status=$?
# Processes the command left, in its cgroup or its group, are stopped too, so that nothing keeps running unguarded.
stop_all
echo "guard: exit $status, peak CPU $((peak / 1000)) C, acpitz $((apeak / 1000)) C, $stops pauses" >&2
exit $status
