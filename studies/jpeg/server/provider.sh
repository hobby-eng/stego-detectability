# Sourced by run_stage.sh and the four stage scripts: the cloud this machine runs on, how it stops
# itself, and its cores and memory. RunPod (a pod beside a network volume) and Vast.ai (an instance with
# its own disk) are both supported; the code of either is kept.
#   PROVIDER: runpod, vast or none; unset, it is seen from the variables each provider sets
#   (RunPod: RUNPOD_POD_ID; Vast: CONTAINER_ID and CONTAINER_API_KEY).
# A stage started from an ssh session may lack the container's variables (Vast does not pass them to
# ssh): they are read from the environment of the container's first process, these three names only.
if [ -r /proc/1/environ ]; then
  while IFS='=' read -r -d '' name value; do
    case $name in RUNPOD_POD_ID | CONTAINER_ID | CONTAINER_API_KEY) [ -n "${!name:-}" ] || export "$name=$value" ;; esac
  done < /proc/1/environ
fi
provider() {
  case ${PROVIDER:-} in
    runpod | vast | none) echo "$PROVIDER" ;;
    *)
      if [ -n "${RUNPOD_POD_ID:-}" ]; then
        echo runpod
      elif [ -n "${CONTAINER_ID:-}${CONTAINER_API_KEY:-}" ]; then
        echo vast
      else
        echo none
      fi
      ;;
  esac
}

# Managed jobs and remote copies are disabled until an enforceable whole-lifetime budget exists.
require_local_stage() {
  if [ "${1:-$(provider)}" != none ] || [ -n "${RUNPOD_POD_ID:-}${CONTAINER_ID:-}${CONTAINER_API_KEY:-}" ]; then
    echo "Managed execution is on hold. The deployment has no enforced compute, storage and transfer budget." >&2
    return 2
  fi
}
# machine_id: this pod's or instance's ID, empty without a provider.
machine_id() {
  case $(provider) in
    runpod) echo "${RUNPOD_POD_ID:-}" ;;
    vast) echo "${CONTAINER_ID:-}" ;;
  esac
}

# console: where a machine is stopped by hand.
console() {
  case $(provider) in
    vast) echo "the Vast.ai console (cloud.vast.ai/instances)" ;;
    *) echo "the RunPod console" ;;
  esac
}

# stop_machine: asks the provider to stop this machine; its disk and every file on it stay. Returns 0
# when the request was accepted: the stop itself comes later and ends this process. On Vast the
# instance's own key (CONTAINER_API_KEY) may start, stop or destroy this instance and nothing else.
stop_machine() {
  case $(provider) in
    runpod)
      timeout -k 5 45 runpodctl pod stop "$RUNPOD_POD_ID" || timeout -k 5 45 runpodctl stop pod "$RUNPOD_POD_ID"
      ;;
    vast)
      [ -n "${CONTAINER_ID:-}" ] && [ -n "${CONTAINER_API_KEY:-}" ] && [[ $CONTAINER_ID =~ ^[0-9]+$ ]] || return 1
      # The request `vastai stop instance` makes (vastai 1.10.0: PUT /api/v0/instances/ID/ with
      # {"state": "stopped"} and the key as a bearer token), sent with curl: nothing is installed at stop
      # time, and the key reaches curl on its standard input, from the shell's own printf, never on a
      # command line nor in a file (AUD-021-BLD002). Only a reply with "success": true is an acceptance, as
      # for the CLI.
      local said
      said=$(printf 'Authorization: Bearer %s\n' "$CONTAINER_API_KEY" |
        timeout -k 5 60 curl -sS --max-time 50 -X PUT -H @- -H 'Content-Type: application/json' \
          --data '{"state": "stopped"}' "https://console.vast.ai/api/v0/instances/$CONTAINER_ID/" 2>&1)
      echo "$said" | head -c 2000
      python3 -I -c 'import json, sys; sys.exit(0 if json.loads(sys.argv[1]).get("success") is True else 1)' "$said" 2> /dev/null
      ;;
    *) return 1 ;;
  esac
}

