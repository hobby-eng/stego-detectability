#!/usr/bin/env bash
# AUD-022 probe (new finding on AUD-020-FUN017's fix): does a command started by guard.sh keep the limits and the
# freezer of the cgroup its caller runs in? A transient user service with MemoryMax=150M (as run_command.py --mem
# makes one around guard.sh) runs `alloc.py 300` (300 MiB, touched) directly, under 231da4e's guard and under
# 2ee3832's guard; then a service running the new guard is frozen with `systemctl --user freeze` (CORE-53's pause)
# while its guarded command appends ticks to a file.
#   bash probe_caller_limits.sh PYTHON NEW_GUARD OLD_GUARD SCRATCH
set -u
py=$1 new=$2 old=$3 scratch=$4 here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$scratch"
for variant in direct new-guard old-guard; do
  case $variant in
    direct) wrap=() ;;
    new-guard) wrap=(env CPU_HOT=95 ACPI_HOT=92 bash "$new") ;;
    old-guard) wrap=(env CPU_HOT=95 ACPI_HOT=92 bash "$old") ;;
  esac
  echo "=== $variant: MemoryMax=150M service, alloc 300 MiB"
  timeout 120 systemd-run --user --wait --pipe --quiet --collect --unit="aud022-ops-mem-$variant-$$" \
    -p MemoryMax=150M -p MemorySwapMax=0 -p WorkingDirectory="$here" "${wrap[@]}" "$py" -IB "$here/alloc.py" 300
  echo "systemd-run exit $?"
done
ticks=$scratch/freeze-ticks unit=aud022-ops-freeze-$$
rm -f "$ticks"
systemd-run --user --quiet --collect --unit="$unit" -p WorkingDirectory="$here" env CPU_HOT=95 ACPI_HOT=92 bash "$new" \
  bash -c 'for i in $(seq 600); do echo $i >> "$0"; sleep 0.1; done' "$ticks"
sleep 3
systemctl --user freeze "$unit.service"
echo "=== $unit.service: $(systemctl --user show -p FreezerState --value "$unit.service")"
a=$(wc -l < "$ticks"); sleep 3; b=$(wc -l < "$ticks")
echo "ticks of the guarded command during 3 s with the caller's unit frozen: $a -> $b"
systemctl --user thaw "$unit.service"; systemctl --user stop "$unit.service"; sleep 2
c=$(wc -l < "$ticks"); sleep 2; d=$(wc -l < "$ticks")
echo "after the caller's unit was stopped (TERM to the guard): $c -> $d"
