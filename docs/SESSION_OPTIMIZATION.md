# Session optimization (LeanContext 0.4.0)

LeanContext 0.4.0 includes the v0.3 development work and session-level optimizations. These are
opt-in tools, not automatic agent context management. No new runtime
dependency, service, model call, permission change, or global setting is
required by the default path.

## Differential diagnostics

Capture a baseline with a normal wrapped test run and keep its immutable
diagnostic snapshot reference. Compare a later run explicitly:

    leancontext run --root PROJECT --compare-to BEFORE_REF -- pytest -v
    leancontext diff-diagnostics BEFORE_REF AFTER_REF --root PROJECT

The second form never runs either command. The first always runs the requested
command, preserves exit status and raw streams, then compares recognized
inventories. If a baseline is unavailable or formats are incompatible, the
normal view is retained. Use the same test selection and reporter settings.

Identity uses literal label, phase and status. Identical observed detail,
traceback, signature and message are paired before changed records, including
duplicates. A prior record not found now is not proof of a fix; it could have
been deselected or never run. Only an unambiguous displayed pytest PASSED
record in a completed recognized inventory is counted as observed passing for
a prior call-phase failure. Setup, teardown and collection errors are not
resolved by that observation. Custom reporters may be incomplete.

Plain text gives every newly observed/changed ID and whole evidence that fits
the target, with full before/after references. JSON additionally contains all
mappings and deferred IDs. Full current and prior inventories and exact
details remain accessible through diagnostics and recall-many. JSON is intended
for automation; it can exceed the plain-text payload because it includes the
mapping. The MCP operation diff_diagnostics accepts before_ref and after_ref.

## Acknowledged evidence receipts

There is no inference that an agent remembers old evidence. Explicitly choose
a local session ID and a context epoch, then acknowledge only a receipt whose
evidence is still visible to the agent:

    leancontext run --session-id coding --epoch 1 -- make test
    leancontext run --session-id coding --epoch 1 --known-ref RECEIPT -- make test
    leancontext context --session-id coding --epoch 1 read src/app.py --start 1 --end 80
    leancontext context --session-id coding --epoch 1 --known-ref RECEIPT read src/app.py --start 50 --end 120

A run executes again before comparison. Exact raw streams, exit status,
command/cwd, rendering and budget policy must match for repeat suppression.
The new status and raw references still appear. For source, overlapping lines
are omitted only when the acknowledged receipt covers them and the freshly
read file hash matches; exact repeated displayed search results may also be
reused. A changed source hash disables overlap suppression. Unobserved files
are not asserted unchanged. Reduced overlap responses do not issue a receipt
claiming that the full range was displayed. Missing or pruned receipts fail
open. Reset the epoch and stop acknowledging old receipts after host context
compaction or uncertainty. The host is not modified to force this.

The MCP source operations accept session_id, epoch and known_refs. Receipt
and returned-view references are local artifacts; use ordinary recall to
recover them. A receipt does not establish provider cache hits. Receipt
overhead is included in the local ledger.

## Symbol inspection and incremental indexing

    leancontext context inspect-symbol NAME --indexed --glob 'src/*'
    leancontext context index --glob '*.py' --page-files 250
    leancontext context inspect-symbol NAME --indexed --after 'src/last.py'

The single request ranks Python AST definitions, calls, imports, references
and candidate tests, and returns exact current lines. Other languages or
unparseable Python use explicitly labeled lexical candidates, not resolved
references. Imports in definition files are context, not proven dependencies;
read exact current source before edits. A long definition may be returned as
a location with a header line rather than its full body.

Indexing is optional. Parser metadata is cached by content digest and language
suffix; source bodies are not cached in the index. Each page rediscovers
eligible files using Git semantics where available, rereads and hashes
current source, and reuses metadata only after validation. New and changed
files are parsed; deleted or ignored files are not returned. A private
content-addressed metadata cache may retain old entries; removing the
symbol-index-v1 directory from the project state cache rebuilds it. The
default secret/generated exclusions still apply. No embeddings or database.

