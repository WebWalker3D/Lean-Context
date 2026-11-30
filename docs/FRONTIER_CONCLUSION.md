# Conclusion: output compression cannot cut frontier CLI token use

**Finding.** Wrapping and compressing command output cannot produce meaningful total-token savings on Claude Code or Codex CLI. Both hosts already cap tool output before the model sees it. They apply that cap in both arms and without any per-request overhead. Claude's hook interface also cannot replace the output of a failed command. This is a limitation of the approach, not an implementation defect, so no further token-saving trials are planned for it.

Correctness was never harmed. LeanContext's evidence features do work as designed: the archived full output, the structured failure index and lossless recall. Those features may still be worth having for their own sake, but they are not a token-saving claim.

## Evidence

### 1. Paired benchmarks: no demonstrated saving

All results below are from real, authenticated CLI sessions, checked with hidden tests run outside the agent's workspace.

| Study | Valid trials | Claude total tokens | Codex total tokens | Correctness |
|---|---|---|---|---|
| v0.5.0 (MCP + instructions) | 20 | −14.7% (excluding cache reads +9.1%) | +39.7%, 6/6 pairs higher | unchanged |
| v0.5.1 (wrapper-only) | 24 | +16.0% | +6.6% | unchanged |
| v0.5.1 + 1b1a735 (tail-safe, compact siblings; debug workload only) | 8 | +16.4% | +11.1% | unchanged |

Details: [FRONTIER_BENCHMARKS.md](FRONTIER_BENCHMARKS.md) and [FRONTIER_BENCHMARKS_0.5.1.md](FRONTIER_BENCHMARKS_0.5.1.md).

### 2. What reaches the model (host probes, 2026-11-30)

The probe scripts and instructions are in `benchmarks/frontier/probes/`. Each probe ran a failing command that printed N lines of 72 characters.

**Claude Code 2.1.332**

- **Failed commands go to a different hook event.** A failed Bash command fires `PostToolUseFailure`, not `PostToolUse`. Its payload has `tool_response: null`, and the output appears only in an `error` string.
- **Failure output cannot be replaced.** An `updatedToolOutput` returned from `PostToolUseFailure` is ignored: the model quoted the original output verbatim.
- **Successful output can be replaced.** On `PostToolUse` the replacement works.
- **The optional LeanContext hook never sees a failed run.** It registers only `PostToolUse` and also returns early for piped commands. So during repair cycles it never acts on the failing runs that matter.
- **Failure output is cut to its head.** 345 KB of failing output reached the model as 10,040 characters: the first ~410 lines, then cut. A pytest summary at the end would be lost.
- **Claude also trims output itself.** It habitually pipes test runs through `tail -30` to `-60`. Across the debug trials it took in about 3–4 KB of pytest output per run, in both arms.

**Codex CLI 0.172.0**

- **Large output is cut to about 10,000 tokens.** The model sees the head and tail, with a notice such as `Warning: truncated output (original token count: 45628)` … `…35628 tokens truncated…`. A 182 KB output reached the model as roughly 10k tokens. A 29 KB output arrived whole.
- **Two readings are unexplained.** For outputs of 73 KB and 365 KB, input tokens grew by fewer than 200 over an empty output, yet the model reported seeing all of the lines. Those two results are not relied on here.

### 3. Why the ceiling is too low

- **Claude:** a failing run adds at most about 2.5k tokens to the context in either arm, and usually less, because the agent tails the output. Repair sessions use 200k–700k tokens. Saving at most a few thousand tokens per run, minus LeanContext's own instruction and framing overhead, cannot reach a 10% total saving.
- **Codex:** each run that hits the cap can save at most about 7–8k tokens, which are then re-read from cache on later requests. That leaves a narrow theoretical window, but only if LeanContext's own report stays far below the cap. With hundreds of KB of distinct failures, the balanced policy of keeping one full trace per distinct failure group would exceed the cap itself. No measured study came close.
- **Most tokens are not command output.** Totals are dominated by cache reads of the growing conversation: source files the agent reads, its own reasoning and the system prompt. Command output is a small share.

## Decision criteria

The pre-agreed criteria for a large-output study were at least 10% fewer total tokens in at least 4 of 6 pairs per host, with correctness unchanged. That study was not run. The probes show its input premise, several hundred KB of diagnostic output reaching the model, does not hold for either host in either arm. The Claude half was unreachable by construction. The Codex half had only a narrow theoretical window that no earlier measurement approached.

## What remains valid

- **Benchmark infrastructure.** The paired-worktree harness, arm-neutral paths, checkers run outside the agent's workspace, Claude and Codex usage audit fixes, the sanitized analyzer and these probes. Together they measure any agent tooling honestly.
- **Evidence handling, if valued for its own sake.**
  - complete archived output beyond the host's cap
  - a failure index that survives `tail`
  - grouped recall
  - output that never drops evidence silently

  None of these is a token-saving claim.
- **Re-evaluate if the hosts change.** The conclusion should be revisited if either host removes its output cap, or if Claude's failure hook gains output replacement.
