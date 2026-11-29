# Development and release qualification

LeanContext 0.4.0 is the combined v0.3/v0.4 release. Historical v0.2.0
artifacts and verification evidence remain available at their original tag and
release. The source tree does not contain stale generated distributions.

The GitHub Actions workflow runs the complete unittest suite with the optional
pytest fixture dependency across Ubuntu, Windows and macOS on Python 3.11,
3.12, 3.13 and 3.14. POSIX-only process-group tests are skipped on Windows;
symlink tests skip there only when creating a link is denied. This matrix
tests ordinary supported foreground commands. It does not establish native
Windows descendant-process termination, or authenticated Codex/Claude behavior.

After all matrix jobs pass, a Linux packaging job builds the wheel and zipapp,
creates the source distribution and SHA-256 manifests, verifies module byte
identity and checksums, then exercises the wheel and zipapp from an isolated
virtual environment. It uploads CI artifacts. For the explicitly designated v0.4.0 release commit on
main, a separate publication job with release-only write access downloads the
verified artifacts, checks their manifest, and creates the GitHub release.

Qualification of the development heads before promotion:

- [v0.3 matrix and packaging](https://github.com/WebWalker3D/Lean-Context/actions/runs/46211319273)
- [v0.4 matrix and packaging](https://github.com/WebWalker3D/Lean-Context/actions/runs/46213356274)

The final release commit is also subject to the same CI matrix and packaging
gate. The Linux synthetic repeated-diagnostic benchmark runs in CI and is
not an authenticated agent test. See [release notes](RELEASE_0.4.0.md).

Local reproduction:

    python -m pip install "pytest>=9,<10" build
    python -m unittest discover -v
    python -m build --wheel
    python scripts/build_release.py
    python scripts/verify_release.py

The build derives its version from pyproject.toml and rejects a mismatch with
the package version. Use a clean dist/ for release builds. Do not treat
historical benchmark or VERIFICATION.json evidence as a new release's results.
