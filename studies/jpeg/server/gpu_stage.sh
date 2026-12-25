#!/usr/bin/env bash
# GPU stage of protocol 3.3 (section 8.1) on a GPU pod with the same network volume at /workspace,
# after cpu_stage.sh has written the finalists' stego and windows (variants.json and families.json from
# main_variants.py). For every finalist (a family of families.json) three judge chains:
# - B1 and B2: EfficientNet-B4 from ImageNet, three channels (luminance and chroma), clean negatives,
#   seeds 1 and 2: stage 1 on load 0.2, stage 2 on 0.02/0.05/0.1 mixed, then one fine-tune per rung
#   (chosen by the share caught at 1 % false alarms, at most 15 epochs, plateau recorded);
# - C: SRNet from Jin's public weights, luminance only, the same curriculum.
# Then the learning curve: judge B of the mode-1 finalist least caught at rungs 0.05 and 0.1 (B1's
# fine-tunes, half A) again on the first 5,000 and the first 2,500 training photos, both seeds, stages
# 1 and 2 and the rungs 0.05 and 0.1; and the mode-2 null test's network: B1 of the mode-2 finalist
# fine-tuned on "decoy with coins - the same decoy with the hidden record" pairs (train.py --base),
# scored on halves A and B and judged by null_net.py.
# Chains are dealt round-robin to the GPUs. Everything resumes after a stop: a finished run
# (results.json) is kept, an unfinished one starts over, and so does everything built on it.
# The test is not opened here: the admission analysis follows (admit.py --stage dev, confirm_stage.sh).
#   cd /workspace/real-stego-pack && nohup bash gpu_stage.sh > /workspace/gpu_stage.log 2>&1 &
# Settings: BATCH (pairs per step, 8, from the pilot; fixed: nothing splits a batch, and a run that runs
# out of GPU memory stops; rerun with a smaller BATCH, and every run whose recipe differs, which is every
# run, trains again, so that all finalists keep one batch), WORKERS (loaders per GPU), STAGE_EPOCHS (40),
# RUNG_EPOCHS (15), RUN_HOURS (a hang guard per run, 30), FAMILIES (comma list, default all),
# STOP_WHEN_DONE=0 to keep the pod running, HOLD_HOURS (3) to wait for the download before stopping.
set -uo pipefail
cd "$(dirname "$0")"
source ./watch.sh
source ./provider.sh
require_local_stage || exit 2
export VOLUME=${VOLUME:-/workspace}
WORK=${WORK:-"$VOLUME/real-stego"}
# The work folder is locked for the whole stage, and its development must still be open; it is checked
# again before each step that deletes or replaces results (AUD-020-FUN018).
lock_work development || exit 2
development_open || exit 2
locked_python || exit 2
# Partition and other overrides (REHEARSAL_*) belong to a marked rehearsal (ALLOW_CPU=1) only, and the
# networks are trained on the parts the census cut (census-partition.json; AUD-020-FUN008).
overrides=$(env | grep -o '^REHEARSAL_[A-Z0-9_]*' | sort | tr '\n' ' ')
if [ -n "$overrides" ] && [ "${ALLOW_CPU:-0}" != 1 ]; then
  echo "rehearsal settings on a production GPU stage: $overrides; unset them" >&2
  exit 2
fi
python3 -I -c 'import json, sys; sys.path.append("."); from base import partition_settings; sys.exit(json.load(open(sys.argv[1])) != partition_settings())' \
  "$WORK/census-partition.json" || { echo "the partition settings differ from the census's ($WORK/census-partition.json)" >&2; exit 2; }
