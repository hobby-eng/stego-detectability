#!/usr/bin/env bash
# CPU stage of the real-program steganalysis run (DESIGN.md steps 1-4 and 7), on a CPU-only pod with
# many cores and the network volume at /workspace. Every step resumes after a stop; rerun the script.
#   cd /workspace/real-stego-pack && nohup bash cpu_stage.sh > /workspace/cpu_stage.log 2>&1 &
# Settings: JOBS (default: the pod's vCPUs, at most one per 2 GB of memory), SCA=1 to save the analyst's
# change maps next to the training windows (for train.py --sca; about 250 GB more; experimental:
# gpu_stage.sh does not use them, and evaluate.py --sca needs whole-photo maps that no step writes yet),
# STOP_AFTER_CENSUS=1 to stop after the census and the parts check, before any stego, with what to check
# named in the log (RUN.md, section 4). The writer's stego JPEGs and change lists stay on the volume and
# must not be deleted: a resumed writer retires a record whose files are gone and writes that photo again,
# and the screening's assessment reads them (AUD-020-DOC002).
# Two or more CPU pods on the same volume (a pod has at most 32 vCPU): start the first with
# SHARD=0/N; it builds the tools, downloads the photos and makes the census, then does its share of
# the stego. Start each other pod with SHARD=I/N once the first has unpacked the pack and started:
# it waits for the census, this stage's tools and the first pod's admission, does its share in a tree of its own (stage/, which only the
# first pod moves into the shared tree) and writes stego-shard-I.done (or .failed),
# and stops there. The first pod waits for every share, joins the logs and goes on with windows and
# tests.
# STAGE=screen runs the screening of protocol 3.3, section 4.4, instead (before renting GPUs): the
# same tools, photos and census, then the variants of screen-variants.json (and screen-jmipod.json,
# the follow-up for the two best mode-1 profiles, once it is packed) on the screening photos in
# $WORK/screening, DCTR features and the classic-detector assessment (screen.py). Shards work the
# same way, with STAGE=screen on every pod; the result is $WORK/screening/screen/summary.md.
set -uo pipefail
cd "$(dirname "$0")"
source ./watch.sh
source ./provider.sh || exit 2  # the machine's cores and memory
require_local_stage || exit 2
PACK=$PWD
export VOLUME=${VOLUME:-/workspace}
WORK=${WORK:-"$VOLUME/real-stego"}
# The work folder is locked for the whole stage, shared only by the pods of one sharded stage (its STAGE, shard
# count and package), one pod per shard, and its development must still be open; it is checked again before
# each step that writes results (AUD-020-FUN018).
mkdir -p "$WORK" || exit 2
if [ -n "${SHARD:-}" ]; then
  pack_id=$(head -c 16 PACK-IDENTITY 2> /dev/null) || pack_id=
  lock_work development shared "${STAGE:-main}-of-${SHARD#*/}-${pack_id:-unpacked}" "${SHARD%/*}" || exit 2
else
  lock_work development || exit 2
fi
development_open || exit 2
locked_python || exit 2
python3 -I source_roster.py --work "$WORK" --initialize || exit 2
if [ "${STAGE:-main}" = main ] && [ "${CONTROL:-0}" = 1 ]; then python3 -I source_roster.py --external-control || exit 2; fi
PHOTOS=${PHOTOS:-"$VOLUME/photos"}
mkdir -p "$WORK" "$PHOTOS"
say() { echo "$(date -u +%FT%TZ) $*"; }
free_gb() { df -BG --output=avail "$WORK" | tail -1 | tr -dc 0-9; }
# The machine's own limits (provider.sh); the writers need up to 2 GB each on the largest photos.
CORES=$(cores)
MEMORY=$(memory_gb)
JOBS=${JOBS:-$((CORES < MEMORY / 2 ? CORES : MEMORY / 2))}
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || { say "the CPU stage needs a positive job count and sufficient memory"; exit 2; }
STAGE=${STAGE:-main}
case "$STAGE" in
  # The share markers belong to one list of variants (AUD-001-BLD002): added bracket rungs start new ones.
  main)
    VARIANTS=variants.json SWORK=$WORK
    # The finalists' lists (main_variants.py, written after the screening). A pack built for the
    # screening holds none of them, and a day of writing by an earlier design's lists would be lost.
    # They must hold exactly the finalists of this volume's final screening summary, and every added
    # rung the development record (requests/) that asked for it, a record of this work folder.
    python3 -I main_variants.py --check --variants "$VARIANTS" --families families.json \
      --screening "$WORK/screening/screen/summary.json" --work "$WORK" ||
      { say "Invalid main-stage manifests. Generate them from the finalized screening decisions."; exit 2; }
    MARK=$WORK/stego-$(sha256sum variants.json | cut -c1-8)-shard ;;
  screen)
    VARIANTS=screen-variants.json
    # The follow-up list counts only when the package lists it (watch.sh, optional; AUD-020-BLD001).
    optional screen-jmipod.json && VARIANTS=$VARIANTS,screen-jmipod.json
    # The lists are the generator's: the follow-up that of this volume's summary (AUD-021-API001).
    followup=()
    optional screen-jmipod.json && followup=(--followup screen-jmipod.json --summary "$WORK/screening/screen/summary.json")
    python3 -I screen_variants.py --check screen-variants.json "${followup[@]}" ||
      { say "the screening lists differ from screen_variants.py's: rebuild the package"; exit 2; }
    # The shard markers carry a hash of the variant files, so that a marker of an earlier screening
    # run (the J-MiPOD follow-up adds a file) never counts for this one.
    SWORK=$WORK/screening MARK=$WORK/screen-$(cat ${VARIANTS//,/ } | sha256sum | cut -c1-8)-shard
    mkdir -p "$SWORK" ;;
  *) echo "STAGE must be main or screen"; exit 2 ;;
esac
# The setup time of this run is spent (watch.sh, setup: SETUP_LEFT is 0 or less from then on): the stage stops
# at once, wherever that is noticed, after a try or after a pause between tries, with nothing marked
# as done. The pod stays on.
setup_spent() {
  say "SETUP TIME SPENT while $1: see $2; this pod stays on, rerun this script or delete the pod"
  exit 2
}
# make_stego.py exits 3 when a writer or a worker was killed (out of memory, say): those jobs are not
# in the logs, and a new run does them, with fewer processes. Any other failure stops the stage.
stego() {
  local status jobs=$JOBS
  development_open "the stego" || exit 2
  for attempt in 1 2 3; do
    # make_stego.py rewrites the progress file while it is healthy; a run whose file goes stale is
    # stopped from here with everything it started (watch.sh; AUD-001-BLD003).
    local writer_progress=
    if [ -n "${STAGE_GENERATION:-}" ]; then
      mkdir -p "$WORK/progress/$STAGE_GENERATION" || return 3
      writer_progress=$WORK/progress/$STAGE_GENERATION/writer.json
    fi
    PROGRESS_FILE="$writer_progress" watched_progress "$PROGRESS" "$((${PROGRESS_STALE_MINUTES:-5} * 60))" \
      python3 -I make_stego.py --census "$WORK/census.csv" --variants "$VARIANTS" --photos "$PHOTOS" \
      --lab "$LAB" --work "$SOUT" --jobs "$jobs" --progress "$PROGRESS" "${shard[@]}" "${fence[@]}"
    status=$?
    # A run that wedged (6: its own watcher saw a job outlive every time limit; 125: the whole run
    # stood still and was stopped from here) is run again like one that lost jobs: what it finished
    # is in the logs, and a job wedged three times is recorded as an error.
    case $status in
      6 | 125) say "stego: run $attempt wedged (status $status); what it finished is kept"; status=3 ;;
    esac
    [ "$status" = 3 ] && [ "$attempt" -lt 3 ] || break
    jobs=$((JOBS * (4 - attempt) / 4))
    [ "$jobs" -ge 1 ] || jobs=1
    say "stego: jobs lost on run $attempt, running again with $jobs processes"
  done
  [ "$status" = 5 ] && { say "this share is no longer this pod's (taken over, or the helper was started again); stopping here"; return 5; }
  [ "$status" = 0 ] || say "STEGO FAILED (exit $status) or incomplete; see the lines above, then rerun this script"
  return "$status"
}

