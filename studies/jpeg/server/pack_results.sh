#!/usr/bin/env bash
# Packs the evidence of a stage: /workspace/results-NAME.tar, its SHA-256 receipt and MANIFEST-NAME.sha256
# inside; protocol 3.9, section 0, lists what is packed and what stays (CHANGES=1 adds the change lists).
#   bash pack_results.sh NAME        (screen after the screening, full after the GPU stage)
# Any failure exits 1, and the receipt exists only for an archive this run published: a caller that
# finds no receipt has nothing to wait for (AUD-004-BLD002).
set -u
# A failing command anywhere in a pipeline fails it: a listing cut short by find must not pass through
# sort as a complete one (AUD-005 on AUD-004-BLD002).
set -o pipefail
cd "$(dirname "$0")"
NAME=${1:?usage: pack_results.sh NAME}
case "$NAME" in screen|full|confirm|confirm-diagnostics) ;; *) echo "invalid archive name" >&2; exit 2 ;; esac
WORK=${WORK:-/workspace/real-stego}
PHOTOS=${PHOTOS:-${VOLUME:-/workspace}/photos}
VOLUME=${VOLUME:-/workspace}
OUT=$VOLUME/results-$NAME.tar
CONTROL_DIR=${CONTROL_DIR:-$VOLUME/control}
say() { echo "$(date -u +%FT%TZ) $*"; }
# Direct and supervised confirmation exports share one permanent lock per published archive.
if [ "$NAME" = screen ]; then
  case "${SCREEN_CNN:-}" in 0|1) ;; *) say "set SCREEN_CNN to the completed screening role (0 or 1)"; exit 2 ;; esac
  if [ -f "$WORK/screening/cnn-complete" ] && [ "$SCREEN_CNN" != 1 ]; then
    say "convolutional screening is required for this run"; exit 2
  fi
fi
if [ "$NAME" = confirm ]; then
  lock=$VOLUME/results-confirm.publish.lock
  if ! [[ /proc/self/fd/8 -ef "$lock" ]]; then exec 8>>"$lock" || exit 2; fi
  flock -n -E 7 8 || { rc=$?; say "confirmation export is locked or locking failed ($rc)"; exit "$rc"; }
  if [ -z "${CONFIRM_OWNER:-}" ] || [ "$(cat "$WORK/confirm.claim" 2>/dev/null)" != "$CONFIRM_OWNER" ]; then
    say "final confirmation exports must be published by confirm_stage.sh"
    exit 2
  fi
else
  # Workers can prepare in parallel; only a producer that actually publishes this name takes the lock.
  mkdir -p "$VOLUME/status" && exec 5>>"$VOLUME/status/archive-$NAME.lock" || exit 2
  flock -w "${PUBLISH_LOCK_SECONDS:-300}" 5 || { say "timed out waiting to publish $NAME"; exit 7; }
fi
# The role and provenance files in WORK are shared across archive names.
exec 6>>"$WORK/.results-publish.lock" || exit 2
flock -w "${PUBLISH_LOCK_SECONDS:-300}" 6 || exit 7
if [ "$NAME" = screen ] || [ "$NAME" = full ]; then
  [ ! -e "$WORK/test-opened" ] && [ ! -e "$WORK/admit-confirm.json" ] ||
    { say "a work directory with confirmation evidence cannot publish a development archive"; exit 2; }
fi
# Keep the previous archive bytes, but mark this archive name unavailable until the new publication succeeds.
printf 'building\n' > "$OUT.current.part" && mv "$OUT.current.part" "$OUT.current" || exit 2
# A failure removes this run's staging files (the archive's may be tens of GB).
stage=$$.$(hostname 2> /dev/null || echo host)
list=$WORK/.results-$NAME.list.$stage
fail() {
  say "RESULTS NOT PACKED: $*"
  rm -f "$list" "$WORK/MANIFEST-$NAME.sha256.part.$stage" "$OUT.part.$stage" "$OUT.sha256.part.$stage"
  exit 1
}
# Record the requested scope before validating the new manifest. A failed export keeps the previous archive.
printf '{"scope":"%s","screen_cnn":%s,"control":%s}\n' "$NAME" "$(if [ "${SCREEN_CNN:-0}" = 1 ] || [ "$NAME" != screen ]; then echo true; else echo false; fi)" "$(if [ "${CONTROL:-0}" = 1 ]; then echo true; else echo false; fi)" \
  > "$WORK/archive-scope.json.part" && mv "$WORK/archive-scope.json.part" "$WORK/archive-scope.json" ||
  fail "the stage role could not be recorded"
