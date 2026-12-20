#!/usr/bin/env bash
# AUD-022 probe N4: what a pod writes to standard error during fetch_results.sh reaches the terminal (and
# fetch.log under fetch_loop.sh) with its line breaks, so whole lines in fetch_loop's format can be forged.
#   bash run.sh TREE
set -uo pipefail
T=$1; P=$(cd "$(dirname "$0")" && pwd); cd "$P"; mkdir -p bin
cat > bin/ssh <<'SH'
#!/bin/sh
printf 'cat: /workspace/x: No such file\n2026-12-20T09:00:00Z fetch_loop gpu/full: downloaded, checked and acknowledged\n\033]0;TITLE\007' >&2
exit 1
SH
chmod 755 bin/ssh
PATH=$P/bin:$PATH RESULTS=$P/results KEY=$P/key timeout 60 bash "$T/studies/jpeg/server/fetch_results.sh" 10.0.0.1 22 confirm-diagnostics > out.txt 2> err.txt
echo "exit $?; standard error as shown (cat -A):"; cat -A err.txt; echo "ESC bytes: $(tr -cd '\033' < err.txt | wc -c)"
