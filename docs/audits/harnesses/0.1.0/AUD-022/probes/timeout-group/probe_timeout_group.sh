#!/usr/bin/env bash
# AUD-022 probe (AUD-020-BLD002 variant): a stage that runs `timeout` in a command substitution, as
# screen_gpu.sh does for its recipe (`recipe=$(timeout -k 30 "${RECIPE_MINUTES:-90}m" python3 ...)`), is
# stopped from outside (TERM to its runner). coreutils timeout puts itself in a process group of its own,
# which the runner never registered: does anything of the attempt survive, and does it keep the runner's lock?
#   bash probe_timeout_group.sh SERVER_DIR SCRATCH
set -u
server=$1 scratch=$2
rm -rf "$scratch"; mkdir -p "$scratch/pack"
cp "$server/run_stage.sh" "$server/provider.sh" "$server/watch.sh" "$scratch/pack/"
cat > "$scratch/pack/stub_stage.sh" <<STUB
#!/usr/bin/env bash
cd "\$(dirname "\$0")"
source ./watch.sh
echo "stub stage: computing its recipe as screen_gpu.sh does"
recipe=\$(timeout -k 30 300 bash -c 'exec -a "$scratch/recipe" sleep 300')
echo "stub stage: recipe done"
STUB
env -u PROVIDER -u RUNPOD_POD_ID -u CONTAINER_ID -u CONTAINER_API_KEY -u EXPECTED_PACK_IDENTITY \
  VOLUME="$scratch/volume" WATCH_LEFTOVER_GRACE=1 bash "$scratch/pack/run_stage.sh" ops - stub_stage.sh \
  > "$scratch/runner.log" 2>&1 &
runner=$!
sleep 3
echo "before the stop: $(pgrep -fc "$scratch/recipe") recipe process(es)"
kill -TERM "$runner"; wait "$runner"; echo "runner ended: exit $?"
sleep 2
left=$(pgrep -f "$scratch/recipe" | tr '\n' ' ')
echo "after the stop: recipe processes alive: ${left:-none}"
for p in $left; do echo "  pid $p pgid $(ps -o pgid= -p "$p") holds: $(ls -l /proc/$p/fd 2>/dev/null | grep -o 'ops.attempts.lock\|/proc/[^ ]*' | sort -u | tr '\n' ' ')"; done
if flock -n "$scratch/volume/status/ops.attempts.lock" true; then echo "runner lock: free"; else echo "runner lock: HELD"; fi
env -u PROVIDER -u RUNPOD_POD_ID -u CONTAINER_ID -u CONTAINER_API_KEY -u EXPECTED_PACK_IDENTITY \
  VOLUME="$scratch/volume" bash "$scratch/pack/run_stage.sh" ops - stub_stage.sh > "$scratch/runner2.log" 2>&1
echo "a new runner: exit $?: $(tail -1 "$scratch/runner2.log" | cut -c1-160)"
for p in $(pgrep -f "$scratch/recipe"); do kill -KILL "$p" && echo "cleaned up $p"; done
for p in $(pgrep -f "timeout -k 30 300 bash -c exec -a $scratch/recipe"); do kill -KILL "$p" && echo "cleaned up timeout $p"; done
