"""control.py's own readers over the archives of make_sources.py. python -IB read_sources.py TREE DATA list|zip"""
import os, sys, resource
sys.path.insert(0, os.path.join(sys.argv[1], "studies/jpeg/server"))
import control
data, what = sys.argv[2], sys.argv[3]
try:
    if what == "list":
        control.list_images(data)
    else:
        print("first image", len(next(control.source_images(data, {"boss": ["BOSSbase_1.01/1.pgm"], "bows": []}, set()))[1]))
except Exception as error:
    print(f"{what}: {type(error).__name__}: {str(error)[:120]}")
print(f"{what}: peak RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024} MiB")
