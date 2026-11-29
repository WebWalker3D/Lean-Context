"""Explicit local A/B trials against a pinned commit. No agent execution by default."""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import random
import re
import subprocess
import time

from .audit import audit_paths, compare_reports, METRICS
from .install import setup_project, _checked_path
from .report import usage_report
from .runner import run_command
from .store import Store, _atomic


def _argv(value, field):
    if (not isinstance(value, list) or not value or len(value) > 128
            or any(not isinstance(a,str) or not a or '\0' in a or len(a)>100000 for a in value)):
        raise ValueError(f'{field} must be a bounded argv array (no implicit shell)')
    return list(value)


def _bounded_int(value, field, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{field} must be {low}–{high}')
    return value


def _git(repo, *args):
    p = subprocess.run(['git','-C',str(repo),*args],capture_output=True,
                       text=True,encoding='utf-8',errors='replace',timeout=90)
    if p.returncode:
        raise RuntimeError(f'Git {args[0]} failed: {p.stderr.strip()[:500]}')
    return p.stdout.strip()


def _config(manifest):
    path = Path(manifest)
    if path.stat().st_size > 512*1024:
        raise ValueError('Benchmark manifest exceeds 512 KiB')
    obj = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(obj,dict):
        raise ValueError('Benchmark manifest must be an object')
    allowed = {'repo','commit','agent','agent_argv','verify_argv','prompt','repetitions','seed',
               'timeout','verify_timeout','session_logs','stdout_is_session','claude_hooks','settings'}
    if set(obj)-allowed:
        raise ValueError('Unknown benchmark manifest keys: '+', '.join(sorted(set(obj)-allowed)))
    root = Path(obj['repo']).expanduser().resolve(strict=True)
    commit = obj.get('commit')
    if not isinstance(commit,str) or not re.fullmatch(r'[0-9a-fA-F]{40}|[0-9a-fA-F]{64}',commit):
        raise ValueError('commit must be a full immutable Git commit hash')
    if obj.get('agent') not in ('codex','claude'):
        raise ValueError('agent must be codex or claude')
    args = _argv(obj.get('agent_argv'),'agent_argv')
    verify = _argv(obj.get('verify_argv'),'verify_argv')
    prompt = obj.get('prompt')
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>100000 or '\0' in prompt:
        raise ValueError('prompt must be a nonempty bounded string')
    if args.count('{prompt}') != 1:
        raise ValueError('agent_argv must contain exactly one separate {prompt} argument')
    logs = obj.get('session_logs',[])
    if not isinstance(logs,list) or len(logs)>32:
        raise ValueError('session_logs must contain at most 32 explicit repository-relative paths')
    for name in logs:
        if (not isinstance(name,str) or not name or len(name)>512 or '\\' in name
                or ':' in name or PurePosixPath(name).is_absolute() or '..' in PurePosixPath(name).parts):
            raise ValueError('Use explicit safe relative POSIX session log paths')
    for field in ('stdout_is_session','claude_hooks'):
        if type(obj.get(field,False)) is not bool:
            raise ValueError(f'{field} must be boolean')
    if obj.get('claude_hooks') and obj['agent'] != 'claude':
        raise ValueError('Claude hooks are only supported in Claude treatment')
    return {**obj, 'repo':str(root), 'commit':commit.lower(), 'agent_argv':args,
            'verify_argv':verify,'session_logs':logs,
            'repetitions':_bounded_int(obj.get('repetitions',2),'repetitions',1,20),
            'seed':_bounded_int(obj.get('seed',42),'seed',0,2**32-1),
            'timeout':_bounded_int(obj.get('timeout',1800),'timeout',1,86400),
            'verify_timeout':_bounded_int(obj.get('verify_timeout',300),'verify_timeout',1,86400)}


def _check_unintegrated(root):
    # A frozen source commit already containing a LeanContext integration is
    # not an untreated baseline. Reject instead of stripping arbitrary config.
    for name in ('AGENTS.md','CLAUDE.md','.codex/config.toml','.mcp.json','.claude/settings.local.json'):
        path = _checked_path(root,name)
        if not path.exists():
            continue
        if path.is_symlink() or path.stat().st_size>2*1024*1024:
            raise ValueError(f'Cannot establish untreated baseline: {name}')
        if 'leancontext' in path.read_text(encoding='utf-8').casefold():
            raise ValueError(f'Frozen project already references LeanContext in {name}; choose an untreated commit')


def _copy_session(root, name, dest):
    current = root
    for part in PurePosixPath(name).parts:
        current = current/part
        if current.is_symlink():
            raise ValueError('Refusing symlink session log')
    current.resolve(strict=True).relative_to(root.resolve())
    if not current.is_file() or current.stat().st_size > 64*1024*1024:
        raise ValueError('Session log must be a regular file at most 64 MiB')
    _atomic(dest,current.read_bytes())


def _write_json(path,value):
    _atomic(path,(json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))


def _trial(config, launcher, output, pair, arm):
    directory = output/f'pair-{pair:02d}-{arm}'
    directory.mkdir(mode=0o700)
    repo = Path(config['repo'])
    checkout = directory/'worktree'
    trial = {'pair':pair,'arm':arm,'agent_exit':None,'verify_exit':None,'passed':False,
             'wall_seconds':None,'agent_seconds':None,'verify_seconds':None,
             'observed_usage':None,'warnings':[],'cleanup_ok':False}
    created = False
    started = time.monotonic()
    try:
        _git(repo,'worktree','add','--detach',str(checkout),config['commit'])
        created = True
        _check_unintegrated(checkout)
        if arm=='treatment':
            setup_project(checkout,config['agent'],launcher,hooks=config.get('claude_hooks',False))
        # Harness capture is separate from the application's local ledger.
        capture = Store(checkout,directory/'harness-state')
        cache_home = directory/'local-cache'
        env = {**{k:v for k,v in os.environ.items() if k not in ('LEANCONTEXT_SESSION_ID','LEANCONTEXT_EPOCH')},
               'LEANCONTEXT_CACHE_HOME':str(cache_home)}
        agent_argv = [config['prompt'] if arg=='{prompt}' else arg for arg in config['agent_argv']]
        result = run_command(agent_argv,store=capture,cwd=checkout,timeout=config['timeout'],
                             max_chars=1200,strategy='generic',env=env)
        trial['agent_exit'] = result.exit_code
        trial['agent_seconds'] = result.elapsed_seconds
        trial['capture_incomplete'] = result.timed_out or result.output_limited
        stdout = directory/'agent.stdout.jsonl'
        _atomic(stdout,capture.read_bytes(result.stdout_ref))
        _atomic(directory/'agent.stderr.txt',capture.read_bytes(result.stderr_ref))
        # Always grade the resulting checkout, even if the agent failed.
        try:
            verify = run_command(config['verify_argv'],store=capture,cwd=checkout,
                                 timeout=config['verify_timeout'],max_chars=1200,strategy='generic',env=env)
            trial['verify_exit'] = verify.exit_code
            trial['verify_seconds'] = verify.elapsed_seconds
            trial['passed'] = result.exit_code==0 and verify.exit_code==0
            _atomic(directory/'verify.stdout.txt',capture.read_bytes(verify.stdout_ref))
            _atomic(directory/'verify.stderr.txt',capture.read_bytes(verify.stderr_ref))
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
            trial['warnings'].append(f'Verifier failed to run: {exc}')
        session_paths = [stdout] if config.get('stdout_is_session') else []
        for i,name in enumerate(config['session_logs']):
            dest = directory/f'provided-session-{i:02d}.jsonl'
            try:
                _copy_session(checkout,name,dest)
                session_paths.append(dest)
            except (OSError,ValueError) as exc:
                trial['warnings'].append(f'Explicit session log {i} unavailable: {exc}')
        if session_paths:
            trial['observed_usage'] = audit_paths(session_paths)
        else:
            trial['warnings'].append('No recognized session sources supplied; provider usage remains unknown.')
        trial['local_ledger'] = usage_report(Store(checkout, Store.default_state_dir(checkout,cache_home=cache_home)))
        # Retain tracked diff and untracked path status for later inspection.
        for filename, argv in (('tracked.diff',['git','diff','--binary','HEAD']),
                               ('worktree.status',['git','status','--porcelain=v1'])):
            try:
                patch = run_command(argv,store=capture,cwd=checkout,timeout=30,max_chars=1200,
                                    strategy='generic',env=env)
                _atomic(directory/filename,capture.read_bytes(patch.stdout_ref))
                if patch.exit_code:
                    trial['warnings'].append(f'{filename} capture incomplete or unsuccessful')
            except (OSError,ValueError,RuntimeError) as exc:
                trial['warnings'].append(f'{filename} unavailable: {exc}')
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,subprocess.TimeoutExpired) as exc:
        trial['warnings'].append(f'Trial failed: {exc}')
    finally:
        trial['wall_seconds'] = round(time.monotonic()-started,4)
        if created:
            try:
                _git(repo,'worktree','remove','--force',str(checkout))
                trial['cleanup_ok'] = True
            except (RuntimeError,OSError,subprocess.TimeoutExpired) as exc:
                trial['warnings'].append(f'Worktree cleanup failed: {exc}')
        _write_json(directory/'trial.json',trial)
    return trial


