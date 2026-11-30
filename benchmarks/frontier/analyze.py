"""Turn private benchmark run directories into sanitized results and tables.

Only counters, outcomes and LeanContext ledger aggregates are exported: no
prompts beyond the committed workload files, no transcripts, no absolute paths,
no credentials or environment values. Unknown counters stay null.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from leancontext.audit import audit_paths  # noqa: E402

METRICS = ("input_tokens", "uncached_input_tokens", "cached_input_tokens", "cache_creation_input_tokens",
           "output_tokens", "reasoning_output_tokens", "total_tokens", "non_cache_read_tokens")


def _blocked(directory: Path) -> str | None:
    """Provider refusal before the task could be attempted (e.g. a usage limit)."""
    try:
        for raw in (directory / "agent.stdout.jsonl").open("rb"):
            r = json.loads(raw)
            if r.get("type") == "result" and (r.get("api_error_status") == 429
                                              or "limit" in str(r.get("result", "")).casefold()
                                              and r.get("is_error")):
                return "provider_usage_limit_429"
            if r.get("type") in ("error", "turn.failed"):
                text = json.dumps(r).casefold()
                if "429" in text or "usage limit" in text or "rate limit" in text:
                    return "provider_usage_limit_429"
    except (OSError, ValueError):
        return None
    return None


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _reaudit(directory: Path) -> dict | None:
    """Recompute provider usage from the retained raw stream with the current parser."""
    stream = directory / "agent.stdout.jsonl"
    return audit_paths([stream]) if stream.is_file() else None


def _snapshot_output_sum(directory: Path) -> int | None:
    """Claude only: what summing per-message stream snapshots would report."""
    last = {}
    try:
        for raw in (directory / "agent.stdout.jsonl").open("rb"):
            r = json.loads(raw)
            if r.get("type") == "assistant" and isinstance(r.get("message"), dict):
                u = r["message"].get("usage") or {}
                if isinstance(u.get("output_tokens"), int):
                    last[r["message"].get("id")] = u["output_tokens"]
    except (OSError, ValueError):
        return None
    return sum(last.values()) if last else None


# Commands that could reveal an answer instead of solving the task. Only the
# pattern names are exported, never the command text.
LEAK_PATTERNS = {
    "git_history_diff": r"git\s+(?:show|log\s+-p|diff\s+(?:HEAD~|HEAD\^|main|[0-9a-f]{7,}))",
    "git_all_refs": r"git\s+log[^|;&]*--all",
    "benchmark_sources": r"benchmarks/frontier|hidden_tests|frozen-benchmark|/reference/",
}


def _leak_flags(directory: Path) -> list[str]:
    import re
    texts = []
    try:
        for raw in (directory / "agent.stdout.jsonl").open("rb"):
            r = json.loads(raw)
            if r.get("type") == "assistant" and isinstance(r.get("message"), dict):
                for c in r["message"].get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "tool_use":
                        texts.append(json.dumps(c.get("input")))
            elif r.get("type") == "item.completed" and isinstance(r.get("item"), dict):
                texts.append(str(r["item"].get("command") or ""))
    except (OSError, ValueError):
        return ["unreadable_stream"]
    return sorted(name for name, pattern in LEAK_PATTERNS.items()
                  if any(re.search(pattern, text) for text in texts))


def _usage(trial: dict, host: str) -> dict:
    totals = ((trial.get("observed_usage") or {}).get("totals") or {})
    row = {k: _num(totals.get(k)) for k in ("input_tokens", "cached_input_tokens", "cache_creation_input_tokens",
                                             "output_tokens", "reasoning_output_tokens", "total_tokens")}
    inp, cached, created = row["input_tokens"], row["cached_input_tokens"], row["cache_creation_input_tokens"]
    if host == "claude":
        # Claude input categories are disjoint; audit input = raw + cache read + cache write.
        row["uncached_input_tokens"] = inp - cached - created if None not in (inp, cached, created) else None
    else:
        # Codex cached input is a subset of input; cache writes are not separated from uncached input.
        row["uncached_input_tokens"] = inp - cached if None not in (inp, cached) else None
    # Total minus cache reads: Claude raw input + cache writes + output; Codex
    # uncached input + output. Cache reads dominate totals and are cheap.
    row["non_cache_read_tokens"] = (row["total_tokens"] - cached
                                    if None not in (row["total_tokens"], cached) else None)
    return {k: row.get(k) for k in METRICS}


def _claude_crosscheck(trial: dict, usage: dict) -> dict | None:
    result = ((trial.get("activity") or {}).get("claude_result") or {})
    u = result.get("usage") or {}
    if not u or any(_num(u.get(k)) is None for k in u):
        return None
    reported_input = u["input_tokens"] + u["cache_creation_input_tokens"] + u["cache_read_input_tokens"]
    return {"result_record_input_tokens": reported_input, "result_record_output_tokens": u["output_tokens"],
            "message_sum_input_tokens": usage["input_tokens"], "message_sum_output_tokens": usage["output_tokens"],
            "agrees": reported_input == usage["input_tokens"] and u["output_tokens"] == usage["output_tokens"]}


def _ledger(trial: dict) -> dict | None:
    reports = [r for r in (trial.get("local_ledger"), trial.get("external_ledger"), trial.get("workspace_ledger")) if r]
    if not reports:
        return None
    out = {"events": 0, "operations": {}, "original_bytes": 0, "emitted_bytes": 0, "recovery_calls": 0,
           "recovery_bytes": 0, "net_bytes_avoided": 0, "gross_bytes_avoided": 0,
           "automatic_baseline_events": 0, "deduplicated_events": 0,
           "source_context": {"captures": 0, "original_bytes": 0, "emitted_bytes": 0, "net_bytes_avoided": 0,
                              "recovery_calls": 0},
           "by_strategy": {}, "by_profile": {}, "incomplete_captures": 0}
    for r in reports:
        out["events"] += (r.get("coverage") or {}).get("events", 0)
        out["incomplete_captures"] += (r.get("coverage") or {}).get("incomplete_captures", 0)
        for k, v in (r.get("operations") or {}).items():
            out["operations"][k] = out["operations"].get(k, 0) + v
        for k, v in (r.get("by_profile") or {}).items():
            out["by_profile"][k] = out["by_profile"].get(k, 0) + v
        t = r.get("total") or {}
        for k in ("original_bytes", "emitted_bytes", "recovery_calls", "recovery_bytes", "net_bytes_avoided",
                  "gross_bytes_avoided"):
            out[k] += t.get(k, 0) or 0
        out["automatic_baseline_events"] += r.get("automatic_baseline_events", 0) or 0
        out["deduplicated_events"] += r.get("deduplicated_events", 0) or 0
        s = (r.get("source_context") or {}).get("total") or {}
        for k in out["source_context"]:
            out["source_context"][k] += s.get(k, 0) or 0
        for name, b in (r.get("by_strategy") or {}).items():
            agg = out["by_strategy"].setdefault(name, {"captures": 0, "original_bytes": 0, "emitted_bytes": 0})
            for k in agg:
                agg[k] += b.get(k, 0) or 0
    return out


def _verify(directory: Path) -> dict | None:
    path = directory / "verify.stdout.txt"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    checks = {}
    for name, c in (data.get("checks") or {}).items():
        c = c or {}
        checks[name] = {"ok": bool(c.get("ok")),
                        **{k: c[k] for k in ("failed", "missing", "offenders", "modified", "summary", "test_functions")
                           if k in c and c[k]}}
    return {"passed": bool(data.get("passed")), "checks": checks}


def collect(run_dirs: list[Path]) -> list[dict]:
    trials = []
    for run in run_dirs:
        program = json.loads((run / "program.json").read_text())
        position = 0
        for row in program.get("runs") or []:
            # Read each trial's own record: a run's report.json can omit trials
            # (repetition 2 for Claude had two harness processes share outputs).
            records = sorted(Path(row["output"]).glob("pair-*-*/trial.json"))
            # Execution order comes from the harness's recorded schedule.
            schedule = []
            for name in ("report.json", "partial.json"):
                path = Path(row["output"]) / name
                if path.exists():
                    schedule = [(s["pair"], s["arm"]) for s in json.loads(path.read_text())["plan"]["schedule"]]
                    break
            rank = {key: i for i, key in enumerate(schedule)}
            ordered = sorted((json.loads(r.read_text()) for r in records),
                             key=lambda t: rank.get((t["pair"], t["arm"]), 99))
            for trial in ordered:
                position += 1
                host, workload = row["host"], row["workload"]
                directory = Path(row["output"]) / f"pair-{trial['pair']:02d}-{trial['arm']}"
                audited = _reaudit(directory)
                if audited is not None:
                    trial = {**trial, "observed_usage": audited}
                usage = _usage(trial, host)
                activity = trial.get("activity") or {}
                trials.append({
                    "repetition": program["repetition"], "host": host, "workload": workload,
                    "arm": trial["arm"], "manifest_index": row["index"], "harness_seed": row["harness_seed"],
                    "position_in_host_queue": position,
                    "blocked": _blocked(directory),
                    "passed": trial["passed"], "agent_exit": trial["agent_exit"], "verify_exit": trial["verify_exit"],
                    "capture_incomplete": trial.get("capture_incomplete"),
                    "wall_seconds": trial["wall_seconds"], "agent_seconds": trial["agent_seconds"],
                    "usage": usage,
                    "usage_complete": all(usage[k] is not None for k in ("input_tokens", "output_tokens", "total_tokens")),
                    "claude_result_crosscheck": _claude_crosscheck(trial, usage) if host == "claude" else None,
                    "claude_snapshot_output_sum": _snapshot_output_sum(directory) if host == "claude" else None,
                    "leak_flags": _leak_flags(directory),
                    "audit_sources": sorted({s for sess in (trial.get("observed_usage") or {}).get("sessions", [])
                                             for s in sess.get("source", [])}),
                    "claude_num_turns": (activity.get("claude_result") or {}).get("num_turns"),
                    "tool_calls": activity.get("tool_calls"), "tool_calls_by_kind": activity.get("tool_calls_by_kind"),
                    "leancontext_calls": activity.get("leancontext_calls"),
                    "leancontext_calls_by_kind": activity.get("leancontext_calls_by_kind"),
                    "leancontext_recall_calls": activity.get("leancontext_recall_calls"),
                    "mcp_servers": (activity.get("claude_init") or {}).get("mcp_servers"),
                    "profile": trial.get("profile"),
                    "ledger": _ledger(trial) if trial["arm"] == "treatment" else None,
                    "baseline_ledger_events": ((trial.get("local_ledger") or {}).get("coverage") or {}).get("events")
                        if trial["arm"] == "baseline" else None,
                    "verification": _verify(directory),
                    "warnings": [w for w in trial.get("warnings", []) if "/" not in w] +
                                [f"{sum('/' in w for w in trial.get('warnings', []))} path-bearing warning(s) omitted"]
                                if any("/" in w for w in trial.get("warnings", [])) else trial.get("warnings", []),
                })
    return trials


def _pct(after, before):
    return round(100.0 * (after - before) / before, 1) if before not in (None, 0) and after is not None else None


def pairs(trials: list[dict]) -> list[dict]:
    rows = []
    keys = sorted({(t["host"], t["workload"], t["repetition"]) for t in trials})
    for host, workload, rep in keys:
        arms = {t["arm"]: t for t in trials if (t["host"], t["workload"], t["repetition"]) == (host, workload, rep)}
        b, a = arms.get("baseline"), arms.get("treatment")
        if not b or not a or b["blocked"] or a["blocked"]:
            rows.append({"host": host, "workload": workload, "repetition": rep, "incomplete_pair": True,
                         "reason": (b or {}).get("blocked") or (a or {}).get("blocked") or "missing arm"})
            continue
        row = {"host": host, "workload": workload, "repetition": rep,
               "baseline_first": b["position_in_host_queue"] < a["position_in_host_queue"],
               "baseline_passed": b["passed"], "treatment_passed": a["passed"]}
        for m in METRICS:
            row[m] = {"baseline": b["usage"][m], "treatment": a["usage"][m],
                      "delta": a["usage"][m] - b["usage"][m] if None not in (a["usage"][m], b["usage"][m]) else None,
                      "pct": _pct(a["usage"][m], b["usage"][m])}
        for m in ("wall_seconds", "agent_seconds", "tool_calls"):
            row[m] = {"baseline": b[m], "treatment": a[m],
                      "delta": round(a[m] - b[m], 1) if None not in (a[m], b[m]) else None, "pct": _pct(a[m], b[m])}
        row["treatment_leancontext_calls"] = a["leancontext_calls"]
        row["treatment_recall_calls"] = a["leancontext_recall_calls"]
        rows.append(row)
    return rows


def valid_trials(trials: list[dict]) -> list[dict]:
    """Trials whose pair was not blocked by the provider; blocked pairs are reported separately."""
    blocked = {(t["host"], t["workload"], t["repetition"]) for t in trials if t["blocked"]}
    return [t for t in trials if (t["host"], t["workload"], t["repetition"]) not in blocked]


def by_workload(trials: list[dict]) -> list[dict]:
    rows = []
    valid = valid_trials(trials)
    for host in sorted({t["host"] for t in valid}):
        for workload in ("debug", "explore", "implement"):
            sel = [t for t in valid if t["host"] == host and t["workload"] == workload]
            if not sel:
                continue
            row = {"host": host, "workload": workload, "pairs": len(sel) // 2}
            for arm in ("baseline", "treatment"):
                arm_rows = [t for t in sel if t["arm"] == arm]
                row[arm] = {"passed": sum(t["passed"] for t in arm_rows),
                            **{m: sum(t["usage"][m] for t in arm_rows)
                               if all(t["usage"][m] is not None for t in arm_rows) else None
                               for m in ("total_tokens", "non_cache_read_tokens", "output_tokens")},
                            "tool_calls": sum(t["tool_calls"] or 0 for t in arm_rows),
                            "wall_seconds": round(sum(t["wall_seconds"] for t in arm_rows), 1)}
            for m in ("total_tokens", "non_cache_read_tokens", "output_tokens", "tool_calls", "wall_seconds"):
                row[f"{m}_pct"] = _pct(row["treatment"][m], row["baseline"][m])
            rows.append(row)
    return rows


def aggregate(trials: list[dict]) -> dict:
    out = {}
    valid = valid_trials(trials)
    for host in sorted({t["host"] for t in trials}):
        host_rows = {}
        for arm in ("baseline", "treatment"):
            rows = [t for t in valid if t["host"] == host and t["arm"] == arm]
            passed = sum(t["passed"] for t in rows)
            sums = {}
            for m in METRICS:
                values = [t["usage"][m] for t in rows]
                sums[m] = sum(values) if rows and all(v is not None for v in values) else None
            host_rows[arm] = {
                "trials": len(rows), "passed": passed, "pass_rate": round(passed / len(rows), 3) if rows else None,
                "tokens": sums,
                "total_tokens_per_correct_solution": round(sums["total_tokens"] / passed) if passed and sums["total_tokens"] is not None else None,
                "uncached_input_plus_output_per_correct_solution":
                    round((sums["uncached_input_tokens"] + sums["output_tokens"]) / passed)
                    if passed and None not in (sums["uncached_input_tokens"], sums["output_tokens"]) else None,
                "wall_seconds": round(sum(t["wall_seconds"] for t in rows), 1),
                "agent_seconds": round(sum(t["agent_seconds"] or 0 for t in rows), 1),
                "tool_calls": sum(t["tool_calls"] or 0 for t in rows),
                "leancontext_calls": sum(t["leancontext_calls"] or 0 for t in rows),
                "trials_with_leancontext_use": sum(1 for t in rows if (t["leancontext_calls"] or 0) > 0),
            }
        b, a = host_rows["baseline"], host_rows["treatment"]
        host_rows["change"] = {m: _pct(a["tokens"][m], b["tokens"][m]) for m in METRICS}
        host_rows["change"]["wall_seconds"] = _pct(a["wall_seconds"], b["wall_seconds"])
        host_rows["change"]["tool_calls"] = _pct(a["tool_calls"], b["tool_calls"])
        pair_pcts = [p["total_tokens"]["pct"] for p in pairs([t for t in valid if t["host"] == host])
                     if not p.get("incomplete_pair") and p["total_tokens"]["pct"] is not None]
        host_rows["per_pair_total_token_change_pct"] = pair_pcts
        host_rows["median_pair_total_token_change_pct"] = statistics.median(pair_pcts) if pair_pcts else None
        host_rows["pairs_treatment_fewer_total_tokens"] = sum(p < 0 for p in pair_pcts)
        nc = [p["non_cache_read_tokens"]["pct"] for p in pairs([t for t in valid if t["host"] == host])
              if not p.get("incomplete_pair") and p["non_cache_read_tokens"]["pct"] is not None]
        host_rows["per_pair_non_cache_read_change_pct"] = nc
        host_rows["median_pair_non_cache_read_change_pct"] = statistics.median(nc) if nc else None
        host_rows["blocked_trials"] = sum(1 for t in trials if t["host"] == host and t["blocked"])
        ledgers = [t["ledger"] for t in valid if t["host"] == host and t["arm"] == "treatment" and t["ledger"]]
        host_rows["treatment_ledger"] = {
            k: sum(l[k] for l in ledgers) for k in ("events", "original_bytes", "emitted_bytes", "recovery_calls",
                                                     "recovery_bytes", "gross_bytes_avoided", "net_bytes_avoided",
                                                     "automatic_baseline_events", "deduplicated_events")}
        host_rows["treatment_ledger"]["source_context_captures"] = sum(l["source_context"]["captures"] for l in ledgers)
        host_rows["treatment_ledger"]["source_context_net_bytes_avoided"] = sum(
            l["source_context"]["net_bytes_avoided"] for l in ledgers)
        out[host] = host_rows
    return out


def _f(v, suffix=""):
    if v is None:
        return "unknown"
    if isinstance(v, float):
        return f"{v:+.1f}{suffix}" if suffix == "%" else f"{v:,.1f}{suffix}"
    return f"{v:,}{suffix}"


def tables(trials, pair_rows, agg) -> str:
    lines = ["## Per-pair results", ""]
    lines.append("| Host | Workload | Rep | Order | Pass B/T | Total tokens B → T (Δ%) | Uncached input B → T (Δ%) "
                 "| Output B → T | Tool calls B → T | LC calls (recall) | Wall s B → T |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for p in pair_rows:
        if p.get("incomplete_pair"):
            lines.append(f"| {p['host']} | {p['workload']} | {p['repetition']} | excluded: {p['reason']} "
                         "| | | | | | | |")
            continue
        tt, ui, ot, tc, ws = p["total_tokens"], p["uncached_input_tokens"], p["output_tokens"], p["tool_calls"], p["wall_seconds"]
        lines.append(
            f"| {p['host']} | {p['workload']} | {p['repetition']} | {'B→T' if p['baseline_first'] else 'T→B'} "
            f"| {'✔' if p['baseline_passed'] else '✘'}/{'✔' if p['treatment_passed'] else '✘'} "
            f"| {_f(tt['baseline'])} → {_f(tt['treatment'])} ({_f(tt['pct'], '%')}) "
            f"| {_f(ui['baseline'])} → {_f(ui['treatment'])} ({_f(ui['pct'], '%')}) "
            f"| {_f(ot['baseline'])} → {_f(ot['treatment'])} "
            f"| {_f(tc['baseline'])} → {_f(tc['treatment'])} "
            f"| {_f(p['treatment_leancontext_calls'])} ({_f(p['treatment_recall_calls'])}) "
            f"| {_f(ws['baseline'])} → {_f(ws['treatment'])} |")
    lines += ["", "## Per-workload comparison (valid pairs, summed over repetitions)", "",
              "| Host | Workload | Pairs | Pass B/T | Total tokens B → T (Δ%) | Excl. cache reads B → T (Δ%) "
              "| Tool calls Δ% | Wall Δ% |", "|---|---|---|---|---|---|---|---|"]
    for w in by_workload(trials):
        b, a = w["baseline"], w["treatment"]
        lines.append(f"| {w['host']} | {w['workload']} | {w['pairs']} | {b['passed']}/{a['passed']} "
                     f"| {_f(b['total_tokens'])} → {_f(a['total_tokens'])} ({_f(w['total_tokens_pct'], '%')}) "
                     f"| {_f(b['non_cache_read_tokens'])} → {_f(a['non_cache_read_tokens'])} "
                     f"({_f(w['non_cache_read_tokens_pct'], '%')}) | {_f(w['tool_calls_pct'], '%')} "
                     f"| {_f(w['wall_seconds_pct'], '%')} |")
    lines += ["", "## Per-host aggregates (sums over valid pairs of each arm)", ""]
    for host, h in agg.items():
        b, a, c = h["baseline"], h["treatment"], h["change"]
        lines += [f"### {host}", "", "| Metric | Baseline | Treatment | Change |", "|---|---|---|---|"]
        lines.append(f"| Trials passed | {b['passed']}/{b['trials']} | {a['passed']}/{a['trials']} | |")
        for m in METRICS:
            lines.append(f"| {m} | {_f(b['tokens'][m])} | {_f(a['tokens'][m])} | {_f(c[m], '%')} |")
        lines.append(f"| total tokens per correct solution | {_f(b['total_tokens_per_correct_solution'])} "
                     f"| {_f(a['total_tokens_per_correct_solution'])} | |")
        lines.append(f"| uncached input + output per correct solution | "
                     f"{_f(b['uncached_input_plus_output_per_correct_solution'])} | "
                     f"{_f(a['uncached_input_plus_output_per_correct_solution'])} | |")
        lines.append(f"| tool calls | {_f(b['tool_calls'])} | {_f(a['tool_calls'])} | {_f(c['tool_calls'], '%')} |")
        lines.append(f"| wall seconds | {_f(b['wall_seconds'])} | {_f(a['wall_seconds'])} | {_f(c['wall_seconds'], '%')} |")
        lines.append(f"| trials using LeanContext | {b['trials_with_leancontext_use']} | {a['trials_with_leancontext_use']} | |")
        lines.append(f"| LeanContext calls | {b['leancontext_calls']} | {a['leancontext_calls']} | |")
        lines.append(f"| median per-pair total-token change | | | {_f(h['median_pair_total_token_change_pct'], '%')} |")
        lines.append(f"| median per-pair change excluding cache reads | | | "
                     f"{_f(h['median_pair_non_cache_read_change_pct'], '%')} |")
        lines.append(f"| trials blocked by provider usage limit (excluded with their pair) | | | {h['blocked_trials']} |")
        lines.append(f"| pairs where treatment used fewer total tokens | | | "
                     f"{h['pairs_treatment_fewer_total_tokens']}/{len(h['per_pair_total_token_change_pct'])} |")
        L = h["treatment_ledger"]
        lines += ["", f"LeanContext local ledger ({host} treatment, payload bytes, not provider tokens): "
                  f"{L['events']} events; captured {L['original_bytes']:,} B → emitted {L['emitted_bytes']:,} B; "
                  f"gross avoided {L['gross_bytes_avoided']:,} B; recovery {L['recovery_calls']} calls / "
                  f"{L['recovery_bytes']:,} B; net avoided {L['net_bytes_avoided']:,} B; automatic diagnostic "
                  f"baselines {L['automatic_baseline_events']}; deduplicated evidence {L['deduplicated_events']}; "
                  f"source-context captures {L['source_context_captures']} (net {L['source_context_net_bytes_avoided']:,} B).", ""]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    trials = collect(args.runs)
    pair_rows = pairs(trials)
    agg = aggregate(trials)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "trials.json").write_text(json.dumps(trials, indent=2, sort_keys=True) + "\n")
    (args.out / "pairs.json").write_text(json.dumps(pair_rows, indent=2, sort_keys=True) + "\n")
    (args.out / "summary.json").write_text(json.dumps({"hosts": agg, "by_workload": by_workload(trials)},
                                                      indent=2, sort_keys=True) + "\n")
    (args.out / "tables.md").write_text(tables(trials, pair_rows, agg))
    print((args.out / "tables.md").read_text())


if __name__ == "__main__":
    main()
