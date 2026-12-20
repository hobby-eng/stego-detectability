"""Two control source archives of a few hundred kB that decompress far past PGM_LIMIT before control.py checks a
member: a BOSSbase zip whose member declares 1,000 bytes but inflates to MIB MiB, and a BOWS2 .tar.gz whose
first header is a pax header of MIB MiB.  python -IB make_sources.py DATA MIB"""
import gzip, struct, sys, zlib, os
data, mib = sys.argv[1], int(sys.argv[2])
raw = os.path.join(data, "raw"); os.makedirs(raw, exist_ok=True)
chunk = bytes(1 << 20)
deflate = zlib.compressobj(9, zlib.DEFLATED, -15)
packed = b"".join(deflate.compress(chunk) for _ in range(mib)) + deflate.flush()
name = b"BOSSbase_1.01/1.pgm"
declared = 1000
local = struct.pack("<4sHHHHHIIIHH", b"PK\x03\x04", 20, 0, 8, 0, 0, 0, len(packed), declared, len(name), 0) + name
central = struct.pack("<4sHHHHHHIIIHHHHHII", b"PK\x01\x02", 20, 20, 0, 8, 0, 0, 0, len(packed), declared, len(name),
                      0, 0, 0, 0, 0, 0) + name
end = struct.pack("<4sHHHHIIH", b"PK\x05\x06", 0, 0, 1, 1, len(central), len(local) + len(packed), 0)
with open(os.path.join(raw, "BOSSbase_1.01.zip"), "wb") as f:
    f.write(local + packed + central + end)
def header(nm, kind, size):
    h = bytearray(512); h[:len(nm)] = nm; h[100:108] = b"0000644\0"; h[124:136] = b"%011o\0" % size
    h[136:148] = b"%011o\0" % 0; h[156:157] = kind; h[257:265] = b"ustar\x0000"
    h[148:156] = b" " * 8; h[148:156] = b"%06o\0 " % sum(h); return bytes(h)
with gzip.open(os.path.join(raw, "bows2-1g.tar.gz"), "wb", compresslevel=9) as f:
    f.write(header(b"PaxHeaders/x", b"x", mib << 20))
    for _ in range(mib):
        f.write(chunk)
    f.write(header(b"bows2/1.pgm", b"0", 3) + b"abc" + bytes(509) + bytes(1024))
for n in ("BOSSbase_1.01.zip", "bows2-1g.tar.gz"):
    print(n, os.path.getsize(os.path.join(raw, n)), "bytes")
