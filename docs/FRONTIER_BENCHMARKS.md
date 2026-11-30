# v0.5.1 frontier-model CLI benchmarks

Status: **historical v0.5.0 measurements, published with v0.5.1.** The v0.5.1 integration was measured afterwards in a repeat study: see [FRONTIER_BENCHMARKS_0.5.1.md](FRONTIER_BENCHMARKS_0.5.1.md) (no demonstrated saving).

This report measures whether LeanContext v0.5.0 (balanced profile) reduces the
provider tokens that real, authenticated Claude Code and Codex CLI sessions
consume on actual coding work, without hurting correctness or time.

## Answer in brief

| Question | Claude Code (4 valid pairs) | Codex (6 valid pairs) |
|---|---|---|
| 1. Fewer observed provider tokens? | **Not established.** Total tokens −14.7%, but tokens excluding cache reads **+9.1%** (median pair +10.1%). The total-token difference is far larger than anything LeanContext touched (see below), so it is most plausibly run-to-run variance. | **No — consumption increased.** Total +39.7%, excluding cache reads +30.0%; treatment used more total tokens in **6 of 6** pairs. |
| 2. Correctness preserved? | Yes: 4/4 baseline, 4/4 treatment passed independent verification. | Yes: 6/6 and 6/6. |
| 3. Does overhead offset savings? | Savings were small (≈47 KB local payload avoided in 4 trials) and were offset by the added instruction/tool prefix (cache writes +12.3%). | Yes, and more: tool calls +126%; source reads moved to MCP `read` saved 0 bytes; recall recovered 33.7 KB of the 48.4 KB avoided. |
| 4. Which workloads benefit most? | None measurably. Debugging is the only workload where LeanContext compressed meaningful output (pytest failures 29 KB → 5.6 KB), yet those pairs still used more tokens (+18.0% total). | None. Smallest increase: exploration (+15.7% total); largest: debugging (+65.7%). |
| 5. Execution time? | −3.0% wall time (within noise). | +4.4% wall time (debugging +57%). |
| 6. Meaningful adoption? | **Shallow.** 7 LeanContext calls in 4 trials (1–2 `leancontext run` per trial); the connected MCP tool was never used. | **Heavy but unproductive.** 122 calls in 6 trials, mostly MCP `read`/`search` replacing ordinary reads. |

**Conclusion: on these workloads LeanContext v0.5.0 did not reduce observed
frontier-model token consumption on either host, and it increased Codex
consumption substantially. Correctness was unaffected.** The sample is small
(10 valid pairs), so these results rule out large savings on these tasks; they
do not prove that no workload benefits.

## What was run

| Item | Value |
|---|---|
| Claude Code | 2.1.332, `claude-opus-5-5`, `--effort medium` |
| Codex CLI | codex-cli 0.172.0, `gpt-6.2-sol`, `model_reasoning_effort="medium"` |
| LeanContext (treatment) | installed 0.5.0 `.pyz`, `leancontext setup --profile balanced` (default integration, no Claude hooks) |
| Harness | `leancontext benchmark` from branch commit `88d3447` |
| Trials | 24 executed (2 hosts × 3 workloads × 2 arms × 2 repetitions); 20 valid, 4 blocked |
| Master seed | 52001 (per-manifest harness seeds recorded in `benchmarks/frontier/results/trials.json`) |
| Start commits | explore/implement `ae78655…`, debug `6a9d57a…` (each alone in its own one-commit repository) |

Exact argv per host is in [`benchmarks/frontier/run_program.py`](../benchmarks/frontier/run_program.py).
Reproduce with:

```
python3 benchmarks/frontier/preflight_verifiers.py          # model-free verifier qualification
python3 benchmarks/frontier/run_program.py OUT --neutral-root /tmp/NEUTRAL --seed 52001 --repetition 1 --preflight
python3 benchmarks/frontier/run_program.py OUT1 --neutral-root /tmp/N1 --seed 52001 --repetition 1
python3 benchmarks/frontier/run_program.py OUT2 --neutral-root /tmp/N2 --seed 52001 --repetition 2
python3 benchmarks/frontier/analyze.py OUT1 OUT2 --out benchmarks/frontier/results
```

### Workloads

