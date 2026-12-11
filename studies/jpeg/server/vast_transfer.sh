#!/usr/bin/env bash
# Moves the work of one Vast.ai instance to another, run on the laptop: between the two machines of
# VAST.md, or to a new instance when a stopped one cannot get its GPUs back. Vast instances have no
# shared volume, so the next stage gets the files by a direct copy (vastai copy: rsync between the two
# machines, free inside one machine or local network, charged per GB otherwise), and the copy is proved:
# a SHA-256 manifest of every file under FOLDER (provider.sh, manifest) is made on the source first and
# checked on the destination after the copy. Only a checked copy writes the receipt
# MANIFESTS/SRC-to-DST.verified on the laptop. A confirmed interrupted copy can be resumed by
# the same command and goes on where rsync stopped. Nothing is destroyed here; the source may be
# destroyed only after the receipt, and only once its stage's results are downloaded to the laptop too.
#   bash vast_transfer.sh SRC_ID DST_ID [FOLDER]     (FOLDER: /workspace; ssh key: ~/.ssh/vast or KEY=path)
# The vastai CLI on the laptop uses the account's key (~/.config/vastai/vast_api_key). The source's
# stage must be over (its /workspace/status says so); FORCE=1 copies anyway, e.g. from a stopped
# stage. A source that does not start (its host's GPUs are rented by others) is copied, without being
# started, only with STOPPED_SOURCE=1, and then checked against the digests of the manifest run_stage.sh
# made on it before its stop, as fetch_results.sh kept them on the laptop (vast-manifests/ID.info) or as
# EXPECT_MANIFEST gives them. PRUNE=1 deletes entries that only the destination has (see below).
# A submitted provider copy is polled until the complete manifest matches or VERIFY_SECONDS expires.
set -uo pipefail
source "$(dirname "$(readlink -f "$0")")/provider.sh" || exit 2
require_local_stage vast || exit 2
src=${1:?usage: vast_transfer.sh SRC_ID DST_ID [FOLDER]} dst=${2:?usage: vast_transfer.sh SRC_ID DST_ID [FOLDER]}
folder=${3:-/workspace}
pack=${PACK_DIR:-$folder/real-stego-pack}  # where provider.sh is on the source
key=${KEY:-$HOME/.ssh/vast}
say() { echo "$(date '+%F %T') $*"; }
fail() { say "TRANSFER NOT VERIFIED: $*"; exit 1; }
[[ "$src" =~ ^[1-9][0-9]*$ && "$dst" =~ ^[1-9][0-9]*$ && "$src" != "$dst" ]] ||
  fail "source and destination must be distinct canonical instance IDs"
workspace_path "$folder" && workspace_path "$pack" || fail "invalid workspace path"
records=${MANIFESTS:-$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)/vast-manifests}
mkdir -p "$records" || fail "cannot keep a local transfer receipt"
receipt=$records/$src-to-$dst.verified
exec 9>>"$records/$dst.transfer.lock" && flock -n 9 || fail "another transfer owns destination $dst"
rm -f "$receipt" || fail "cannot invalidate previous local receipt"
status_of() { # ID: the instance's actual_status (vastai show instance --raw)
  timeout 60 vastai show instance "$1" --raw < /dev/null 2> /dev/null |
    python3 -I -c 'import json, sys
d = json.load(sys.stdin)
d = d.get("instances", d) if isinstance(d, dict) else d  # the envelope is not documented
d = d[0] if isinstance(d, list) and d else d
print(d.get("actual_status") if isinstance(d, dict) else "")' 2> /dev/null
}
source "$(dirname "$(readlink -f "$0")")/vast_address.sh" || exit 2
on() { # ID COMMAND: runs COMMAND on the instance over ssh
  local host port
  read -r host port < <(vast_address "$1") && [ -n "$port" ] || return 255
  timeout "${SSH_SECONDS:-3600}" ssh -n -i "$key" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new \
    -o ConnectTimeout=30 -o BatchMode=yes -p "$port" "root@$host" "$2"
}
check_remote_paths() {
  on "$1" "test \"\$(realpath -e -- '$folder')\" = '$folder' &&
    test ! -L '$folder/.transfer' && test \"\$(realpath -e -- '$pack')\" = '$pack'"
}

