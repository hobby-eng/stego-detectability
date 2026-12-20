#!/usr/bin/env bash
# AUD-022 probe (AUD-020-BLD001): does train.py, started isolated (-I) as gpu_stage.sh starts it, take a module
# from its own folder before site-packages? The test of 231da4e plants torch.py and timm.py; this plants the
# other third-party modules its imports reach (jpeglib, numpy, scipy, PIL) one at a time.
#   bash probe_train_shadow.sh PYTHON SERVER_DIR SCRATCH
set -u
py=$1 server=$2 scratch=$3
for module in torch timm jpeglib scipy PIL; do
  d=$scratch/$module; rm -rf "$d"; mkdir -p "$d"; cp "$server"/*.py "$d/"
  printf 'print("PLANTED %s.py RAN", flush=True)\nraise ImportError("planted")\n' "$module" > "$d/$module.py"
  out=$(cd "$scratch" && env -i PATH=/usr/bin:/bin HOME="$scratch" CUDA_VISIBLE_DEVICES= "$py" -I "$d/train.py" --help 2>&1 | grep -m1 -o 'PLANTED [a-zA-Z]*.py RAN\|usage: train.py')
  echo "$module.py planted beside train.py: ${out:-no output}"
done
