# Frontier CLI benchmark: LeanContext v0.5.1 (repeat study)

**Result: no demonstrated token reduction.** On the same three workloads as the
v0.5.0 study, the v0.5.1 balanced wrapper-only treatment used more tokens than
the untreated baseline on both hosts. Correctness was unaffected: all 24
trials passed independent verification. The Codex overhead is much smaller
than with v0.5.0 (+6.6% total tokens, against +39.7%), but it is still an
increase, not a saving.

The first study ([FRONTIER_BENCHMARKS.md](FRONTIER_BENCHMARKS.md),
`benchmarks/frontier/results/`) is retained unchanged.

## Setup

| Item | Value |
|---|---|
| Treatment | LeanContext 0.5.1 zipapp built from tag `v0.5.1` (sha256 `f3591fc7…3a60fff`), installed by its own `setup --agent X --profile balanced --no-mcp` (wrapper-only, short instructions, no MCP server) |
| Baseline | the same repository, untreated |
| Hosts | Claude Code 2.1.332 (`claude-opus-5-5`, effort medium); Codex CLI 0.172.0 (`gpt-6.2-sol`, reasoning medium) |
| Workloads | debug, explore, implement (unchanged prompts, fixtures and hidden-test verifiers) |
| Design | 2 hosts × 3 workloads × 2 repetitions = 12 pairs = 24 trials. Each trial ran in a fresh worktree with a fresh session; argv was identical in both arms. |
| Seeds | master seeds 61001 (rep 1) and 62001 (rep 2); per-pair arm order is derived from these |
| Valid | 24/24 (no usage-limit blocks) |

Harness changes in this study:

- `run_program.py --treatment 0.5.1` selects the pinned build.
- The Codex MCP `-c` overrides are dropped from both arms, because v0.5.1 installs no MCP server.
- The analyzer also reads the workspace ledger.
- Regression tests: `tests/test_frontier_program.py`.

One deviation from the shipped defaults: the harness sets `LEANCONTEXT_CACHE_HOME` to a per-trial directory, so the trial's ledger is written there instead of to `.leancontext/state`. Codex is given that directory with `--add-dir` in both arms. Where the ledger is stored does not change what the model sees.

## Results

| Host | Pairs | Total tokens | Excluding cache reads | Median pair Δ (total) | Fewer total tokens | Tool calls | Wall time | Pass B/T |
|---|---|---|---|---|---|---|---|---|
| Claude | 6 | **+16.0%** | **+7.0%** | +15.9% | 3/6 | +15.6% | +4.4% | 6/6 · 6/6 |
| Codex | 6 | **+6.6%** | **+18.4%** | +1.2% | 3/6 | −4.2% | +9.9% | 6/6 · 6/6 |

Per workload (summed over both repetitions):

| Host | Workload | Total tokens Δ | Excluding cache reads Δ |
|---|---|---|---|
| Claude | debug | +21.3% | +21.2% |
| Claude | explore | +16.3% | +8.4% |
| Claude | implement | +13.9% | +1.0% |
| Codex | debug | −3.6% | +55.7% |
| Codex | explore | −5.6% | −6.5% |
| Codex | implement | +25.6% | +23.0% |

The per-pair tables are in `benchmarks/frontier/results-0.5.1/tables.md`.

Pair-to-pair variance is large. Single pairs range from −11.7% to +50.8%, and on both hosts 3 of 6 pairs went down. With six pairs per host, neither the Claude increase nor the Codex increase is statistically established. The result does **not** show a saving.

## Why there is no saving

1. **The wrapper barely compresses anything now.**
   - Across the 12 treatment trials, the ledger records 17 wrapped commands and 10.1 KB of avoided payload in total.
   - Most wrapped commands were small passing runs (`plain-small`), which pass through unchanged.
   - The one noisy output, the failing pytest run in the debug workload, went from 29,264 B to 27,219 B (−7%). v0.5.0 cut that same output from about 29 KB to 5.6 KB.
   - The v0.5.1 change that keeps a complete representative of every distinct diagnostic group removed nearly all of the reduction on this workload.
2. **There is a fixed instruction cost on every request.** The managed `CLAUDE.md`/`AGENTS.md` block is short, but it is still present in every request, and the agents read it, reason about it and sometimes run extra commands. With so little compression, nothing offsets that cost.
3. **The MCP problems are gone.**
   - There were no MCP calls, no `max_chars` rejections and no recall calls (0 in all trials).
   - Codex tool calls fell from +126% with v0.5.0 to −4.2%.
   - This is why the Codex overhead shrank so much.

## Limitations

- **Small sample:** 6 pairs per host, 2 per workload.
- **Arm order:** Claude ran treatment first in 4 of its 6 pairs, Codex in 3 of 6. That is the luck of the recorded seeds; they were not re-drawn.
- **Small workloads:** the fixture repository is small. Large, noisy builds, where compression could matter more, were not measured.
- **Codex cache writes:** Codex does not report cache-write tokens (the counter is 0 or unknown), so Codex "excluding cache reads" equals uncached input plus output.
- **Provider caching:** caching is not controlled, and cache-read volume dominates totals on both hosts.
- **Ledger units:** ledger figures are local payload bytes, not provider tokens.

## Reproduce

    python3 benchmarks/frontier/run_program.py OUT1 --neutral-root /tmp/srbench-g1 --seed 61001 --repetition 1 --treatment 0.5.1
    python3 benchmarks/frontier/run_program.py OUT2 --neutral-root /tmp/srbench-g2 --seed 62001 --repetition 2 --treatment 0.5.1
    python3 benchmarks/frontier/analyze.py OUT1 OUT2 --out benchmarks/frontier/results-0.5.1

Raw transcripts are kept privately, outside the repository. Only sanitized counters and outcomes are committed.
