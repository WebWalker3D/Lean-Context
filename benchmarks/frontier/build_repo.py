"""Materialize the untreated stockroom benchmark repository with fixed commits.

Commit identities and dates are pinned so the same bytes always produce the
same commit hashes. The repository never contains LeanContext configuration.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture"
WORKLOADS = HERE / "workloads"
IGNORE = shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc")
_ENV = {"GIT_AUTHOR_NAME": "Stockroom Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Stockroom Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+00:00", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+00:00",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def materialize(dest: Path, workload: str | None = None, *, reference: bool = False) -> Path:
    """Copy the fixture (plus a workload's start overlay or reference) to dest."""
    shutil.copytree(FIXTURE, dest, ignore=IGNORE)
    if workload == "debug" and not reference:
        shutil.copytree(WORKLOADS / "debug/overlay", dest, dirs_exist_ok=True, ignore=IGNORE)
    if reference and workload in ("explore", "implement"):
        shutil.copytree(WORKLOADS / workload / "reference", dest, dirs_exist_ok=True, ignore=IGNORE)
    return dest


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, **_ENV}).stdout.strip()


def build(dest: Path) -> dict:
    dest = dest.resolve()
    if dest.exists():
        raise SystemExit(f"{dest} already exists; choose a new path")
    materialize(dest)
    _git(dest, "init", "-q", "-b", "main")
    (dest / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n*.pyc\nstockroom.json\n")
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", "stockroom 1.4.0")
    base = _git(dest, "rev-parse", "HEAD")
    shutil.copytree(WORKLOADS / "debug/overlay", dest, dirs_exist_ok=True, ignore=IGNORE)
    _git(dest, "checkout", "-q", "-b", "refactor")
    _git(dest, "add", "-A")
    _git(dest, "commit", "-q", "-m", "Refactor money, stock and order internals")
    refactor = _git(dest, "rev-parse", "HEAD")
    _git(dest, "checkout", "-q", "main")
    return {"repo": str(dest), "commits": {"explore": base, "implement": base, "debug": refactor}}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dest", type=Path)
    print(json.dumps(build(parser.parse_args().dest), indent=2))


if __name__ == "__main__":
    main()
