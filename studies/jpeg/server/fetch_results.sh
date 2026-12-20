#!/usr/bin/env bash
# Runs on the laptop. Downloads a stage's results (/workspace/results-NAME.tar: full after the GPU
# stage, screen after the screening), checks the archive's SHA-256, unpacks it, checks every file
# against MANIFEST-NAME.sha256, and only then acknowledges the download on the pod by writing the
# archive's hash to /workspace/DOWNLOADED-NAME (gpu_stage.sh waits for that before stopping its pod).
#   bash fetch_results.sh IP PORT [NAME]        (NAME: full by default; key: ~/.ssh/runpod, or KEY=path)
#   bash fetch_results.sh vast:ID [NAME]        (a Vast.ai instance: its address is looked up; key: ~/.ssh/vast)
set -euo pipefail
instance=
[[ $# -gt 0 ]] || { echo "usage: fetch_results.sh IP PORT [NAME] or vast:ID [NAME]" >&2; exit 2; }
if [[ $1 =~ ^vast:([0-9]+)$ ]]; then
  instance=${BASH_REMATCH[1]}
  source "$(dirname "$(readlink -f "$0")")/vast_address.sh"
  read -r ip port < <(vast_address "${BASH_REMATCH[1]}") || { echo "no ssh address for Vast instance ${BASH_REMATCH[1]} (is it running?)"; exit 1; }
  name=${2:-full}
  key=${KEY:-$HOME/.ssh/vast}
else
  ip=$1
  port=${2:?set the SSH port}
  name=${3:-full}
  key=${KEY:-$HOME/.ssh/runpod}
fi
case "$name" in screen|full|confirm|confirm-diagnostics) ;; *) echo "invalid archive name" >&2; exit 2 ;; esac
if [ "$name" != confirm-diagnostics ]; then
  : "${EXPECTED_PACK_IDENTITY:?set the recorded package identity}"
  : "${EXPECTED_PACK_MANIFEST:?set the local deployment package manifest}"
  [ "$(sha256sum "$EXPECTED_PACK_MANIFEST" | cut -d' ' -f1)" = "$EXPECTED_PACK_IDENTITY" ] ||
    { echo "the local package manifest differs from EXPECTED_PACK_IDENTITY" >&2; exit 2; }
fi
checker="$(dirname "$0")/science_index.py"
check_py=${CHECK_PY:-python3}
parent=${RESULTS:-$(cd "$(dirname "$0")/.." && pwd)/results}
mkdir -p "$parent/.verified"
# Only this key is offered: an SSH agent with several keys would otherwise use up the server's
# authentication attempts before this one is tried ("Too many authentication failures"). No prompt, and a
# dead connection ends instead of hanging (AUD-009-BLD006).
opts=(-i "$key" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o BatchMode=yes -o ConnectTimeout=30
  -o ServerAliveInterval=30 -o ServerAliveCountMax=4)
# What the pod writes to standard error, and names that come from the archive, reach this terminal as
# printable ASCII only, and the acknowledgments' standard output not at all: no escape sequence of the
# pod's can drive it (AUD-021-SEC002). Each line of the pod's starts with "pod: ", so that none can pass
# for a line of this script or of fetch_loop.sh in their log. pod_value checks the values it returns.
from_pod() { "$@" 2> >(LC_ALL=C tr -cd '\11\12\40-\176' | LC_ALL=C sed 's/^/pod: /' >&2); }
printable() { printf '%s' "$1" | LC_ALL=C tr -cd '\40-\176'; }
MANIFEST_BYTES=4096  # a stage manifest is two short lines
# A short value read from the pod: at most 256 bytes are held, and a longer reply is refused before any
# check reads it (AUD-021-SEC003).
pod_value() {
  local - value
  set +o pipefail
  value=$(from_pod ssh -p "$port" "${opts[@]}" "root@$ip" "$1" | head -c 257)
  [ "${#value}" -le 256 ] || { echo "the pod's reply to '$1' is longer than 256 bytes; NOT acknowledged" >&2; return 1; }
  printf '%s\n' "$value"
}
remote=$(pod_value "cat /workspace/results-$name.tar.current") || exit 1
[ "$remote" = "$(pod_value "cut -d' ' -f1 /workspace/results-$name.tar.sha256")" ] ||
  { echo "the latest archive publication has not completed; NOT acknowledged"; exit 1; }
