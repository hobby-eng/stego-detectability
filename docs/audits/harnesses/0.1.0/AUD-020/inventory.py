"""AUD-020 source inventory of the reviewed snapshot: syntax of every tracked Python, shell, JSON and
JSONL file; the CORE-15 limits (800 lines of code per file, 150 per function, comments, docstrings
and blank lines left out, an exception written as `long: <reason>` on a file's first line); TOOL-02
(`set -euo pipefail` in every shell script); and a list of the calls and commands that a security
review reads by hand (processes, shells, deserialization, archives, network, temporary files, SSH).

  python3 -I docs/audits/harnesses/0.1.0/AUD-020/inventory.py [--json OUT]

Run from the repository root. Prints one line per measurement and per listed call, and exits 1 when a
file fails to parse or a CORE-15 or TOOL-02 limit is broken without a written exception."""
import argparse
import ast
import io
import json
import re
import subprocess
import sys
import tokenize
from pathlib import Path

FILE_LIMIT, FUNCTION_LIMIT = 800, 150
# Calls a security review reads by hand: (module or object, attribute) or a bare name.
PY_CALLS = {
    ("subprocess", "run"), ("subprocess", "Popen"), ("subprocess", "call"), ("subprocess", "check_call"),
    ("subprocess", "check_output"), ("os", "system"), ("os", "popen"), ("os", "execv"), ("os", "execvp"),
    ("pickle", "load"), ("pickle", "loads"), ("torch", "load"), ("np", "load"), ("numpy", "load"),
    ("tarfile", "open"), ("zipfile", "ZipFile"), ("shutil", "unpack_archive"), ("shutil", "rmtree"),
    ("tempfile", "mktemp"), ("urllib.request", "urlopen"), ("request", "urlopen"), ("hashlib", "md5"),
    ("hashlib", "sha1"), ("os", "chmod"), ("os", "kill"), ("os", "killpg"),
}
PY_NAMES = {"eval", "exec", "compile", "__import__"}
PY_METHODS = {"extractall", "extract", "extractfile"}
SH_PATTERNS = {
    "eval": r"(^|[;&|]\s*|\s)eval\s", "ssh/scp": r"\b(ssh|scp|rsync)\b", "curl/wget": r"\b(curl|wget)\b",
    "rm -rf": r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f|\brm\s+-[a-zA-Z]*f[a-zA-Z]*r", "host keys": r"StrictHostKeyChecking",
    "sudo": r"\bsudo\b", "chmod": r"\bchmod\b", "kill": r"\bkill\b", "tar": r"\btar\b",
    "source": r"(^|\s)(source|\.)\s+[\"$\w/]", "bash -c": r"\b(bash|sh)\s+-c\b",
}


def tracked():
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout
    return [Path(p) for p in out.splitlines()]


def python_code_lines(text):
    """The line numbers that hold code: tokens other than comments, newlines and docstrings."""
    docstrings = set()
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                docstrings.update(range(body[0].lineno, body[0].end_lineno + 1))
    lines = set()
    skip = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING,
            tokenize.ENDMARKER}
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type not in skip:
            for line in range(tok.start[0], tok.end[0] + 1):
                if line not in docstrings:
                    lines.add(line)
    return tree, lines


def shell_code_lines(text):
    return {n for n, line in enumerate(text.splitlines(), 1) if line.strip() and not line.strip().startswith("#")}


def rust_code_lines(text):
    """CORE-15 leaves a file's `#[cfg(test)]` module out of its count."""
    lines, block = set(), False
    for n, line in enumerate(text.splitlines(), 1):
        if line.startswith("#[cfg(test)]"):
            break
        s = line.strip()
        if block:
            if "*/" in s:
                block = False
            continue
        if s.startswith("/*"):
            block = "*/" not in s
            continue
        if s and not s.startswith("//"):
            lines.add(n)
    return lines


def exception_of(text):
    first = text.splitlines()[0] if text else ""
    return "long:" in first


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    report = dict(parse_errors=[], files=[], long_files=[], long_functions=[], shell_without_strict_mode=[],
                  python_calls=[], shell_commands=[])
    for path in tracked():
        if not path.is_file():
            continue
        suffix = path.suffix
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        code = None
        if suffix == ".py":
            try:
                tree, code = python_code_lines(text)
            except (SyntaxError, tokenize.TokenError) as error:
                report["parse_errors"].append(f"{path}: {error}")
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    count = sum(1 for n in code if node.lineno <= n <= node.end_lineno)
                    if count > FUNCTION_LIMIT:
                        report["long_functions"].append(f"{path}:{node.lineno} {node.name} {count}")
                if isinstance(node, ast.Call):
                    func = node.func
                    name = None
                    if isinstance(func, ast.Attribute):
                        base = ast.unparse(func.value)
                        if (base, func.attr) in PY_CALLS or func.attr in PY_METHODS:
                            name = f"{base}.{func.attr}"
                    elif isinstance(func, ast.Name) and func.id in PY_NAMES:
                        name = func.id
                    if name:
                        keywords = sorted(k.arg for k in node.keywords if k.arg)
                        shell = any(k.arg == "shell" and getattr(k.value, "value", None) is True for k in node.keywords)
                        report["python_calls"].append(f"{path}:{node.lineno} {name} kw={','.join(keywords)}"
                                                      + (" SHELL=TRUE" if shell else ""))
        elif suffix == ".sh":
            done = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
            if done.returncode:
                report["parse_errors"].append(f"{path}: {done.stderr.strip()}")
            code = shell_code_lines(text)
            head = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")][:3]
            if not any(re.match(r"set -[a-z]*e[a-z]*u[a-z]* -?o? ?pipefail|set -euo pipefail", h) for h in head):
                report["shell_without_strict_mode"].append(f"{path}: {head[0] if head else ''}")
            for n, line in enumerate(text.splitlines(), 1):
                if line.strip().startswith("#"):
                    continue
                for label, pattern in SH_PATTERNS.items():
                    if re.search(pattern, line):
                        report["shell_commands"].append(f"{path}:{n} [{label}] {line.strip()[:140]}")
        elif suffix == ".rs":
            code = rust_code_lines(text)
        elif suffix == ".json":
            try:
                json.loads(text)
            except ValueError as error:
                report["parse_errors"].append(f"{path}: {error}")
        elif suffix == ".jsonl":
            for n, line in enumerate(text.splitlines(), 1):
                if line.strip():
                    try:
                        json.loads(line)
                    except ValueError as error:
                        report["parse_errors"].append(f"{path}:{n}: {error}")
                        break
        if code is not None:
            report["files"].append(f"{path} {len(code)}")
            if len(code) > FILE_LIMIT and not exception_of(text):
                report["long_files"].append(f"{path} {len(code)}")
    for key, values in report.items():
        print(f"== {key}: {len(values)}")
        for value in values:
            print(f"   {value}")
    if a.json:
        Path(a.json).write_text(json.dumps(report, indent=1) + "\n")
    broken = report["parse_errors"] or report["long_files"] or report["long_functions"] or report["shell_without_strict_mode"]
    sys.exit(1 if broken else 0)


if __name__ == "__main__":
    main()
