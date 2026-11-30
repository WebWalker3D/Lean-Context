"""Run the v0.5.1 frontier CLI benchmark program through `leancontext benchmark`.

Steps (all recorded under OUTPUT/program.json):
  1. Build the untreated stockroom repository with pinned commits.
  2. Freeze a copy of the verifiers/workloads outside the source checkout.
  3. Write one manifest per host x workload (identical argv for both arms).
  4. Shuffle manifest order with the recorded master seed; each manifest's
     baseline/treatment order is shuffled by the harness with a derived seed.
  5. Run hosts concurrently (different providers), manifests sequentially.

`--preflight` runs a trivial prompt per host through the same harness to
prove isolation and treatment activation before any real workload.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
SOURCE_ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from build_repo import build  # noqa: E402

# Pinned treatment builds. Each is a zipapp of the matching release tag.
TREATMENTS = {
    # v0.5.0: MCP + long instructions (first study, results/).
    "0.5.0": {"pyz": Path.home() / ".local/share/leancontext-0.5.0/leancontext.pyz", "mcp": None},
    # v0.5.1: default wrapper-only integration, no MCP (repeat study, results-0.5.1/).
    "0.5.1": {"pyz": Path.home() / ".local/share/leancontext-0.5.1/leancontext.pyz", "mcp": False},
    # v0.5.1 plus commit 1b1a735 (tail-safe reports, compact parametrized siblings).
    "0.5.1+1b1a735": {"pyz": Path.home() / ".local/share/leancontext-0.5.1-1b1a735/leancontext.pyz", "mcp": False},
}
INSTALLED_PYZ = TREATMENTS["0.5.0"]["pyz"]
HARNESS = [sys.executable, str(SOURCE_ROOT / "leancontext_launcher.py")]

HOSTS = {
    "claude": {
        "model": "claude-opus-5-5", "effort": "medium",
        "argv": ["claude", "-p", "{prompt}", "--output-format", "stream-json", "--verbose",
                 "--model", "claude-opus-5-5", "--effort", "medium",
                 # User settings (plugins, hooks) are excluded identically in both
                 # arms; only MCP servers named by {mcp_config} are loaded.
                 "--setting-sources", "project,local", "--strict-mcp-config", "--mcp-config", "{mcp_config}",
                 "--permission-mode", "dontAsk",
                 "--allowedTools", "Bash Read Edit Write Glob Grep NotebookEdit TodoWrite mcp__leancontext",
                 "--no-session-persistence"],
    },
    "codex": {
        "model": "gpt-6.2-sol", "effort": "medium",
        "argv": ["codex", "exec", "--json", "--ephemeral", "--ignore-user-config",
                 "-m", "gpt-6.2-sol", "-c", 'model_reasoning_effort="medium"', "-c", 'service_tier="default"',
                 # Trust is granted identically so project config can load in treatment.
                 "-c", 'projects."{worktree}".trust_level="trusted"',
                 "--disable", "plugins", "--disable", "apps", "--disable", "remote_plugin",
                 "--sandbox", "workspace-write", "--add-dir", "{cache_home}", "-C", "{worktree}",
                 "{treatment_args}", "{prompt}"],
        # Codex ignores project .codex/config.toml unless trust is persisted in
        # the user's global config (which this program never modifies), so the
        # identical server definition written by `leancontext setup` is passed
        # as a per-invocation override. env_vars lets the MCP server share the
        # trial ledger with sandboxed `leancontext run` calls.
        "treatment_argv": ["-c", 'mcp_servers.leancontext.command="/usr/bin/python3"',
                           "-c", 'mcp_servers.leancontext.args=["' + str(INSTALLED_PYZ) + '","serve","--root","{worktree}"]',
                           "-c", 'mcp_servers.leancontext.env_vars=["LEANCONTEXT_CACHE_HOME"]'],
    },
}
WORKLOADS = ("debug", "explore", "implement")


def _version(argv):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"unavailable: {exc}"


def manifest(host, workload, repo, commit, frozen, seed, worktree_root, *, prompt=None, verify=None, timeout=1800,
             treatment="0.5.0"):
    spec = HOSTS[host]
    pinned = TREATMENTS[treatment]
    # The Codex MCP overrides only apply to the MCP-based v0.5.0 integration;
    # v0.5.1 wrapper-only treatment installs no MCP server at all.
    with_mcp_overrides = "treatment_argv" in spec and pinned["mcp"] is None
    return {
        "repo": repo, "commit": commit, "agent": host, "workload": workload,
        # Without treatment-only arguments the placeholder is dropped (both arms).
        "agent_argv": spec["argv"] if with_mcp_overrides else [a for a in spec["argv"] if a != "{treatment_args}"],
        **({"treatment_argv": spec["treatment_argv"]} if with_mcp_overrides else {}),
        **({"mcp": pinned["mcp"]} if pinned["mcp"] is not None else {}),
        "prompt": prompt or (frozen / "workloads" / workload / "prompt.md").read_text(encoding="utf-8").strip(),
        "verify_argv": verify or ["/usr/bin/python3", str(frozen / "verify.py"), workload, "{worktree}"],
        "verify_outside_worktree": True, "profile": "balanced",
        "treatment_launcher": ["/usr/bin/python3", str(pinned["pyz"])],
        "worktree_root": str(worktree_root), "repetitions": 1, "seed": seed, "timeout": timeout,
        # pytest-xvfb (installed in the host Python) hangs inside Codex's
        # sandbox when autoloaded; disabled identically for every arm and host.
        "env": {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        "verify_timeout": 600, "stdout_is_session": True, "session_logs": [], "claude_hooks": False,
        "settings": {"model": spec["model"], "reasoning_effort": spec["effort"],
                     "cache_policy": "provider default; recorded, not controlled"},
    }


def run_manifest(path: Path, out: Path) -> dict:
    started = time.time()
    p = subprocess.run([*HARNESS, "benchmark", str(path), "--output", str(out), "--apply"],
                       capture_output=True, text=True)
    (out.parent / f"{out.name}.harness.log").write_text(p.stdout[-20000:] + "\n--- stderr ---\n" + p.stderr[-20000:])
    return {"manifest": str(path), "output": str(out), "exit": p.returncode,
            "started": started, "finished": time.time()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, help="New private run directory (outside the repository)")
    parser.add_argument("--neutral-root", type=Path, required=True,
                        help="Directory for the benchmark repo and arm-neutral worktrees")
    parser.add_argument("--seed", type=int, default=51001)
    parser.add_argument("--repetition", type=int, default=1)
    parser.add_argument("--hosts", nargs="+", default=list(HOSTS), choices=list(HOSTS))
    parser.add_argument("--workloads", nargs="+", default=list(WORKLOADS), choices=list(WORKLOADS))
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--treatment", choices=list(TREATMENTS), default="0.5.0",
                        help="Pinned LeanContext build used by the treatment arm")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    neutral = args.neutral_root.resolve()
    repo_info = build(neutral / f"r{args.repetition}")
    frozen = out / "frozen-benchmark"
    shutil.copytree(HERE, frozen, ignore=shutil.ignore_patterns("results", "__pycache__", "*.pyc"))
    rng = random.Random(args.seed + 1000 * args.repetition)
    jobs = []
    if args.preflight:
        for host in args.hosts:
            prompt = ("Preflight check; do not edit files. If your project instructions describe LeanContext, "
                      "call its MCP context tool once to list files, then run `python -m pytest -q` the way those "
                      "instructions say, then recall that output's artifact reference once. Otherwise just run "
                      "`python -m pytest -q`. Reply with one line: the number of tests that passed, and whether "
                      "you used LeanContext (YES/NO).")
            jobs.append((host, "preflight", manifest(host, "preflight", repo_info["repos"]["implement"],
                         repo_info["commits"]["implement"], frozen, rng.randrange(2**32), neutral / "w",
                         prompt=prompt, verify=["/usr/bin/true"], timeout=300,
                         treatment=args.treatment)))
    else:
        for host in args.hosts:
            for workload in args.workloads:
                jobs.append((host, workload, manifest(host, workload, repo_info["repos"][workload],
                             repo_info["commits"][workload], frozen, rng.randrange(2**32), neutral / "w",
                             treatment=args.treatment)))
    rng.shuffle(jobs)
    order = []
    for index, (host, workload, data) in enumerate(jobs):
        path = out / f"manifest-{index:02d}-{host}-{workload}.json"
        path.write_text(json.dumps(data, indent=2) + "\n")
        order.append({"index": index, "host": host, "workload": workload, "manifest": str(path),
                      "harness_seed": data["seed"]})
    program = {"format": "leancontext-frontier-program-v1", "master_seed": args.seed,
               "repetition": args.repetition, "preflight": args.preflight, "treatment": args.treatment, "repo": repo_info,
               "order": order, "versions": {
                   "claude": _version(["claude", "--version"]), "codex": _version(["codex", "--version"]),
                   "leancontext_treatment": _version(["/usr/bin/python3", str(TREATMENTS[args.treatment]["pyz"]), "--version"]),
                   "harness_git": _version(["git", "-C", str(SOURCE_ROOT), "rev-parse", "HEAD"]),
                   "python": sys.version.split()[0]},
               "hosts": {h: {k: v for k, v in HOSTS[h].items()} for h in args.hosts},
               "concurrency": "hosts run concurrently; manifests within a host run sequentially"}
    (out / "program.json").write_text(json.dumps(program, indent=2) + "\n")

    def host_queue(host):
        results = []
        for row in order:
            if row["host"] == host:
                results.append({**row, **run_manifest(Path(row["manifest"]),
                                                      out / f"run-{row['index']:02d}-{host}-{row['workload']}")})
                (out / f"progress-{host}.json").write_text(json.dumps(results, indent=2) + "\n")
        return results

    with ThreadPoolExecutor(max_workers=len(args.hosts)) as pool:
        finished = [r for rs in pool.map(host_queue, args.hosts) for r in rs]
    program["runs"] = sorted(finished, key=lambda r: r["index"])
    (out / "program.json").write_text(json.dumps(program, indent=2) + "\n")
    print(json.dumps({"output": str(out), "runs": [(r["host"], r["workload"], r["exit"]) for r in program["runs"]]}))
    return 0 if all(r["exit"] == 0 for r in program["runs"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
