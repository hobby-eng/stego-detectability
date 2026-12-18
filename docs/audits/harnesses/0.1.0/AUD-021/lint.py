"""Static checks of the study's Python code with the standard library only (AUD-021, audit-only).

  python3 -I docs/audits/harnesses/0.1.0/AUD-021/lint.py [--json FILE]

Run from the repository root. Reads every tracked Python file under studies/ (git ls-files) and
reports, with file and line:

  errors    undefined-name   a global name read somewhere and bound nowhere in its module or builtins
            is-literal       `is` or `is not` against a str, bytes or number literal
            dict-key         the same constant key twice in one dict literal
            redefined        a function or class bound twice in one scope, the first never read between
  warnings  late-binding     a function or lambda made in a loop that reads a variable the loop rebinds
            mutable-default  a list, dict or set literal as a parameter default
            assert           an assert in a server module, which `python -O` removes
            open-encoding    a text-mode open() without encoding=, which follows the locale
            unused-import    an imported name never read in its module (and not in __all__)
            unused-local     a local name assigned once and never read

Exit code 1 when any error is reported, 0 otherwise. The checks are approximations of pyflakes and
flake8-bugbear rules; each reported line is to be read before it becomes a finding."""
import argparse
import ast
import builtins
import json
import subprocess
import symtable
import sys

MODULE_NAMES = {"__file__", "__name__", "__doc__", "__builtins__", "__spec__", "__loader__", "__package__",
                "__path__", "__annotations__", "__dict__", "__module__", "__qualname__", "__class__"}
ERRORS = {"undefined-name", "is-literal", "dict-key", "redefined"}


def tables(table):
    """The table and every nested table."""
    yield table
    for child in table.get_children():
        yield from tables(child)


def undefined_names(tree, source, path):
    """Global reads that no module binding, import or builtin provides."""
    module = symtable.symtable(source, path, "exec")
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in ast.walk(tree)):
        return []
    bound = {s.get_name() for s in module.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    bound |= set(dir(builtins)) | MODULE_NAMES
    missing = set()
    for table in tables(module):
        for symbol in table.get_symbols():
            reads_global = symbol.is_global() or (table.get_type() == "module" and not symbol.is_assigned())
            if symbol.is_referenced() and reads_global and symbol.get_name() not in bound:
                missing.add(symbol.get_name())
    return [(n.lineno, "undefined-name", n.id) for n in ast.walk(tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in missing]


def literal(node):
    """True for a str, bytes or number constant (not None, True, False or Ellipsis)."""
    return isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes, int, float, complex)) \
        and not isinstance(node.value, bool)


def expression_checks(tree):
    """is-literal, dict-key and mutable-default."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.Is, ast.IsNot)) and (literal(right) or literal(node.left)):
                    out.append((node.lineno, "is-literal", ast.unparse(node)[:80]))
        elif isinstance(node, ast.Dict):
            keys = [ast.unparse(k) for k in node.keys if k is not None and isinstance(k, ast.Constant)]
            out += [(node.lineno, "dict-key", k) for k in sorted({k for k in keys if keys.count(k) > 1})]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            for default in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    out.append((default.lineno, "mutable-default", getattr(node, "name", "lambda")))
    return out


def loaded_names(nodes):
    """Names read anywhere in the nodes."""
    return {n.id for node in nodes for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def redefinitions(tree):
    """A def or class bound again in the same body before any read of the first binding."""
    out = []
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            continue
        seen = {}
        for index, statement in enumerate(body):
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = statement.name
                if name in seen and name not in loaded_names(body[seen[name] + 1:index]) \
                        and not statement.decorator_list:
                    out.append((statement.lineno, "redefined", name))
                seen[name] = index
    return out


def late_binding(tree):
    """Closures made in a loop body that read the loop's variable (bugbear B023)."""
    out = []
    for loop in (n for n in ast.walk(tree) if isinstance(n, (ast.For, ast.AsyncFor, ast.While))):
        targets = {n.id for n in ast.walk(loop.target) if isinstance(n, ast.Name)} \
            if isinstance(loop, (ast.For, ast.AsyncFor)) else set()
        targets |= {t.id for s in loop.body for n in ast.walk(s) if isinstance(n, ast.Assign)
                    for t in n.targets if isinstance(t, ast.Name)}
        for inner in (n for s in loop.body for n in ast.walk(s) if isinstance(n, (ast.Lambda, ast.FunctionDef))):
            params = {a.arg for a in inner.args.args + inner.args.kwonlyargs}
            body = inner.body if isinstance(inner.body, list) else [inner.body]
            free = (loaded_names(body) & targets) - params
            out += [(inner.lineno, "late-binding", name) for name in sorted(free)]
    return out


def usage_checks(tree, path):
    """assert in server modules, open() without encoding, unused imports and unused locals."""
    out = []
    server_module = "/server/" in path and "/rehearsal-kit/" not in path
    exported = {e.value for n in ast.walk(tree) if isinstance(n, ast.Assign)
                for t in n.targets if isinstance(t, ast.Name) and t.id == "__all__"
                for e in getattr(n.value, "elts", []) if isinstance(e, ast.Constant)}
    reads = loaded_names([tree]) | exported
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert) and server_module:
            out.append((node.lineno, "assert", ast.unparse(node.test)[:80]))
        elif isinstance(node, ast.Call) and getattr(node.func, "id", None) == "open":
            mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
            binary = isinstance(mode, ast.Constant) and "b" in str(mode.value)
            if not binary and not any(k.arg == "encoding" for k in node.keywords):
                out.append((node.lineno, "open-encoding", ast.unparse(node)[:80]))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound = (alias.asname or alias.name).split(".")[0]
                if bound not in reads and alias.name != "*" and not path.endswith("__init__.py"):
                    out.append((node.lineno, "unused-import", bound))
    return out + unused_locals(tree)


def unused_locals(tree):
    """Plain local assignments in a function whose name is never read in it."""
    out = []
    for function in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        reads = loaded_names(function.body)
        declared = {name for n in ast.walk(function) if isinstance(n, (ast.Global, ast.Nonlocal)) for name in n.names}
        for node in ast.walk(function):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                if name not in reads and name not in declared and not name.startswith("_"):
                    out.append((node.lineno, "unused-local", name))
    return out


def check(path):
    """Every report for one file, sorted by line."""
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    tree = ast.parse(source, path)
    found = undefined_names(tree, source, path) + expression_checks(tree) + redefinitions(tree)
    found += late_binding(tree) + usage_checks(tree, path)
    return sorted(set(found))


def main():
    """Check the tracked Python files under studies/ and print the reports."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    files = subprocess.run(["git", "ls-files", "-z", "--", "studies/*.py"], capture_output=True, text=True,
                           check=True).stdout.split("\0")
    report = {path: check(path) for path in sorted(f for f in files if f)}
    counts = {}
    for path, found in report.items():
        for line, kind, detail in found:
            counts[kind] = counts.get(kind, 0) + 1
            print(f"{'ERROR' if kind in ERRORS else 'warn '} {path}:{line} {kind} {detail}")
    print(f"{len(report)} files; " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as out:
            json.dump({p: [list(f) for f in found] for p, found in report.items()}, out, indent=1)
    sys.exit(1 if any(kind in ERRORS for found in report.values() for _, kind, _ in found) else 0)


if __name__ == "__main__":
    main()