cleanup() {
  local rc=$? reply state
  if [ -n "${meta_dir:-}" ]; then rm -f "$meta_dir/MANIFEST.info"; rmdir "$meta_dir" 2>/dev/null || :; fi
  trap - EXIT INT TERM HUP
  if [ "$started" = 1 ]; then
    reply=$(timeout 60 vastai stop instance "$src" </dev/null) || rc=1
    if ! grep -Fxq "stopping instance $src." <<< "$reply"; then
      say "STOP NOT CONFIRMED for source $src: inspect the Vast console"; rc=1
    else
      for _ in $(seq 1 "${STOP_POLLS:-12}"); do
        state=$(status_of "$src")
        [[ "$state" = stopped || "$state" = exited ]] && break
        sleep "${POLL_SECONDS:-10}"
      done
      [[ "$state" = stopped || "$state" = exited ]] || { say "source $src still requires a stop check"; rc=1; }
    fi
  fi
  exit "$rc"
}
started=0 meta_dir=
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
compact=0 stopped_source=0 digest= files= inventory= before= origin=
[ "$(status_of "$dst")" = running ] || fail "the destination $dst is not running (vastai copy needs it running)"
check_remote_paths "$dst" || fail "destination workspace or deployment is not canonical"
if [ "${STOPPED_SOURCE:-0}" = 1 ]; then
  # A source that cannot start: copied as it is, and checked against the digests of the manifest it made
  # before its stop, as recorded outside both machines: EXPECT_MANIFEST ("FILES DIGEST INVENTORY"), or
  # the record fetch_results.sh kept on the laptop. The copy brings a manifest along, but one already on
  # the destination must never stand for the source.
  stopped_source=1
  record=${MANIFESTS:-$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)/vast-manifests}/$src.info
  if [ -n "${EXPECT_MANIFEST:-}" ]; then
    read -r files digest inventory <<< "$EXPECT_MANIFEST"
    origin="given as EXPECT_MANIFEST"
  elif [ -f "$record" ]; then
    read -r files digest inventory < <(sed -n 5p "$record")
    origin="made by $src before its stop ($(sed -n 4p "$record")), kept on the laptop $(sed -n 2p "$record" | cut -d' ' -f2)"
  fi
  state=$(status_of "$src")
  [[ "$state" = stopped || "$state" = exited ]] || fail "STOPPED_SOURCE requires a confirmed stopped source"
  meta_dir=$(mktemp -d "$records/.manifest-XXXXXX") || fail "cannot stage source manifest"
  timeout 120 vastai copy "C.$src:$folder/.transfer/MANIFEST.info" "local:$meta_dir/" --identity "$key" </dev/null >/dev/null ||
    fail "cannot read the stopped source manifest"
  info=$meta_dir/MANIFEST.info
  [ -s "$info" ] || fail "no record of $src's current manifest on its disk"
  grep -q '^compact ' "$info" && compact=1
  actual=$(sed -n 3p "$info")
  [[ "$actual" =~ ^[0-9]+\ [0-9a-f]{64}\ [0-9a-f]{64}$ ]] || fail "invalid manifest on the stopped source"
  if [ -n "${EXPECT_MANIFEST:-}" ] && [ "$actual" != "$EXPECT_MANIFEST" ]; then fail "stopped source differs from EXPECT_MANIFEST"; fi
  if [ "$actual" != "$files $digest $inventory" ]; then
    grep -Eq "^after stage [^ ]+ \((done|failed)\) instance $src generation " "$info" ||
      fail "no record of $src's current stage manifest"
    origin="read independently from stopped instance $src"
  fi
  read -r files digest inventory <<< "$actual"
  say "the source $src stays stopped; its disk is checked against the manifest $origin"
