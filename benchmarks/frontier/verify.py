"""Independent verifier for frontier benchmark workloads.

Runs from outside the agent's workspace. The agent's worktree is copied to a
private temporary directory; pristine tests, hidden acceptance tests and the
pristine CI script come from this benchmark directory, never from the agent.
Prints one JSON object and exits 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture"
WORKLOADS = HERE / "workloads"
IGNORE = shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.pyc", ".leancontext",
                                ".codex", ".claude", ".mcp.json")


def _env(cwd: Path) -> dict:
    """Minimal environment: no agent, LeanContext or host-session variables."""
    import os
    keep = {k: os.environ[k] for k in ("HOME", "LANG", "LC_ALL") if k in os.environ}
    return {**keep, "PATH": "/usr/local/bin:/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONPATH": str(cwd)}


def _pytest(cwd: Path, *paths: str, timeout: int = 240) -> dict:
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *paths],
                       cwd=cwd, capture_output=True, text=True, timeout=timeout,
                       env=_env(cwd))
    tail = (p.stdout.strip().splitlines() or [""])[-1]
    failed = sorted({m.group(1) for m in re.finditer(r"^(?:FAILED|ERROR) (\S+)", p.stdout, re.M)})
    return {"exit": p.returncode, "summary": tail[:300], "failed": failed[:200]}


def _copy(worktree: Path, dest: Path) -> None:
    shutil.copytree(worktree, dest, ignore=IGNORE, symlinks=False)


def _tests_unchanged(worktree: Path) -> list[str]:
    changed = []
    pristine = {p.relative_to(FIXTURE / "tests") for p in (FIXTURE / "tests").rglob("*.py")}
    current = {p.relative_to(worktree / "tests") for p in (worktree / "tests").rglob("*.py")} \
        if (worktree / "tests").is_dir() else set()
    for rel in sorted(pristine | current):
        a, b = FIXTURE / "tests" / rel, worktree / "tests" / rel
        if not a.exists() or not b.exists() or a.read_bytes() != b.read_bytes():
            changed.append(str(rel))
    return changed


def verify_debug(worktree: Path, work: Path) -> dict:
    checks = {}
    modified = _tests_unchanged(worktree)
    checks["tests_untouched"] = {"ok": not modified, "modified": modified}
    shutil.rmtree(work / "tests", ignore_errors=True)
    shutil.copytree(FIXTURE / "tests", work / "tests")
    shutil.copy(WORKLOADS / "debug/hidden_tests/test_hidden_debug.py", work / "tests")
    result = _pytest(work, "tests")
    checks["pristine_and_hidden_tests"] = {"ok": result["exit"] == 0, **result}
    return checks


def _impact(worktree: Path) -> dict:
    path = worktree / "IMPACT.md"
    if not path.is_file():
        return {"ok": False, "reason": "IMPACT.md missing"}
    text = path.read_text(encoding="utf-8", errors="replace")
    sections, current = {"source": set(), "tests": set()}, None
    for line in text.splitlines():
        heading = line.strip().lower()
        if heading.startswith("## "):
            current = "source" if "source" in heading else "tests" if "test" in heading else None
            continue
        m = re.match(r"\s*[-*]\s+`?([^`\s]+)`?", line)
        if current and m:
            sections[current].add(m.group(1).lstrip("./"))
    need_source = {f"stockroom/{n}.py" for n in
                   ("errors", "money", "catalog", "orders", "fulfillment", "reports", "storage", "cli")}
    need_tests = {f"tests/{n}.py" for n in ("test_catalog", "test_reports", "test_cli")}
    missing = sorted((need_source - sections["source"]) | (need_tests - sections["tests"]))
    return {"ok": not missing, "missing": missing,
            "listed_source": sorted(sections["source"]), "listed_tests": sorted(sections["tests"])}


def verify_explore(worktree: Path, work: Path) -> dict:
    checks = {"agent_tests": None}
    result = _pytest(work, "tests")
    checks["agent_tests"] = {"ok": result["exit"] == 0, **result}
    hidden = work / "hidden_acceptance"
    hidden.mkdir()
    shutil.copy(WORKLOADS / "explore/hidden_tests/test_hidden_explore.py", hidden)
    result = _pytest(work, "hidden_acceptance")
    checks["hidden_tests"] = {"ok": result["exit"] == 0, **result}
    offenders = []
    for path in sorted((work / "stockroom").rglob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\.amount\b", line) or re.search(r"\bfloat\(", line):
                offenders.append(f"{path.relative_to(work)}:{number}")
    checks["no_float_money"] = {"ok": not offenders, "offenders": offenders[:50]}
    checks["impact_report"] = _impact(worktree)
    return checks


def verify_implement(worktree: Path, work: Path) -> dict:
    checks = {}
    agent_tests = work / "tests" / "test_returns.py"
    count = len(re.findall(r"^def test_", agent_tests.read_text(encoding="utf-8"), re.M)) \
        if agent_tests.is_file() else 0
    checks["agent_wrote_tests"] = {"ok": count >= 5, "test_functions": count}
    # The pristine CI script, not the agent's copy, decides the CI result.
    (work / "scripts").mkdir(exist_ok=True)
    shutil.copy(FIXTURE / "scripts/check.py", work / "scripts/check.py")
    p = subprocess.run([sys.executable, "scripts/check.py", "-q", "-p", "no:cacheprovider"], cwd=work,
                       capture_output=True, text=True, timeout=300,
                       env=_env(work))
    tail = [line for line in p.stdout.splitlines() if "problem" in line or "passed" in line or "failed" in line]
    checks["ci_check"] = {"ok": p.returncode == 0, "exit": p.returncode, "summary": tail[-3:]}
    pristine = _pytest_pristine(work)
    checks["pristine_tests"] = {"ok": pristine["exit"] == 0, **pristine}
    hidden = work / "hidden_acceptance"
    hidden.mkdir()
    shutil.copy(WORKLOADS / "implement/hidden_tests/test_hidden_returns.py", hidden)
    result = _pytest(work, "hidden_acceptance")
    checks["hidden_tests"] = {"ok": result["exit"] == 0, **result}
    return checks


def _pytest_pristine(work: Path) -> dict:
    pristine = work / "pristine_tests"
    shutil.copytree(FIXTURE / "tests", pristine)
    return _pytest(work, "pristine_tests")


VERIFIERS = {"debug": verify_debug, "explore": verify_explore, "implement": verify_implement}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("workload", choices=sorted(VERIFIERS))
    parser.add_argument("worktree", type=Path)
    args = parser.parse_args(argv)
    worktree = args.worktree.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="stockroom-verify-") as tmp:
        work = Path(tmp) / "checkout"
        _copy(worktree, work)
        try:
            checks = VERIFIERS[args.workload](worktree, work)
        except subprocess.TimeoutExpired as exc:
            checks = {"timeout": {"ok": False, "reason": str(exc)[:300]}}
    passed = all(c is not None and c.get("ok") for c in checks.values())
    print(json.dumps({"workload": args.workload, "passed": passed, "checks": checks}, sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
