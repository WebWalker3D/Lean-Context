# LeanContext v0.4.0

A combined release of the v0.3 performance/integration work and v0.4 session
optimization work.

## Highlights

- Differential diagnostic reports with explicit new, changed, unchanged,
  observed-passing and not-observed records.
- Opt-in acknowledged session/epoch evidence receipts for repeated command
  output and overlapping unchanged source ranges.
- Ranked source-exact symbol inspection and optional incremental indexing,
  with paged discovery across larger repositories.
- Structured diagnostics for additional test/build/lint/log formats,
  progressive whole-representative recovery and adaptive token targets.
- Local usage analytics and an explicit, isolated Git-worktree A/B harness.
- Safe project upgrade/uninstall, local integration canary, short successful
  output passthrough, and verified cross-platform distributions.
- [PR #2](https://github.com/WebWalker3D/Lean-Context/pull/2): lazy generic
  compaction by Keath Mueller (@KiloMusician), including the exact
  rendered-cost correction and long-line regression coverage.

## Measured results

In the deterministic repeated-diagnostic workload, 1,002 prior records are
compared with 923 current records. 920 are unchanged, three changed, 79
not observed, zero new and zero explicitly observed passing.

- Second full view: 171,696 bytes.
- Second differential view: 1,243 bytes (99.28% smaller).
- Both full views: 358,106 bytes.
- First full view plus differential view: 187,653 bytes (47.60% smaller).

Source: [successful v0.4 development CI](https://github.com/WebWalker3D/Lean-Context/actions/runs/46213356274),
local synthetic payload benchmark. It excludes follow-up recall and provider
framing. Absent records do not establish that tests passed. No authenticated
Codex/Claude savings or quota improvement has been established.

## Qualification and installation

The v0.3 and v0.4 development heads passed Linux, macOS and Windows CI with
Python 3.11–3.14, plus verified wheel, zipapp, source bundle and checksums.
Publication of the release is gated on the same checks for the final main
commit. Windows descendant-process termination is not qualified.

Download the wheel, zipapp or full bundle and verify the SHA-256 manifest.
The zipapp needs no installation: `python3 leancontext.pyz --version`.
Read the [README](https://github.com/WebWalker3D/Lean-Context#readme) and
[session optimization guide](https://github.com/WebWalker3D/Lean-Context/blob/main/docs/SESSION_OPTIMIZATION.md).
No new mandatory runtime dependencies or model requests by default.

Thanks to @KiloMusician for the optimization and contributor test coverage.