python3 -I source_roster.py --work "$WORK" || exit 2
if [ "${CONTROL:-0}" = 1 ]; then python3 -I source_roster.py --external-control || exit 2; fi
PHOTOS=${PHOTOS:-"$VOLUME/photos"}
python3 -I source_roster.py --work "$WORK" --photos "$PHOTOS" || exit 2
# Pairs per step: the pilot's (screen_cnn.py, pilot.json) unless BATCH is set, else 8.
pilot_batch=$(python3 -I -c 'import json, sys; print(int(json.load(open(sys.argv[1]))["batch_pairs"]))' "$WORK/screening/cnn/pilot.json" 2> /dev/null)
BATCH=${BATCH:-${pilot_batch:-8}}
say() { echo "$(date -u +%FT%TZ) $*"; }
finish() {
  say "$1"
  # The whole evidence of the run (pack_results.sh: trained models, logs, records, targeted tests,
  # screening results, environment), with a manifest of every file's SHA-256.
  local status=${2:-0} want= generation= root=${VOLUME:-/workspace}
  # A failed pack leaves no receipt (pack_results.sh), so there is nothing to wait for (AUD-004-BLD002).
  if WORK=$WORK bash pack_results.sh full; then
    want=$(cat "$root/results-full.tar.current")
    generation=$(cat "$root/results-full.tar.generation")
  else
    say "RESULTS NOT PACKED: see the line above; the files stay on the volume"
    [ "$status" != 0 ] || status=1
  fi
  if [ "${STOP_WHEN_DONE:-1}" = 1 ] && [ "$(provider)" = none ]; then
    say "no RunPod pod or Vast.ai instance is named here, so the machine is not stopped automatically: download with fetch_results.sh, then stop it"
  elif [ "${STOP_WHEN_DONE:-1}" = 1 ]; then
    # Everything is downloaded before the volume goes: fetch_results.sh writes the archive's hash to
    # /workspace/DOWNLOADED-full after checking every file. Stopping the pod keeps the volume.
    if [[ "$want" =~ ^[a-f0-9]{64}$ && "$generation" =~ ^[a-f0-9-]{36}$ ]]; then
      want="$want $generation"
      local until=$(($(date +%s) + ${HOLD_HOURS:-3} * 3600))
      say "waiting for the download (fetch_results.sh IP PORT full) up to ${HOLD_HOURS:-3} h"
      state "waiting for the download of results-full.tar (fetch_results.sh IP PORT full)" "$until"
      while [ "$(cat "$root/DOWNLOADED-full" 2> /dev/null)" != "$want" ] && [ "$(date +%s)" -lt "$until" ]; do sleep 60; done
      if [ "$(cat "$root/DOWNLOADED-full" 2> /dev/null)" = "$want" ]; then
        say "downloaded and checked, stopping the pod (the volume keeps every file)"
      else
        say "NOT DOWNLOADED within ${HOLD_HOURS:-3} h: stopping the pod anyway; every file stays on the volume, download it before deleting the volume"
      fi
    else
      say "NOTHING TO DOWNLOAD: no archive was packed; stopping the pod, every file stays on the volume (pack and download from a new pod)"
    fi
    stop_machine || echo "COULD NOT STOP THE POD: stop it in $(console)"
  fi
  exit "$status"
}
exec 9> /tmp/gpu_stage.lock
flock -n 9 || { say "gpu_stage.sh is already running on this pod; watch its log instead"; exit 2; }
rm -f "$VOLUME/DOWNLOADED-full"
# The package's families.json counts only when the package lists it (watch.sh, optional; AUD-020-BLD001).
if [ ! -f "$WORK/families.json" ] && optional families.json; then cp families.json "$WORK/" 2> /dev/null; fi
# The development records of added rungs enter $WORK/requests only through the CPU stage, which checks
# that they come from this work folder; the seal refuses an added rung whose record is not there.
[ -f "$WORK/families.json" ] || { say "no families.json: run main_variants.py and cpu_stage.sh first"; exit 2; }

# ALLOW_CPU=1: a rehearsal in a container without a GPU (tiny data, CPU torch); never on a paid pod.
python3 -I -c "import timm, jpeglib, sealwatch; from sealwatch.nn import SRNet" ||
  finish "the locked Python environment lacks detector dependencies" 2
configure_cuda || exit 2
CORES=$(cores)  # the machine's share of the host (provider.sh), not nproc
WORKERS=${WORKERS:-$((CORES / GPUS > 8 ? 8 : CORES / GPUS))}
say "CUDA workers: $GPUS slot(s), $WORKERS loaders per slot"
fam() { python3 -I -c "import json,sys;f={x['name']:x for x in json.load(open(sys.argv[1]))}[sys.argv[2]];v=f.get(sys.argv[3],'');print(','.join(v) if isinstance(v,list) else v)" "$WORK/families.json" "$1" "$2"; }
# The judges a family trains: all three for every finalist, standard J-UNIWARD included (protocol 3.9).
judges() { echo "B1 B2 C"; }
FAMILIES=${FAMILIES:-$(python3 -I -c "import json,sys;print(','.join(f['name'] for f in json.load(open(sys.argv[1]))))" "$WORK/families.json")}
REFERENCE=$(python3 -I -c "import json,sys;print(','.join(f['name'] for f in json.load(open(sys.argv[1])) if f.get('compare_reference')))" "$WORK/families.json")
mkdir -p "$WORK/runs"
code_guard "$WORK/runs/code.fingerprint" || exit 2

checkpoints_ok() {
  python3 -I -c 'import sys; sys.path.append("."); from seal import training_receipt; training_receipt(sys.argv[1])' "$1"
}

