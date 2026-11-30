# Development and release qualification

LeanContext 0.5.1 responds to the measured integration overhead of v0.5.0.
Historical v0.2.0/v0.4.0/v0.5.0 artifacts and verification evidence remain
available at their original tags and releases. The source tree does not contain stale generated distributions.

The GitHub Actions workflow runs the complete unittest suite with the optional
pytest fixture dependency across Ubuntu, Windows and macOS on Python 3.11,
3.12, 3.13 and 3.14. POSIX-only process-group tests are skipped on Windows;
symlink tests skip there only when creating a link is denied. This matrix
tests ordinary supported foreground commands. It does not establish native
Windows descendant-process termination, or authenticated Codex/Claude behavior.

After all matrix jobs pass, a Linux packaging job builds the wheel and zipapp,
creates the source distribution and SHA-256 manifests, verifies module byte
identity and checksums, then exercises the wheel and zipapp from an isolated
virtual environment. It uploads CI artifacts. For the explicitly designated v0.5.1 release commit on
main, a separate publication job with release-only write access downloads the
verified artifacts, checks their manifest, and creates the GitHub release.

Qualification of the development heads before promotion:

- [v0.3 matrix and packaging](https://github.com/WebWalker3D/Lean-Context/actions/runs/46211319273)
- [v0.4 matrix and packaging](https://github.com/WebWalker3D/Lean-Context/actions/runs/46213356274)
- [v0.5.0 release qualification](https://github.com/WebWalker3D/Lean-Context/actions/runs/46318163405)
- [v0.5.1 correction matrix and packaging](https://github.com/WebWalker3D/Lean-Context/actions/runs/46396668580)

The final release commit is also subject to the same CI matrix and packaging
gate. The Linux synthetic repeated-diagnostic benchmark runs in CI and is
not an authenticated agent test. See [v0.5.1 release notes](RELEASE_0.5.1.md).
The [frontier CLI benchmark report](FRONTIER_BENCHMARKS.md) documents measured
v0.5.0 behavior, including the negative results. Corrected v0.5.1 provider-token
savings have not been established.

Local reproduction:

    python -m pip install "pytest>=9,<10" build
    python -m unittest discover -v
    python -m build
    python scripts/build_release.py
    python scripts/verify_release.py

The build derives its version from pyproject.toml and rejects a mismatch with
the package version. Use a clean dist/ for release builds. Do not treat
historical benchmark or VERIFICATION.json evidence as a new release's results.

## Optional PyPI publication

The GitHub release does not automatically publish to PyPI. After confirming
ownership/availability of the project name on PyPI, configure a Trusted
Publisher with owner `WebWalker3D`, repository `Lean-Context`, workflow
`publish-pypi.yml`, and GitHub environment `pypi`. Restrict that environment to
approved maintainers and the main branch. Run the workflow manually from main
with the published stable release tag. It downloads the exact release assets,
verifies checksums, module identity, isolated startup and package metadata,
then publishes only the wheel and sdist using PyPI OIDC in a separate job.
No API token or automatic publication is configured.

See [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/).
