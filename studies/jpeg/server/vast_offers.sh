#!/usr/bin/env bash
# Runs on the laptop. Lists the Vast.ai offers that fit this run, cheapest first, and prints the command
# that rents the chosen one. Nothing is rented here; the search itself is free.
#   bash vast_offers.sh one|cpu|gpu [COUNT]
# one: one machine for every stage (GPUs and many cores, no transfers; VAST.md); cpu and gpu: the two
# machines of VAST.md when no single offer fits. Settings: DISK (GB, 2000; a Vast disk cannot grow later),
# GPUS, GPU_RAM (GB per GPU), CORES, MEMORY (GB), MIN_DAYS (14: how long the host lets the machine be
# rented; a contract that ends takes the instance and its disk away), IMAGE, MORE (vastai query syntax).
set -euo pipefail
role=${1:-}
count=${2:-15}
disk=${DISK:-2000}
image=${IMAGE:-pytorch/pytorch:2.15.0-cuda13.2-cudnn9-runtime@sha256:924707fa828f821c9a82d987b405675df6369eee5ce368aece6757b025ffcde5}  # the digest pins the bytes; a tag can move
# The image's CUDA 13.2 needs a driver for it (cuda_vers) on every machine, the CPU one too: the same
# image runs on both, so that the tools built on one run on the other.
query="reliability>0.98 cpu_arch=amd64 cuda_vers>=13.2 direct_port_count>=2 disk_space>=$disk inet_down>=500 duration>=${MIN_DAYS:-14}"
case $role in
  one) query+=" num_gpus>=${GPUS:-4} gpu_ram>=${GPU_RAM:-24} cpu_cores_effective>=${CORES:-128} cpu_ram>=${MEMORY:-256}" ;;
  cpu) query+=" cpu_cores_effective>=${CORES:-128} cpu_ram>=${MEMORY:-256}" ;;
  gpu) query+=" num_gpus>=${GPUS:-4} gpu_ram>=${GPU_RAM:-24} cpu_cores_effective>=${CORES:-32}" ;;
  *) echo "usage: vast_offers.sh one|cpu|gpu [COUNT]" >&2; exit 2 ;;
esac
query+=" ${MORE:-}"
echo "query: $query (disk $disk GB, priced in)"
# --storage prices the disk into dph_total; vastai adds its own defaults (rentable, verified, on demand).
offers=$(timeout 120 vastai search offers "$query" --storage "$disk" --limit 300 -o dph_total --raw < /dev/null) ||
  { echo "the search failed: $offers" >&2; exit 1; }
# The table, cheapest first: the hourly price with the disk, the daily price of the disk while stopped,
# the days the host lets the machine be rented (the record holds seconds).
table=$(cat << 'PY'
import json, sys
count, disk = int(sys.argv[1]), float(sys.argv[2])
rows = sorted(json.loads(sys.stdin.read()), key=lambda r: r.get("dph_total") or 1e9)
print(f"{len(rows)} offers; the {min(count, len(rows))} cheapest:")
print(f"{'offer':>9} {'$/h':>6} {'$/GPU-h':>7} {'$/day off':>9} {'GPUs':<24} {'vCPU':>5} {'RAM GB':>6} {'disk GB':>7} "
      f"{'in $/GB':>7} {'out $/GB':>8} {'reliab.':>7} {'CUDA':>5} {'days':>5}  place")
for r in rows[:count]:
    gpus = f"{r.get('num_gpus', 0)}x {r.get('gpu_name', '?')} {round((r.get('gpu_ram') or 0) / 1024)}GB"
    off = (r.get("storage_cost") or 0) * disk / 30  # a stopped instance pays for its disk only
    print(f"{r['id']:>9} {r.get('dph_total') or 0:>6.3f} {(r.get('dph_total') or 0) / max(r.get('num_gpus') or 1, 1):>7.3f} {off:>9.2f} {gpus:<24} {r.get('cpu_cores_effective') or 0:>5.0f} "
          f"{(r.get('cpu_ram') or 0) / 1024:>6.0f} {r.get('disk_space') or 0:>7.0f} {r.get('inet_down_cost') or 0:>7.3f} "
          f"{r.get('inet_up_cost') or 0:>8.3f} {r.get('reliability2') or r.get('reliability') or 0:>7.3f} "
          f"{r.get('cuda_max_good') or 0:>5} {(r.get('duration') or 0) / 86400:>5.0f} {r.get('geolocation') or ''}")
PY
)
python3 -I -c "$table" "$count" "$disk" <<< "$offers" || exit 1
cat << EOF

To rent offer N (billing starts once it runs; stop or destroy it in the console or with vastai):
  vastai create instance N --image $image --disk $disk --ssh --direct --cancel-unavail --label real-stego-$role --onstart-cmd 'mkdir -p /workspace'
EOF
