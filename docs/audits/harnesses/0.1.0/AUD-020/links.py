"""AUD-020 link check of the reviewed snapshot: every relative Markdown link of a tracked `.md` file must
name a tracked file (or folder), and every `#anchor` must name a heading or an `<a id="...">` of the
target. External links (http, https, mailto) are listed, not fetched.

  python3 -I docs/audits/harnesses/0.1.0/AUD-020/links.py

Run from the repository root. Exits 1 when a relative link or an anchor does not resolve."""
import re
import subprocess
import sys
from pathlib import PurePosixPath

LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
ANCHOR = re.compile(r"<a\s+id=\"([^\"]+)\"")


def slug(heading):
    """GitHub's anchor of a heading: lower case, markup and punctuation dropped, spaces to hyphens."""
    text = re.sub(r"`([^`]*)`", r"\1", heading)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(text):
    found, counts, fence = set(), {}, False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        if fence:
            continue
        found.update(ANCHOR.findall(line))
        match = HEADING.match(line)
        if match:
            base = slug(match.group(1))
            n = counts.get(base, 0)
            counts[base] = n + 1
            found.add(base if n == 0 else f"{base}-{n}")
    return found


def main():
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.splitlines()
    tracked = set(files)
    folders = {str(PurePosixPath(f).parent) for f in files} | {str(p) for f in files for p in PurePosixPath(f).parents}
    cache, broken, external, checked = {}, [], set(), 0
    for name in (f for f in files if f.endswith(".md")):
        text = open(name, encoding="utf-8").read()
        fence = False
        for number, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith(("```", "~~~")):
                fence = not fence
                continue
            if fence:
                continue
            for target in LINK.findall(line):
                if re.match(r"^[a-z]+:", target):
                    external.add(target)
                    continue
                checked += 1
                path, _, anchor = target.partition("#")
                resolved = str(PurePosixPath(name).parent / path) if path else name
                resolved = str(PurePosixPath(*[p for p in PurePosixPath(resolved).parts]))
                parts = []
                for part in PurePosixPath(resolved).parts:
                    if part == "..":
                        if parts:
                            parts.pop()
                    elif part != ".":
                        parts.append(part)
                resolved = "/".join(parts)
                if path and resolved not in tracked and resolved not in folders:
                    broken.append(f"{name}:{number}: {target} (no tracked {resolved})")
                    continue
                if anchor and resolved.endswith(".md"):
                    if resolved not in cache:
                        cache[resolved] = anchors(open(resolved, encoding="utf-8").read())
                    if anchor not in cache[resolved]:
                        broken.append(f"{name}:{number}: {target} (no anchor #{anchor} in {resolved})")
    print(f"{checked} relative links checked, {len(broken)} broken, {len(external)} external links listed")
    for entry in broken:
        print(f"   BROKEN {entry}")
    for entry in sorted(external):
        print(f"   external {entry}")
    sys.exit(1 if broken else 0)


if __name__ == "__main__":
    main()