if [ "$NAME" = full ]; then
  heads=(B1- B2- C-)
  [ "${CONTROL:-0}" != 1 ] || heads+=(control-)
  for head in "${heads[@]}"; do
    for record in "$WORK"/runs/"$head"*/results.json; do
      [ -f "$record" ] || continue
      (cd "$(dirname "$record")" && [ -s best.pt ] && [ -s last.pt ] && sha256sum --quiet -c checkpoints.sha256) ||
        fail "incomplete checkpoints for $record"
    done
  done
fi
mkdir -p "$WORK/pod-logs" || fail "no folder $WORK/pod-logs"
for log in "$VOLUME"/*.log; do
  [ ! -f "$log" ] || cp "$log" "$WORK/pod-logs/" || fail "$log could not be copied"
done
[ ! -f "$PHOTOS/fetch-report.json" ] || cp "$PHOTOS/fetch-report.json" "$WORK/pod-logs/" || fail "the photo download report could not be copied"
mkdir -p "$WORK/pod-logs/status" || fail "no folder $WORK/pod-logs/status"
for record in "$VOLUME"/status/*.json "$VOLUME"/status/*.jsonl; do
  [ ! -f "$record" ] || cp "$record" "$WORK/pod-logs/status/" || fail "$record could not be copied"
done
# This script runs from the pack: its identity and the program's commit name what produced the results.
for record in PACK-IDENTITY stego-core/COMMIT PROTOCOL.md; do
  cp "$record" "$WORK/pod-logs/${record//\//-}" || fail "$record could not be copied"
done
# The control experiment's small records (sources, the order and tables of its arrays, its ensembles),
# which live outside the work folder; its raw data and arrays are rebuilt from them (AUD-004-BLD005).
# Made again on every export, so that an export never carries records of a control folder that is gone.
rm -rf "$WORK/control-provenance" || fail "the earlier $WORK/control-provenance could not be removed"
if [ "${CONTROL:-0}" = 1 ] && [ -d "$CONTROL_DIR" ] && python3 -I source_roster.py --external-control >/dev/null 2>&1; then
  mkdir -p "$WORK/control-provenance" || fail "no folder $WORK/control-provenance"
  for f in sources.json arrays/index.json arrays/qts.json ensembles.json fetch.done prepare.done features.done \
    ensemble-scores-q{75,95}-{dctr,gfr}.npz; do
    [ ! -f "$CONTROL_DIR/$f" ] || cp "$CONTROL_DIR/$f" "$WORK/control-provenance/${f//\//-}" || fail "$CONTROL_DIR/$f could not be copied"
  done
  echo "$CONTROL_DIR" > "$WORK/control-provenance/folder.txt" || fail "the control folder could not be named"
fi
{
  echo "packed: $(date -u +%FT%TZ)"
  uname -a
  echo "vCPU seen: $(nproc)"; free -g
  head -n 2 /etc/os-release 2> /dev/null
  python3 --version
  printf 'Python dependency lock SHA-256: %s\n' "${STEGO_PYTHON_LOCK_SHA256:-local}"
  python3 -I -m pip freeze 2> /dev/null
  python3 -I -c 'import torch; print("torch", torch.__version__, "CUDA", torch.version.cuda, "cuDNN", torch.backends.cudnn.version())' 2> /dev/null
  command -v nvidia-smi > /dev/null && nvidia-smi
  command -v rustc > /dev/null && rustc --version
} > "$WORK/pod-logs/environment-$NAME.txt" 2>&1
if [ -n "${PYTHON_WHEELHOUSE:-}" ]; then
  lock="$WORK/pod-logs/requirements-$NAME.lock"
  cp "$PYTHON_WHEELHOUSE/requirements.lock" "$lock.part" &&
    [ "$(sha256sum "$lock.part" | cut -d' ' -f1)" = "${STEGO_PYTHON_LOCK_SHA256:-}" ] &&
    mv "$lock.part" "$lock" || fail "the exact dependency lock could not be retained"
fi
# Its tools differ by pod (no rustc on a GPU pod), so only the record itself is checked.
[ -s "$WORK/pod-logs/environment-$NAME.txt" ] || fail "the environment could not be written"
# The staging names (above) are this run's only, so that two runs never write the same temporary file.
changes=(-name changes -o)
[ "${CHANGES:-0}" != 1 ] || changes=()
# Identify change lists omitted from the archive in both stages. An export that holds the lists themselves names
# them in its manifest and carries no list of an earlier export (AUD-023-BLD006).
if [ "${CHANGES:-0}" = 1 ]; then
  rm -f "$WORK/pod-logs/changes.sha256" || fail "the earlier list of the change lists could not be removed"
else
  (cd "$WORK" && for directory in changes screening/changes; do
    if [ -d "$directory" ]; then find "$directory" -type f -name '*.npz' -print0 || exit 1; fi
  done | LC_ALL=C sort -z | xargs -0 -r sha256sum) > "$WORK/pod-logs/changes.sha256" ||
    fail "the change lists could not be hashed"
fi
# The stages' locks of the work folder (watch.sh, lock_work) and the records' lock (logs.records_lock) are not
# evidence.
(cd "$WORK" && find . \( -type d \( "${changes[@]}" -name tiles -o -name codes -o -name scratch -o -name features \
  -o -name sets -o -path './dctr/*/train' \) -prune \) -o \( -type f ! -name '*.part' ! -name '*.part.*' ! -name '.results-*' \
  ! -name 'MANIFEST-*.sha256' ! -name 'science-index.json' ! -name '*.pmap.npy' ! -path './.stage*.lock' \
  ! -path './.records.lock' -print \) |
  LC_ALL=C sort) > "$list" || fail "the files could not be listed"