[[ $remote =~ ^[0-9a-f]{64}$ ]] || { echo "no archive receipt for $name on the pod; NOT acknowledged"; exit 1; }
gen=$(pod_value "cat /workspace/results-$name.tar.generation") || exit 1
[[ "$gen" =~ ^[0-9a-f-]{36}$ || "$gen" = local ]] || { echo "no publication generation"; exit 1; }
if [ "$remote" != "${EXPECT_ARCHIVE_SHA:-$remote}" ] || [ "$gen" != "${EXPECT_ARCHIVE_GENERATION:-$gen}" ]; then
  echo "the requested stage publication changed; retry the stage poll" >&2
  exit 1
fi
# A copy of this very archive checked by an earlier attempt is used again; only the acknowledgment is
# retried, so retries keep one copy (AUD-009-BLD005).
earlier=$(cat "$parent/.verified/$remote" 2> /dev/null || true)
if [ -n "$earlier" ] && [ -f "$earlier/results-$name.tar" ] && [ "$(cut -d' ' -f1 "$earlier/results-$name.tar.sha256")" = "$remote" ] &&
   [ "$(sha256sum "$earlier/results-$name.tar" | cut -d' ' -f1)" = "$remote" ] &&
   "$check_py" -I "$checker" --work "$earlier" --archive "$name" --check-transfer; then
  dest=$earlier verified=1
  echo "using the copy checked before: $dest"
else
dest=$(mktemp -d "$parent/$name-$(date -u +%Y%m%dT%H%MZ)-XXXXXX")
# A download that fails its checks is removed, so that retries do not fill the disk; a checked one is
# kept even when the acknowledgment fails (it may have reached the pod).
trap '[ "${verified:-0}" = 1 ] || rm -rf "$dest"' EXIT
# Only the archive is copied: its receipt is read as a bounded value and written here, so that no reply of
# the pod's is held or kept beyond its size (AUD-021-SEC003).
from_pod scp -P "$port" "${opts[@]}" "root@$ip:/workspace/results-$name.tar" "$dest/"
[ "$(pod_value "head -c 64 /workspace/results-$name.tar.sha256")" = "$remote" ] ||
  { echo "the archive digest changed during the download"; exit 1; }
printf '%s  results-%s.tar\n' "$remote" "$name" > "$dest/results-$name.tar.sha256"
[ "$(sha256sum "$dest/results-$name.tar" | cut -d' ' -f1)" = "$remote" ] ||
  { echo "downloaded tar checksum differs from the publication" >&2; exit 1; }
"$check_py" -I "$checker" --work "$dest" --archive "$name" --unpack "$dest/results-$name.tar" ||
  { echo "files differ from the manifest; NOT acknowledged"; exit 1; }
