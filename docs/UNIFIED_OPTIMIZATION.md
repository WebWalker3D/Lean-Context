# Unified optimization (v0.5.0)

## Project policy

    leancontext setup --root /path/to/project --agent both --profile balanced
    leancontext profile --root /path/to/project
    leancontext profile aggressive --root /path/to/project --dry-run

A managed configuration file at .leancontext/config.json accepts only a
version, profile, cache_location and numeric storage settings. There are no executable
commands, permission changes or model selections in this file. Review setup's
dry run before applying. Existing profiles are preserved by upgrade unless
explicitly changed. Uninstall removes managed host integration but retains
project policy and archived data; use profile conservative to restore default
optimization behavior.

Conservative is the backward-compatible default. Balanced turns on adaptive
views, small-success passthrough, indexed symbol inspection and automatic
comparable pytest baselines. Balanced keeps complete distinct diagnostic
representatives by default; explicit progressive mode can defer them.
Aggressive adds a 1000-token soft target for
eligible views. Exact source reads and recovery still prioritize requested
evidence. Explicit per-invocation profile or Boolean overrides win.
MCP accepts profile, adaptive and indexed options. Existing model settings
and host permission rules are not modified.

With no explicit root, CLI operations find the nearest configured project
without crossing an intervening Git repository boundary. A normal wrapped
command runs in the actual working directory; explicit --root retains the
previous root-as-cwd behavior. Use --cwd relative to root to select a
subdirectory. MCP and installed Claude hooks use the registered project root.

## Comparable baselines

    leancontext run --compare-last -- pytest -v
    leancontext run --compare-last -- pytest -v
    leancontext run --no-compare-last -- pytest -v

Balanced and aggressive enable compare-last. A previous baseline is selected
before execution, never substituted for execution. Matching is deliberately
restricted to direct pytest or python -m pytest invocations. The key includes
exact argv and cwd, project namespace, executable identity and metadata,
environment digest, parser strategy, session ID, and bounded root/ancestor
pytest configuration digests. External config overrides and ambiguous
executable/PATH cases fall back to ordinary rendering. No raw environment
values are persisted by the baseline index.

Complete captured pytest inventories, including a recognized all-pass
inventory, are eligible; timeouts, output caps and incomplete/unknown
inventories are not new automatic baselines. A changed configuration or
selection key does not reuse an unrelated pointer. The preceding completed
qualified snapshot is retained through an unqualified run. Concurrent
identical runs compare to their respective prior observed pointer; last
qualified completion wins. Matching does not prove identical collection:
test files and plugin behavior can change during development. A missing record
does not mean fixed. Only explicit observed passing records are counted as
passing. Full snapshots and raw streams remain recoverable. Invalid, missing,
or pruned pointers fail open. Other reporters can use explicit compare-to.

## Managed sessions

    leancontext session start --id coding
    leancontext run --session-id coding -- pytest -v
    leancontext context --session-id coding inspect-symbol target
    leancontext report --session-id coding
    leancontext session status --id coding
    leancontext session reset --id coding
    leancontext session end --id coding

The session registry keeps a random context epoch for each explicit managed ID.
Set LEANCONTEXT_SESSION_ID explicitly in the environment of the CLI/MCP host
if desired. Legacy explicit session-id/epoch pairs are still accepted. Reset
rotates the epoch; stale explicit epochs are rejected. Ended managed IDs
cannot be reused. No automatic receipt acknowledgment occurs, even under
aggressive policy. Acknowledge a receipt only when its displayed evidence
is still in context. Host compaction is not detected by assuming elapsed time
or a persistent process. Reset the session after compaction or uncertainty.

Batch accepts session-id, epoch and explicit known-ref arguments. Differential
and exact repeat receipt handling can coexist; the reduced response retains
current command status and comparison refs/counts. No command is skipped.

The installed Claude hook passes its registered root and records the host
session identifier in usage events when supplied. Host epoch is unknown;
hook results do not establish a managed session or receipt acknowledgment.
Only recognized eligible successful tool responses may be replaced; actual
host output completeness remains unknown. No automatic Codex interception or
authenticated host verification is claimed.

## Dashboard and local adoption

    leancontext dashboard
    leancontext dashboard --session-id coding --json
    leancontext doctor --full

The dashboard reports signed net capture byte savings, recovery costs, source
view reuse against a separate ordinary-view denominator, automatic baseline
events, deduplication, local invocation origins and storage. Its token estimate
is bytes/4, not provider tokens. Explicit session logs may be supplied using
--session and --baseline-session. The doctor reports local config, installed
host versions, canary, policy, storage and recorded local events. A shared MCP
ledger does not identify the authenticated host. Direct bypassed commands,
unobserved provider calls, trust prompts and actual quota usage remain unknown.
No frontier-model benchmark is run in v0.5.0.

## Storage safety and ledger packing

    leancontext storage status
    leancontext storage configure --max-mb 1024 --retain-days 30 --index-days 30 --ledger-days 7
    leancontext storage configure --max-mb 1024 --retain-days 30 --index-days 30 --ledger-days 7 --apply
    leancontext storage clean
    leancontext storage clean --to-limit
    leancontext storage compact

The default size target is 1024 MiB per project. It is advisory: no automatic
pruning, no hard limit that invalidates evidence mid-run. Retention is based
on file modification age; an index entry may be rebuilt if removed.
Cleanup previews eligible artifact pairs, old symbol cache entries and
baseline pointers. With --to-limit, oldest eligible entries are selected
only until the target is reached. Retention floors are never overridden
to meet a size target, and the report may show remaining overage.

Stop clients and finish all managed sessions before applying maintenance.
Explicit managed active sessions conservatively protect all project artifacts,
not just recorded references. Invalid session records block deletion as
well. Legacy unregistered scopes and unknown host sessions are not liveness
proof; the operator must keep those clients idle. The short maintenance guard
coordinates session transitions and explicit maintenance, not ordinary
command execution. If a process crashes while holding maintenance.guard,
verify no maintenance or transition remains active before manually removing
that file. No background service is involved.

    leancontext storage compact --apply
    leancontext storage clean --to-limit --apply

Ledger compaction packs bounded groups of valid old loose event files into
immutable gzip JSONL files with a digest in their name. It verifies each
pack before unlinking unchanged originals. Reports and stats read both
formats and deduplicate by original event ID, so a crash leaving both
copies does not count events twice. Corrupt packs and invalid individual
events are disclosed; invalid events are not silently deleted. Packs are
not automatically pruned. Backup the private state if long-term evidence is
important. Legacy prune --apply now obeys the same active-session fence.