(cd "$WORK" && xargs -d '\n' sha256sum < "$list") > "$WORK/MANIFEST-$NAME.sha256.part.$stage" &&
  mv "$WORK/MANIFEST-$NAME.sha256.part.$stage" "$WORK/MANIFEST-$NAME.sha256" || fail "a file could not be read"
echo "./MANIFEST-$NAME.sha256" >> "$list" || fail "the list could not be written"
verify=(--work "$WORK" --archive "$NAME" --no-verify --out "$WORK/.results-$NAME.index.part.$stage")
if [ "${CONTROL:-0}" = 1 ]; then verify+=(--control); fi
if [ "$NAME" = screen ] && [ "${SCREEN_CNN:-0}" != 1 ]; then verify+=(--screen-role cpu); fi
if [ "$NAME" != confirm-diagnostics ]; then
  python3 -I science_index.py "${verify[@]}" || fail "the archive omits required scientific evidence"
  rm -f "$WORK/.results-$NAME.index.part.$stage"
fi
tar -C "$WORK" -cf "$OUT.part.$stage" -T "$list" || fail "tar failed"
python3 -I science_index.py --work "$WORK" --archive "$NAME" --check-tar "$OUT.part.$stage" ||
  fail "archived files changed during publication"
sum=$(sha256sum "$OUT.part.$stage" | cut -d' ' -f1) && [ ${#sum} = 64 ] || fail "the archive's SHA-256 could not be computed"
rm -f "$OUT.current" || fail "the previous publication could not be retired"
mv "$OUT.part.$stage" "$OUT" || fail "the archive could not be moved to $OUT"
echo "$sum  results-$NAME.tar" > "$OUT.sha256.part.$stage" && mv "$OUT.sha256.part.$stage" "$OUT.sha256" ||
  fail "the receipt $OUT.sha256 could not be written"
generation=${STAGE_GENERATION:-$(cat /proc/sys/kernel/random/uuid)}
[ -n "$generation" ] || fail "could not assign a publication generation"
printf '%s\n' "$generation" > "$OUT.generation.part" &&
  mv "$OUT.generation.part" "$OUT.generation" || fail "the publication generation could not be marked"
printf '%s\n' "$sum" > "$OUT.current.part" && mv "$OUT.current.part" "$OUT.current" ||
  fail "the current archive could not be marked"
if [ -n "${STAGE_EXPORT_RECEIPT:-}" ]; then
  printf '%s %s %s\n' "$NAME" "$sum" "$generation" > "$STAGE_EXPORT_RECEIPT" || fail "cannot record this attempt's published result"
fi
files=$(wc -l < "$list")
rm -f "$list"
say "results: $OUT ($(du -h "$OUT" | cut -f1), $files files, SHA-256 ${sum:0:16})"