if [ "$name" = full ]; then
  models=$(find "$dest" -name '*.pt' | wc -l)
  [ "$models" -gt 0 ] || { echo "no model files in the archive; NOT acknowledged"; exit 1; }
  # Every finished training run (it wrote results.json) must have both its best and its last weights.
  # A run that failed on the server has no results.json; its log is in the archive.
  for run in "$dest"/runs/*/; do
    [ -f "${run}results.json" ] || { echo "note: $(printable "$run") did not finish (see its runs-*.log)"; continue; }
    for f in best.pt last.pt; do
      [ -s "$run$f" ] || { echo "missing $(printable "$run$f"); NOT acknowledged"; exit 1; }
    done
  done
fi
# The runs' checkpoint receipts are archive data: the scientific check below reads them with fixed file
# names (science_index.check_evidence, seal.training_receipt); no tool here follows the paths they name
# (AUD-020-SEC004).

verified=1
echo "$dest" > "$parent/.verified/$remote.part" && mv "$parent/.verified/$remote.part" "$parent/.verified/$remote"
fi
if [ "$name" != confirm-diagnostics ]; then
  expectation=(--screen-role "${EXPECT_SCREEN_ROLE:-gpu}"
               --expected-package "$EXPECTED_PACK_IDENTITY" --package-manifest "$EXPECTED_PACK_MANIFEST")
  if [ "${EXPECT_CONTROL:-0}" = 1 ]; then expectation+=(--control); fi
  if [ "$name" = confirm ]; then expectation+=(--expected-seal "${EXPECTED_DEV_SEAL:?set the recorded development seal SHA-256}"); fi
  "$check_py" -I "$checker" --archive "$name" --work "$dest" "${expectation[@]}" ||
    { echo "scientific evidence is incomplete; NOT acknowledged"; exit 1; }
fi
hash=$(cut -d' ' -f1 "$dest/results-$name.tar.sha256")
if [ -n "$instance" ] && [ "${MANIFEST_REQUIRED:-1}" = 1 ]; then
  records=${MANIFESTS:-$(cd "$(dirname "$0")/.." && pwd)/vast-manifests}
  mkdir -p "$records"
  # The manifest reply is held to MANIFEST_BYTES; a longer one is refused before anything reads it
  # (AUD-021-SEC003).
  if ! from_pod ssh -p "$port" "${opts[@]}" "root@$ip" "python3 -I - $instance $name $hash" <<'MANIFEST' | head -c $((MANIFEST_BYTES + 1)) > "$dest/MANIFEST.info.part"
import json, pathlib, re, sys
instance, archive, digest = sys.argv[1:]
root = pathlib.Path("/workspace")
info = (root / ".transfer/MANIFEST.info").read_text()
note, _, digests = info.splitlines()
match = re.fullmatch(r"after stage ([A-Za-z0-9_.-]+) \(done\) instance (\d+) generation ([0-9a-f-]+) archive (\S+) ([a-f0-9]{64})", note)
if not match or not re.fullmatch(r"\d+ [a-f0-9]{64} [a-f0-9]{64}", digests):
    sys.exit("await the completed stage manifest and retry the download")
stage, owner, gen, name, sha = match.groups()
status = json.loads((root / "status" / (stage + ".json")).read_bytes())
if (owner, name, sha, gen) != (instance, archive, digest, status["archive_generation"]) or status.get("outcome") != "done":
    sys.exit("manifest differs from current stage and archive")
print(info, end="")
MANIFEST
  then echo "disk manifest pending or stale; download not acknowledged"; exit 1; fi
  [ "$(stat -c %s "$dest/MANIFEST.info.part")" -le "$MANIFEST_BYTES" ] ||
    { echo "the pod's manifest reply is longer than $MANIFEST_BYTES bytes; NOT acknowledged"; exit 1; }
  mv "$dest/MANIFEST.info.part" "$dest/MANIFEST.info"
  manifest_gen=$(awk 'NR==1 {for(i=1;i<NF;i++) if($i=="generation") print $(i+1)}' "$dest/MANIFEST.info")
  [ "$manifest_gen" = "$gen" ] || { echo "stage manifest is for another publication generation"; exit 1; }
  local_record=$(mktemp "$records/$instance.XXXXXX")
  { echo "instance $instance"; echo "fetched $(date -u +%FT%TZ) with results-$name.tar $hash"; cat "$dest/MANIFEST.info"; } > "$local_record"
  mv "$local_record" "$records/$instance.info"
fi
if [ "$name" = confirm ]; then
  seal=$(sha256sum "$dest/dev-seal.json" | cut -d' ' -f1)
  [[ "$hash" =~ ^[a-f0-9]{64}$ && "$seal" =~ ^[a-f0-9]{64}$ ]] || exit 1
  # The atomically replaced completion record is the commit point. Recheck it under the same
  # lock as the publisher when acknowledging the downloaded bytes, even on a concurrent retry.
  from_pod ssh -p "$port" "${opts[@]}" "root@$ip" "bash -s -- $seal $hash ${gen:-}" > /dev/null <<'VERIFY'
set -eu
exec 8>> /workspace/results-confirm.publish.lock
flock -w 30 8
[ "$(cat /workspace/results-confirm.complete)" = "$1 $2" ]
[ "$(cat /workspace/RECORDED-dev)" = "$1" ]
[ "$(cut -d' ' -f1 /workspace/results-confirm.tar.sha256)" = "$2" ]
[ "$(cat /workspace/results-confirm.tar.current)" = "$2" ]
[ "$(cat /workspace/results-confirm.tar.generation)" = "$3" ]
echo "${2}${3:+ $3}" > /workspace/DOWNLOADED-confirm.part && mv /workspace/DOWNLOADED-confirm.part /workspace/DOWNLOADED-confirm
VERIFY
else
  from_pod ssh -p "$port" "${opts[@]}" "root@$ip" "bash -s -- $name $hash ${gen:-}" > /dev/null <<'VERIFY'
set -eu
name=$1
exec 5>>"/workspace/status/archive-$name.lock"
flock -w 30 5
[ "$(cat "/workspace/results-$name.tar.current")" = "$2" ]
[ "$(cut -d' ' -f1 "/workspace/results-$name.tar.sha256")" = "$2" ]
[ "$(cat "/workspace/results-$name.tar.generation")" = "$3" ]
echo "${2}${3:+ $3}" > "/workspace/DOWNLOADED-$name.part"
mv "/workspace/DOWNLOADED-$name.part" "/workspace/DOWNLOADED-$name"
VERIFY
fi
echo "saved in $dest: $(find "$dest" -type f | wc -l) files, $(du -sh "$dest" | cut -f1); download acknowledged ($hash)"