All three run against `stockroom`, a small but realistic inventory/pricing/order
library (11 modules, 167 tests, an AST-based CI check) written for this benchmark.
Output is never inflated artificially; pytest uses its normal `-ra` setting.

1. **Diagnostic-heavy debugging** (`debug`): six injected regressions with
   repeated and distinct root causes (commercial rounding broken everywhere,
   off-by-one reservation, missing cancel transitions, unnormalized tax
   exemption, timezone loss on load, wrong buy-X-get-Y grouping) → 30 failing
   tests, ~30 KB of pytest output. The agent may not modify tests.
2. **Repository exploration** (`explore`): retire `Money.amount` (float) and make
   `Catalog.lookup` strict across eight modules, update affected tests and write
   `IMPACT.md` listing changed modules and relevant tests.
3. **Implementation and validation** (`implement`): add customer returns (RMAs)
   with refunds, restocking fees, state-machine changes, persistence, a CLI
   command and reports, plus tests, passing `python scripts/check.py`.

### Independent verification

[`benchmarks/frontier/verify.py`](../benchmarks/frontier/verify.py) runs from
outside the agent's worktree on a private copy, using pristine tests, hidden
acceptance tests and the pristine CI script from this repository — never the
agent's copies. Debugging also fails if any test file changed; exploration also
checks `IMPACT.md` and that no float money remains. Before any paid trial,
`preflight_verifiers.py` confirmed every start state fails and every reference
solution passes.

### Isolation and equivalence

* Fresh `git worktree` and fresh non-persistent conversation per trial; neutral
  random paths so neither the cwd nor cache path reveals the arm.
* Global configs were inspected and never modified. Neither global config
  integrates LeanContext. Both arms exclude the same user-level extras: Claude
  `--setting-sources project,local --strict-mcp-config` (no user plugins, hooks
  or the global `rea` MCP server); Codex `--ignore-user-config` and
  `--disable plugins/apps/remote_plugin`.
