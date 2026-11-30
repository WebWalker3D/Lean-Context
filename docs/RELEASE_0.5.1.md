# LeanContext v0.5.1 — Benchmark evidence and lower-overhead integration

This release publishes the first authenticated frontier CLI benchmark results
for v0.5.0 and addresses the product problems uncovered by those measurements.
It does **not** claim that the revised integration has demonstrated provider-token savings.

## What we learned

24 fresh Claude Code and Codex CLI trials were executed; 20 were valid and
four were blocked by Claude's usage limit. All valid trials passed independent
correctness verification.

| Host | Valid pairs | Total tokens | Excluding cache reads | Tool calls | Correctness |
| --- | ---: | ---: | ---: | ---: | --- |
| Claude Code | 4 | -14.7% | +9.1% | -5.1% | 4/4 in both arms |
| Codex CLI | 6 | +39.7% | +30.0% | +126% | 6/6 in both arms |

No demonstrated saving on these workloads. Claude's total-token difference
is inconclusive; Codex used more total tokens in all six valid pairs.
The measured treatment was v0.5.0 balanced, not the corrected release.

[Full benchmark report and limitations](https://github.com/WebWalker3D/Lean-Context/blob/main/docs/FRONTIER_BENCHMARKS.md)

## Product corrections

- Minimal wrapper-only installation by default; native reads, searches and edits preferred.
- Much shorter managed instructions, and optional MCP with no automatic trust or permission changes.
- Git-excluded project-local cache to address workspace-write sandbox restrictions.
- Oversized MCP character requests are clamped with visible continuation notices rather than rejected.
- Balanced mode retains complete distinct diagnostic representatives by default to reduce unnecessary recovery.
- Unchanged small successful stdout can pass through without wrapper framing.
- Historical benchmark harness and audit corrections, reproducible workloads, independent verifiers and sanitized results.
- Local regressions for migration, optional MCP, cache exclusion, diagnostic evidence and cross-platform behavior.

## Upgrade existing projects

Install the new verified wheel or zipapp first, stop the coding agents, and run:

```bash
leancontext upgrade --root . --agent both --profile balanced --no-mcp --no-hooks --dry-run
leancontext upgrade --root . --agent both --profile balanced --no-mcp --no-hooks
leancontext doctor --full
```

Review the dry run. Custom or unrecognized MCP entries are refused for manual
review; unrelated settings and previous global archives are retained. Restart
the agents to load the new instructions. Use `--mcp` only if the optional
archive/symbol workflow is useful. An explicit cache override remains available.

[Migration and evidence handling](https://github.com/WebWalker3D/Lean-Context/blob/main/docs/LOW_OVERHEAD.md)

## Qualification

The correction branch passed the complete Linux/macOS/Windows Python 3.11–3.14
matrix and distribution verification before promotion. Publication is gated
on the same checks for this stable release commit.
There are no new mandatory runtime dependencies or model requests by default.
Native Windows descendant-process termination remains unqualified.

The next step is a controlled repeat benchmark of this minimal integration,
not additional speculative features. No new paid-model trials were conducted
during this correction.

Thanks to the contributors whose work remains part of this release.
