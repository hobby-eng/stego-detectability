"""Scan the repository's whole history for secrets, large files and commit hygiene (AUD-021, audit-only).

  python3 -I docs/audits/harnesses/0.1.0/AUD-021/history.py [--literals FILE] [--json FILE]

Run from the repository root. Reads every commit reachable from any ref, its message and every blob
it holds:

  errors   unsigned     a commit of a branch or remote-tracking ref without a signature header
           not-utc      an author or committer date of such a commit whose offset is not +0000
           private-key  a PEM private-key header
           token        an AWS, GitHub or Slack access token
           literal      one of the strings of FILE (one per line, matched without case); FILE stays
                        local and its strings are never printed
           data-file    a path with a photo, weight, array, archive or pickle extension
  review   local-only   the same two checks for a commit that only other refs (backups, editor
                        checkpoints) hold, which a push of the branches does not publish
           large        a blob over 1 MiB
           e-mail       an address other than a noreply or example one
           ipv4         an address outside loopback, private and documentation ranges
           assignment   a quoted literal of 20 or more characters assigned to a key, secret, token or
                        password name
           flickr-key   32 hexadecimal digits on a line that names Flickr

A match is shown by path (or commit, for a message) with a redacted preview: its first four
characters and its length. Exit code 1 when an error is found, 0 otherwise; review lines are for
reading."""
import argparse
import json
import re
import subprocess
import sys

PATTERNS = {
    "private-key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "token": re.compile(rb"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_\w{40,}|xox[abprs]-[A-Za-z0-9-]{10,}"),
    "e-mail": re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    "ipv4": re.compile(rb"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"),
    "assignment": re.compile(rb"(?i)(?:api[_-]?key|secret|token|passw(?:or)?d)\w*['\"]?\s*[:=]\s*['\"]([A-Za-z0-9_\-+/]{20,})['\"]"),
    "flickr-key": re.compile(rb"(?i)flickr[^\n]{0,120}?(?<![0-9a-f])([0-9a-f]{32})(?![0-9a-f])"),
}
ERRORS = {"unsigned", "not-utc", "private-key", "token", "literal", "data-file"}
DATA = re.compile(r"(?i)\.(jpe?g|png|tiff?|webp|heic|dng|cr2|nef|npy|npz|pt|pth|ckpt|safetensors|onnx|h5|pkl|pickle|"
                  r"zip|tar|tgz|gz|xz|zst|7z|bz2)$")
QUIET_MAIL = re.compile(rb"(?i)noreply|no-reply|@example\.(com|org|net)|@users\.noreply\.github\.com")


def git(*args, data=None):
    """Output of a git command as bytes."""
    return subprocess.run(["git", *args], input=data, capture_output=True, check=True).stdout


def batch(names):
    """(type, content) of each object, read with one git cat-file --batch."""
    out = git("cat-file", "--batch", data=b"".join(n.encode() + b"\n" for n in names))
    objects, at = {}, 0
    for name in names:
        header_end = out.index(b"\n", at)
        _, kind, size = out[at:header_end].split()
        start = header_end + 1
        objects[name] = (kind.decode(), out[start:start + int(size)])
        at = start + int(size) + 1
    return objects


def public_ip(match):
    """False for loopback, private, link-local, documentation and malformed addresses."""
    parts = [int(p) for p in match.split(b".")]
    if any(p > 255 for p in parts):
        return False
    a, b, c = parts[:3]
    return not (a in (0, 10, 127, 255) or (a, b) in ((169, 254), (192, 168)) or (a == 172 and 16 <= b <= 31)
                or (a, b, c) in ((192, 0, 2), (198, 51, 100), (203, 0, 113)))


def scan(where, data, literals, found):
    """Record the pattern and literal matches of one blob or message."""
    for kind, pattern in PATTERNS.items():
        for match in pattern.finditer(data):
            text = match.group(match.lastindex or 0)
            if (kind == "e-mail" and QUIET_MAIL.search(text)) or (kind == "ipv4" and not public_ip(text)):
                continue
            found.append((kind, where, f"{text[:4].decode(errors='replace')}… ({len(text)} characters)"))
    lowered = data.lower()
    for index, literal in enumerate(literals, 1):
        count = lowered.count(literal)
        if count:
            found.append(("literal", where, f"literal #{index}, {count} times"))


def commits(found, literals):
    """Signature and UTC dates of every commit; its message is scanned like a blob."""
    names = git("rev-list", "--all").decode().split()
    published = set(git("rev-list", "--branches", "--remotes").decode().split())
    for name, (_, body) in batch(names).items():
        header, _, message = body.partition(b"\n\n")
        prefix = "" if name in published else "local-only "
        if b"\ngpgsig " not in b"\n" + header:
            found.append((prefix + "unsigned", name[:12], "no signature header"))
        for line in header.split(b"\n"):
            if line.startswith((b"author ", b"committer ")) and not line.endswith(b" +0000"):
                found.append((prefix + "not-utc", name[:12],
                              line.split(b" ")[0].decode() + " date offset " + line[-5:].decode()))
        scan(f"message {name[:12]}", message, literals, found)
    return len(names)


def blobs(found, literals):
    """Every blob of the history under each path that held it."""
    paths = {}
    for line in git("rev-list", "--objects", "--all").decode().splitlines():
        name, _, path = line.partition(" ")
        if path:
            paths.setdefault(name, set()).add(path)
            if DATA.search(path):
                found.append(("data-file", path, "extension"))
    objects = {n: v for n, v in batch(sorted(paths)).items() if v[0] == "blob"}
    for name, (_, data) in objects.items():
        where = sorted(paths[name])[0]
        if len(data) > 1 << 20:
            found.append(("large", where, f"{len(data)} bytes"))
        scan(where, data, literals, found)
    return len(objects)


def main():
    """Scan the history and print the matches."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--literals", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    literals = []
    if a.literals:
        with open(a.literals, "rb") as handle:
            literals = [line.strip().lower() for line in handle if line.strip()]
    found = []
    n_commits, n_blobs = commits(found, literals), blobs(found, literals)
    found = sorted(set(found))
    for kind, where, detail in found:
        print(f"{'ERROR ' if kind in ERRORS else 'review'} {kind} {where}: {detail}")
    kinds = sorted({k for k, _, _ in found})
    print(f"{n_commits} commits, {n_blobs} blobs, {len(literals)} literals; "
          + ", ".join(f"{k} {sum(1 for f in found if f[0] == k)}" for k in kinds))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as out:
            json.dump([list(f) for f in found], out, indent=1)
    sys.exit(1 if any(k in ERRORS for k in kinds) else 0)


if __name__ == "__main__":
    main()
