#!/usr/bin/env bash
# Package the declared inputs, analysis scripts and exact stego-core sources.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(realpath -m "${1:-$here/../real-stego-pack.tar.zst}")
repo=$(cd "$here/../../.." && pwd)
core=${STEGO_CORE_REPO:-${BIP_TOOLS:-$(dirname "$repo")}/stego-core}
rev=$(cat "$here/stego-core.rev")
git -C "$core" cat-file -e "$rev^{commit}"
# Every script must at least build its argument parser (Python 3.14 checks help strings at once):
# --help with the analysis environment's Python, when it is there.
check_py=${CHECK_PY:-}
if [ -x "$check_py" ]; then
  for f in "$here"/*.py; do
    grep -q "argparse" "$f" && grep -q "__main__" "$f" || continue
    "$check_py" -I "$f" --help > /dev/null 2>&1 || { echo "pack.sh: $(basename "$f") --help fails; not packed"; exit 1; }
  done
fi
python3 -I "$here/source_roster.py" || exit 2
exec 9<"$(dirname "$out")"
flock 9
[ ! -e "$out" ] || { echo "pack.sh: output exists; choose a new archive name" >&2; exit 2; }
stage=$(mktemp -d "$(dirname "$out")/.pack-XXXX")
trap 'rm -rf "$stage"' EXIT
P=$stage/real-stego-pack
mkdir -p "$P/stego-core" "$P/stego-next"
# Every script (the modules import each other: targeted.py needs report.py, gpu_stage.sh runs curve.py).
for script in "$here"/*.py; do
  [ "${script##*/}" = stc_sweep.py ] || cp "$script" "$P/"
done
cp "$here"/{cpu_stage.sh,gpu_stage.sh,screen_gpu.sh,confirm_stage.sh,watch.sh,provider.sh,run_stage.sh,pack_results.sh,screen-variants.json,camera-identities.tsv,photos.jsonl,photos-imagine.jsonl,photos-wikimedia.jsonl,photos-flickr.jsonl,source-roster.json,exposed.json,harica-geant-tls-r1.pem,DESIGN.md} "$P/"
cp -r "$here/requirements" "$P/"  # the locks of the stages' Python environments (README.md)
cp "$here/../PROTOCOL.md" "$P/"
cp "$repo/LICENSE-MIT" "$repo/LICENSE-APACHE" "$here/../LICENSING.md" "$P/"
if [ -n "${MAIN_VARIANT_DIR:-}" ]; then
  # The declarations must hold exactly the finalists of the final screening summary they name.
  [ -s "${SCREEN_SUMMARY:-}" ] || {
    echo "the main package requires SCREEN_SUMMARY, the final screening summary (screening/screen/summary.json)" >&2
    exit 2
  }
  python3 -I "$here/main_variants.py" --check --variants "$MAIN_VARIANT_DIR/variants.json" \
    --families "$MAIN_VARIANT_DIR/families.json" --screening "$SCREEN_SUMMARY"
  cp "$MAIN_VARIANT_DIR/variants.json" "$MAIN_VARIANT_DIR/families.json" "$P/"
  # The development records that requested the declared intermediate rungs.
  if [ -d "$MAIN_VARIANT_DIR/requests" ]; then
    mkdir "$P/requests"
    cp "$MAIN_VARIANT_DIR"/requests/*.json "$P/requests/"
  fi
fi
# The J-MiPOD follow-up of the screening, once screen.py has named the two best mode-1 profiles.
followup=${SCREEN_JMIPOD:-$here/screen-jmipod.json}
if [ -n "${MAIN_VARIANT_DIR:-}" ] && [ ! -s "$followup" ]; then
  echo "the main package requires SCREEN_JMIPOD from the completed follow-up screening" >&2
  exit 2
fi
# The screening lists are the generator's own: the list of section 4.4, and the J-MiPOD follow-up of the
# Mode 1 finalists of the summary that named them (AUD-021-API001).
python3 -I "$here/screen_variants.py" --check "$here/screen-variants.json"
if [ -n "${SCREEN_JMIPOD:-}" ] || [ -f "$followup" ]; then
  [ -s "${SCREEN_SUMMARY:-}" ] || {
    echo "a package with the J-MiPOD follow-up requires SCREEN_SUMMARY, the screening summary that named its finalists" >&2
    exit 2
  }
  python3 -I "$here/screen_variants.py" --check "$here/screen-variants.json" --followup "$followup" --summary "$SCREEN_SUMMARY"
  cp "$followup" "$P/screen-jmipod.json"
fi
[ -f "$here/RUNPOD.md" ] && cp "$here/RUNPOD.md" "$P/"
[ -f "$here/VAST.md" ] && cp "$here/VAST.md" "$P/"
# The local synthetic rehearsal and bracket checker.
mkdir "$P/rehearsal-kit"
cp "$here"/rehearsal-kit/{bracket_check.py,local_smoke.py,suite.py,test_regressions.py,test_laptop_tools.py,test_decision_records.py,test_study_rules.py,test_census_rules.py,test_declarations.py,test_photo_sources.py,test_decision_rules.py,test_decision_answers.py,test_operations.py,test_operation_limits.py,test_source_tools.py,test_report_groups.py} "$P/rehearsal-kit/"
git -C "$core" archive "$rev" Cargo.toml Cargo.lock rust-toolchain.toml src lab xtask LICENSE-MIT LICENSE-APACHE |
  tar -C "$P/stego-core" -xf -
printf '%s\n' "$rev" > "$P/stego-core/COMMIT"
# Jin's SRNet weights for judge C (train.py checks their SHA-256 before loading them).
mkdir -p "$P/weights"
cp "$here/../weights/jin_srnet.ckpt" "$P/weights/"
for item in Cargo.toml Cargo.lock LICENSING.md clippy.toml src examples; do
  cp -a "$here/../tools/stego-next/$item" "$P/stego-next/"
done
(cd "$P" && LC_ALL=C find . -type f ! -name PACK-FILES.sha256 -print0 | LC_ALL=C sort -z |
  xargs -0 sha256sum) > "$P/PACK-FILES.sha256"
sha256sum "$P/PACK-FILES.sha256" | cut -c1-64 > "$P/PACK-IDENTITY"
tar -C "$stage" -cf - real-stego-pack | zstd -T1 -8 -q -o "$stage/archive.tar.zst"
zstd -q -t "$stage/archive.tar.zst"
(cd "$stage" && sha256sum archive.tar.zst) | awk -v name="$(basename "$out")" '{ print $1 "  " name }' > "$stage/archive.sha256"
cp "$P/PACK-FILES.sha256" "$stage/archive.files.sha256"
mv -f "$stage/archive.files.sha256" "$out.files.sha256"
mv -f "$stage/archive.sha256" "$out.sha256"
mv -f "$stage/archive.tar.zst" "$out"
echo "$out: $(cat "$P/PACK-IDENTITY"); stego-core $rev"
