#!/bin/bash
# AUD-021 checks of the two Rust programs the study runs, sca_dctr and photo_costs (audit-only).
#
#   bash docs/audits/harnesses/0.1.0/AUD-021/programs.sh
#
# Run from the repository root with the workspace toolchain (CARGO_HOME, RUSTUP_HOME). Builds both
# programs in release from the checkout into a temporary folder (offline), then checks that
#   1. sca_dctr refuses a long window list cleanly (exit 1) under a 19,500 KiB address-space limit,
#      which lets the fallible reservation succeed and fails the copy at examples/sca_dctr.rs:276;
#   2. both programs refuse an argument that is not UTF-8 with exit 1, not a panic (exit 101).
# Exit code 1 when a check fails, 0 when both pass, 2 when the build fails.
set -u
root=$(pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/aud021-programs.XXXXXX") || exit 2
cargo +1.99.1 build -q --release --locked --offline --manifest-path "$root/studies/jpeg/tools/stego-next/Cargo.toml" \
  --target-dir "$work/target" --example sca_dctr --example photo_costs || exit 2
bin=$work/target/release/examples
head -c $((512 * 512 * 8)) /dev/zero > "$work/plane.bin"
yes '0 0' | head -n 256 > "$work/corners.txt"
failed=0
(ulimit -c 0; ulimit -v 19500; exec "$bin/sca_dctr" "$work/plane.bin" 512 512 1.0 "$work/corners.txt" "$work/out.bin") \
  > "$work/long.log" 2>&1
code=$?
echo "sca_dctr, 256 windows under a 19,500 KiB limit: exit $code ($(tail -n 1 "$work/long.log"))"
[ "$code" = 1 ] || failed=1
"$bin/sca_dctr" "$work/plane"$'\377'".bin" 512 512 1.0 "$work/corners.txt" "$work/out2.bin" > "$work/arg1.log" 2>&1
code=$?
echo "sca_dctr, argument not UTF-8: exit $code"
[ "$code" = 1 ] || failed=1
"$bin/photo_costs" "$work/y"$'\377'".bin" 1 1 "$work/qt.bin" "$work/out3.bin" > "$work/arg2.log" 2>&1
code=$?
echo "photo_costs, argument not UTF-8: exit $code"
[ "$code" = 1 ] || failed=1
echo "temporary folder: $work"
exit "$failed"