def _aggregate(trials):
    result = {}
    for arm in ('baseline','treatment'):
        rows = [t for t in trials if t['arm']==arm]
        passed = sum(t['passed'] for t in rows)
        counters = {}
        for metric in METRICS:
            values = [(t.get('observed_usage') or {}).get('totals',{}).get(metric) for t in rows]
            counters[metric] = sum(values) if rows and all(type(v) is int for v in values) else None
        result[arm] = {'trials':len(rows),'passed':passed,
                       'pass_rate':passed/len(rows) if rows else None,
                       'wall_seconds':sum(t['wall_seconds'] for t in rows),
                       'observed_totals':counters,
                       'observed_tokens_per_correct_solution':counters['total_tokens']/passed
                           if passed and counters['total_tokens'] is not None else None}
    return result


def benchmark(manifest, output, launcher, *, apply=False):
    """Dry-run by default; explicit apply may execute paid agent requests."""
    config = _config(manifest)
    repo = Path(config['repo'])
    commit = _git(repo,'rev-parse','--verify',config['commit']+'^{commit}')
    if commit.lower()!=config['commit']:
        raise ValueError('The supplied hash is not the pinned commit')
    output = Path(output).expanduser().resolve()
    if output==repo or repo in output.parents:
        raise ValueError('Benchmark output must be outside the source repository')
    if output.exists():
        raise ValueError('Use a new benchmark output directory')
    rng = random.Random(config['seed'])
    schedule = []
    for pair in range(1,config['repetitions']+1):
        arms = ['baseline','treatment']
        rng.shuffle(arms)
        schedule.extend((pair,arm) for arm in arms)
    plan = {'dry_run':not apply,'repo':str(repo),'commit':commit,'agent':config['agent'],
            'output':str(output),'schedule':[{'pair':p,'arm':a} for p,a in schedule],
            'warning':'Apply runs trusted manifest argv, may call paid models, and retains private logs. Pin the model, effort, agent version and verifier yourself; global integration/cache policy can confound trials.'}
    if not apply:
        return plan
    output.mkdir(parents=True,mode=0o700)
    # Keep a reproducible private manifest; stdout and all detailed results are local.
    _write_json(output/'manifest.json',config)
    trials = []
    for pair,arm in schedule:
        trials.append(_trial(config,launcher,output,pair,arm))
        _write_json(output/'partial.json',{'plan':plan,'trials':trials})
    pairs = []
    for pair in range(1,config['repetitions']+1):
        before = next(t for t in trials if t['pair']==pair and t['arm']=='baseline')
        after = next(t for t in trials if t['pair']==pair and t['arm']=='treatment')
        comparison = None
        if before['observed_usage'] is not None and after['observed_usage'] is not None:
            comparison = compare_reports(before['observed_usage'],after['observed_usage'])
        pairs.append({'pair':pair,'baseline_passed':before['passed'],'treatment_passed':after['passed'],
                      'comparison':comparison})
    summary = _aggregate(trials)
    report = {'format':'leancontext-benchmark-v1','plan':plan,'summary':summary,'pairs':pairs,'trials':trials,
              'limits':['Reported session counters are not guaranteed complete, monetary cost or quota.',
                        'No trials are discarded; success requires both agent and verifier exit 0.',
                        'Identical argv and frozen commit do not establish matched provider caching or hidden retries.']}
    _write_json(output/'report.json',report)
    return {**plan,'report':str(output/'report.json'),'summary':summary}
