"""AUD-022: CORE-15 sizes of the tracked Python files at a commit, against a base commit.

  python3 -I docs/audits/harnesses/0.1.0/AUD-022/core15.py [BASE] [HEAD]

Run from the repository root. Counts lines of code as AUD-020's inventory.py does (comments, docstrings
and blank lines left out; a `long: <reason>` comment on a file's first line is the written exception)
for every Python file HEAD (default fc245a3) tracks, and prints each file over 800 lines of code and each
function over 150, with its size at BASE (default 2ee3832). Exits 1 when a limit is broken without a
written exception (AUD-022-ARC001 on fc245a3), 0 otherwise."""
import ast
import importlib.util
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # importing the AUD-020 inventory must leave no __pycache__ in the harness folder
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("inventory", HERE.parent / "AUD-020" / "inventory.py")
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)


def text_at(commit, path):
    shown = subprocess.run(["git", "show", f"{commit}:{path}"], capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else None


def sizes(text):
    """(lines of code, [(function, line, lines of code) over the function limit], written exception)."""
    tree, code = inventory.python_code_lines(text)
    long = [(node.name, node.lineno, sum(1 for n in code if node.lineno <= n <= node.end_lineno))
            for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return len(code), [f for f in long if f[2] > inventory.FUNCTION_LIMIT], inventory.exception_of(text)


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else "2ee3832"
    head = sys.argv[2] if len(sys.argv) > 2 else "fc245a3"
    paths = subprocess.run(["git", "ls-tree", "-r", "--name-only", head], capture_output=True, text=True,
                           check=True).stdout.split()
    broken = 0
    for path in sorted(p for p in paths if p.endswith(".py")):
        now = text_at(head, path)
        lines, functions, excepted = sizes(now)
        before = text_at(base, path)
        was = sizes(before) if before is not None else None
        over_file = lines > inventory.FILE_LIMIT and not excepted
        if over_file:
            print(f"file over 800: {path} {lines} lines of code at {head} "
                  f"({was[0] if was else 'absent'} at {base})")
        for name, line, count in functions:
            old = [c for n, _, c in (was[1] if was else []) if n == name]
            print(f"function over 150: {path}:{line} {name} {count} lines of code at {head} "
                  f"({'over the limit too' if old else 'within the limit or absent'} at {base})")
        broken += over_file + len(functions)
    print(f"{broken} CORE-15 limits broken at {head} without a written exception")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