else
  # The source's stage stopped it when it ended (run_stage.sh): it is started for the manifest and the
  # copy, and stopped again once the copy checks.
  initial=$(status_of "$src")
  [[ "$initial" = running || "$initial" = stopped || "$initial" = exited ]] || fail "unknown or transitional source state; retry when stable"
  if [ "$initial" != running ]; then
    say "starting the source $src (stopped instances keep their disk; a start waits for its host's resources)"
    started=1
    if timeout 60 vastai start instance "$src" < /dev/null > /dev/null; then
      for _ in $(seq 1 "${START_MINUTES:-30}"); do
        [ "$(status_of "$src")" = running ] && break
        sleep "${POLL_SECONDS:-60}"
      done
    fi
  fi
  if [ "$(status_of "$src")" != running ]; then
    # A start that waits for its host's GPUs is withdrawn: it would begin billing, or change the disk, later.
    fail "the source $src could not be started; STOPPED_SOURCE=1 copies its disk as it is (see VAST.md)"
  fi
  check_remote_paths "$src" || fail "source workspace or deployment is not canonical"
  if [ "${FORCE:-0}" != 1 ]; then
    busy=$(set -o pipefail; on "$src" "for f in '$folder'/status/*.json; do [ ! -f \"\$f\" ] || cat \"\$f\" || exit 1; done" |
      python3 -I -c 'import json, sys
for line in sys.stdin:
    s = json.loads(line)
    if s.get("state") in ("running", "retrying", "waiting"):
        print(s.get("stage"))' 2> /dev/null) || fail "cannot verify whether the source has a running stage"
    [ -z "$busy" ] || fail "a stage is still at work on $src ($busy): its files may change; FORCE=1 to copy anyway"
  fi
  # 1. The manifest and inventory, on the source, and the state of its files to see later that they did
  # not change while they were copied.
  say "manifest of $src:$folder"
  before=$(on "$src" "cd '$pack' && source ./provider.sh && disk_state '$folder'")
  made=$(on "$src" "cd '$pack' && source ./provider.sh && manifest '$folder' 'vast_transfer.sh, source $src'") ||
    fail "the manifest could not be made on $src"
  read -r files digest inventory <<< "$made"
  [ ${#digest} = 64 ] && [ ${#inventory} = 64 ] && [ ${#before} = 64 ] || fail "no manifest digest from $src"
  if on "$src" "grep -q '^compact ' '$folder/.transfer/MANIFEST.info'"; then compact=1; fi
  origin="made on the running source"
  say "manifest: $files files, SHA-256 $digest, inventory $inventory"
fi
# An earlier receipt on the destination stands for an earlier copy only.
on "$dst" "rm -f '$folder/.transfer/VERIFIED'" || fail "the destination $dst cannot be reached to clear its earlier receipt"
# One accepted request per invocation. Initiation is asynchronous; only a complete
# manifest and inventory check can certify the destination.
if [ "${PRUNE:-0}" = 1 ]; then
  [ "$compact" = 0 ] || fail "compact source manifest: use an empty destination for verification"
  on "$dst" "cd '$pack' && source ./provider.sh && cd '$folder' && [ \"\$(sha256sum < .transfer/INVENTORY | cut -c1-64)\" = '$inventory' ] && prune_extra ." ||
    fail "pruning requires the matching source inventory already on the destination"
fi
# Require the accepted transfer to deliver its own manifest, even if the two disks matched beforehand.
on "$dst" "rm -f '$folder/.transfer/MANIFEST.sha256' '$folder/.transfer/MANIFEST.info'" || fail "cannot reset destination manifest witness"
say "copy C.$src:$folder/ to C.$dst:$folder/"
reply=$(timeout "${COPY_HOURS:-12}h" vastai copy "C.$src:$folder/" "C.$dst:$folder/" </dev/null 2>&1) ||
  fail "copy submission failed: not checked; verify provider copy status before retry"
grep -Eq '^Remote to Remote copy initiated( |$)' <<< "$reply" ||
  fail "copy was not accepted: not checked ($reply)"
deadline=$(($(date +%s) + ${VERIFY_SECONDS:-$(("${COPY_HOURS:-12}" * 3600))}))
while :; do
  if [ "$compact" = 1 ]; then
    bad=unchecked
    if on "$dst" "grep -Fxq '$files $digest $inventory' '$folder/.transfer/MANIFEST.info'"; then
      got=$(on "$dst" "cd '$pack' && source ./provider.sh && compact_signature '$folder'") &&
        [ "$got" = "$files $digest $inventory" ] && bad=0
    fi
  else
    bad=$(on "$dst" "cd '$pack' && source ./provider.sh && check_copy '$folder' '$digest' '$inventory'") || bad=unchecked
  fi
  if [ "$bad" = 0 ]; then break; fi
  say "awaiting a complete copy ($bad discrepancies or unavailable manifest)"
  if [ "$(date +%s)" -ge "$deadline" ]; then
    on "$dst" "cd '$pack' && source ./provider.sh && cd '$folder' && inventory . | diff - .transfer/INVENTORY | head -n 20" | sed 's/^/  differs: /'
    fail "copy has not converged; keep the source and check provider status before retry"
  fi
  sleep "${POLL_SECONDS:-60}"
done
if [ -n "$before" ] && [ "$(on "$src" "cd '$pack' && source ./provider.sh && disk_state '$folder'")" != "$before" ]; then
  fail "files on $src changed while they were copied"
fi
tmp=$(mktemp "$receipt.XXXXXX") || fail "cannot create local receipt"
printf '%s\n' "source $src" "destination $dst" "folder $folder" "manifest $digest" "inventory $inventory" "files $files" "manifest $origin" "checked $(date -u +%FT%TZ)" > "$tmp" &&
  mv "$tmp" "$receipt" || fail "cannot save local transfer receipt"
say "VERIFIED $receipt: $files files, inventory, modes and links match."
