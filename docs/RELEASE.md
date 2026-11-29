# Development and release qualification

The current development version on the session-optimization branch is 0.4.0.dev0; no stable release is implied.
Published 0.2.0 artifacts remain unchanged.

The GitHub Actions workflow runs the complete unittest suite with the optional
pytest fixture dependency across Ubuntu, Windows and macOS on Python 3.11,
3.12, 3.13 and 3.14. POSIX-only process-group tests are skipped on Windows;
symlink tests skip there only when creating a link is denied. This matrix
tests ordinary supported foreground commands. It does not establish native
Windows descendant-process termination, or authenticated Codex/Claude behavior.

After all matrix jobs pass, a Linux packaging job builds the wheel and zipapp,
creates the source distribution and SHA-256 manifests, verifies module byte
identity and checksums, then exercises the wheel and zipapp from an isolated
virtual environment. It uploads CI artifacts, not a public GitHub release.
Release publishing and promotion from the development version remain explicit.

Local reproduction:

    python -m pip install "pytest>=9,<10" build
    python -m unittest discover -v
    python -m build --wheel
    python scripts/build_release.py
    python scripts/verify_release.py

The build derives its version from pyproject.toml and rejects a mismatch with
the package version. Use a clean dist/ for release builds. Do not treat
historical benchmark or VERIFICATION.json evidence as a new release's results.
