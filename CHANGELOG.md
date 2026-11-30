# Changelog

## Unreleased

- Conclude the token-saving investigation: both hosts already cap tool output, and Claude failure hooks cannot replace output, so output compression cannot meaningfully reduce frontier CLI token use. Add host output-path probes. See docs/FRONTIER_CONCLUSION.md.
- Repeat frontier CLI benchmark of v0.5.1 wrapper-only integration (24/24 valid trials): no demonstrated saving (Claude +16.0% total tokens, Codex +6.6%); correctness unchanged. See docs/FRONTIER_BENCHMARKS_0.5.1.md.
- Diagnostic reports now print traces first and the summary, failure index and recall reference last, as pytest does. Agents that pipe output through `tail` (Claude did in every debug trial, then reran pytest natively) keep every failure identity.
- Pytest group representatives sharing frames and marked source with an earlier group show only their differing lines (values, parameters, assertion details); every trace line remains in the output. On the benchmark debug run: 27,219 B → 21,730 B (raw 29,264 B).

## 0.5.1 — 2026-11-30

- Run the first real frontier-model CLI benchmark (Claude Code 2.1.332, Codex CLI 0.172.0; 24 trials, 20 valid). Result: no demonstrated token reduction on Claude (total −14.7%, excluding cache reads +9.1%) and a consistent increase on Codex (+39.7% total, 6/6 pairs); correctness unchanged. See docs/FRONTIER_BENCHMARKS.md.
- Benchmark: activate the requested profile with a pinned treatment launcher; arm-neutral worktree/cache paths; drop launching host-session variables; identical `env` controls; verification outside the agent worktree; `{worktree}`, `{mcp_config}`, `{cache_home}` and `{treatment_args}` placeholders and treatment-only `treatment_argv`; tool-call and LeanContext adoption counts; patches include new files; ledgers captured from the default cache too.
- Audit: use Claude stream-json `result` totals instead of partial per-block message snapshots (previously undercounted Claude output severalfold) and report its thinking tokens; read codex-cli 0.17x top-level `cache_write_input_tokens`.
- Add the `stockroom` benchmark fixture, three workloads with hidden acceptance tests, reference solutions, model-free verifier qualification, a program runner, and a sanitized results analyzer with a history-leak scan.
- Respond to benchmark findings: short wrapper-only integration by default; native reads/searches preferred; MCP opt-in, with no trust or permission changes. Upgrade removes only recognized managed entries.
- Use Git-excluded project-local state by default for installed projects; retain old global evidence and explicit cache overrides.
- Clamp oversized MCP requests with a visible limit and continuation rather than reject/retry.
- Balanced diagnostics retain complete distinct representatives by default, with selective group-first recall; small unchanged successes avoid extra framing.
- Reproduce historical trials with the pinned release's own installer; fix Windows path fixture. Local regressions qualify the changes, not new provider-token savings.

## 0.5.0

- Connect conservative, balanced and aggressive project profiles to CLI, runner, batch and MCP.
- Automatically select the last qualified matching direct pytest baseline; keep full raw evidence and explicit absence semantics.
- Add managed sessions, context-epoch reset, session-scoped batches, and acknowledged differential evidence reuse.
- Fix Claude hook project and host-session attribution; apply eligible profile budgets without assuming complete host capture.
- Add human-readable dashboard and full local doctor with observed adoption indicators.
- Add disk reporting, configurable advisory limits, retention previews, active-session maintenance protection, index/baseline cleanup and verified immutable event packs.
- Add isolated install guidance, source distributions, package metadata and an opt-in verified-release PyPI workflow.
- Frontier-model CLI qualification and authenticated comparisons are reserved for 0.5.1. No new provider measurements are claimed.

## 0.4.0 — 2026-11-29

This release incorporates the v0.3 development work and the v0.4 session optimization work into one published version.

- Compare explicit diagnostic snapshots, separating unchanged, changed, newly observed, observed passing and not-observed records; commands still execute once.
- Add session/epoch evidence receipts, with caller acknowledgement required for exact repeated output and overlapping unchanged source ranges.
- Add batched symbol inspection and bounded content-hash metadata index with fresh discovery, invalidation and page continuation.
- Add adaptive output targets and optional exact named BPE counts; preserve mandatory evidence and disclose overrun.
- Add session-filtered local accounting and explicit paired Git-worktree benchmark harness with independent verifier outcomes and private trial logs.

- Add command-aware diagnostic adapters for Jest/Vitest/Playwright, Cargo/Go tests, ESLint/Ruff, Git/CI and Docker/systemd logs; unsupported output falls back conservatively.
- Add opt-in progressive retrieval that keeps every recognized ID, defers only whole representatives and preserves full immutable recall.
- Improve agent adoption instructions; add opt-in small successful stdout passthrough, read-only project inspection and local canary.
- Add project upgrade/uninstall with reviewable preflight and private backups; never delete local evidence.
- Add cross-platform CI, portable Git discovery, version-derived development builds and artifact verification.

- Add a local `report` command for gross and net capture payload savings, recall overhead, expansion counts, per-command/strategy breakdowns, and explicitly labeled token estimates.
- Record allowlisted command families, actual strategy, capture completeness, and artifact references; preserve legacy ledger compatibility.
- Optionally include observed provider usage and a baseline comparison using explicitly supplied session logs.
- Integrate contributor PR #2's lazy generic compaction with exact candidate-cost checks and golden/recovery regressions.

## 0.2.0 — 2026-11-25

- Index every identified pytest failure/error, including setup, teardown, and collection records.
- Group matching exception/traceback signatures conservatively and retain a whole captured representative for each group.
- Treat diagnostic character budgets as soft targets; visibly report excess instead of clipping identities or tracebacks.
- Add `diagnostics` and `recall-many` CLI commands, plus `diagnostics`/`recall_many` operations in the existing read-only MCP tool.
- Preserve immutable diagnostic snapshots so later captures of identical text cannot change failure IDs or completeness notices.
- Select strategies for pytest, successful pytest/unittest runs, compiler errors, exact source/search output, and generic fallback; add `--strategy` override.
- Preserve complete compiler error blocks and notes across common GCC/Clang, TypeScript, MSVC, and Rust formats.
- Count batch recovery in local accounting; retain existing process/permission/hook boundaries and zero-dependency runtime.
- Add real executed 25-failure/202-pass fixtures, independent whole-trace checks, counterexample measurements, and adversarial parser/integration regressions.

## 0.1.0 — 2026-11-25

- Add bounded command capture with exact raw archives and exit preservation.
- Add source-exact retrieval, lazy discovery, outlines and one read-only MCP tool.
- Add project Codex/Claude setup and optional successful Claude Bash filtering.
- Add one-request, evidence-checked optional worker and actual-session audit.
- Include adversarial behavior tests, protocol checks, local BPE benchmark and honest limits.