# One copy of this script per pod: a second one would share the first one's scratch folders.
exec 9> /tmp/cpu_stage.lock
flock -n 9 || { say "cpu_stage.sh is already running on this pod; watch its log instead"; exit 2; }
SHARD=${SHARD:-}
INDEX=${SHARD%/*}
COUNT=${SHARD#*/}
# The progress file of this pod's make_stego.py (stego(), and a helper's sign of life).
PROGRESS=$MARK-${INDEX:-0}.progress
# Results are reused by the presence of their files, so a work folder must not mix the results of
# different code, nor a variant list's shares of different shard counts. The first run records the
# code; a later run of other code stops (ALLOW_CODE_CHANGE=1 accepts a deliberate change, for example
# a fix of a step not yet reached). A new variant list (the J-MiPOD follow-up) is not a change of code.
mkdir -p "$SWORK"
# Every script, and every source of the research crate (nested modules included) with its manifest.
fingerprint=$( (ls ./*.py ./*.sh; find stego-next/src stego-next/examples stego-next/Cargo.toml stego-next/Cargo.lock -type f) |
  LC_ALL=C sort | xargs -d '\n' sha256sum | sha256sum | cut -c1-16)
if [ -f "$SWORK/run.fingerprint" ] && [ "$(cat "$SWORK/run.fingerprint")" != "$fingerprint" ]; then
  if [ "${ALLOW_CODE_CHANGE:-0}" != 1 ]; then
    say "CODE CHANGED since this work began ($(cat "$SWORK/run.fingerprint"), now $fingerprint): results of the old code would mix with new ones. Use the old pack, or rerun with ALLOW_CODE_CHANGE=1 if the change only touches steps not yet reached"
    exit 2
  fi
  say "code changed since this work began; going on (ALLOW_CODE_CHANGE=1)"
fi
write_marker "$SWORK/run.fingerprint" "$fingerprint" || { say "the code's fingerprint could not be recorded in $SWORK"; exit 2; }
shards=1
[ -n "$SHARD" ] && shards=$COUNT
shard_file=$SWORK/shards-$(cat ${VARIANTS//,/ } | sha256sum | cut -c1-8)
if [ -f "$shard_file" ] && [ "$(cat "$shard_file")" != "$shards" ]; then
  say "SHARD COUNT CHANGED for these variants ($(cat "$shard_file") pods before, now $shards): keep the same number of pods until this list is written"
  exit 2
fi
write_marker "$shard_file" "$shards" || { say "the shard count could not be recorded in $shard_file"; exit 2; }
# The first pod retains the declared screening inputs with the results.
if [ "$STAGE" = screen ] && [ "${INDEX:-0}" = 0 ]; then
  mkdir -p "$SWORK/declared"
  for list in ${VARIANTS//,/ }; do
    cp "$list" "$SWORK/declared/$list.part" && mv "$SWORK/declared/$list.part" "$SWORK/declared/$list" ||
      { say "the variant list $list could not be copied into $SWORK/declared"; exit 2; }
  done
fi
shard=(); [ -n "$SHARD" ] && shard=(--shard "$SHARD")
# Where make_stego.py writes: the shared tree, except on a helper pod, which writes into a tree of its
# own and stops when it loses its share (AUD-002-BLD002, AUD-003).
SOUT=$SWORK
fence=()
# What one start of a helper logged moves into the shared tree, once: share number, the start's token.
take_share() {
  local i=$1 token=$2 tree rc
  [ -n "$token" ] || return 0
  tree=$SWORK/stage/$(basename "$MARK")-$i.$token
  [ -f "$tree/owner.json" ] || { say "shard $i/$COUNT: its helper wrote nothing to take"; return 0; }
  python3 -I import_share.py --stage "$tree" --work "$SWORK" --shard "$i/$COUNT" --variants "$VARIANTS" --token "$token"
  rc=$?
  [ "$rc" = 0 ] || return "$rc"
  return 0
}
sca=(); [ "${SCA:-0}" = 1 ] && sca=(--sca-maps)
say "start: $STAGE stage, $CORES vCPU, $MEMORY GB memory, $JOBS processes, $(free_gb) GB free on /workspace"
# 0. Tools: the Python packages (locked_python), Rust, stego-lab from the packed sources and the detector tools.
# A C compiler and linker for the Rust builds and curl for rustup.
if ! command -v cc > /dev/null || ! command -v curl > /dev/null; then
  setup "$WORK/apt.log" sh -c 'apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y build-essential curl ca-certificates procps' ||
    { [ "$SETUP_LEFT" -gt 0 ] || setup_spent "installing the system packages" "$WORK/apt.log"; say "system packages install failed, see $WORK/apt.log"; exit 2; }
fi
python3 -I -c "import jpeglib, numpy" || { say "Python packages missing"; exit 2; }
LAB=$PACK/stego-core/target/release/stego-lab
COSTS=$PACK/stego-next/target/release/examples/photo_costs
SCA=$PACK/stego-next/target/release/examples/sca_dctr
# Both stages build the same three: stego-lab, which writes the photos, and the two detector tools.
# The built tools stay in the pack folder on the volume, and tools.hash names what they were built
# for: the stage and the sources. A restarted pod (its own disk starts empty, without Rust) reuses
# them while their sources are the same, instead of installing Rust again; a helper pod waits for them.
sources() {
  find stego-next -path stego-next/target -prune -o -type f -print
  find stego-core -path stego-core/target -prune -o -type f -print
}
# The two builds, as run below: their toolchains and arguments are part of what the tools are.
BUILD_LAB='cd stego-core && exec cargo +1.100.1 build --locked --release -p stego-lab'
BUILD_TOOLS='cd stego-next && exec cargo +1.99.1 build --locked --release --example photo_costs --example sca_dctr'
# The identity of the tools: every source file's SHA-256 and path (two trees whose files concatenate to
# the same bytes differ here), the installer and the build commands (AUD-021-BLD001).
tools_hash=$STAGE-$({ sources | LC_ALL=C sort | xargs -d '\n' sha256sum; printf '%s\n' "rustup-init 1.29.3" "$BUILD_LAB" "$BUILD_TOOLS"; } | sha256sum | cut -c1-16)
# The binaries a build made, by SHA-256 and by their paths in the package: a reused tool must still be the
# bytes its build wrote, checked where this package runs it, not where an earlier package had it.
TOOLS_SUMS=$WORK/tools.sha256
tool_paths() { printf '%s\n' "${LAB#"$PACK"/}" "${COSTS#"$PACK"/}" "${SCA#"$PACK"/}"; }
# The tools must run on this pod: built on another image (a newer C library, say), a writer that cannot
# start would be recorded as a failure on every photo. Without arguments each prints its usage.
runs() {
  local output
  output=$("$1" 2>&1) || true
  [[ "$output" == *"usage:"* || "$output" == *"Usage:"* ]]
}
tools_run() { "$LAB" --version | grep -q '^stego-lab ' && runs "$COSTS" && runs "$SCA"; }
tools_kept() {
  [ -s "$TOOLS_SUMS" ] && [ "$(cut -c67- "$TOOLS_SUMS")" = "$(tool_paths)" ] &&
    (cd "$PACK" && sha256sum --quiet -c "$TOOLS_SUMS") > /dev/null 2>&1
}
if [ -n "$SHARD" ] && [ "$INDEX" != 0 ]; then
  # A helper pod: the first pod's tools, photos and census, then this share of the stego only.
  # The first pod takes a share over when its helper never started or went silent; a helper that
  # starts after that leaves it alone.
  [ -f "$MARK-$INDEX.taken" ] && { say "shard $SHARD was taken over by the first pod; nothing to do here, terminate this pod"; exit 0; }
  rm -f "$MARK-$INDEX.failed"
  # A sign of life for the first pod, which stops waiting for this share when it goes stale: while
  # make_stego.py runs, its progress file is fresh; before it runs (setup, waiting to be admitted, taking
  # an earlier tree), only for HELPER_SETUP_MINUTES (120) from this start. A run that stands still, or a
  # setup that never ends, is no sign of life, whatever the shell does (AUD-001-BLD003, AUD-006-BLD002).
  began=$(date +%s)
  (while kill -0 $$ 2> /dev/null; do
    if [ -f "$PROGRESS" ]; then
      [ -n "$(find "$PROGRESS" -mmin +"${PROGRESS_STALE_MINUTES:-5}" 2> /dev/null)" ] || touch "$MARK-$INDEX.alive"
    elif [ $(($(date +%s) - began)) -lt $((${HELPER_SETUP_MINUTES:-120} * 60)) ]; then
      touch "$MARK-$INDEX.alive"
    fi
    sleep "${HEARTBEAT_SECONDS:-300}"
  done) 9>&- 4>&- 3>&- 10>&- &
  # The tools of this stage, built by the first pod from these sources. The markers of another stage or
  # of other sources do not count (tools_hash names both).
  tools_there() {
    [ "$(cat "$WORK/tools.hash" 2> /dev/null)" = "$tools_hash" ] && [ -f "$WORK/tools.ready" ] && tools_kept && tools_run
  }
  # The first pod's admission for this stage and variant list (MARK), these tools and this census: it
  # is published once the first pod has passed its own checks (the sizes of the parts among them) and
  # is about to write. A first pod that stopped there admits no helper, and no paid writing starts.
  admitted() {
    [ -f "$WORK/census.csv" ] && [ "$(cat "$MARK-admitted" 2> /dev/null)" = "$tools_hash $(sha256sum < "$WORK/census.csv" | cut -c1-16)" ]
  }
  wait_minutes=${HELPER_WAIT_MINUTES:-$((${HELPER_WAIT_HOURS:-12} * 60))}
  say "shard $SHARD: waiting for the first pod's tools ($tools_hash), census and admission (at most $wait_minutes minutes)"
  waited=0
  until tools_there && admitted; do
    [ "$waited" -ge "$wait_minutes" ] && {
      missing=""
      tools_there || missing="this stage's tools, "
      [ -f "$WORK/census.csv" ] || missing="${missing}the census, "
      admitted || missing="${missing}the first pod's admission (it has not passed its checks)"
      say "SHARD $SHARD GAVE UP after $wait_minutes minutes without ${missing%, }; nothing was written; see the first pod's log"
      touch "$MARK-$INDEX.failed"
      exit 3
    }
    sleep 60
    waited=$((waited + 1))
  done
  [ -f "$MARK-$INDEX.taken" ] && { say "shard $SHARD was taken over while this pod waited; terminate this pod"; exit 0; }
  # The first pod built the tools on its own image; they must run here too.
  tools_run || {
    say "SHARD $SHARD: THE FIRST POD'S TOOLS DO NOT RUN ON THIS POD (another image?): start this share on the first pod's template; nothing was written"
    touch "$MARK-$INDEX.failed"
    exit 3
  }
  python3 -I source_roster.py --work "$WORK" --photos "$PHOTOS" || exit 2
  # This start of the helper owns the share from here on: its token names the tree it writes into,
  # and an earlier start that is still running stops when it sees another token.
  token=$(date -u +%Y%m%dT%H%M%SZ)-$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')
  previous=$(cat "$MARK-$INDEX.owner" 2> /dev/null)
  write_marker "$MARK-$INDEX.owner" "$token" ||
    { say "SHARD $SHARD: this start could not be recorded in $MARK-$INDEX.owner; nothing was written; rerun this script"; exit 3; }
  SOUT=$SWORK/stage/$(basename "$MARK")-$INDEX.$token
  mkdir -p "$SOUT"
  fence=(--base "$SWORK" --fence "$MARK-$INDEX.taken" --owner "$MARK-$INDEX.owner" --token "$token")
  earlier=$SWORK/stage/$(basename "$MARK")-$INDEX.$previous
  if [ -n "$previous" ] && [ -f "$earlier/owner.json" ]; then
    say "shard $SHARD: taking what an earlier start of this helper finished"
    python3 -I import_share.py --stage "$earlier" --work "$SOUT" --shard "$SHARD" --variants "$VARIANTS" --token "$previous"
    imported=$?
    [ "$imported" = 0 ] || [ "$imported" = 4 ] ||
      { say "SHARD $SHARD: taking the earlier start's results failed: see the lines above"; touch "$MARK-$INDEX.failed"; exit 3; }
  fi
  stego
  status=$?
  # A share taken over meanwhile belongs to the first pod: this pod marks nothing.
  [ -f "$MARK-$INDEX.taken" ] && { say "shard $SHARD was taken over by the first pod; nothing marked here, terminate this pod"; exit 0; }
  [ "$status" = 5 ] && { say "shard $SHARD belongs to a later start of this helper; terminate this pod"; exit 0; }
  if [ "$status" = 0 ]; then
    # The token tells the first pod which tree to take.
    write_marker "$MARK-$INDEX.done" "$token" || {
      say "SHARD $SHARD IS WRITTEN BUT NOT REPORTED: $MARK-$INDEX.done could not be written, so the first pod still waits; rerun this script, which keeps what is written"
      exit 3
    }
    say "shard $SHARD done; this pod can be terminated (its results are on the volume, where the first pod takes them)"
    exit 0
  fi
  touch "$MARK-$INDEX.failed"
  exit 3
fi
# A first pod's new start admits no helper by an earlier start's marker: the admission is published
# again below, once this start has passed its own checks.
[ -n "$SHARD" ] && rm -f "$MARK-admitted"
if [ "$(cat "$WORK/tools.hash" 2> /dev/null)" = "$tools_hash" ] && tools_kept && tools_run; then
  say "tools: built by an earlier run from the same sources, reused"
else
  [ -s "$TOOLS_SUMS" ] && ! tools_kept && say "tools: the binaries an earlier build recorded are not this package's, or one changed; building again"
  rm -f "$WORK/tools.hash" "$WORK/tools.ready" "$TOOLS_SUMS"
  # rustup, not a system cargo: each build names its pinned toolchain, 1.99.1 for the detector tools and
  # 1.100.1 for stego-lab, and both are installed explicitly rather than on first use. A slow or broken connection: three tries, each with a time limit, all within the setup time
  # of this run (watch.sh, setup), as the two builds below are.
  rust=0
  for attempt in 1 2 3; do
    if ! command -v rustup > /dev/null && [ ! -x "$HOME/.cargo/bin/rustup" ]; then
      # The installer is the published rustup-init 1.29.3 for x86-64 Linux, run only when it has the
      # SHA-256 pinned here (the value of its .sha256 file at static.rust-lang.org, 18 December 2026),
      # not a script fetched and piped to a shell (AUD-020-BLD006).
      setup "$WORK/rustup.log" timeout 1200 sh -c 'set -e
        dir=$(mktemp -d)
        curl -sSf --retry 5 -o "$dir/rustup-init" https://static.rust-lang.org/rustup/archive/1.29.3/x86_64-unknown-linux-gnu/rustup-init
        echo "b1c8cb14e30889e7e2999e6b69e62d9e9b9ffc0f4df8180564d306d9680e6c55  $dir/rustup-init" | sha256sum -c -
        chmod 700 "$dir/rustup-init"
        "$dir/rustup-init" -y --profile minimal --default-toolchain none
        rm -rf "$dir"'
    fi
    [ -f "$HOME/.cargo/env" ] && source "$HOME/.cargo/env"
    command -v rustup > /dev/null && setup "$WORK/rustup.log" timeout 3600 rustup toolchain install 1.99.1 --profile minimal && { rust=1; break; }
    [ "$SETUP_LEFT" -gt 0 ] || setup_spent "installing Rust" "$WORK/rustup.log"
    say "Rust 1.99.1 install failed or timed out (attempt $attempt of 3), see $WORK/rustup.log"
    # The pause between tries is setup time too; when the time is spent by its end, there is no further try.
    setup "$WORK/rustup.log" sleep 60
    [ "$SETUP_LEFT" -gt 0 ] || setup_spent "installing Rust" "$WORK/rustup.log"
  done
  [ "$rust" = 1 ] || { say "RUST INSTALL FAILED, see $WORK/rustup.log; rerun this script"; exit 2; }
  setup "$WORK/rustup-core.log" timeout 3600 rustup toolchain install 1.100.1 --profile minimal ||
    { say "Rust 1.100.1 install failed, see $WORK/rustup-core.log; rerun this script"; exit 2; }
  setup "$WORK/build-lab.log" sh -c "$BUILD_LAB" ||
    { say "stego-lab build failed, see $WORK/build-lab.log"; exit 2; }
  setup "$WORK/build-costs.log" sh -c "$BUILD_TOOLS" ||
    { say "detector tools build failed, see $WORK/build-costs.log"; exit 2; }
  tools_run || { say "THE BUILT TOOLS DO NOT RUN ON THIS POD: see $WORK/build-lab.log and $WORK/build-costs.log"; exit 2; }
  (cd "$PACK" && tool_paths | xargs -d '\n' sha256sum) > "$TOOLS_SUMS.part" && mv "$TOOLS_SUMS.part" "$TOOLS_SUMS" ||
    { say "the built tools could not be hashed"; exit 2; }
  write_marker "$WORK/tools.hash" "$tools_hash" || { say "the built tools could not be recorded in $WORK/tools.hash"; exit 2; }
fi
say "tools: $("$LAB" --version)"
touch "$WORK/tools.ready" || { say "the tools could not be marked ready in $WORK"; exit 2; }
say "tools ready"

# 1. Photos: the public datasets, IMAGINE cameras, Wikimedia and Flickr camera originals in one list.
#    The Flickr originals held locally are copied to $PHOTOS beforehand (RUNPOD.md, step 5);
#    fetch_photos.py only checks them. A host may fail for a while: three passes (a pass keeps the
#    files already checked). Before the census exists, more than 1 % missing stops here, because the
#    census would leave them out for good; ALLOW_PARTIAL=1 goes on anyway. The report gives the reason
#    of every failure (gone at the source, not the original, an original not uploaded, ...).
python3 -I source_roster.py --work "$WORK" --output "$WORK/photos-all.jsonl" || exit 2
fetched=0
for pass in 1 2 3; do
  rm -f "$PHOTOS/fetch-report.json" || exit 2
  # Proof of work (watch.sh, supervised): a photo fetched. Each pass has a time limit of its own.
  supervised "$WORK/fetch.log" "$WORK/progress/fetch.json" "${FETCH_IDLE_MINUTES:-45}" "$((${FETCH_HOURS:-24} * 60))" \
    python3 -I fetch_photos.py "$WORK/photos-all.jsonl" --dest "$PHOTOS" && { fetched=1; break; }
  # Failures that another pass cannot change (gone, refused, not the original, not uploaded): no
  # further pass when every failure is one of them.
  python3 -I -c 'import json, sys
with open(sys.argv[1]) as stream:
    failures = json.load(stream)["failures"]
sys.exit(0 if failures and all(f.get("reason", "error") != "error" for f in failures) else 1)' \
    "$PHOTOS/fetch-report.json" 2> /dev/null && { say "photos: every failure is permanent, no further pass"; break; }
  [ "$pass" -lt 3 ] && { say "photos: some downloads failed, trying them again in ${PHOTO_RETRY_MINUTES:-5} minutes"; sleep $((${PHOTO_RETRY_MINUTES:-5} * 60)); }
done
if [ "$fetched" != 1 ]; then
  total=$(wc -l < "$WORK/photos-all.jsonl")
  failed=$(python3 -I -c 'import hashlib, json, sys
report = json.load(open(sys.argv[1]))
roster = hashlib.sha256(open(sys.argv[2], "rb").read()).hexdigest()
assert report["roster_sha256"] == roster and report["photos"] == int(sys.argv[3])
assert sum(report["status"].values()) == report["photos"]
print(len(report["failures"]))' "$PHOTOS/fetch-report.json" "$WORK/photos-all.jsonl" "$total" 2> /dev/null)
  failed=${failed:-$total}
  reasons=$(python3 -I -c 'import json, sys
with open(sys.argv[1]) as stream:
    reasons = json.load(stream).get("failure_reasons", {})
print(", ".join(f"{reason} {count}" for reason, count in sorted(reasons.items())))' "$PHOTOS/fetch-report.json" 2> /dev/null)
  # Why the stage goes on: at most 1 % is missing, the census exists already, or ALLOW_PARTIAL=1.
  if [ $((failed * 100)) -le "$total" ]; then
    because="at most 1 % is missing"
  elif [ -f "$WORK/census.csv" ]; then
    because="more than 1 % is missing, but the census exists already and stays as it is"
  elif [ "${ALLOW_PARTIAL:-0}" = 1 ]; then
    because="more than 1 % is missing, accepted with ALLOW_PARTIAL=1"
  else
    say "PHOTO DOWNLOAD INCOMPLETE: $failed of $total failed (${reasons:-reasons unknown}), see $PHOTOS/fetch-report.json; rerun later, or with ALLOW_PARTIAL=1 to go on without them"
    exit 2
  fi
  say "photos: $failed of $total could not be downloaded (${reasons:-reasons unknown}), going on without them: $because (see $PHOTOS/fetch-report.json)"
fi
python3 -I source_roster.py --work "$WORK" --photos "$PHOTOS" --create-receipt || exit 2
# 2. Census and split, once: a rerun keeps it, so that late downloads cannot move a photo between
#    training and test or change which photos a capped variant uses. Delete census.csv to redo it.
census_recipe() {
  { sha256sum exposed.json census.py scenes.py base.py fetch_photos.py camera-identities.tsv "$WORK/scenes.json" "$WORK/photos-used.jsonl" \
      "$WORK/photo-digests.json" "$WORK/photos-all.jsonl" &&
    python3 -I -c 'import json,sys; sys.path.append("."); from base import partition_settings; print(json.dumps(partition_settings(), sort_keys=True))'; } |
    sha256sum | cut -d' ' -f1
}
if [ ! -f "$WORK/census.csv" ]; then
  # Scene twins first (protocol, section 5.2): perceptual hashes of every photo; the census quarantines
  # every group of near-identical photos that would fall into different parts, or onto different
  # devices of the training part.
  if ! python3 -I -c 'import json,sys; sys.path.append("."); from scenes import HASH_VERSION, SCENE_DISTANCE; from seal import digest_of; cached=json.load(open(sys.argv[1])); sys.exit((cached.get("version"), cached.get("distance"), cached.get("corpus_sha256")) != (HASH_VERSION, SCENE_DISTANCE, digest_of(sys.argv[2])))' "$WORK/scenes.json" "$WORK/photo-digests.json" 2>/dev/null; then
    supervised "$WORK/scenes.log" "$WORK/progress/scenes.json" "${IDLE_MINUTES:-60}" "$((${SCENES_HOURS:-12} * 60))" \
      python3 -I scenes.py --list "$WORK/photos-used.jsonl" --photos "$PHOTOS" --out "$WORK/scenes.json" \
      --photo-digests "$WORK/photo-digests.json" --jobs "$JOBS" || { say "scene hashes failed or stopped, see $WORK/scenes.log; rerun this script"; exit 4; }
  fi
  # exposed.json: test photos a detector has seen before leave the test (protocol, section 5.2). The
  # census records which list it applied (census.exposed).
  python3 -I census.py --list "$WORK/photos-used.jsonl" --photos "$PHOTOS" --scenes "$WORK/scenes.json" \
    --exposed exposed.json --photo-digests "$WORK/photo-digests.json" --source-list "$WORK/photos-all.jsonl" \
    --out "$WORK/census.csv" > "$WORK/census.log" 2>&1 && rm -f "$WORK/wide-scenes.csv" &&
    census_recipe > "$WORK/census.exposed" || { rm -f "$WORK/census.csv"; say "census failed, see $WORK/census.log"; exit 2; }
  say "census: $(tail -1 "$WORK/census.log")"
fi
[ -f "$WORK/census.csv" ] || { say "no census"; exit 2; }
# A census made with another exclusion list, or none, is not this pack's: it is never used in silence.
[ "$(cat "$WORK/census.exposed" 2> /dev/null)" = "$(census_recipe)" ] || {
  say "THE CENSUS DOES NOT MATCH THIS PACK'S EXCLUSION LIST AND CENSUS RULES: the census is made once, so stop here; remove $WORK/census.csv and everything built on it only by a recorded decision"
  exit 2
}
# The partition settings the census was cut with (its recipe binds them): every training run and the
# seal compare theirs with these (AUD-020-FUN008).
python3 -I -c 'import json,sys; sys.path.append("."); from base import partition_settings; print(json.dumps(partition_settings(), sort_keys=True))' \
  > "$WORK/census-partition.json.part" && mv "$WORK/census-partition.json.part" "$WORK/census-partition.json" ||
  { say "the census's partition settings could not be recorded"; exit 2; }
# The sizes of the parts (protocol 3.4, section 9.2). The admission is decided at 1 % false alarms,
# which needs half B to hold at least 1,000 clean photos and 30 device groups: the screening only
# warns (the shortfall shows a day early); the main stage stops here, before any stego, unless
# ALLOW_SMALL_B=1 (every admission conclusion is then "inconclusive").
python3 -I parts.py "$WORK/census.csv" > "$WORK/parts.log" 2>&1
parts=$?
say "parts: $(head -1 "$WORK/parts.log")"
if [ "$parts" != 0 ] && [ "$parts" != 3 ]; then
  say "the parts check failed, see $WORK/parts.log"
  exit 2
fi
# STOP_AFTER_CENSUS=1: the stage stops here, after the census and the parts check and before any stego, so
# that the census is checked before anything is built on it (RUN.md, section 4; protocol, section 5.2): the
# exclusions by reason, the scene groups (a sample, and every group wider than the hash distance, listed
# whole in wide-scenes.csv, the largest twenty also in the log) and the sizes of the parts. Started again without it, the stage goes on with
# the same census (AUD-020-DOC008).
if [ "${STOP_AFTER_CENSUS:-0}" = 1 ]; then
  summary=$(python3 -I -c 'import collections, csv, json, os, sys
with open(sys.argv[1], newline="") as stream:
    rows = list(csv.DictReader(stream))
excluded = collections.Counter(r.get("reason") or "no reason" for r in rows if r.get("split") == "excluded")
print(f"census: {len(rows)} photos, {sum(excluded.values())} excluded, by reason: "
      + (", ".join(f"{reason} {n}" for reason, n in sorted(excluded.items())) or "none"))
with open(sys.argv[2]) as stream:
    scenes = json.load(stream)
groups, diameters, wide = scenes.get("groups") or [], scenes.get("diameters") or [], scenes.get("wide") or []
distance = scenes.get("distance")
wide = sorted(wide, key=lambda i: (-len(groups[i]), i))
with open(sys.argv[3] + ".part", "w", newline="") as stream:
    table = csv.writer(stream)
    table.writerow(["group", "photos", "diameter_bits", "path"])
    table.writerows([i, len(groups[i]), diameters[i], path] for i in wide for path in groups[i])
os.replace(sys.argv[3] + ".part", sys.argv[3])
print(f"scene groups: {len(groups)}; wider than the hash distance {distance}: {len(wide)}, every one in {sys.argv[3]}")
for i in wide[:20]:
    print(f"  wide scene group {i}: {len(groups[i])} photos, diameter {diameters[i]} bits")
if len(wide) > 20:
    print(f"  and {len(wide) - 20} more, in {sys.argv[3]} only")' \
    "$WORK/census.csv" "$WORK/scenes.json" "$WORK/wide-scenes.csv" 2> "$WORK/census-check.log") || {
    say "THE CENSUS COULD NOT BE SUMMED UP FOR THE CHECK (from $WORK/census.csv and $WORK/scenes.json): $(tail -1 "$WORK/census-check.log"); rerun this script"
    exit 2
  }
  while IFS= read -r line; do say "$line"; done <<< "$summary"
  [ "$parts" != 3 ] || say "$(tail -1 "$WORK/parts.log")"
  say "STOPPED AFTER THE CENSUS (STOP_AFTER_CENSUS=1), before any stego: check the exclusions by reason in $WORK/census.csv, a sample of the scene groups in $WORK/scenes.json and every wide group in $WORK/wide-scenes.csv, and the parts in $WORK/parts.log; then start this stage again without STOP_AFTER_CENSUS"
  exit 0
fi
if [ "$parts" = 3 ]; then
  if [ "$STAGE" = main ] && [ "${ALLOW_SMALL_B:-0}" != 1 ]; then
    say "$(tail -1 "$WORK/parts.log"); decide as RUNPOD.md says, then rerun, with ALLOW_SMALL_B=1 to go on"
    exit 2
  fi
  say "WARNING: $(tail -1 "$WORK/parts.log")"
fi
# From here on the stage writes on the census: development must still be open (AUD-020-FUN018).
development_open "the stego" || exit 2
if [ "$STAGE" = main ]; then
  cp variants.json families.json "$WORK/" || { say "cannot copy the registered main manifests"; exit 2; }
  if [ -d requests ]; then
    # The development records that the package lists, and no other (watch.sh, optional; AUD-020-BLD001).
    for request in requests/*.json; do optional "$request" || :; done
    mkdir -p "$WORK/requests" && cp requests/*.json "$WORK/requests/" ||
      { say "cannot copy the development records of the added rungs"; exit 2; }
  fi
fi

# 3. Stego, written by stego-lab (make_stego.py); the first variants (the training curriculum's starts) first.
# The census the stego was written for: a later run with another census would mix photo sets.
census_hash=$(sha256sum < "$WORK/census.csv" | cut -c1-16)
if [ -f "$SWORK/census.used" ] && [ "$(cat "$SWORK/census.used")" != "$census_hash" ]; then
  say "CENSUS CHANGED since the stego of this work began ($(cat "$SWORK/census.used"), now $census_hash): restore the old census.csv, or start a new work folder"
  exit 2
fi
write_marker "$SWORK/census.used" "$census_hash" || { say "the census could not be recorded in $SWORK/census.used"; exit 2; }
# The helper pods are admitted from here: this stage's tools are built, the parts check has passed (or
# ALLOW_SMALL_B was chosen) and the census is the one this work began with.
if [ -n "$SHARD" ]; then
  write_marker "$MARK-admitted" "$tools_hash $census_hash" ||
    { say "THE HELPER PODS COULD NOT BE ADMITTED: $MARK-admitted could not be written; rerun this script"; exit 3; }
  say "helper pods admitted (tools $tools_hash, census $census_hash)"
fi
say "stego: $(free_gb) GB free"
stego || exit 3
if [ -n "$SHARD" ]; then
  # Each other share: wait while its helper is alive. A helper that has not started within
  # START_GRACE_MINUTES (60) after this pod's own share, that gave no sign of life for
  # HELPER_SILENT_MINUTES (30: its script stopped, or its make_stego.py stood still), or that
  # failed, has its share done here instead (make_stego.py resumes from that share's log).
  say "waiting for the other shares"
  for i in $(seq 1 $((COUNT - 1))); do
    waited=0
    until [ -f "$MARK-$i.done" ] && [ ! -e "$MARK-$i.recovering" ]; do
      reason=
      [ ! -f "$MARK-$i.recovering" ] || reason="its local recovery was interrupted"
      [ -f "$MARK-$i.failed" ] && reason="it failed"
      [ -n "$(find "$MARK-$i.alive" -mmin +"${HELPER_SILENT_MINUTES:-30}" 2> /dev/null)" ] && reason="no sign of life for ${HELPER_SILENT_MINUTES:-30} minutes"
      [ ! -f "$MARK-$i.alive" ] && [ "$waited" -ge "${START_GRACE_MINUTES:-60}" ] &&
        reason="its pod did not start within ${START_GRACE_MINUTES:-60} minutes"
      # However alive it looks, a share has SHARD_WAIT_HOURS (24) from here (AUD-006-BLD002).
      [ "$waited" -ge $((${SHARD_WAIT_HOURS:-24} * 60)) ] && reason="not done after ${SHARD_WAIT_HOURS:-24} hours of waiting"
      state "waiting for shard $i/$COUNT (minute $waited of at most $((${SHARD_WAIT_HOURS:-24} * 60)))" \
        "$(($(date +%s) + (${SHARD_WAIT_HOURS:-24} * 60 - waited) * 60))"
      if [ -n "$reason" ]; then
        say "shard $i/$COUNT: $reason; this pod does that share now"
        state "recovering shard $i"
        # An interrupted helper may still be appending after the fence. Keep its private tree and
        # rerun the shard from the coordinator's own committed records.
        touch "$MARK-$i.recovering" "$MARK-$i.taken" || exit 3
        rm -f "$MARK-$i.done" "$MARK-$i.failed" || exit 3
        shard=(--shard "$i/$COUNT")
        if stego; then
          touch "$MARK-$i.done" && rm -f "$MARK-$i.recovering" || exit 3
        else
          say "SHARD $i/$COUNT FAILED here too: see the lines above, then rerun this script"
          exit 3
        fi
        break
      fi
      sleep 60
      waited=$((waited + 1))
    done
    # A helper that finished on its own named its tree in the marker: it is taken whole. A share this
    # pod took over was taken before the fence and finished here.
    if [ ! -f "$MARK-$i.taken" ]; then
      take_share "$i" "$(cat "$MARK-$i.done")"
      imported=$?
      if [ "$imported" = 4 ]; then
        say "shard $i/$COUNT is missing result files; recomputing incomplete cases"
        touch "$MARK-$i.recovering" "$MARK-$i.taken" || exit 3
        rm -f "$MARK-$i.done" || exit 3
        shard=(--shard "$i/$COUNT")
        stego && touch "$MARK-$i.done" && rm -f "$MARK-$i.recovering" || exit 3
      elif [ "$imported" != 0 ]; then
        exit 3
      fi
    fi
  done
  state "merging completed shards"
  shard=(--shard "$SHARD")
  python3 -I merge_shards.py --work "$SWORK" || { say "MERGING THE SHARES FAILED: see the lines above"; exit 3; }
  # The helpers' own trees hold only what was not taken: records without their files, and whatever a
  # fenced helper wrote afterwards.
  # Retain imported shard evidence until the archive has been verified.
fi
# The joint log against the frozen plan, one pod's or the union of the shares, before any features
# (AUD-017-FUN001). It reads the log only, in seconds. Planned jobs without a record (a share that
# finished without them) are written here once, by one run over the whole plan that resumes from the
# joint log; a record outside the plan, or a job still missing after that, stops the stage.
plan_check() {
  python3 -I make_stego.py --check-plan --census "$WORK/census.csv" --variants "$VARIANTS" --work "$SWORK"
}
plan_check
plan=$?
if [ "$plan" = 7 ] && [ -n "$SHARD" ]; then
  say "the joint log lacks planned jobs: this pod writes them"
  shard=()
  stego || exit 3
  python3 -I merge_shards.py --work "$SWORK" || { say "MERGING THE SHARES FAILED: see the lines above"; exit 3; }
  plan_check
  plan=$?
fi
case $plan in
  0) ;;
  8) say "THE WRITTEN JOBS DO NOT MATCH THE PLAN: records outside the plan (see the lines above); keep this log and start a new work folder"; exit 3 ;;
  *) say "THE WRITTEN JOBS DO NOT MATCH THE PLAN (exit $plan): see the lines above; rerun this script"; exit 3 ;;
esac
say "stego: $(python3 -I -c 'import collections, sys; sys.path.append("."); from logs import read_jsonl
print(collections.Counter(r.get("status") for r in read_jsonl(sys.argv[1])))' "$SWORK/stego.jsonl")"

if [ "$STAGE" = screen ]; then
  # Screening: DCTR features per photo (a rerun adds only what is missing), then the assessment.
  python3 -I -c "import sealwatch" || { say "sealwatch missing, see $WORK/python-env.log"; exit 2; }
  # One BLAS thread per process: JOBS processes with a pool of the host's threads each crawl.
  export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
  development_open "the screening features and assessment" || exit 2
  say "screen features: $(free_gb) GB free"
  ok=0
  # The second run accepts up to 0.5 % of photos failing for good (a damaged file, say), with half the
  # processes in case a worker ran out of memory.
  tolerate=() jobs=$JOBS
  for attempt in 1 2; do
    supervised "$WORK/screen.log" "$WORK/progress/screen-features.json" "${IDLE_MINUTES:-60}" "$((${FEATURES_HOURS:-48} * 60))" \
      python3 -I screen.py features --census "$WORK/census.csv" --variants "$VARIANTS" --photos "$PHOTOS" \
      --work "$SWORK" --jobs "$jobs" "${tolerate[@]}" && { ok=1; break; }
    tolerate=(--max-failed-share 0.005) jobs=$(((JOBS + 1) / 2))
  done
  [ "$ok" = 1 ] || { say "SCREEN FEATURES INCOMPLETE: see $WORK/screen.log; rerun this script"; exit 4; }
  # SCREEN_MIN_PHOTOS: training and assessment photos an ensemble needs (20; lower only on a rehearsal).
  # An ensemble is the unit here, and one may train for hours: ENSEMBLE_IDLE_MINUTES (240).
  supervised "$WORK/screen.log" "$WORK/progress/screen-assess.json" "${ENSEMBLE_IDLE_MINUTES:-240}" "$((${ASSESS_HOURS:-48} * 60))" \
    python3 -I screen.py assess --census "$WORK/census.csv" --variants "$VARIANTS" --work "$SWORK" --photos "$PHOTOS" \
    --jobs "$JOBS" --min-photos "${SCREEN_MIN_PHOTOS:-20}" ||
    { say "SCREEN ASSESSMENT FAILED: see $WORK/screen.log (summary.partial.md has what was done)"; exit 4; }
  # After the network ranking (screen_gpu.sh), a rerun of this stage (the J-MiPOD follow-up) keeps it.
  # The network ranking counts only with its pilot (watch.sh, cnn_complete); a ranking without one is the
  # trace of a stopped network screening, which screen_gpu.sh makes again (AUD-004-BLD006).
  if [ -f "$SWORK/cnn/cnn_ranking.json" ] && ! cnn_complete "$SWORK/cnn"; then
    say "THE NETWORK RANKING IS INCOMPLETE ($SWORK/cnn has no whole pilot.json): run screen_gpu.sh again, then this script"
    exit 4
  fi
  if [ -f "$SWORK/cnn/cnn_ranking.json" ]; then
    export SCREEN_CNN=1
    python3 -I screen.py rerank --census "$WORK/census.csv" --variants "$VARIANTS" --work "$SWORK" \
      --cnn-ranking "$SWORK/cnn/cnn_ranking.json" >> "$WORK/screen.log" 2>&1 ||
      { say "SCREEN RANKING FAILED: see $WORK/screen.log"; exit 4; }
  fi
  # Every screening photo now has its features and the summary is written. The change lists stay on the
  # volume; the archive names their hashes (pod-logs/changes.sha256), and CHANGES=1 packs them too.
  SCREEN_CNN=${SCREEN_CNN:-0} bash pack_results.sh screen || { say "RESULTS NOT PACKED: see the line above; the files stay on the volume, rerun this script"; exit 4; }
  say "screening done: $SWORK/screen/summary.md ($(free_gb) GB free); download /workspace/results-screen.tar (fetch_results.sh IP PORT screen), then stop this pod"
  exit 0
fi

# 4. Windows. 7. Targeted tests (CPU; they share the report code of evaluate.py, which needs torch).
# A photo that fails is recorded in errors.jsonl and retried by a second run.
development_open "the windows" || exit 2
say "windows: $(free_gb) GB free"
ok=0
# The second run accepts up to 0.5 % of photos failing for good (a damaged file, say): they get no
# windows and are left out of the test, which the log says.
tolerate=()
for attempt in 1 2; do
  supervised "$WORK/windows.log" "$WORK/progress/windows.json" "${IDLE_MINUTES:-60}" "$((${WINDOWS_HOURS:-48} * 60))" \
    python3 -I windows.py --census "$WORK/census.csv" --work "$WORK" --photos "$PHOTOS" --costs-tool "$COSTS" \
    --jobs "$JOBS" "${sca[@]}" "${tolerate[@]}" && { ok=1; break; }
  tolerate=(--max-failed-share 0.005)
done
[ "$ok" = 1 ] || { say "WINDOWS INCOMPLETE: see $WORK/windows/errors.jsonl; rerun this script"; exit 4; }
# 5. Judges D and E (protocol 3.4, 8.1): DCTR and SCA-DCTR ensembles per finalist and rung, trained on
#    the training windows and scored on the full grid of halves A and B (dctr_judge.py; the GPU pod
#    scores judges B and C). sealwatch needs torch; the CPU build. DCTR_JUDGES=0 skips this step.
#    D/E train on the first DCTR_TRAIN_PHOTOS entries in the common list. The default is 10,000.
# That number belongs to the work folder: the first start records it (dctr/train-photos), a later start
# without DCTR_TRAIN_PHOTOS uses the recorded one, and a start that asks for another number stops,
# because the step markers below name only the rungs and would pass the steps as done (AUD-001-BLD002;
# gpu_stage.sh reads score.done the same way, so the markers keep their form). With
# ALLOW_DCTR_TRAIN_CHANGE=1 the new number is taken and every family's features, ensembles and scores
# are made again. A work folder with finished steps and no record (an earlier pack's) is treated as a
# folder of another number. Prints the number; returns 1, printing nothing, when the start must stop:
# also when a marker cannot be removed or the number cannot be recorded. The markers go first and the
# record last, so that a failure in between leaves the earlier number beside open steps, never the new
# number beside a marker of the old one.
dctr_train_photos() {
  local record=$WORK/dctr/train-photos asked=${DCTR_TRAIN_PHOTOS:-} known= marker
  # The protocol's two sizes only, outside a rehearsal marked by partition overrides (AUD-021-FUN012).
  case "${asked:-10000}" in
    5000 | 10000) ;;
    *) if ! env | grep -q '^REHEARSAL_\(VAL\|TRAIN\|ASSESS\|TEST\)_'; then
         say "JUDGES D AND E: DCTR_TRAIN_PHOTOS must be 5000 or 10000, not ${asked}" >&2
         return 1
       fi ;;
  esac
  [ -f "$record" ] && known=$(cat "$record")
  if [ -z "$known" ] && ls "$WORK"/dctr/*/*.done > /dev/null 2>&1; then known="not recorded"; fi
  if [ -z "$known" ]; then
    known=${asked:-10000}
  elif [ "$known" = "not recorded" ] || { [ -n "$asked" ] && [ "$asked" != "$known" ]; }; then
    if [ "${ALLOW_DCTR_TRAIN_CHANGE:-0}" != 1 ]; then
      say "JUDGES D AND E: the training photos of this work folder are $known and this start asks for ${asked:-10000}: start with the same number (or without DCTR_TRAIN_PHOTOS), or add ALLOW_DCTR_TRAIN_CHANGE=1 to make their features, ensembles and scores again" >&2
      return 1
    fi
    say "judges D and E: training photos $known before, ${asked:-10000} now; features, ensembles and scores are made again (ALLOW_DCTR_TRAIN_CHANGE=1)" >&2
    for marker in "$WORK"/dctr/*/features.done "$WORK"/dctr/*/train.done "$WORK"/dctr/*/score.done; do
      [ -e "$marker" ] || continue
      rm -f "$marker" 2> /dev/null
      [ ! -e "$marker" ] ||
        { say "JUDGES D AND E: the marker $marker could not be removed; nothing is done on the new number" >&2; return 1; }
    done
    known=${asked:-10000}
  fi
  mkdir -p "$WORK/dctr" 2> /dev/null && echo "$known" 2> /dev/null > "$record.part" && mv "$record.part" "$record" 2> /dev/null &&
    [ "$(cat "$record" 2> /dev/null)" = "$known" ] ||
    { say "JUDGES D AND E: the number of training photos could not be recorded in $record" >&2; return 1; }
  echo "$known"
}
if [ "${DCTR_JUDGES:-1}" = 1 ]; then
  development_open "judges D and E" || exit 2
  DCTR_N=$(dctr_train_photos) || exit 2
  python3 -I -c "import sealwatch" || { say "sealwatch missing, see $WORK/python-env.log"; exit 2; }
  export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
  for f in $(python3 -I -c "import json,sys;print(' '.join(f['name'] for f in json.load(open(sys.argv[1]))))" "$WORK/families.json"); do
    # A step is done for the family's rungs at that time: the bracket's added rungs rerun it (each
    # step resumes and adds only what is missing).
    rungs=$(python3 -I -c "import json,sys;print(','.join({x['name']:x for x in json.load(open(sys.argv[1]))}[sys.argv[2]]['rungs']))" "$WORK/families.json" "$f")
    for step in features train score; do
      say "judges D and E, $f: $step"
      # The unit is a photo, but an ensemble for training: DE_TRAIN_IDLE_MINUTES (720), one may take hours.
      idle=${IDLE_MINUTES:-60}
      [ "$step" = train ] && idle=${DE_TRAIN_IDLE_MINUTES:-720}
      supervised "$WORK/dctr.log" "$WORK/progress/dctr-$step.json" "$idle" "$((${DE_STEP_HOURS:-96} * 60))" \
        python3 -I dctr_judge.py "$step" --work "$WORK" --photos "$PHOTOS" --census "$WORK/census.csv" --family "$f" \
        --lab "$LAB" --sca-tool "$SCA" --jobs "$JOBS" --train-photos "$DCTR_N" \
        --max-failed-share 0.005 ||
        { say "JUDGES D AND E FAILED at $f $step: see $WORK/dctr.log; rerun this script"; exit 4; }
      write_marker "$WORK/dctr/$f/$step.done" "$rungs" ||
        { say "JUDGES D AND E: $f $step ended but could not be recorded in $WORK/dctr/$f; rerun this script"; exit 4; }
    done
  done
fi
python3 -I -c "import torch, timm" || exit 2
development_open "the targeted tests" || exit 2
ok=0
for attempt in 1 2; do
  supervised "$WORK/targeted.log" "$WORK/progress/targeted.json" "${IDLE_MINUTES:-60}" "$((${TARGETED_HOURS:-48} * 60))" \
    python3 -I targeted.py --work "$WORK" --photos "$PHOTOS" --census "$WORK/census.csv" --jobs "$JOBS" && { ok=1; break; }
done
[ "$ok" = 1 ] || say "TARGETED TESTS INCOMPLETE: see $WORK/targeted.log and targeted/errors.jsonl (training does not need them)"
# 6. The control experiment's data (protocol 3.5, section 10; control.py): BOSSbase and BOWS2 downloaded
#    and checked against their sizes, resized to 256 x 256, compressed at qualities 75 and 95, J-UNIWARD
#    of conseal at 0.4, then DCTR and GFR with their ensembles. The GPU stage trains the two networks on
#    it. The first pod only; CONTROL=0 skips it. Each step resumes; a hang is cut by its time limit.
CONTROL_DIR=${CONTROL_DIR:-"$VOLUME/control"}
if [ "${CONTROL:-0}" = 1 ] && { [ -z "$SHARD" ] || [ "$INDEX" = 0 ]; }; then
  python3 -I -c "import torch, sealwatch, conseal, scipy" || { say "control experiment: Python packages missing, see $WORK/python-env.log"; exit 2; }
  development_open "the control experiment's data" || exit 2
  mkdir -p "$CONTROL_DIR"
  for step in fetch prepare features; do
    # prepare returns at once when its arrays and tables are
    # complete and repairs an index without tables (AUD-004-BLD004); features skips what its own version
    # made and redoes what an earlier pack computed otherwise (control.py, FEATURES).
    # fetch validates even cached archives against their receipts on every invocation.
    say "control experiment: $step"
    supervised "$WORK/control.log" "$WORK/progress/control-$step.json" "${CONTROL_IDLE_MINUTES:-120}" "$((${CONTROL_HOURS:-12} * 60))" \
      python3 -I control.py "$step" --data "$CONTROL_DIR" --jobs "$JOBS" &&
      touch "$CONTROL_DIR/$step.done" ||
      { say "CONTROL EXPERIMENT $step FAILED or timed out: see $WORK/control.log; rerun this script (it resumes)"; exit 4; }
  done
fi
say "CPU stage done ($(free_gb) GB free); stop this pod and start the GPU pod with the same volume"