# The machine's own limits. A container can see all of the host's cores in nproc while its cgroup allows
# fewer (Vast gives an instance a share of a larger host), and the memory the same way.
cores() {
  local q p
  if [ -r /sys/fs/cgroup/cpu.max ]; then
    read -r q p < /sys/fs/cgroup/cpu.max
  elif [ -r /sys/fs/cgroup/cpu/cpu.cfs_quota_us ]; then
    q=$(cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us) p=$(cat /sys/fs/cgroup/cpu/cpu.cfs_period_us)
  fi
  if [ -n "${q:-}" ] && [ "$q" != max ] && [ "$q" -gt 0 ] 2> /dev/null; then echo $(((q + p - 1) / p)); else nproc; fi
}
memory_gb() {
  local m host
  m=$(cat /sys/fs/cgroup/memory.max 2> /dev/null || cat /sys/fs/cgroup/memory/memory.limit_in_bytes 2> /dev/null)
  host=$(($(awk '/MemTotal/ {print $2}' /proc/meminfo) / 1048576))
  if [ -n "$m" ] && [ "$m" != max ] && [ $((m / 1073741824)) -lt "$host" ]; then echo $((m / 1073741824)); else echo "$host"; fi
}

# The proof of a disk copied to another Vast instance (vast_transfer.sh). Left out: the transfer and
# temporary operator status, log and lock files. Retry budgets and completed-stage receipts are included.
# Also excluded are stage logs at the top of the folder and the
# download receipts (DOWNLOADED-*), which change after the manifest while a machine finishes and stops.
skipped=('(' -path ./.transfer -o -path './status/*.json' -o -path './status/*.json.part' -o -path './status/*.log' -o -path './status/*.lock' -o -regex '\./[^/]*\.log' -o -regex '\./DOWNLOADED-[^/]*' ')' -prune -o)
# inventory FOLDER: every entry, one line each: path, type, mode and link target, in path order, so that
# empty folders, links, modes (the built tools must stay executable) and extra files are compared too.
inventory() {
  (set -o pipefail; cd "$1" && find . -mindepth 1 "${skipped[@]}" -printf '%p\t%y %m %l\n' | LC_ALL=C sort)
}
# disk_state FOLDER: a digest of every file's path, size and time, to see that a source did not change while
# it was copied.
disk_state() {
  (set -o pipefail; cd "$1" && find . "${skipped[@]}" -type f -printf '%p\t%s %T@\n' |
    LC_ALL=C sort | sha256sum | cut -c1-64)
}
# manifest FOLDER [NOTE]: the SHA-256 of every file in FOLDER/.transfer/MANIFEST.sha256, the inventory in
# FOLDER/.transfer/INVENTORY, NOTE and the time in MANIFEST.info; prints "FILES DIGEST INVENTORY_DIGEST".
# A Vast instance makes it before its download and stop (run_stage.sh); fetch_results.sh takes the
# digests to the laptop, so that the disk can be copied and checked even if the instance never starts again.
file_hashes() {
  (set -o pipefail; cd "$1" && find . "${skipped[@]}" -type f -print0 |
    xargs -0 -r -n 64 -P "$(cores)" sha256sum | LC_ALL=C sort -k2)
}
compact_signature() {
  local files inventory_hash
  files=$(set -o pipefail; file_hashes "$1" | python3 -I -c 'import sys, hashlib
h=hashlib.sha256()
n=0
for line in sys.stdin.buffer:
    n+=1
    h.update(line)
print(n, h.hexdigest())') || return 1
  inventory_hash=$(set -o pipefail; inventory "$1" | sha256sum | cut -c1-64) || return 1
  printf '%s %s\n' "$files" "$inventory_hash"
}
manifest() {
  (set -o pipefail; cd "$1" && mkdir -p .transfer || exit 1
    local made mode=made
    if file_hashes . > .transfer/MANIFEST.part && inventory . > .transfer/INVENTORY.part &&
       mv .transfer/MANIFEST.part .transfer/MANIFEST.sha256 && mv .transfer/INVENTORY.part .transfer/INVENTORY; then
      made="$(wc -l < .transfer/MANIFEST.sha256) $(sha256sum < .transfer/MANIFEST.sha256 | cut -c1-64) $(sha256sum < .transfer/INVENTORY | cut -c1-64)"
    else
      # Disk full: retain only the independent source digest. The destination recomputes both streams.
      rm -f .transfer/recovery.reserve .transfer/MANIFEST.part .transfer/INVENTORY.part || exit 1
      made=$(compact_signature .) || exit 1
      mode=compact
    fi
    rm -f .transfer/recovery.reserve || exit 1
    printf '%s\n' "${2:-}" "$mode $(date -u +%FT%TZ) on $(hostname)" "$made" > .transfer/MANIFEST.info.part &&
      mv .transfer/MANIFEST.info.part .transfer/MANIFEST.info && echo "$made")
}
# check_copy FOLDER DIGEST INVENTORY_DIGEST: run on the destination; prints the number of problems
# (files missing or different, entries different or extra), 0 for a true copy, or "unchecked" when the
# manifest or inventory there is not the source's.
check_copy() {
  (cd "$1" && [ "$(sha256sum < .transfer/MANIFEST.sha256 | cut -c1-64)" = "$2" ] &&
    [ "$(sha256sum < .transfer/INVENTORY | cut -c1-64)" = "$3" ] || { echo unchecked; exit 0; }
    if [ -s .transfer/MANIFEST.sha256 ] && ! sha256sum -c --quiet .transfer/MANIFEST.sha256 >/dev/null 2>&1; then echo 1; exit; fi
    set -o pipefail
    if inventory . | cmp -s - .transfer/INVENTORY; then echo 0; else echo 1; fi)
}
workspace_path() {
  [[ "$1" =~ ^/workspace(/[A-Za-z0-9_.-]+)*$ && "$1/" != */./* && "$1/" != */../* ]]
}
# prune_extra FOLDER: run on the destination with PRUNE=1 only; deletes, and names, the entries that the
# source's inventory does not have (left by an earlier copy or stage). Whatever is only here goes.
prune_extra() {
  (cd "$1" || exit 1
    inventory . > .transfer/actual.part || exit 1
    diff .transfer/actual.part .transfer/INVENTORY > .transfer/DIFF
    [ "$?" -le 1 ] || exit 1
    LC_ALL=C comm -23 <(sed -n 's/^< //p' .transfer/DIFF | cut -f1 | LC_ALL=C sort -u) \
      <(sed -n 's/^> //p' .transfer/DIFF | cut -f1 | LC_ALL=C sort -u) |
      while IFS= read -r path; do echo "pruned $path"; rm -rf -- "$path"; done)
}

# The final current marker is written after the digest and generation.
archive_current() {
  local volume=$1 name=$2 digest=$3 generation=$4 file="$1/results-$2.tar" seal
  [[ $digest =~ ^[a-f0-9]{64}$ && $generation =~ ^[a-f0-9-]{36}$ ]] || return 1
  [ "$(cat "$file.current" 2>/dev/null)" = "$digest" ] &&
    [ "$(cat "$file.generation" 2>/dev/null)" = "$generation" ] &&
    [ "$(cut -d' ' -f1 "$file.sha256" 2>/dev/null)" = "$digest" ] &&
    [ "$(sha256sum "$file" 2>/dev/null | cut -d' ' -f1)" = "$digest" ] || return 1
  if [ "$name" = confirm ]; then
    read -r seal < "$volume/RECORDED-dev" || return 1
    [ "$(cat "$volume/results-confirm.complete" 2>/dev/null)" = "$seal $digest" ] || return 1
  fi
}
