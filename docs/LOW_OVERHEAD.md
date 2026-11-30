# Low-overhead integration after the v0.5.0 benchmarks

The first real A/B study found no demonstrated token benefit on the tested
workloads and an increase in all six valid Codex pairs. Those results are
retained unchanged in FRONTIER_BENCHMARKS.md and benchmarks/frontier/results.
This is a targeted integration correction, not evidence of improved provider
usage yet.

## Migrate an existing project

Use the v0.5.1 package or zipapp, not the existing 0.5.0 binary. Stop active agents before changing their managed settings.

    leancontext upgrade --root . --agent both --profile balanced --no-mcp --no-hooks --dry-run
    leancontext upgrade --root . --agent both --profile balanced --no-mcp --no-hooks
    leancontext doctor --full

The default managed block is intentionally short. Use native tools for reads,
searches, edits and small commands. For likely noisy tests/builds/logs, use the
wrapper once. Retrieve only missing diagnostic groups as necessary, not every
failure traceback by default. No runtime daemon or model request is added.

MCP is optional: use --mcp to retain it if a specific archive or batched symbol
workflow benefits. Normal wrapping does not depend on Codex project trust.
No global trust, sandbox, approval or permission setting is changed. Unowned
or customized MCP entries require manual review; the installer refuses to
delete them. Existing separately opted-in Claude hooks are refreshed unless
explicitly disabled with --no-hooks. Restart hosts to reload their project
instructions and optional server configuration.

## Cache location

Setup and upgrade default to .leancontext/state inside the configured project,
with an anchored /state/ rule in .leancontext/.gitignore. This avoids the
observed home-cache write denial in workspace-write sandboxes. The installer
refuses a known tracked state directory and unsafe symlink paths. Do not force
add the private state to Git. The existing global archive is not moved or
deleted. If you need its older references, use the reported previous path
with --state-dir, or retain global storage with --cache-location global.
An explicit LEANCONTEXT_CACHE_HOME or --state-dir still wins. Unconfigured
projects retain the original global cache behavior.

## Budgets and evidence

MCP accepts integer max_chars requests and clamps to 512–12000 with a visible
notice; source and line recall preserve continuations. Mandatory semantic
evidence may exceed its target. Balanced keeps a complete representative of
each distinct recognized diagnostic group instead of making the agent fetch
the representative later. A pytest group whose frames and marked source
match an earlier group shows only the lines that differ (parameter values,
assertion details), so every trace line is still present. Traces come first
and the summary, failure index and recall reference last, so piping the
result through `tail` keeps every failure identity. Explicit progressive or aggressive operation may
defer whole blocks. For small auto-detected diagnostics where the exact
original presentation is shorter, balanced returns that presentation with
the diagnostic snapshot reference. Balanced also passes through unchanged
UTF-8 success stdout up to 2048 bytes when it fits, without extra framing;
the explicit --plain-small switch retains its 512-byte threshold. Original
streams are still archived and exit status is preserved.

## Next measurement

No paid or authenticated CLI trials are run as part of this correction.
The benchmark harness now invokes the pinned treatment launcher's own
installer when specified, so the historical 0.5.0 script reproduces that
version's defaults. New manifests can opt in to MCP with "mcp": true;
current wrapper-only treatment should omit MCP activation arguments or set
"mcp": false with a compatible pinned launcher. Keep the same tasks,
correctness checks, model/effort and settings, with counterbalanced order.
Start with a limited number of paired diagnostic-heavy trials. Report
negative results as well as positive results; do not infer provider savings
from local instruction or payload byte reductions.
