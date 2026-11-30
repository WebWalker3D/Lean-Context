# LeanContext

**Spend frontier-model context on decisions and relevant evidence.**

LeanContext is a deterministic, local context-optimization toolkit for Codex
and Claude Code. It captures verbose command output once, compresses diagnostics
without losing recoverability, avoids repeatedly sending unchanged evidence, and
retrieves relevant source instead of entire files or repositories.

**v0.5.1** responds to the real v0.5.0 frontier benchmarks: native
source tools first, wrapper-only integration by default, optional MCP, workspace
cache, and evidence-first balanced diagnostics. The previous benchmark results
remain below; the revised integration has not yet been re-benchmarked on models.
The v0.4.0 history includes contributor
[PR #2](https://github.com/WebWalker3D/Lean-Context/pull/2).

- Zero model requests and zero third-party Python runtime dependencies by default.
- Exact captured stdout/stderr and recoverable diagnostic evidence.
- No global permission changes, model swaps, or telemetry.
- Python 3.11–3.14; Linux, Windows and macOS CI.
- Opt-in differential reports, acknowledged session evidence reuse, incremental
  symbol indexing, adaptive budgets and controlled agent benchmarks.

The runner is intended for noninteractive foreground commands. Native Windows
descendant-process termination is not yet qualified; use WSL/Linux for workloads
that require process-group termination. Authenticated Codex/Claude behavior and
whole-session provider-token savings have not been independently established.

## Install

Download the [latest published GitHub release](https://github.com/WebWalker3D/Lean-Context/releases/latest). For the low-overhead integration described here, use [v0.5.1](https://github.com/WebWalker3D/Lean-Context/releases/tag/v0.5.1) or the corresponding source checkout.
Choose the self-contained `leancontext.pyz`, the wheel, or the source bundle.
Compare downloaded files with `SHA256SUMS-release.txt`; the bundle also includes
a manifest of its contents.

**No-install zipapp:**

```bash
python3 /absolute/path/leancontext.pyz --version
python3 /absolute/path/leancontext.pyz doctor --canary
python3 /absolute/path/leancontext.pyz setup --root /absolute/path/to/project --agent both --profile balanced
```

**Wheel (in your chosen virtual environment):**

```bash
python3 -m pip install --no-deps leancontext-0.5.1-py3-none-any.whl
leancontext --version
leancontext setup --root /absolute/path/to/project --agent both --profile balanced
```

**pipx (isolated CLI):** after verifying the release wheel, run `pipx install /path/to/leancontext-0.5.1-py3-none-any.whl`. The manual PyPI publication workflow requires maintainer configuration; do not assume the package name on PyPI is this project.

**Source checkout:** clone the repository, then run `python -m leancontext`
from its root, or install it with `python -m pip install .` in a virtual
environment. Generated distributions are published with releases rather than
checked into the source tree. See [release engineering](docs/RELEASE.md) for
local build and verification commands.

Use `--agent codex` or `--agent claude` for one host. Add `--dry-run` to inspect
the proposed changes first. The installer preserves unrelated settings and
creates private backups. Restart the agent inside the project and review its
MCP/trust prompts.

The v0.5.1 setup defaults to a short managed instruction block in `AGENTS.md`
and/or `CLAUDE.md`, with a Git-excluded project-local cache at
`.leancontext/state/`. Native source tools and short commands remain preferred.
Only use the wrapper for likely verbose tests, builds and logs. MCP is opt-in
(`--mcp`); the Claude hook is independently opt-in (`--hooks`).
Use the new launcher when migrating an existing installation:

```bash
leancontext upgrade --root . --agent both --profile balanced --no-mcp --no-hooks --dry-run
leancontext upgrade --root . --agent both --profile balanced --no-mcp --no-hooks
```

Review the dry run first. Only recognized managed entries are removed;
custom servers require manual review. Older global evidence is retained;
the upgrade reports its path for explicit `--state-dir` recovery. Explicit
`LEANCONTEXT_CACHE_HOME` or `--state-dir` overrides remain available.
Restart the host after applying. Adoption is instruction-driven, not
interception, and no global trust or permission setting is changed.

The examples below use the zipapp or the installed `leancontext` command.
See [integration details](docs/INTEGRATIONS.md) for compatibility and removal.

## Unified optimization (v0.5.0)

Choose an explicit project policy once, then use the ordinary commands:

```bash
leancontext setup --root . --agent both --profile balanced
leancontext run -- pytest -v
leancontext run -- pytest -v
leancontext context inspect-symbol run_command
leancontext dashboard
leancontext doctor --full
```

| Profile | Behavior |
| --- | --- |
| conservative (default) | Preserves v0.4.0 defaults; optimization flags remain explicit |
| balanced | Evidence-first diagnostics, adaptive success views, unchanged small-output passthrough, indexed symbol inspection when explicitly requested and automatic qualified pytest baseline comparisons |
| aggressive | Balanced behavior plus a 1,000-token soft target for eligible views |

Profiles are stored in `.leancontext/config.json`. Use `leancontext profile`
to inspect, `leancontext profile conservative` to switch, or
`--profile conservative` for a single run or context request. Explicit
`--no-adaptive`, `--no-compare-last`, `--no-plain-small`,
`--no-progressive` and `--no-indexed` overrides are available where relevant.
The nearest configured root is found from subdirectories; a wrapped command
still runs in its actual cwd unless explicitly redirected with `--root` or
`--cwd`.

Automatic baselines apply only to recognized, fully captured, complete
pytest inventories and matching direct invocations. Different arguments,
selection configuration, environment, executable or working directory do
not share a baseline. A missing record is never declared a passed test.
Other formats remain available through explicit `--compare-to`.

```bash
leancontext session start --id coding
leancontext run --session-id coding -- pytest -v
leancontext session reset --id coding
leancontext session end --id coding
```

Managed sessions resolve their current epoch automatically. Alternatively,
explicitly set `LEANCONTEXT_SESSION_ID` in the environment shared by the CLI
and MCP server. No receipt is automatically acknowledged; use
`--known-ref` (or MCP `known_refs`) only when its actual evidence is still in
context. Reset the epoch after compaction. Active managed sessions fence
destructive maintenance; end them only when their evidence no longer needs
protection.

```bash
leancontext storage status
leancontext storage configure --max-mb 1024 --retain-days 30 --index-days 30 --ledger-days 7
leancontext storage configure --max-mb 1024 --retain-days 30 --apply
leancontext storage clean --to-limit
leancontext storage compact
```

Storage limits are advisory; no automatic evidence deletion occurs.
Maintenance defaults to preview. Stop idle/unregistered clients and end
managed sessions before explicitly using `--apply`. Compaction uses verified
immutable gzip event packs without discarding usage events. Dashboard shows
capture and source accounting separately, recovery overhead, observed local
entry points, and storage. Doctor checks local integration, not live
authenticated adoption.

See the [v0.5.0 operating guide](docs/UNIFIED_OPTIMIZATION.md) for examples,
scope and maintenance safety.

## What reduces frontier use

| Capability | What stays outside frontier context | What the agent receives |
| --- | --- | --- |
| Command capture | Full stdout/stderr, repetitive progress and passing-test output | Exit code, complete recognized failure index, representative traces, explicit uncertainty |
| Diagnostic grouping | Repeated matching traces and captured logs | All failure identifiers, one whole representative per signature, batch detail recall |
| Exact source retrieval | Unrelated files and unrelated functions | Literal search matches, actual source lines, symbol locations |
| Batch checks | Intermediate orchestration and separate round trips | One adaptive result per independent check |
| Progressive diagnostics | Deferred whole representative blocks | Complete recognized IDs and recoverable representatives |
| Differential diagnostics | Repeated failure records | Newly observed/changed evidence and explicit absent/pass distinctions |
| Acknowledged evidence reuse | Exact repeated output and overlapping unchanged source | Verified references to evidence acknowledged for the same session/epoch |
| Symbol inspection and index | Repeated discovery and parsing | Ranked exact source, candidate callers/imports/tests, paginated results |
| Adaptive budgets | Unnecessary generic/success/discovery text | Target-aware output with explicit evidence overruns |
| Session reporting and A/B harness | Unverified savings claims | Scoped local accounting, observed counters and verifier outcomes |
| Unified profiles and baselines | Repeated optimization options and manual baseline references | Project policy, qualified prior snapshots and opt-in managed sessions |
| Local dashboard and storage lifecycle | Unreviewed cache growth and fragmented event logs | Signed payload estimates, adoption evidence, retention previews and verified ledger packs |
| Optional worker | Bounded discovery/explanation on a configured cheaper model | A short untrusted draft with checked literal evidence quotes |
| Usage audit | Unsupported guesses about quota or dollar savings | Observed provider counters from explicitly supplied logs |

Output reduction and selective retrieval are established methods, also used by
RTK, Context Mode, Serena and other tools. This project does not claim they are
novel. Its implementation emphasizes a small offline distribution, recoverable
evidence, cautious host integration, and measurements with clear denominators.
See [research and comparisons](docs/RESEARCH.md).

## Frontier CLI benchmark results (measured v0.5.0)

Real authenticated Claude Code 2.1.332 (`claude-opus-5-5`, medium effort) and
Codex CLI 0.172.0 (`gpt-6.2-sol`, medium) sessions; LeanContext 0.5.0 balanced
profile vs. an untreated baseline; three coding workloads; 24 trials, 20 valid
(4 Claude trials were blocked by the account's 5-hour usage limit). Observed
provider counters, independent hidden-test verification:

| Host | Valid pairs | Correct B/T | Total tokens | Excluding cache reads | Tool calls | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Claude Code | 4 | 4/4 · 4/4 | −14.7% | **+9.1%** | −5.1% | −3.0% |
| Codex CLI | 6 | 6/6 · 6/6 | **+39.7%** | **+30.0%** | +126% | +4.4% |

**LeanContext v0.5.0 did not demonstrably reduce frontier-model token use on
these workloads, and it increased Codex use in every pair.** Claude's lower
total is not attributable to LeanContext: its local net saving was ~47 KB,
while the cache-read difference was ~299k tokens from differing turn counts,
and tokens excluding cache reads rose. Codex routed ordinary reads through MCP
(net 0 bytes saved, 35 of 108 calls rejected for exceeding `max_chars`),
doubling round trips. Correctness was unchanged. Full methodology, per-pair
data, counterexamples and product findings:
[docs/FRONTIER_BENCHMARKS.md](docs/FRONTIER_BENCHMARKS.md).

The v0.5.1 integration fixes are described in [LOW_OVERHEAD.md](docs/LOW_OVERHEAD.md). The table above is historical v0.5.0 evidence, not a measurement of the revised implementation.

**Conclusion after three studies (52 valid trials) and host probes:** neither v0.5.1 (+16.0% Claude, +6.6% Codex) nor a follow-up fix showed a saving. Both CLIs already cap tool output before the model sees it: Claude about 10 KB on failure, Codex about 10k tokens. Claude's hook cannot replace failed-command output. Output compression therefore cannot meaningfully reduce frontier CLI token use. See [docs/FRONTIER_CONCLUSION.md](docs/FRONTIER_CONCLUSION.md).

## Results: what is measured

These are local payload measurements, **not billed-token, quota, or whole-agent
savings guarantees**.

| Workload | Measured reduction |
| --- | ---: |
| 25 failures in three groups + 202 passing tests (initial view, v0.2 evidence) | 88.58% BPE tokens |
| Same workload, including batch recall | 81.05% BPE tokens |
| 25 distinct failures + 202 passing tests (full evidence) | 48.64% BPE tokens |
| 202 successful tests | 98.34% BPE tokens |
| v0.4 synthetic repeated diagnostic inventory, two complete observations | 47.60% payload bytes |
| Same v0.4 workload, second observation only (differential view) | 99.28% payload bytes |

For the v0.4 synthetic benchmark, the second full view was 171,696 bytes and
the differential view was 1,243 bytes. The two-view total went from 358,106 to
187,653 bytes. The 79 absent records are explicitly **not** counted as fixed;
920 were unchanged, three changed, zero newly observed and zero explicitly
observed passing. The benchmark excludes follow-up recall and provider framing.

See [historical release measurements](docs/RESULTS.md), the
[session benchmark](benchmarks/session.py), and
[qualification and limitations](docs/RELEASE.md).

## Session optimization

```bash
leancontext run --compare-to PRIOR_DIAGNOSTIC_REF -- pytest -v
leancontext diff-diagnostics BEFORE_REF AFTER_REF
leancontext run --session-id coding --epoch 1 --known-ref RECEIPT -- make test
leancontext context --session-id coding --epoch 1 --known-ref RECEIPT read src/app.py --start 50 --end 120
leancontext context inspect-symbol run_command --indexed
leancontext context index --glob '*.py' --page-files 250
leancontext run --adaptive --token-budget 1000 -- npm test
leancontext report --session-id coding --epoch 1
```

Commands still execute each time. A differential report compares explicit
observations; a missing failure does not prove a passing test. Evidence
deduplication requires an acknowledged receipt for the same session and context
epoch. Reset the epoch after compaction or when prior evidence is uncertain.

Symbol inspection combines exact current source and candidate references in one
request. The optional content-hash index avoids repeated parser work, not
all file reads; changed files are reparsed and deleted/ignored paths are excluded.
Python uses AST analysis, other languages use labeled lexical candidates.
Explicit discovery is bounded to 50,000 entries with page continuations.

Adaptive budgets and optional named BPE counts (`--encoding o200k_base` or
`cl100k_base`, requiring the optional metrics extra) preserve required evidence
and disclose overruns. Default behavior remains conservative and dependency-free.

```bash
leancontext benchmark manifest.json --output /private/new-results
```

This produces a plan only. `--apply` explicitly executes trusted commands
and can incur model charges. Use a pinned untreated commit, consistent agent
settings, an independent verifier and controlled repetitions. See the
[example manifest](integrations/benchmark.example.json) and
[session optimization guide](docs/SESSION_OPTIMIZATION.md).

## Capture a verbose command

```bash
python3 /absolute/path/leancontext.pyz run --root /path/to/project --timeout 120 -- python3 -m unittest discover -v
python3 /absolute/path/leancontext.pyz run --root /path/to/project --max-chars 6000 -- npm test
```

Arguments after `--` are passed directly to the executable. There is no implicit
shell. When shell syntax is actually needed, request it explicitly:

```bash
python3 /absolute/path/leancontext.pyz run --root /path/to/project -- bash -lc 'npm run lint && npm test'
```

The command runs exactly once. The wrapper preserves its exit code; timeout is
124 and output-cap termination is 125. A signal exit uses the customary 128+
signal value. Timeout and output-cap results explicitly say **INCOMPLETE**.
Defaults are 120 seconds, 64 MiB captured output and a 6,000-character return
target. `--timeout`, `--max-output-mb`, and `--max-chars` adjust them.

For semantic failure/compiler reports, **the character target is soft**: the
complete recognized index and whole representative traces take priority. A
visible notice and JSON `budget_exceeded` flag report an overrun. Source, ordinary
line recall, generic excerpts, and optional worker output retain hard budgets.
`--strategy generic` explicitly requests the old bounded excerpt with omission
notices; use `--strategy pytest`, `compiler`, or `source` to override detection.

The default budget is characters. Opt in to `--adaptive` or `--token-budget`
for target-aware rendering; use the optional `--encoding` for exact local BPE
counts with a named tokenizer. Neither estimates nor local BPE counts establish
billed provider usage. Session audits report recognized provider counters separately. Archives preserve separate process streams byte-for-byte;
the combined diagnostic view does not promise original interleaving order.

The wrapper remains an ordinary native-shell command. It does not add approval
rules. Its arguments must be assessed under the host's normal approval process;
do not blanket-allow arbitrary `leancontext run` commands if you rely on
command-specific approvals.

**Keep short commands direct.** A wrapper adds status and reference text and can
increase tokens for a command that already emits a few lines. The setup
instructions deliberately reserve it for expected verbose work. Generic excerpts
remain lossy selections. Semantic reports preserve identified diagnostic records
but cannot restore identifiers or frames that the underlying tool never printed.
Read inventory-completeness notices before making an exhaustive claim.

### Recover the original without rerunning

```bash
python3 /absolute/path/leancontext.pyz recall ARTIFACT_REF --root /path/to/project --query AssertionError
python3 /absolute/path/leancontext.pyz recall ARTIFACT_REF --root /path/to/project --start 120 --lines 80
python3 /absolute/path/leancontext.pyz recall ARTIFACT_REF --root /path/to/project --raw > full-output.bin
```

For a long single line, bounded recall returns a continuation `--start` and
`--offset`. `--raw` deliberately removes the output budget and is intended for
file redirection or local processing. Sending it wholesale back to the model
undoes the savings. References are scoped to the project root used at capture.

### Diagnose failures and recall several details together

Recognized pytest output automatically gets F1, F2, … failure IDs and G1, G2, …
signature groups. Compiler errors use D1, D2, …. Grouping requires matching
evidence; equal exception classes alone are not enough. These groups suggest
where to investigate, without proving a shared underlying cause.

```bash
python3 /absolute/path/leancontext.pyz run --root /path/to/project -- python3 -m pytest -v
python3 /absolute/path/leancontext.pyz recall-many DIAGNOSTIC_REF F1 F8 F25 --root /path/to/project
python3 /absolute/path/leancontext.pyz diagnostics OLD_RAW_REF --root /path/to/project
```

Use the diagnostic reference printed beside `recall-many`. It names an immutable
snapshot, so a later command producing identical raw output cannot change its
IDs or completeness notices. The separate raw reference remains available for
exact line/byte recovery. `diagnostics` can also upgrade existing v0.1 raw archives
without rerunning the failed command.

MCP uses the existing `context` tool:

```json
{"op":"recall_many","ref":"DIAGNOSTIC_REF","selectors":["F1","F8","F25"]}
```

F/D selectors return whole per-record details, including captured logs. A G
selector returns that group's representative; an exact node ID returns every
phase of that test. Repeated selectors are deduplicated and unknown selectors
are reported alongside successful matches. Whole selected details can exceed
the character target.

### Batch independent checks

Create `checks.json` containing argument arrays:

```json
[
  ["python3", "-m", "unittest", "discover"],
  ["git", "diff", "--check"]
]
```

```bash
python3 /absolute/path/leancontext.pyz batch checks.json --root /path/to/project --jobs 2
```

Default is sequential. Only use parallel jobs for independent checks. Each
command has its own budget and exit code; the batch exits nonzero if any check
fails. At most 16 commands and 8 parallel workers are accepted. This reduces
agent round trips when it adopts batching; it does not shorten the underlying
tests or promise a faster whole task.

## Find code before reading it all

```bash
python3 /absolute/path/leancontext.pyz context --root /path/to/project files --glob 'src/*.py'
python3 /absolute/path/leancontext.pyz context --root /path/to/project search 'settle_pending' --glob '*.py'
python3 /absolute/path/leancontext.pyz context --root /path/to/project outline src/runtime.py
python3 /absolute/path/leancontext.pyz context --root /path/to/project read src/runtime.py --start 70 --end 120
```

Read output uses exact source lines and their real line numbers. It never
compresses code into paraphrases. Python outlines use the AST; other supported
patterns are labeled regex heuristics and can miss symbols. Read exact source
before editing. A line too large for the range budget is not clipped: the result
reports the required size. Use a native file tool for such a line if it exceeds
the MCP's 12,000-character limit.

Queries are literal, bounded and lazy. Git ignore rules apply when Git is
available; the fallback walker labels its approximate ignore handling. Default
exclusions cover generated/dependency directories and common secret filenames.
This is **not secret-content detection**: a key placed in an ordinary source
file is ordinary source to this tool. Symlinks, root escapes, nonregular files,
binary/non-UTF-8 files and files over 2 MiB are rejected. Searches report their
scope and any 5,000-entry, 16 MiB, time or output limit.

## Optional automatic Claude filtering

```bash
python3 /absolute/path/leancontext.pyz setup --root /path/to/project --agent claude --hooks
```

The synchronous PostToolUse hook filters large successful Bash results from
recognized test/build/log/status commands on Claude Code versions supporting
`updatedToolOutput` (documented from 2.1.121). It never rewrites the command,
changes permissions, or alters source Read results. Unknown shapes and storage
failures pass through unchanged.

The hook cannot replace PostToolUseFailure errors, recover content Claude already
truncated, or guarantee compatibility with every client version. Its archive is
the complete JSON result received by the hook, not necessarily all original
process bytes. Use the explicit runner for full capture including failed tests.
No equivalent automatic Codex hook is installed: current Codex post hooks do not
provide a reliable universal interception point. Adapter/protocol fixtures were
tested; a live authenticated Claude/Codex session was not run for this release.

## Optional local or cheaper-model worker

The default pipeline needs no smaller model. This optional feature is most useful
when frontier tokens are being spent on repeated discovery or extracting facts
from several files. It makes **one** bounded request, with no automatic retries,
tools, code edits, or model swaps.

Copy [worker.example.json](integrations/worker.example.json) and set the exact
model identifier exposed by your OpenAI-compatible inference server:

```json
{
  "base_url": "http://127.0.0.1:8080/v1",
  "model": "YOUR_LOCAL_MODEL_ID",
  "max_input_chars": 24000,
  "max_output_tokens": 1000,
  "timeout": 60
}
```

```bash
python3 /absolute/path/leancontext.pyz worker 'Explain where this module handles timeouts; cite exact evidence.' --root /path/to/project --config /path/to/worker.json --file src/runtime.py
```

Only explicitly named eligible files are included. File excerpts and the total
request are bounded; large files may be partial. The worker must return a JSON
answer with literal evidence quotes. Unknown IDs or invented quotes are
rejected. Valid quotes establish source attribution, not that the conclusion is
correct; the frontier model must review the untrusted draft.

For a remote endpoint, set `allow_remote: true`; HTTPS is required unless you
explicitly set `allow_insecure_http: true` for a trusted network. If a key is
needed, set `api_key_env` to the name of an environment variable containing it.
Never put the key itself in the JSON file. Redirects and environment proxy
settings are not used. `token_parameter` can select `max_completion_tokens`
instead of the default `max_tokens` for compatible backends.

The worker has been tested against a local protocol stub, **not benchmarked with
a real model**. Its quality and token/time tradeoff depend on the model. No claim
is made that every worker task is cheaper. This package does not load, retrain,
replace, or alter any of your models or their memory systems.

## Measure the right thing

### Local usage report

Run from the updated source tree or an installation built from it:

```bash
python3 -m leancontext report --root /path/to/project
python3 -m leancontext report --root /path/to/project --session treated.jsonl --baseline-session baseline.jsonl
```

The JSON report summarizes observed captures, original/returned bytes, gross
and net payload savings after all recorded recall/diagnostics calls, expansion
counts, and breakdowns by command family and actual compression strategy.
Negative savings are retained; a zero baseline has no reduction percentage.
The signed estimated net token count is **bytes divided by four**, a rough
heuristic, not a model tokenizer or billed tokens. Recall shared between
different command families or strategies is charged globally and not guessed
into a group. The report does not scan raw artifacts or infer labels from
mutable metadata. Old ledger entries without labels remain in an unknown
bucket; missing counts and incomplete captures are disclosed.

New events record allowlisted command families (not arbitrary arguments or
paths) and artifact references for recall attribution. Direct/bypassed commands
are not observed. Source and worker output without a paired baseline is shown
separately; JSON/protocol framing, context replays and model instructions are
outside local payload accounting. No telemetry, credentials, new dependencies,
or model requests are required. Optional explicit session files reuse the
existing auditor and comparison logic; the ledger and observed provider usage
are separate measurements, not additive.

The v0.4.0 and later zipapp and wheel include this command. Use `--session-id` and
`--epoch` for explicitly scoped local events; untagged activity is not assigned
retroactively. See [session accounting](docs/SESSION_OPTIMIZATION.md#session-accounting-and-controlled-ab-trials).

```bash
python3 /absolute/path/leancontext.pyz stats --root /path/to/project
python3 /absolute/path/leancontext.pyz audit /path/to/baseline-session.jsonl > before.json
python3 /absolute/path/leancontext.pyz audit /path/to/treated-session.jsonl > after.json
python3 /absolute/path/leancontext.pyz compare before.json after.json
```

`stats` measures local emitted text/bytes and includes retrieval output. It is not
a cost or quota counter. `audit` only opens the explicit files supplied; it does
not discover sessions or read credential files. It supports recognized Codex
session cumulative counters, Codex exec per-turn usage, and Claude assistant
message usage. Include explicit subagent log paths when needed.

Codex cached input and reasoning output are subsets of input/output totals.
Claude's new-input, cache-read and cache-creation categories are added to compute
total input. Repeated snapshots and overlapping exports are deduplicated where
identities allow. Unknown or missing fields remain unknown. Reports always warn
that logs alone cannot prove complete billable coverage. Do not mix unrelated
tasks or runs and call the delta an intervention effect.

No API invoice, subscription accounting formula, weekly allowance gain, or
whole-agent latency improvement has been measured in this release. Use the
paired-run protocol in [RESEARCH.md](docs/RESEARCH.md): same task, clean starting
tree, same model/reasoning settings, multiple repetitions, compare correctness,
actual usage and wall time. Include worker usage, failures and recovery calls.

## Reproduce validation and the local benchmark

```bash
python3 -m unittest discover -v
python3 -m pip install -r benchmarks/requirements.txt
python3 benchmarks/run.py --output benchmarks/results-rerun.json
python3 benchmarks/semantic.py
python3 -m benchmarks.session
```

[Recorded results](benchmarks/results.json) contain real `o200k_base` BPE counts,
the precise workload category, raw/reduced hashes, reference overhead and
recovery response tokens. These are exact counts for that named encoding,
**not exact current Codex/Claude billed tokens**. Per-row counts exclude model
prompts, tool-call arguments and protocol envelopes; the MCP tool schema is
counted separately. Real project commands, generated executed tests, synthetic
logs and the short-output counterexample are labeled separately.

The benchmark intentionally demonstrates where the wrapper is a bad fit. No
percentage in that file establishes an autonomous task's total savings. The
default 6,000-character budget is an adjustable engineering choice, not a
universal optimum.

The [semantic benchmark](benchmarks/semantic-results.json) measures failure-ID
retention and independently extracted whole traceback retention alongside token
counts. It executes 25-failure/202-pass pytest fixtures with both repeated and
distinct errors, plus a successful run. Its raw transcripts, returned text, and
batch recall are in `benchmarks/semantic-evidence/`. These are controlled generated
workloads, not the user's original failing suite or an autonomous task A/B.
See [release results](docs/RESULTS.md) for measurements and scope.

## Storage, cleanup and removal

Installed v0.5.1 projects default to `.leancontext/state/` with an anchored
Git ignore rule. Unconfigured and explicitly global-cache projects use the
private per-project directory under `$XDG_CACHE_HOME/leancontext` (normally
`~/.cache/leancontext`). `--state-dir` and `LEANCONTEXT_CACHE_HOME` override
the location. Old global caches are retained. Directories use
0700 and files 0600 on POSIX. Source/output stays on the local machine unless you
explicitly invoke the configured worker. Retained output can contain sensitive
data produced by your commands. No automatic expiration occurs while a
conversation may still reference it.

```bash
python3 /absolute/path/leancontext.pyz prune --root /path/to/project --days 30
python3 /absolute/path/leancontext.pyz prune --root /path/to/project --days 30 --apply
```

The first command is a dry run; the second deletes the selected old archives.
Deleted references cannot be recovered. Local measurement events remain.
Project-scoped updates and removal preserve unrelated settings:

```bash
leancontext doctor --root /path/to/project --canary
leancontext upgrade --root /path/to/project --agent both --dry-run
leancontext uninstall --root /path/to/project --agent both --dry-run
```

Review the dry run, then omit `--dry-run` to apply. Installation removal and
backup restoration are documented in
[INTEGRATIONS.md](docs/INTEGRATIONS.md#disable-or-remove-the-integration).

## Release contents

The release contains the runnable zipapp, wheel, Python source distribution (sdist), source bundle, unittest suite,
integration instructions, example worker and benchmark configs, reproducible
benchmarks, and SHA-256 checksums. No third-party implementation
has been vendored.

## License

LeanContext is licensed under the [Common Public Attribution License 1.0](LICENSE) (CPAL-1.0).

The CPAL is the Mozilla Public License 1.1 with two additions:

- **Attribution:** anything built from this code, including larger works that contain it, must display the
  attribution in Exhibit B each time it starts (where it presents a graphical user interface).

  > © 2026 Blaine Bouvier. Originally created by Blaine Bouvier. https://github.com/WebWalker3D/Lean-Context

- **Network use:** letting other people use a modified version over a network counts as distribution, so you
  must make your source code available.

## Contributors

- [Blaine Bouvier (@WebWalker3D)](https://github.com/WebWalker3D)
- [Keath Mueller (@KiloMusician)](https://github.com/KiloMusician) — [PR(1)](https://github.com/WebWalker3D/Lean-Context/pull/1), [PR(2)](https://github.com/WebWalker3D/Lean-Context/pull/2)