run() { # name gpu args...: one train.py run, skipped when finished; an unfinished one starts over
  local name=$1 gpu=$2 now was
  shift 2
  local recipe=(--work "$WORK" --out "$WORK/runs/$name" --batch-pairs "$BATCH"
    --workers "$WORKERS" --max-minutes "$((${RUN_HOURS:-30} * 60))" "${rehearsal_train[@]}" "$@")
  if [ -f "$WORK/runs/$name/results.json" ] && checkpoints_ok "$WORK/runs/$name"; then
    # Reused only for the training photos it was trained on (AUD-001-BLD002); runs it builds on follow (parent checkpoint digest).
    now=$(python3 -I train.py --identity "${recipe[@]}" 2> /dev/null | tail -n 1)
    was=$(python3 -I -c "import json, sys; print(json.dumps(json.load(open(sys.argv[1])).get('training_identity'), sort_keys=True))" \
      "$WORK/runs/$name/results.json" 2> /dev/null)
    [ -n "$now" ] && [ "$now" = "$was" ] && { rm -f "$WORK/runs/$name.failed"; return 0; }
    say "$name: training identity changed ($was, now ${now:-unknown}); training it again"
  fi
  local status attempt
  development_open "training $name" || exit 2
  # The outer watchdog (watch.sh): RUN_HOURS plus an hour for the last validation, and no output for
  # STALL_MINUTES (train.py prints every 200 steps and every epoch) means a blocked loader or read.
  # A stopped run is tried once more from its start.
  for attempt in 1 2; do
    rm -rf "$WORK/runs/$name"
    : > "$WORK/runs-$name.log"
    # Proof of work (watch.sh, supervised): train.py ticks every 200 steps and every validation.
    CUDA_VISIBLE_DEVICES=$gpu supervised "$WORK/runs-$name.log" "$WORK/progress/run-$name.json" "${IDLE_MINUTES:-60}" $((${RUN_HOURS:-30} * 60 + 60)) \
      python3 -I train.py "${recipe[@]}"
    status=$?
    [ "$status" = 124 ] || [ "$status" = 125 ] || break
    say "$name: stopped by the watchdog (status $status, attempt $attempt of 2)"
  done
  say "$name: $(tail -1 "$WORK/runs-$name.log" | cut -c1-300)"
  # A run that failed is recorded as failed until it trains again; the stage cannot end done meanwhile.
  if [ "$status" = 0 ] && [ -f "$WORK/runs/$name/results.json" ] && checkpoints_ok "$WORK/runs/$name"; then
    rm -f "$WORK/runs/$name.failed"
  else
    [ "$status" != 0 ] || status=1
    write_marker "$WORK/runs/$name.failed" "exit $status $(date -u +%FT%TZ)" || say "$name: its failure could not be recorded in $WORK/runs"
  fi
  return $status
}
# invalidate RUN...: the runs built on a parent that failed lose their results and their scores, so that
# nothing of an earlier generation stands for them (AUD-006-BLD005); each is recorded as failed.
invalidate() {
  local r
  development_open "setting aside the runs $*" || exit 2
  for r in "$@"; do
    rm -rf "$WORK/runs/$r"
    [ ! -f "$WORK/scores/$r.jsonl" ] || mv "$WORK/scores/$r.jsonl" "$WORK/scores/$r.jsonl.superseded"
    rm -f "$WORK/scores/$r.done"
    write_marker "$WORK/runs/$r.failed" "parent failed $(date -u +%FT%TZ)" ||
      { say "$r: its parent's failure could not be recorded in $WORK/runs; rerun this script"; exit 3; }
  done
}
# The networks of judges B and C. A rehearsal on a machine with little memory may train smaller ones,
# and on crops of the windows (REHEARSAL_TRAIN_ARGS, such as "--crop 128": the first layer keeps the
# full resolution, so a whole window takes gigabytes in training even with a small network). With
# ALLOW_CPU=1 only: a paid run always trains the protocol's networks on whole windows.
B_MODEL=efficientnet_b4 C_MODEL=srnet-jin
rehearsal_train=()
if [ "${ALLOW_CPU:-0}" = 1 ]; then
  B_MODEL=${REHEARSAL_MODEL:-$B_MODEL} C_MODEL=${REHEARSAL_MODEL_C:-$C_MODEL}
  read -r -a rehearsal_train <<< "${REHEARSAL_TRAIN_ARGS:-}"
