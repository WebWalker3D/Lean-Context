"""CI entry point: unit tests, byte-compilation and lightweight static checks."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "stockroom"


def static_problems(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: dict[str, int] = {}
    used: set[str] = set()
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported[(alias.asname or alias.name).split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "annotations":
                    imported[alias.asname or alias.name] = node.lineno
        elif isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.Attribute):
            root = node
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(root, ast.Name):
                used.add(root.id)
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            problems.append(f"{path.relative_to(ROOT)}:{node.lineno}: bare except")
    exported = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            exported = {elt.value for elt in node.value.elts if isinstance(elt, ast.Constant)}
    for name, line in sorted(imported.items(), key=lambda item: item[1]):
        if name not in used and name not in exported and path.name != "__init__.py":
            problems.append(f"{path.relative_to(ROOT)}:{line}: unused import {name}")
    return problems


def main() -> int:
    print("== unit tests ==", flush=True)
    tests = subprocess.run([sys.executable, "-m", "pytest", *sys.argv[1:]], cwd=ROOT)
    print("== byte-compile ==", flush=True)
    compiled = subprocess.run([sys.executable, "-m", "compileall", "-q", str(PACKAGE)], cwd=ROOT)
    print("== static checks ==", flush=True)
    problems = [p for path in sorted(PACKAGE.rglob("*.py")) for p in static_problems(path)]
    for problem in problems:
        print(problem)
    print(f"{len(problems)} static problem(s)")
    return 1 if tests.returncode or compiled.returncode or problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
