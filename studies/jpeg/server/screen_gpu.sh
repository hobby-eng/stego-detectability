#!/usr/bin/env bash
# The GPU part of the screening (protocol 3.3, section 4.4), on one GPU pod with the network volume at
# /workspace, after `STAGE=screen bash cpu_stage.sh` has finished: the convolutional ranking of the
# mode-1 candidates (screen_cnn.py; it is also the GPU pilot: speed, memory, batch), then the screening
# ranking again with the rank-sum rule (screen.py rerank: the CPU pod's ensembles are not retrained).
# Every step resumes after a stop; rerun the script.
#   cd /workspace/real-stego-pack && nohup bash screen_gpu.sh > /workspace/screen_gpu.log 2>&1 &
# Settings: BATCH (pairs per step, default 8, fixed for the whole run: nothing splits it, and a run that
# runs out of GPU memory stops; rerun with a smaller BATCH, which starts the ranking anew), WORKERS (data
# loader processes, default the pod's vCPUs within its cgroup, at most 8), CNN_EPOCHS (default 12),
# CNN_MINUTES (hang guard, 900).
set -uo pipefail
cd "$(dirname "$0")"
source ./watch.sh
source ./provider.sh || exit 2  # the machine's cores
require_local_stage || exit 2
export VOLUME=${VOLUME:-/workspace}
WORK=${WORK:-"$VOLUME/real-stego"}
# The work folder is locked for the whole stage, and its development must still be open; it is checked
# again before the steps that replace results (AUD-020-FUN018).
lock_work development || exit 2
development_open || exit 2
locked_python || exit 2
python3 -I source_roster.py --work "$WORK" || exit 2
SWORK=$WORK/screening
say() { echo "$(date -u +%FT%TZ) $*"; }
CORES=$(cores)
export WORKERS=${WORKERS:-$((CORES > 8 ? 8 : CORES))}
# One BLAS thread per process: many processes with a pool of the host's threads each crawl.
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
exec 9> /tmp/screen_gpu.lock
flock -n 9 || { say "screen_gpu.sh is already running on this pod; watch its log instead"; exit 2; }
[ -f "$SWORK/screen/summary.json" ] || { say "no screening results in $SWORK: run STAGE=screen cpu_stage.sh first"; exit 2; }
command -v nvidia-smi > /dev/null && nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | sed 's/^/gpu: /'
# ALLOW_CPU=1: a rehearsal in a container without a GPU (tiny data, CPU torch); never on a paid pod.
python3 -I -c "import timm, jpeglib, sealwatch" ||
  { say "the locked Python environment lacks detector dependencies"; exit 2; }
configure_cuda || exit 2
export CUDA_VISIBLE_DEVICES="${CUDA_SLOTS[0]}"
VARIANTS=screen-variants.json
# The follow-up list counts only when the package lists it (watch.sh, optional; AUD-020-BLD001).
optional screen-jmipod.json && VARIANTS=$VARIANTS,screen-jmipod.json
# The lists are the generator's: the follow-up that of this volume's summary (AUD-021-API001).
followup=()
optional screen-jmipod.json && followup=(--followup screen-jmipod.json --summary "$SWORK/screen/summary.json")
python3 -I screen_variants.py --check screen-variants.json "${followup[@]}" ||
  { say "the screening lists differ from screen_variants.py's: rebuild the package"; exit 2; }
# A rehearsal on a machine with little memory may train a smaller network (with ALLOW_CPU=1 only: a
# paid run always trains the protocol's network).
rehearsal_model=()
[ "${ALLOW_CPU:-0}" = 1 ] && [ -n "${REHEARSAL_MODEL:-}" ] && rehearsal_model=(--model "$REHEARSAL_MODEL")
# And on crops of the windows (REHEARSAL_TRAIN_ARGS, such as "--crop 128"), under the same condition.
[ "${ALLOW_CPU:-0}" = 1 ] && read -r -a more <<< "${REHEARSAL_TRAIN_ARGS:-}" && rehearsal_model+=("${more[@]}")
CNN=$SWORK/cnn
mkdir -p "$CNN"
code_guard "$SWORK/cnn.fingerprint" || exit 2
# Complete only with both files (a ranking of an earlier version could stand without its pilot).
recipe=$(timeout -k 30 "${RECIPE_MINUTES:-90}m" python3 -I source_roster.py --work "$WORK" --stage-recipe "$0") || exit 2
if ! cnn_complete "$CNN" || [ "$(cat "$CNN/recipe.sha256" 2>/dev/null)" != "$recipe" ]; then
  # Started over after a stop: an unfinished run's weights are not resumed.
  development_open "the network ranking" || exit 2
  rm -rf "$CNN"
  say "convolutional ranking: training one network on the mixture of mode-1 candidates at 0.05"
  # The outer watchdog (watch.sh, supervised): the run's own limit plus an hour, and IDLE_MINUTES without
  # a tick of its training (train.fit ticks every 200 steps and every validation).
  : > "$WORK/screen_cnn.log"
  supervised "$WORK/screen_cnn.log" "$WORK/progress/screen_cnn.json" "${IDLE_MINUTES:-60}" $((${CNN_MINUTES:-900} + 60)) \
    python3 -I screen_cnn.py --work "$SWORK" --variants "$VARIANTS" --out "$CNN" --pretrained --color \
    --clean-negatives --batch-pairs "${BATCH:-8}" --workers "$WORKERS" --epochs "${CNN_EPOCHS:-12}" \
    --patience 3 --plateau 2 --max-minutes "${CNN_MINUTES:-900}" "${rehearsal_model[@]}" ||
    { say "CONVOLUTIONAL RANKING FAILED or stopped: see $WORK/screen_cnn.log; rerun this script"; exit 3; }
  printf '%s\n' "$recipe" > "$CNN/recipe.part" && mv "$CNN/recipe.part" "$CNN/recipe.sha256" || exit 2
fi
say "pilot: $(cat "$CNN/pilot.json" | tr -d '\n ')"
development_open "the screening ranking" || exit 2
python3 -I screen.py rerank --census "$WORK/census.csv" --variants "$VARIANTS" --work "$SWORK" \
  --cnn-ranking "$CNN/cnn_ranking.json" >> "$WORK/screen.log" 2>&1 ||
  { say "SCREEN RANKING FAILED: see $WORK/screen.log"; exit 4; }
cp "$CNN/recipe.sha256" "$SWORK/cnn-complete" || exit 2
SCREEN_CNN=1 bash pack_results.sh screen || { say "RESULTS NOT PACKED: see the line above; the files stay on the volume, rerun this script"; exit 4; }
say "screening with the network ranking done: $SWORK/screen/summary.md and $CNN/pilot.json; download /workspace/results-screen.tar (fetch_results.sh IP PORT screen), then stop this pod"