fi
chain() { # judge:family[:photos] gpu
  local spec=$1 gpu=$2 judge family photos="" model=() tag
  IFS=: read -r judge family photos <<< "$spec"
  # Stage 1 starts from the public weights (--pretrained: ImageNet for B, Jin's for C); later runs
  # start from the run before them (--init).
  case $judge in
    B1) model=(--model "$B_MODEL" --color --clean-negatives --seed 1) ;;
    B2) model=(--model "$B_MODEL" --color --clean-negatives --seed 2) ;;
    C) model=(--model "$C_MODEL" --clean-negatives --seed 1) ;;
  esac
  local sub=() rungs
  tag="$judge-$family"
  if [ -n "$photos" ]; then
    sub=(--train-photos "$photos")
    tag="$tag-$photos"
    # The curve compares the rungs 0.05 and 0.1 only.
    rungs=$(fam "$family" rungs | tr ',' '\n' | grep -E -- '-(0\.05|0\.1)$' | paste -sd,)
  else
    rungs=$(fam "$family" rungs)
  fi
  # The runs built on this chain's stages: its rungs, and for B1 on the full list the null test's network.
  local v below=()
  for v in ${rungs//,/ }; do below+=("$tag-${v##*-}"); done
  if [ "$judge" = B1 ] && [ -z "$photos" ]; then
    local twin marker="$WORK/runs/$tag-null.failed"
    twin=$(fam "$family" null_twin) || return 1
    if [ -n "$twin" ]; then
      below+=("$tag-null")
    elif [ -f "$marker" ] && grep -Eq '^parent failed [0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$' "$marker"; then
      # Earlier queues invalidated a nonexistent null model when this family's parent failed.
      rm -- "$marker" || return 1
    fi
  fi
  run "$tag-stage1" "$gpu" --variants "$(fam "$family" stage1)" --epochs "${STAGE_EPOCHS:-40}" --pretrained \
    "${model[@]}" "${sub[@]}" || { invalidate "$tag-stage2" "${below[@]}"; say "CHAIN $tag FAILED at stage 1"; return 1; }
  run "$tag-stage2" "$gpu" --variants "$(fam "$family" stage2)" --init "$WORK/runs/$tag-stage1/best.pt" \
    --epochs "${STAGE_EPOCHS:-40}" "${model[@]}" "${sub[@]}" || { invalidate "${below[@]}"; say "CHAIN $tag FAILED at stage 2"; return 1; }
  local failed=0
  for v in ${rungs//,/ }; do
    run "$tag-${v##*-}" "$gpu" --variants "$v" --init "$WORK/runs/$tag-stage2/best.pt" --metric tpr1 \
      --epochs "${RUNG_EPOCHS:-15}" --patience 3 --plateau 2 "${model[@]}" "${sub[@]}" ||
      { failed=1; say "RUN $tag-${v##*-} FAILED (the chain goes on with the next rung)"; }
  done
  return $failed
}

deal() { # function jobs...: jobs dealt round-robin to the GPUs; each GPU runs its share in turn
  local fn=$1 i=0 gpu pids=()
  shift
  local -a share=()
  for job in "$@"; do
    share[$((i % GPUS))]="${share[$((i % GPUS))]:-} $job"
    i=$((i + 1))
  done
  # A job that fails is not hidden by the jobs after it: each GPU's share and the deal end unsuccessful.
  for gpu in "${!CUDA_SLOTS[@]}"; do
    [ -n "${share[$gpu]:-}" ] || continue
    (rc=0; for job in ${share[$gpu]}; do "$fn" "$job" "${CUDA_SLOTS[$gpu]}" || rc=1; done; exit $rc) &
    pids+=($!)
  done
  local pid status=0
  for pid in "${pids[@]}"; do wait "$pid" || status=1; done
  return $status
}

# The control experiment's networks (protocol 3.5, section 10; control.py): EfficientNet-B4 with the
# main recipe and SRNet from Jin's weights, at qualities 75 and 95, on the data the CPU stage prepared;
# at most STAGE_EPOCHS epochs, like the judges' first stage (one in a rehearsal).
CONTROL_DIR=${CONTROL_DIR:-"$VOLUME/control"}
control_run() { # CTRL:model:quality gpu
  local model quality name extra=()
  IFS=: read -r _ model quality <<< "$1"
  name=control-$model-q$quality
  [ "$model" = efficientnet_b4 ] && extra=(--color)
  local cmd=(python3 -I control.py train --data "$CONTROL_DIR" --qf "$quality" --model "$model" --pretrained
    "${extra[@]}" --epochs "${STAGE_EPOCHS:-40}" --work "$WORK" --out "$WORK/runs/$name" --batch-pairs "$BATCH" --workers "$WORKERS" --max-minutes "$((${RUN_HOURS:-30} * 60))")
  if [ -f "$WORK/runs/$name/results.json" ] && "${cmd[@]}" --reuse-only; then return 0; fi
  local attempt status
  development_open "training $name" || exit 2
  for attempt in 1 2; do
    rm -rf "$WORK/runs/$name"
    CUDA_VISIBLE_DEVICES=$2 supervised "$WORK/runs-$name.log" "$WORK/progress/run-$name.json" "${IDLE_MINUTES:-60}" $((${RUN_HOURS:-30} * 60 + 60)) \
      "${cmd[@]}"
    status=$?
    [ "$status" = 124 ] || [ "$status" = 125 ] || break
  done
  say "$name: $(tail -1 "$WORK/runs-$name.log" | cut -c1-300)"
}
first() { case $1 in CTRL:*) control_run "$1" "$2" ;; *) chain "$1" "$2" ;; esac; }