Explicit paged discovery is bounded to 50,000 entries and 64 MiB of Git path
data; each page has at most 1,000 files, a 16 MiB content scan and a local time
limit. Follow next_after on a stable working tree, or narrow the glob/root if
discovery itself is limited. Pagination is not a snapshot of a changing
repository; restart when its path set changes. Per-page result/metadata caps
are disclosed. The index avoids repeated AST/lexical parsing, not all file
reads, and does not yet resolve cross-language dependency graphs. MCP operations:
inspect_symbol (symbol, indexed, glob, after, page_files, limit) and index.

## Adaptive budgets

    leancontext run --adaptive --token-budget 1000 -- pytest -v
    leancontext context --adaptive --token-budget 600 inspect-symbol NAME
    leancontext run --token-budget 1000 --encoding o200k_base -- npm test

Adaptive mode reduces successful/generic and discovery targets; aggressive or
explicit progressive mode may defer whole representative blocks, not recognized
failure IDs. Balanced keeps distinct representatives to avoid needless recovery.
Existing default behavior is unchanged. Token targets are soft and may be
exceeded to preserve mandatory evidence and continuations. Re-rendering a
capture never reruns the process. Source requests start from a conservative
character target, then measure the emitted text; exact whole-line evidence
and required cursor notices take priority over the target.

Without an encoding the count is the ceiling of UTF-8 bytes divided by four,
an explicitly rough estimate. Optional exact o200k_base or cl100k_base
counts require the existing metrics extra (tiktoken), including the named
encoding data in its cache (loading it may need network access on first use).
Exact BPE counts cover local rendered text, not provider framing, cache
pricing or hidden reasoning. No tokenizer dependency is loaded by default.

## Session accounting and controlled A/B trials

    leancontext report --session-id coding --epoch 1
    leancontext report --session-id coding --session treated.jsonl --baseline-session base.jsonl
    leancontext benchmark benchmark.json --output /private/new-results-dir
    leancontext benchmark benchmark.json --output /private/new-results-dir --apply

Tag runs and recovery commands with the same session ID/epoch; MCP requests
can supply the same scope. Reports can filter the local ledger; untagged
events remain unassigned. Source-view savings compare the ordinary returned
view to the actual receipt/deduplicated view, not hypothetical full-file
reads. Recovery costs are charged to uniquely attributable source evidence
or the capture/global bucket; other output and measurement methods are
reported separately. Actual observed provider counters are read only from
explicitly supplied logs. Direct/bypassed commands, hidden attempts, transport
framing, context replays and other unobserved work are not fabricated.

The benchmark manifest (see integrations/benchmark.example.json) selects a
trusted local Git repository, full immutable commit, agent argv with exactly
one separate {prompt} placeholder, a fixed prompt, verifier argv, repetition
count, seed, and timeouts. Use a frozen untreated commit, explicitly pin
agent/model/effort/version and cache policy, and choose an independently
controlled verifier that the agent cannot modify. Dependencies, submodules
and environment must already be available or handled by the explicit argv.
The harness does not discover credentials or session files. It does not turn
off unrelated global agent integrations; that must be controlled by the
operator.

Dry-run checks the commit and produces a reproducible paired schedule without
invoking agents or creating worktrees. Apply explicitly invokes the trusted
argv (may incur provider charges). Each trial begins with a clean detached
worktree at the same commit, installs LeanContext only in the treatment,
uses isolated local LeanContext caches, and independently grades the result.
It archives stdout/stderr, specified relative JSONL logs, tracked diff,
untracked path status, local ledger, timing and observed provider usage in
a new private output directory. Untracked contents are not included in the
tracked diff. The original checkout is never edited by the harness, and
trial worktrees are removed after recording results; failed cleanup is
reported. All trials, including failures and unknown usage, remain in the
report. Do not publish these logs without reviewing them for sensitive data.

The verifier must be independent; merely running tests modified by the
agent does not establish correctness. Pass rate, observed total tokens and
tokens per correct solution are reported separately. Missing counters are
null, not zero. Worktree fixture tests use a local synthetic agent; no
authenticated model A/B has been performed to qualify this release.

Run the deterministic local repeated-diagnostics demonstration with
python -m benchmarks.session. Its results are payload measurements on a
synthetic workload, not paid model usage or evidence of task success.
