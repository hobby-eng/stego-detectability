"""Compare two output folders file by file (AUD-021, audit-only).

  python3 -I compare_trees.py FIRST SECOND

Used on two synthetic smoke runs from the same inputs and seeds: lists the files present in only one
folder and the files whose bytes differ. Exit code 0 when both folders hold the same files with the
same bytes, 1 otherwise."""
import hashlib
import os
import sys


def digests(root):
    """SHA-256 of every file under root, keyed by its path relative to root."""
    out = {}
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            if os.path.islink(path):
                out[os.path.relpath(path, root)] = "link:" + os.readlink(path)
                continue
            with open(path, "rb") as handle:
                out[os.path.relpath(path, root)] = hashlib.file_digest(handle, "sha256").hexdigest()
    return out


def main():
    """Print the differences between the two folders."""
    first, second = (digests(root) for root in sys.argv[1:3])
    only = sorted(set(first) ^ set(second))
    differ = sorted(path for path in set(first) & set(second) if first[path] != second[path])
    print(f"{len(first)} and {len(second)} files; {len(only)} in one folder only; {len(differ)} differ")
    for path in only:
        print("ONLY", path, "first" if path in first else "second")
    for path in differ:
        print("DIFF", path)
    sys.exit(1 if only or differ else 0)


if __name__ == "__main__":
    main()