# 1. The judges of every finalist, and the control experiment's networks.
jobs=()
for f in ${FAMILIES//,/ }; do for j in $(judges "$f"); do jobs+=("$j:$f"); done; done
if [ "${CONTROL:-0}" = 1 ]; then
  if [ -f "$CONTROL_DIR/arrays/index.json" ]; then
    jobs+=("CTRL:efficientnet_b4:75" "CTRL:srnet-jin:75" "CTRL:efficientnet_b4:95" "CTRL:srnet-jin:95")
  else
    say "CONTROL EXPERIMENT DATA MISSING ($CONTROL_DIR): run cpu_stage.sh step 6 first, or CONTROL=0"
  fi
fi
deal first "${jobs[@]}" || say "SOME TRAINING JOBS FAILED: see the lines above (runs/*.failed); the stage goes on with the rest"
# Memory and throughput of judge B's network at 8 pairs of 512 x 512 in FP32, and the control's criteria.
if [ "${CONTROL:-0}" = 1 ]; then
  python3 -I -c 'import json,sys; b=json.load(open(sys.argv[1])); sys.exit(0 if b["steps"]>0 and b["pairs_per_second"]>0 else 1)' "$WORK/runs/control-bench.json" 2>/dev/null || CUDA_VISIBLE_DEVICES="${CUDA_SLOTS[0]}" watched "$WORK/control-bench.log" 90 45 python3 -I control.py bench --out "$WORK/runs/control-bench.json" \
    >> "$WORK/control-gpu.log" 2>&1 || finish "CONTROL BENCH FAILED: see $WORK/control-bench.log" 3
  development_open "the control experiment's evaluation" || exit 2
  rm -f "$WORK/runs/control.json" || finish "cannot invalidate the old control evaluation" 3
  watched "$WORK/control-eval.log" 120 60 python3 -I control.py evaluate --data "$CONTROL_DIR" --runs "$WORK/runs" >> "$WORK/control-gpu.log" 2>&1 &&
    say "control experiment: $(grep -m3 -e 'not weaker' -e 'NOT SHOWN' "$WORK/runs/control.md" | tr '\n' ' ')" ||
    say "CONTROL EXPERIMENT INCOMPLETE: see $WORK/control-gpu.log"
fi

# 2. The learning curve on the mode-1 finalist least caught by B1 at rungs 0.05 and 0.1 (half A), and
#    the null test's network on the mode-2 finalist.
CURVE_FAMILY=$(python3 -I - "$WORK" <<'PYTHON'
import json, os, sys
sys.path.append(".")
from main_variants import curve_family, curve_records_missing
work = sys.argv[1]
with open(os.path.join(work, "families.json")) as stream:
    families = json.load(stream)
missing = curve_records_missing(work, families)
if missing:
    print("LEARNING CURVE POSTPONED: the family is chosen among all Mode 1 finalists, and these B1 runs have "
          "no record yet: " + ", ".join(missing), file=sys.stderr)
print(curve_family(work, families) or "")
PYTHON
) || finish "cannot identify the learning-curve family" 2
extra=()
[ -n "$CURVE_FAMILY" ] && extra+=("B1:$CURVE_FAMILY:5000" "B2:$CURVE_FAMILY:5000" "B1:$CURVE_FAMILY:2500" "B2:$CURVE_FAMILY:2500")
[ -n "$CURVE_FAMILY" ] || say "LEARNING CURVE NOT RUN NOW: no learning-curve family yet (the reason is above); rerun this script once every Mode 1 finalist has its B1 records at rungs 0.05 and 0.1"
null_net() { # family gpu
  local f=$1 twin coin
  twin=$(fam "$f" null_twin)
  coin=${twin#n}
  [ -n "$twin" ] && [ -f "$WORK/runs/B1-$f-stage2/results.json" ] || return 0
  run "B1-$f-null" "$2" --variants "$twin" --base "$coin" --kinds estimated,random --init "$WORK/runs/B1-$f-stage2/best.pt" --metric pe \
    --epochs "${RUNG_EPOCHS:-15}" --patience 3 --plateau 2 --model "$B_MODEL" --color --seed 1
}
for f in ${FAMILIES//,/ }; do [ -n "$(fam "$f" null_twin)" ] && extra+=("NULL:$f"); done
both() { case $1 in NULL:*) null_net "${1#NULL:}" "$2" ;; *) chain "$1" "$2" ;; esac; }
[ ${#extra[@]} -gt 0 ] && { deal both "${extra[@]}" || say "SOME LEARNING-CURVE OR NULL-TEST JOBS FAILED: see runs/*.failed"; }
# The window-level learning curve (curve.json): a diagnostic (section 8.1). The decision on 20,000 photos
# rests on the whole-photo gain of the development record (margin.gain in admit-dev.json, below).
development_open "the learning curve" || exit 2
rm -f "$WORK/curve.json"
if [ -n "$CURVE_FAMILY" ]; then
  :  # an older result must not stand in for a failed run
  python3 -I curve.py --work "$WORK" --family "$CURVE_FAMILY" > "$WORK/curve.log" 2>&1 &&
    say "curve (window diagnostic): $(python3 -I -c "import json,sys;c=json.load(open(sys.argv[1]));print('gain per doubling', round(c['gain_per_doubling'],4), 'margin', round(c['margin'],4))" "$WORK/curve.json")" ||
    say "CURVE FAILED: see $WORK/curve.log"
fi

# 3. Whole-photo scores (score_grid.py; protocol 9.1, the full grid) of every rung model on halves A and
#    B, for admit.py: each B or C model of a rung scores the stego of its rung and of the neighbouring
#    rungs on half A (a rung's model is chosen among them) and the clean photos of A and B; each
#    learning-curve model its own rung on half A. The test is not scored here.
plan=$(python3 -I - "$WORK" "${FAMILIES}" <<'EOF'
import json, os, sys
work, names = sys.argv[1], sys.argv[2].split(",")
families = {f["name"]: f for f in json.load(open(os.path.join(work, "families.json")))}
for run in sorted(os.listdir(os.path.join(work, "runs"))):
    if not os.path.exists(os.path.join(work, "runs", run, "results.json")):
        continue
    head, _, rest = run.partition("-")
    for name in names:
        if not rest.startswith(name + "-"):
            continue
        tail = rest[len(name) + 1:].split("-")
        rungs = families[name]["rungs"]
        loads = [v.rsplit("-", 1)[1] for v in rungs]
        if head in ("B1", "B2", "C") and len(tail) == 1 and tail[0] in loads:
            i = loads.index(tail[0])
            print(f"{run}|{','.join(rungs[max(0, i - 1):i + 2])}|A,B")
        elif head in ("B1", "B2") and len(tail) == 2 and tail[1] in loads:
            print(f"{run}|{rungs[loads.index(tail[1])]}|A")
        elif head == "B1" and tail == ["null"] and families[name].get("null_twin"):
            # The null test's network: both files of every photo of halves A and B (null_net.py).
            twin = families[name]["null_twin"]
            print(f"{run}|{twin[1:]},{twin}|A,B|A,B")
EOF
)
score_run() { # run|variants|parts[|stego parts] gpu
  local run variants parts sparts
  IFS='|' read -r run variants parts sparts <<< "$1"
  # Done for this checkpoint, list of variants and parts: a bracket rung added later makes the
  # neighbours' models score it too (score_grid.py adds only the missing lines), and a run trained
  # again is scored again (score_grid.py sets its predecessor's scores aside; AUD-003).
  local mark
  mark=$(sha256sum "$WORK/runs/$run/best.pt" "$WORK/runs/$run/results.json" "$WORK/census.csv" \
    "$WORK/scenes.json" "$WORK/photo-digests.json" "$WORK/stego.jsonl" score_grid.py train.py windows.py common.py base.py |
    sha256sum | cut -c1-64) || return 2
  mark="$mark|$variants|$parts|${sparts:-A,test}|${SCORE_BATCH:-16}"
  [ "$(cat "$WORK/scores/$run.done" 2> /dev/null)" = "$mark" ] && return 0
  development_open "scoring $run" || exit 2
  rm -f "$WORK/scores/$run.done"
  mkdir -p "$WORK/scores"
  CUDA_VISIBLE_DEVICES=$2 supervised "$WORK/scores-$run.log" "$WORK/progress/scores-$run.json" "${IDLE_MINUTES:-60}" "$((${SCORE_HOURS:-8} * 60))" \
    python3 -I score_grid.py --work "$WORK" --photos "$PHOTOS" --census "$WORK/census.csv" --run "$WORK/runs/$run" \
    --variants "$variants" --parts "$parts" --stego-parts "${sparts:-A,test}" --out "$WORK/scores/$run.jsonl" \
    --batch "${SCORE_BATCH:-16}" &&
    echo "$mark" > "$WORK/scores/$run.done" || {
      say "SCORING $run FAILED: see $WORK/scores-$run.log (a rerun resumes it)"
      return 3
    }
}
if [ -n "$plan" ]; then
  deal score_run $plan || { say "SCORING INCOMPLETE: see the lines above"; exit 3; }
fi
# The null test's network (protocol 8.4): pooling and threshold chosen on half A, the folded error on
# half B; a failure stops mode 2 until the fault is found (null_net.py exits 1 then, 2 without enough
# pairs or devices, 3 when its evidence does not identify itself: no test result; AUD-020-FUN015).
development_open "the null test's judgement" || exit 2
for f in ${FAMILIES//,/ }; do
  [ -n "$(fam "$f" null_twin)" ] && [ -f "$WORK/scores/B1-$f-null.done" ] || continue
  rm -f "$WORK/null-net-$f.json"
  python3 -I null_net.py --work "$WORK" --family "$f" > "$WORK/null-net-$f.log" 2>&1
  case $? in
    0) say "$(tail -1 "$WORK/null-net-$f.log")" ;;
    1) say "MODE 2 NULL TEST FAILED (network): $(tail -1 "$WORK/null-net-$f.log"); mode 2 goes no further until the fault is found" ;;
    2) say "NULL TEST NETWORK NOT EVALUATED, too few pairs or devices: $(tail -1 "$WORK/null-net-$f.log")" ;;
    3) say "NULL TEST EVIDENCE ERROR, no test result: $(tail -1 "$WORK/null-net-$f.log"); check the scores and receipts" ;;
    *) say "NULL TEST NETWORK NOT EVALUATED: see $WORK/null-net-$f.log" ;;
  esac
