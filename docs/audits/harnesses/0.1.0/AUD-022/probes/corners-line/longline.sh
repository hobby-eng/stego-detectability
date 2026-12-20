#!/bin/bash
# One corners line of 6,400,000 fields (12,800,001 bytes, within the 12,902,528-byte bound of a 4096 x 4096
# photo) given to sca_dctr under a 64 MiB address-space limit; PIXELS.bin is read after the corners.
set -u
bin=$1; dir=$2
[ -s "$dir/long.txt" ] || python3 -I -c "import sys; open(sys.argv[1], 'w').write('0 ' * 6_400_000 + '\n')" "$dir/long.txt"
printf '0 0\n0 512\n512 0\n' > "$dir/three.txt"
for corners in long three; do
  bash -c "ulimit -c 0; ulimit -v 65536; exec '$bin' '$dir/none.bin' 4096 4096 1.0 '$dir/$corners.txt' '$dir/out-$corners.bin'" > "$dir/$corners.err" 2>&1
  echo "$corners: exit $? $(head -c 200 "$dir/$corners.err" | tr '\n' ' ')"
done