* Baseline Claude sessions reported no MCP servers and no LeanContext
  instructions; treatment sessions reported `leancontext` connected (recorded
  per trial from the CLI's init record). Treatment profile `balanced` was
  confirmed per trial from the project config and ledger events.
* Identical permissions: Claude `--permission-mode dontAsk` with the same
  allowlist (including `mcp__leancontext`, inert in baseline); Codex
  `--sandbox workspace-write` with the same writable cache directory.
* Host-session variables of the launching Claude Code session (`CLAUDECODE`,
  `CLAUDE_CODE_*`, messaging socket, `CLAUDE_EFFORT`) are removed from every trial.
* `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` for every trial and the verifier: the host
  Python's `pytest-xvfb` plugin hangs inside Codex's sandbox.
* Codex only loads project `.codex/config.toml` for projects whose trust is
  persisted in the user's global config. Rather than modify that config, the
  treatment arm receives the identical MCP server definition that
  `leancontext setup` writes, as `-c mcp_servers.leancontext.*` overrides, plus
  `env_vars=["LEANCONTEXT_CACHE_HOME"]` so MCP and shell calls share one ledger.
  This is the only argv difference between arms.
* Hosts ran concurrently (different providers); pairs within a host ran
  sequentially.

### Accounting

Provider usage is re-audited from each retained raw CLI stream with the fixed
parser. No payload estimate substitutes for provider counters.

* **Claude:** totals come from the session `result` record (input = uncached +
  cache read + cache write, disjoint; output includes thinking, reported
  separately as reasoning). The per-message stream snapshots are not used:
  they are partial (see fixes). The result totals matched the corrected audit
  for every trial.
* **Codex:** `turn.completed` usage; cached input and reasoning output are
  subsets of input and output. Codex reported `cache_write_input_tokens: 0`
  throughout, so cache-creation change is shown as unknown rather than 0%.
* **Total tokens** = input + output. **Excluding cache reads** = total − cached
  input (Claude: uncached + cache writes + output; Codex: uncached + output).
  Totals are dominated by cache reads, which are discounted by both providers;
  the two views are reported side by side and are not converted to money.
* Claude and Codex counters are not comparable with each other.

## Results

### Per pair

| Host | Workload | Rep | Order | Pass B/T | Total tokens B → T (Δ%) | Excl. cache reads B → T (Δ%) | Tool calls B → T | LC calls (recall) | Wall s B → T |
|---|---|---|---|---|---|---|---|---|---|
| claude | debug | 1 | T→B | ✔/✔ | 209,593 → 183,231 (−12.6%) | 26,611 → 30,266 (+13.7%) | 6 → 5 | 2 (1) | 26.5 → 26.5 |
| claude | debug | 2 | T→B | ✔/✔ | 159,015 → 251,720 (+58.3%) | 19,975 → 31,832 (+59.4%) | 5 → 7 | 1 (0) | 20.9 → 30.0 |
| claude | explore | 1 | T→B | ✔/✔ | 857,680 → 708,149 (−17.4%) | 69,272 → 73,726 (+6.4%) | 15 → 13 | 2 (0) | 123.3 → 108.4 |
| claude | explore | 2 | — | blocked | Claude 5-hour usage limit (HTTP 429) in both arms | | | | |
| claude | implement | 1 | T→B | ✔/✔ | 692,392 → 493,431 (−28.7%) | 71,063 → 68,152 (−4.1%) | 13 → 12 | 2 (0) | 163.2 → 159.2 |
| claude | implement | 2 | — | blocked | Claude 5-hour usage limit (HTTP 429) in both arms | | | | |
| codex | debug | 1 | T→B | ✔/✔ | 186,185 → 310,643 (+66.8%) | 25,673 → 58,483 (+127.8%) | 9 → 28 | 23 (1) | 25.8 → 43.4 |
| codex | debug | 2 | T→B | ✔/✔ | 143,320 → 235,327 (+64.2%) | 21,592 → 32,703 (+51.5%) | 8 → 19 | 16 (1) | 24.3 → 35.2 |
| codex | explore | 1 | T→B | ✔/✔ | 344,597 → 348,930 (+1.3%) | 35,605 → 41,474 (+16.5%) | 14 → 18 | 7 (0) | 124.9 → 136.1 |
| codex | explore | 2 | B→T | ✔/✔ | 348,881 → 453,430 (+30.0%) | 41,681 → 46,134 (+10.7%) | 15 → 35 | 25 (0) | 170.4 → 153.4 |
| codex | implement | 1 | T→B | ✔/✔ | 290,110 → 426,765 (+47.1%) | 51,902 → 45,069 (−13.2%) | 15 → 31 | 22 (0) | 213.4 → 215.4 |
| codex | implement | 2 | B→T | ✔/✔ | 355,383 → 555,055 (+56.2%) | 39,863 → 57,391 (+44.0%) | 15 → 41 | 29 (0) | 241.8 → 251.8 |

Machine-readable: [`benchmarks/frontier/results/`](../benchmarks/frontier/results/)
(`trials.json`, `pairs.json`, `summary.json`, generated `tables.md` with every
counter category).

### Per workload (valid pairs summed)

| Host | Workload | Pairs | Total Δ | Excl. cache reads Δ | Tool calls Δ | Wall Δ |
|---|---|---|---|---|---|---|
| claude | debug | 2 | +18.0% | +33.3% | +9.1% | +19.2% |
| claude | explore | 1 | −17.4% | +6.4% | −13.3% | −12.1% |
| claude | implement | 1 | −28.7% | −4.1% | −7.7% | −2.5% |
| codex | debug | 2 | +65.7% | +92.9% | +176.5% | +57.1% |
| codex | explore | 2 | +15.7% | +13.4% | +82.8% | −1.9% |
| codex | implement | 2 | +52.1% | +11.7% | +140.0% | +2.6% |

### Per host (sums over valid pairs)

| Metric | Claude B | Claude T | Δ | Codex B | Codex T | Δ |
|---|---|---|---|---|---|---|
| Passed | 4/4 | 4/4 | | 6/6 | 6/6 | |
| Input tokens | 1,878,675 | 1,597,487 | −15.0% | 1,632,448 | 2,293,750 | +40.5% |
| Uncached input | 83 | 74 | −10.8% | 180,288 | 244,854 | +35.8% |
| Cached (read) input | 1,731,759 | 1,432,555 | −17.3% | 1,452,160 | 2,048,896 | +41.1% |
| Cache creation | 146,833 | 164,858 | +12.3% | 0 | 0 | unknown |
| Output | 40,005 | 39,044 | −2.4% | 36,028 | 36,400 | +1.0% |
| Reasoning (subset of output) | 6,914 | 7,167 | +3.7% | 5,032 | 5,781 | +14.9% |
| **Total** | 1,918,680 | 1,636,531 | **−14.7%** | 1,668,476 | 2,330,150 | **+39.7%** |
| **Excluding cache reads** | 186,921 | 203,976 | **+9.1%** | 216,316 | 281,254 | **+30.0%** |
| Total per correct solution | 479,670 | 409,133 | | 278,079 | 388,358 | |
| Tool calls | 39 | 37 | −5.1% | 76 | 172 | +126.3% |
| Wall seconds | 334.0 | 324.1 | −3.0% | 800.5 | 835.4 | +4.4% |
| Pairs with fewer total tokens in treatment | | | 3/4 | | | 0/6 |

### LeanContext local accounting (treatment only; payload bytes, not tokens)

| | Claude (4 trials) | Codex (6 trials) |
|---|---|---|
| Ledger events | 7 | 85 |
| Operations | `run` 6, `recall` 1 | `context_read` 61, `context_search` 9, `context_files` 2, `run` 11, `recall_many` 2 |
| Command output captured → emitted | 60,899 B → 13,808 B | 73,044 B → 24,662 B |
| Gross avoided | 47,091 B | 48,382 B |
| Recovery | 1 call, 399 B | 2 calls, 33,742 B |
| **Net avoided** | **46,692 B (≈11.7k tokens by the bytes/4 heuristic)** | **14,640 B (≈3.7k)** |
| Source retrieval (MCP) | 0 | 72 captures, net 0 B avoided |
| Automatic diagnostic baselines (`--compare-last`) | 0 | 0 |
| Evidence deduplication | 0 | 0 |
| Profile on events | balanced | balanced |

## Interpretation

**Claude: the total-token reduction is not attributable to LeanContext.**
LeanContext's entire net local effect in the four Claude treatment trials was
about 47 KB (~12k tokens by a crude estimate). That payload enters the context
once and is then re-read from cache on later turns, so it could plausibly
account for some cache-read reduction — but the observed cache-read difference
was ~299k tokens, and it was driven by the agent taking different numbers of
turns. The pair where the most output was compressed (debug rep 2) went
the other way (+58%). Meanwhile every treatment request carries the
LeanContext instruction block and MCP tool definition: cache writes rose 12.3%,
and tokens excluding cache reads rose 9.1%. With n=4, Claude's direction is
unresolved; the honest reading is "no demonstrated saving".

**Codex: a consistent increase driven by adoption style.** Codex followed the
instructions to "prefer the read-only LeanContext MCP tool for scoped files,
search, outlines and exact source ranges" literally: it replaced ordinary file
reads with MCP `read` calls (61 in 6 trials), which return the same source (net
0 bytes avoided) but cost more round trips — tool calls rose from 76 to 172 —
and every round trip re-sends the growing context. A third of those MCP calls
(35 of 108) were rejected outright because Codex asked for `max_chars` above
the schema's 12000 maximum and then retried. On debugging, where
LeanContext did compress pytest failures, the agent then recovered the detail
with `recall_many` (26 KB in one trial), largely cancelling the saving.

**Counterexamples and caveats**

* Claude explore/implement rep 1 show large total-token reductions (−17%, −29%)
  with almost no LeanContext activity (two small `run` captures each, 0 B
  saved in implement). These are the clearest evidence that pair-to-pair
  variance exceeds any LeanContext effect at this sample size.
* Codex implement rep 1 is the one Codex pair with fewer tokens excluding cache
  reads (−13.2%), while its total still rose 47%.
* Arm order was randomized by the recorded seeds, but 9 of 12 executed pairs
  (8 of the 10 valid pairs, including all 4 valid Claude pairs) happened to run
  treatment first (seeds produce baseline-first 49.8% of the
  time over 10,000 seeds; this outcome is chance and was not re-drawn). Both
  Codex baseline-first pairs also show increases (+30%, +56%), so order does not
  explain the Codex result. Order effects on Claude cannot be excluded.
* `--compare-last` automatic baselines and evidence deduplication never
  triggered: agents rarely re-ran an identical command through LeanContext.
* The workloads are small (single-package Python, ≤ 30 KB of test output).
  Larger repositories and far noisier builds — where LeanContext's capture is
  designed to help — were not measured.
* One repetition of Claude explore and implement was lost to the account's
  5-hour usage limit. Those trials are preserved and excluded with their pair,
  not counted as failures. They were not rerun to stay within the 24-trial cap.

## Benchmark-specific fixes made (with regression tests)

`tests/test_frontier_benchmark.py` covers each:

1. **Treatment profile:** `leancontext benchmark` installed the default
   (conservative) integration; manifests now take `profile` and a pinned
   `treatment_launcher`, and the effective profile is recorded per trial.
2. **Claude stream-json accounting:** headless `assistant` records carry
   per-content-block usage snapshots whose `output_tokens` are partial (observed
   50 summed vs 395 in the result record). The audit now uses the session
   `result` summary when present (never adding both) and reports its
   `thinking_tokens`. Before this fix, Claude output was undercounted severalfold.
3. **Codex counters:** codex-cli 0.172 reports `cache_write_input_tokens` at the
   top level of `turn.completed`; it is now read.
4. **Independent verification:** `verify_outside_worktree` and `{worktree}`
   placeholders; the verifier never runs in, or trusts files from, the agent's
   workspace.
5. **Isolation:** arm-neutral worktree/cache/MCP paths (`worktree_root`),
   removal of launching-session environment variables, explicit `env`
   controls applied identically to both arms, `{mcp_config}`, `{cache_home}`
   and `{treatment_args}` placeholders, and treatment-only `treatment_argv`.
6. **Measurements:** tool-call counts and LeanContext adoption from both stream
   formats (matching LeanContext invocations, not path substrings), retained
   patches including new files, and ledger capture from both the trial cache
   and the default cache location.

## Product findings in measured v0.5.0 (not fixed during the trials)

* **Codex sandbox and the CLI cache:** under Codex's default `workspace-write`
  sandbox, `leancontext run` cannot write its default cache in `~/.cache` and
  fails (observed in preflight). Users of the default Codex integration will
  hit this unless `LEANCONTEXT_CACHE_HOME` points at a writable path. The
  benchmark supplied one, so it measures LeanContext working as intended.
* **Codex project trust:** `leancontext setup --agent codex` writes a project
  MCP server that Codex ignores until the project is trusted in the global
  config; the instructions are still loaded, so agents are told to use a tool
  they may not have.
* **MCP bounds ignored by the model:** in the valid Codex treatment trials,
  **35 of 108 MCP calls were rejected** with `max_chars must be 512–12000`:
  Codex requested 15000–26000 despite the schema's advertised maximum of 12000,
  then repeated the reads with smaller values. These rejected calls are a
  direct part of the Codex tool-call and token increase. Clamping (with a
  disclosed notice) instead of rejecting would likely remove this overhead.
* **Instruction wording drives costly adoption on Codex:** "prefer the MCP tool
  for … exact source ranges" leads Codex to route ordinary reads through MCP
  for no byte saving.

## Discarded attempt

An earlier attempt was discarded in full at the owner's request, and none of its
data is used here. It exposed two problems, both fixed before the runs above:
the debugging start state was a child of the clean commit, so both hosts simply
reverted `git show HEAD` (fixed: one single-commit repository per start state,
plus a leak scan over every agent command — no trial above was flagged); and an
operator error launched one repetition twice into the same output directory.
Three small preflight runs (trivial prompts) used to qualify isolation are also
not part of the results.

## Data handling

Raw CLI streams, agent stderr, retained patches and private ledgers stay in the
operator's local run directories outside the repository. The committed results
contain only counters, outcomes, verifier check names and fixture test IDs, and
ledger aggregates: no transcripts, prompts other than the committed workload
files, credentials, environment values or absolute paths.

## Follow-up integration changes (not part of the measured trials)

The v0.5.1 release subsequently switched to minimal wrapper-only
installation, optional MCP, Git-excluded project-local state, clamped MCP
budgets and evidence-first balanced rendering. See [LOW_OVERHEAD.md](LOW_OVERHEAD.md).
These changes address the observed mechanisms of overhead but have not been
measured with authenticated frontier sessions. The tables, counters and
conclusions above describe the original v0.5.0 treatment only.