done

# 4. The development analysis (admit.py --stage dev; the test is not read): it needs the CPU judges'
#    scores too (cpu_stage.sh step 5, for the family's current rungs).
dctr_missing=$(for f in ${FAMILIES//,/ }; do
  [ "$(cat "$WORK/dctr/$f/score.done" 2> /dev/null)" = "$(fam "$f" rungs)" ] || echo -n "D/E:$f "
done)
# The earlier development analysis goes only while development is open, checked under the records lock
# that the opening of the test takes (seal.py): a rerun after the opening deletes nothing (AUD-020-FUN018).
# Each record goes with its Markdown, so that no new record stands beside an earlier text (AUD-023-BLD003).
( flock 5 && development_open "the development analysis" &&
    rm -f "$WORK/admit-dev.json" "$WORK/admit-dev.md" "$WORK/dev-seal.json" "$WORK/secondary-A.json" "$WORK/secondary-A.md" \
      "$WORK/reference-dev.json" "$WORK/reference-dev.md"
) 5>> "$WORK/.records.lock" || exit 2
# No analysis and no seal while a run is recorded as failed: they would stand on another generation's models.
failed_runs=$(cd "$WORK/runs" && for f in *.failed; do [ -e "$f" ] && echo -n "${f%.failed} "; done)
if [ -n "$failed_runs" ]; then
  say "development analysis not run: runs recorded as failed ($failed_runs); rerun this script once they can train"
elif [ -z "$dctr_missing" ]; then
  watched "$WORK/admit-dev.log" "${ADMIT_MINUTES:-360}" 180 python3 -I admit.py --work "$WORK" --stage dev &&
    say "development analysis: $WORK/admit-dev.md ($(grep -m1 'Winners' "$WORK/admit-dev.md"))" ||
    say "ADMIT (development) FAILED: see $WORK/admit-dev.log"
  # The whole-photo learning gain and whether it asks for the decision on 20,000 photos (AUD-021-FUN004).
  [ -f "$WORK/admit-dev.json" ] && say "learning gain from 5,000 to 10,000 photos (whole photos): $(python3 -I -c '
import json, sys
m = json.load(open(sys.argv[1])).get("margin") or {}
print(m.get("gain"), "- RECORD THE DECISION ON 20,000 PHOTOS (decision-20000.json) BEFORE THE SEAL" if m.get("decide_20000") else "- no decision needed")' "$WORK/admit-dev.json")"
  # The secondary and diagnostic window modes (protocol 9.1) on half A: reported, they decide nothing.
  [ -f "$WORK/admit-dev.json" ] && { watched "$WORK/secondary-A.log" 240 120 python3 -I secondary.py --work "$WORK" --part A ||
    finish "SECONDARY WINDOW MODES (A) FAILED: see $WORK/secondary-A.log" 3; }
  # Standard J-UNIWARD against each finalist on half A (protocol 3.9): reported, it decides nothing.
  [ -n "$REFERENCE" ] && [ -f "$WORK/admit-dev.json" ] && { watched "$WORK/reference-dev.log" 60 30 python3 -I reference.py --work "$WORK" --stage dev ||
    say "REFERENCE COMPARISON (A) INCOMPLETE: see $WORK/reference-dev.log"; }
else
  say "development analysis not run: CPU judges' scores missing ($dctr_missing): run cpu_stage.sh step 5 first"
fi

# Done means every chain has all its runs, the learning curve its result, every mode-2 finalist its
# null-test network and its judgement, every rung model its whole-photo scores and the development
# analysis its result; anything missing is named and the stage ends unsuccessful.
missing=$(cd "$WORK/runs" && for f in ${FAMILIES//,/ }; do
  for j in $(judges "$f"); do
    for phase in stage1 stage2; do
      [ -f "$j-$f-$phase/results.json" ] || echo -n "$j-$f-$phase "
    done
    for v in $(fam "$f" rungs | tr ',' ' '); do
      [ -f "$j-$f-${v##*-}/results.json" ] || echo -n "$j-$f-${v##*-} "
      [ -f "../scores/$j-$f-${v##*-}.done" ] || echo -n "scores:$j-$f-${v##*-} "
    done
  done
  [ -z "$(fam "$f" null_twin)" ] || [ -f "B1-$f-null/results.json" ] || echo -n "B1-$f-null "
  [ -z "$(fam "$f" null_twin)" ] || [ -f "../null-net-$f.json" ] || echo -n "null-net:$f "
done)
[ -n "$CURVE_FAMILY" ] && [ -f "$WORK/curve.json" ] || missing="$missing learning-curve"
# The whole-photo scores of every learning-curve model, which the admission's margin reads
# (AUD-001-BLD004): a missing one is named here, not discovered by admit.py.
if [ -n "$CURVE_FAMILY" ]; then
  for v in $(fam "$CURVE_FAMILY" rungs | tr ',' '\n' | grep -E -- '-(0\.05|0\.1)$'); do
    for seed in B1 B2; do
      for size in 5000 2500; do
        curve_run=$seed-$CURVE_FAMILY-$size-${v##*-}
        [ -f "$WORK/runs/$curve_run/results.json" ] || missing="$missing $curve_run"
        [ -f "$WORK/scores/$curve_run.done" ] || missing="$missing scores:$curve_run"
      done
    done
  done
fi
# A run recorded as failed (its own failure or its parent's) is missing whatever files an earlier run left.
for f in "$WORK"/runs/*.failed; do
  [ -e "$f" ] && missing="$missing failed:$(basename "$f" .failed)"
done
[ -s "$WORK/admit-dev.json" ] && [ -s "$WORK/admit-dev.md" ] || missing="$missing admit-dev $dctr_missing"
[ -s "$WORK/secondary-A.json" ] && [ -s "$WORK/secondary-A.md" ] || missing="$missing secondary-A"
[ -z "$REFERENCE" ] || { [ -s "$WORK/reference-dev.md" ] && python3 -I -c "import json,sys;d=json.load(open(sys.argv[1]));sys.exit(0 if d['comparisons'] and not d['missing'] else 1)" "$WORK/reference-dev.json" 2> /dev/null; } ||
  missing="$missing reference-dev"
[ "${CONTROL:-0}" = 1 ] && ! python3 -I -c "import json,sys;sys.exit(0 if json.load(open(sys.argv[1])).get('complete') else 1)" "$WORK/runs/control.json" 2> /dev/null &&
  missing="$missing control-experiment"
if [ -z "$missing" ]; then
  development_open "the development seal" || exit 2
  if python3 -I seal.py write --work "$WORK" > "$WORK/dev-seal.log" 2>&1; then
    say "development analysis sealed: $(tail -1 "$WORK/dev-seal.log")"
  else
    say "NOT SEALED: $(tail -1 "$WORK/dev-seal.log")"
    missing="dev-seal"
  fi
fi
[ -z "$missing" ] && finish "TRAINING, WHOLE-PHOTO SCORING AND THE DEVELOPMENT ANALYSIS DONE (test not opened): see admit-dev.md; rungs to add go through bracket.py, the confirmation is confirm_stage.sh" 0
finish "GPU STAGE INCOMPLETE: missing runs: $missing; see the lines above; rerun this script to continue" 3
