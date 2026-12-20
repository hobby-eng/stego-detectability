#!/usr/bin/env bash
# AUD-022 probe N3: fetch_results.sh reads two files the pod supplies with no size bound: the archive's
# .sha256 receipt (scp, then `cut` into a shell variable) and, for a Vast instance, the MANIFEST.info reply
# (written to disk, read by awk, copied to vast-manifests). Stand-ins for ssh, scp and vastai; no network.
#   bash run.sh TREE        (writes under the folder of this script)
set -euo pipefail
T=$1; P=$(cd "$(dirname "$0")" && pwd); cd "$P"; rm -rf bin pod results* records *.log
mkdir -p bin pod/workspace
python3 -IB - <<'PY'
import hashlib, io, tarfile
files = {"admit-confirm.json": b"{}\n"}
manifest = "".join(f"{hashlib.sha256(d).hexdigest()}  ./{n}\n" for n, d in files.items()).encode()
with tarfile.open("pod/workspace/results-confirm-diagnostics.tar", "w", format=tarfile.GNU_FORMAT) as t:
    for name, data in {**files, "MANIFEST-confirm-diagnostics.sha256": manifest}.items():
        info = tarfile.TarInfo("./" + name); info.size = len(data); t.addfile(info, io.BytesIO(data))
PY
H=$(sha256sum pod/workspace/results-confirm-diagnostics.tar | cut -d' ' -f1)
echo "$H" > pod/workspace/results-confirm-diagnostics.tar.current; echo local > pod/workspace/results-confirm-diagnostics.tar.generation
receipt() { { echo "$H  results-confirm-diagnostics.tar"; "$@"; } > pod/workspace/results-confirm-diagnostics.tar.sha256; }
printf '#!/bin/sh\nprintf %s\n' "'{\"actual_status\": \"running\", \"public_ipaddr\": \"10.0.0.9\", \"ports\": {\"22/tcp\": [{\"HostPort\": \"2222\"}]}}\n'" > bin/vastai
cat > bin/ssh <<SH
#!/bin/sh
for last; do :; done
case "\$last" in
  *"tar.current"*) cat $P/pod/workspace/results-confirm-diagnostics.tar.current ;;
  *"tar.sha256"*) echo $H ;;
  *"tar.generation"*) echo local ;;
  *"python3 -I -"*) cat > /dev/null; echo "after stage gpu (done) instance 42 generation local archive confirm-diagnostics $H"
     head -c \$((100 << 20)) /dev/zero | tr '\0' 'A'; echo; echo "1 $H $H" ;;
  *"bash -s --"*) cat > /dev/null ;;
esac
SH
cat > bin/scp <<SH
#!/bin/sh
for last; do :; done
for a; do case "\$a" in root@*:*) cp "$P/pod\${a#*:}" "\$last" ;; esac; done
SH
printf '#!/bin/sh\nexec /usr/bin/time -a -o %s/awk-rss.log -f "awk max RSS %%M KiB" /usr/bin/awk "$@"\n' "$P" > bin/awk
chmod 755 bin/*
echo "== 1. Vast manifest reply of 100 MiB on one line"
receipt true
PATH=$P/bin:$PATH RESULTS=$P/results1 MANIFESTS=$P/records KEY=$P/key bash "$T/studies/jpeg/server/fetch_results.sh" vast:42 confirm-diagnostics | tail -1 | cut -c1-120
cat awk-rss.log; ls -l results1/*/MANIFEST.info records/42.info | awk '{print $5, $NF}'
echo "== 2. archive receipt with 50 MB of extra lines (IP mode)"
receipt sh -c 'head -c $((50 << 20)) /dev/zero | tr "\0" x | fold -w 99'
PATH=$P/bin:$PATH RESULTS=$P/results2 KEY=$P/key /usr/bin/time -f "fetch_results.sh bash max RSS %M KiB" bash "$T/studies/jpeg/server/fetch_results.sh" 10.0.0.9 2222 confirm-diagnostics 2>&1 | tail -3 || true
echo "== 3. archive receipt padded with 100 MB of line breaks: accepted and kept"
receipt sh -c 'head -c $((100 << 20)) /dev/zero | tr "\0" "\n"'
PATH=$P/bin:$PATH RESULTS=$P/results3 KEY=$P/key bash "$T/studies/jpeg/server/fetch_results.sh" 10.0.0.9 2222 confirm-diagnostics | tail -1 | cut -c1-90
ls -l results3/*/results-confirm-diagnostics.tar.sha256 | awk '{print $5, $NF}'
