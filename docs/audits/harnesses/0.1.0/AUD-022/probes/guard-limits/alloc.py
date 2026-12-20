"""Allocate and touch MiB megabytes (argv[1]), then print this process's cgroup and the memory.max of it and its
ancestors, so that a probe can tell which limit applies."""
import os, sys
mib = int(sys.argv[1])
cg = open("/proc/self/cgroup").read().strip().split("::")[-1]
limits = []
path = cg
while path not in ("", "/"):
    try:
        limits.append((path.rsplit("/", 1)[-1], open(f"/sys/fs/cgroup{path}/memory.max").read().strip()))
    except OSError:
        pass
    path = path.rsplit("/", 1)[0]
print("cgroup:", cg, flush=True)
print("memory.max of the cgroup and its ancestors:", [l for l in limits if l[1] != "max"] or "none", flush=True)
data = b"x" * (mib * 2**20)
print(f"allocated and touched {mib} MiB", flush=True)
