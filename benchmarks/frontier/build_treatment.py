"""Rebuild a pinned LeanContext treatment zipapp from a git ref.

run_program.py expects each TREATMENTS entry at
~/.local/share/leancontext-<name>/leancontext.pyz. The builds are not kept in
the repository, so recreate one before running the program, e.g.:

    python3 benchmarks/frontier/build_treatment.py v0.5.0 0.5.0
    python3 benchmarks/frontier/build_treatment.py v0.5.1 0.5.1
    python3 benchmarks/frontier/build_treatment.py 1b1a735 0.5.1-1b1a735

The code is identical to the builds used in the studies, but zip metadata
(timestamps) differs, so the sha256 values recorded in the reports will not
match a rebuild. The 0.5.0 study used the released zipapp from that tag.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import subprocess
import tarfile
import tempfile
import io
import zipapp

SOURCE_ROOT = Path(__file__).resolve().parents[2]


def build(ref: str, name: str, dest_root: Path, *, force: bool = False) -> Path:
    dest = dest_root / f"leancontext-{name}" / "leancontext.pyz"
    if dest.exists() and not force:
        # e.g. ~/.local/share/leancontext-0.5.0 may be a real installation.
        raise SystemExit(f"{dest} already exists; pass --force to replace it")
    archive = subprocess.run(["git", "-C", str(SOURCE_ROOT), "archive", ref, "leancontext"],
                             check=True, capture_output=True).stdout
    with tempfile.TemporaryDirectory(prefix="leancontext-treatment-") as tmp:
        root = Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(root, filter="data")
        (root / "__main__.py").write_text("from leancontext.cli import main\nraise SystemExit(main())\n")
        dest.parent.mkdir(parents=True, exist_ok=True)
        zipapp.create_archive(root, target=dest, interpreter="/usr/bin/env python3", compressed=True)
    return dest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("ref", help="git tag or commit, e.g. v0.5.1")
    parser.add_argument("name", help="TREATMENTS key, e.g. 0.5.1")
    parser.add_argument("--dest-root", type=Path, default=Path.home() / ".local/share")
    parser.add_argument("--force", action="store_true", help="replace an existing build")
    args = parser.parse_args()
    dest = build(args.ref, args.name, args.dest_root, force=args.force)
    version = subprocess.run(["/usr/bin/python3", str(dest), "--version"], capture_output=True, text=True).stdout.strip()
    print(f"{dest}\n{version}\nsha256 {hashlib.sha256(dest.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
