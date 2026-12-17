#!/usr/bin/env bash
# Run the command within the workspace temperature budget.
set -uo pipefail
CPU_HOT=${CPU_HOT:-90} CPU_COOL=${CPU_COOL:-85} ACPI_HOT=${ACPI_HOT:-90} ACPI_COOL=${ACPI_COOL:-85}
sensors() {
  local cpu=0 acpi=0 t z
  for z in /sys/class/thermal/thermal_zone*; do
    t=$(($(cat "$z/temp" 2> /dev/null || echo 0) / 1000))
    case "$(cat "$z/type" 2> /dev/null)" in
      TCPU | TCPU_PCI | x86_pkg_temp) ((t > cpu)) && cpu=$t ;;
      acpitz) ((t > acpi)) && acpi=$t ;;
    esac
  done
  echo "$cpu $acpi"
}
# The kernel kills this job first if memory runs out, never the session that started it.
echo 1000 > /proc/$$/oom_score_adj 2> /dev/null
read -r cpu acpi < <(sensors)
until [ "$cpu" -le "$CPU_COOL" ] && [ "$acpi" -le "$ACPI_COOL" ]; do sleep 5; read -r cpu acpi < <(sensors); done
set -m
"$@" &
pid=$!
# Stopped from outside, the guard stops its command too: the command has a process group of its own,
# and a paused group must be continued before it can act on TERM (AUD-002-BLD003).
stop_command() {
  kill -CONT -- "-$pid" 2> /dev/null
  kill -TERM -- "-$pid" 2> /dev/null
  sleep 5
  kill -KILL -- "-$pid" 2> /dev/null
  trap - "$1"
  kill "-$1" $$
}
for sig in TERM INT HUP; do
  # shellcheck disable=SC2064 # the signal's name is meant to be fixed now
  trap "stop_command $sig" "$sig"
done
paused=0 stops=0 peak=0 apeak=0
while kill -0 "$pid" 2> /dev/null; do
  read -r cpu acpi < <(sensors)
  [ "$cpu" -gt "$peak" ] && peak=$cpu
  [ "$acpi" -gt "$apeak" ] && apeak=$acpi
  if [ "$paused" = 0 ] && { [ "$cpu" -ge "$CPU_HOT" ] || [ "$acpi" -ge "$ACPI_HOT" ]; }; then
    kill -STOP -- "-$pid"
    paused=1 stops=$((stops + 1))
  elif [ "$paused" = 1 ] && [ "$cpu" -le "$CPU_COOL" ] && [ "$acpi" -le "$ACPI_COOL" ]; then
    kill -CONT -- "-$pid"
    paused=0
  fi
  sleep 2
done
wait "$pid"
status=$?
# Processes the command left in its group are stopped too, so that nothing keeps running unguarded.
if kill -0 -- "-$pid" 2> /dev/null; then
  kill -CONT -- "-$pid" 2> /dev/null
  kill -TERM -- "-$pid" 2> /dev/null
  for _ in 1 2 3 4 5; do kill -0 -- "-$pid" 2> /dev/null || break; sleep 1; done
  kill -KILL -- "-$pid" 2> /dev/null
fi
echo "guard: exit $status, peak CPU ${peak} C, acpitz ${apeak} C, $stops pauses" >&2
exit $status
