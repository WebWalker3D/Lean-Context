"""Explicit local A/B trials against a pinned commit. No agent execution by default."""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import random
import re
import shutil
import subprocess
import time

from .audit import audit_paths, compare_reports, METRICS
from .install import setup_project, _checked_path
from .policy import PROFILES, effective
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
               'timeout','verify_timeout','session_logs','stdout_is_session','claude_hooks','settings',
               'profile','treatment_launcher','verify_outside_worktree','workload','worktree_root',
               'treatment_argv','env','mcp'}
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
    for field in ('stdout_is_session','claude_hooks','mcp'):
        if type(obj.get(field,False)) is not bool:
            raise ValueError(f'{field} must be boolean')
    if obj.get('claude_hooks') and obj['agent'] != 'claude':
        raise ValueError('Claude hooks are only supported in Claude treatment')
    if type(obj.get('verify_outside_worktree',False)) is not bool:
        raise ValueError('verify_outside_worktree must be boolean')
    profile = obj.get('profile')
    if profile is not None and profile not in PROFILES:
        raise ValueError('profile must be one of: '+', '.join(PROFILES))
    extra_env = obj.get('env',{})
    if (not isinstance(extra_env,dict) or len(extra_env)>32
            or any(not isinstance(k,str) or not re.fullmatch(r'[A-Z_][A-Z0-9_]{0,63}',k) or k.startswith('LEANCONTEXT_')
                   or not isinstance(v,str) or '\0' in v or len(v)>4096 for k,v in extra_env.items())):
        raise ValueError('env must map up to 32 uppercase names (not LEANCONTEXT_*) to strings')
    if 'worktree_root' in obj and (not isinstance(obj['worktree_root'],str)
                                   or not Path(obj['worktree_root']).is_absolute()):
        raise ValueError('worktree_root must be an absolute path')
    if 'treatment_launcher' in obj:
        _argv(obj['treatment_launcher'],'treatment_launcher')
    # Host-specific activation arguments (for example a CLI override that
    # registers the project MCP server where the host ignores untrusted
    # project config). They replace one whole {treatment_args} argument in
    # treatment and are removed entirely in baseline.
    if 'treatment_argv' in obj:
        _argv(obj['treatment_argv'],'treatment_argv')
        if args.count('{treatment_args}') != 1:
            raise ValueError('treatment_argv requires exactly one {treatment_args} argument in agent_argv')
    elif '{treatment_args}' in args:
        raise ValueError('{treatment_args} requires treatment_argv')
    if any('{prompt}' in a and a != '{prompt}' for a in args):
        raise ValueError('{prompt} must be a whole argument')
    return {**obj, 'repo':str(root), 'commit':commit.lower(), 'agent_argv':args,
            'verify_argv':verify,'session_logs':logs,
            'repetitions':_bounded_int(obj.get('repetitions',2),'repetitions',1,20),
            'seed':_bounded_int(obj.get('seed',42),'seed',0,2**32-1),
            'timeout':_bounded_int(obj.get('timeout',1800),'timeout',1,86400),
            'verify_timeout':_bounded_int(obj.get('verify_timeout',300),'verify_timeout',1,86400)}


def _check_unintegrated(root):
    # A frozen source commit already containing a LeanContext integration is
    # not an untreated baseline. Reject instead of stripping arbitrary config.
    for name in ('AGENTS.md','CLAUDE.md','.codex/config.toml','.mcp.json','.claude/settings.local.json','.leancontext/config.json'):
        path = _checked_path(root,name)
        if not path.exists():
            continue
        if path.is_symlink() or path.stat().st_size>2*1024*1024:
            raise ValueError(f'Cannot establish untreated baseline: {name}')
        if 'leancontext' in path.read_text(encoding='utf-8').casefold():
            raise ValueError(f'Frozen project already references LeanContext in {name}; choose an untreated commit')


# Variables that tie a child CLI to the session that launched the benchmark
# (for example Claude Code's messaging socket or selected effort). Values are
# never recorded; only the dropped names are.
_HOST_SESSION_NAMES = {'CLAUDECODE','CLAUDE_PID','CLAUDE_EFFORT','CODEX_THREAD_ID',
                       'CODEX_SANDBOX','CODEX_SANDBOX_NETWORK_DISABLED',
                       'LEANCONTEXT_SESSION_ID','LEANCONTEXT_EPOCH','LEANCONTEXT_CACHE_HOME'}
_HOST_SESSION_KEEP = {'CLAUDE_CODE_USE_BEDROCK','CLAUDE_CODE_USE_VERTEX'}


def _trial_env(cache_home, extra=None):
    dropped = sorted(k for k in os.environ if k in _HOST_SESSION_NAMES
                     or (k.startswith('CLAUDE_CODE_') and k not in _HOST_SESSION_KEEP))
    env = {k:v for k,v in os.environ.items() if k not in dropped}
    # Identical for both arms: documented environment controls.
    env.update(extra or {})
    env['LEANCONTEXT_CACHE_HOME'] = str(cache_home)
    return env, [k for k in dropped if k != 'LEANCONTEXT_CACHE_HOME']


def _substitute(argv, values, extra=()):
    out = []
    for arg in argv:
        if arg == '{prompt}':
            out.append(values['{prompt}'])
            continue
        if arg == '{treatment_args}':
            out.extend(_substitute(list(extra),values))
            continue
        for key, value in values.items():
            if key != '{prompt}':
                arg = arg.replace(key, value)
        out.append(arg)
    return out


# Invocation patterns, not path substrings: a worktree or cache path may
# itself contain the word, which would otherwise count every baseline call.
_LEAN_INVOCATION = re.compile(
    r'leancontext\.pyz|leancontext_launcher\.py|-m\s+leancontext\b|'
    r'(?:^|[\s;&|(\'"`/])leancontext\s+(?:run|context|recall|recall-many|profile|session|report|'
    r'audit|known-ref|dashboard|doctor|serve)\b', re.I)
_LEAN_RECALL = re.compile(r'\brecall(?:[-_]many)?\b')


def _tool_target(name, payload):
    """Classify one tool call as LeanContext activity, never copying its text."""
    text = json.dumps(payload, ensure_ascii=False) if payload is not None else ''
    if name.startswith('mcp'):
        lean = 'leancontext' in name.casefold()
    else:
        lean = bool(_LEAN_INVOCATION.search(text))
    recall = lean and bool(_LEAN_RECALL.search(text))
    return lean, recall


def session_activity(path):
    """Count tool calls and LeanContext adoption in a Claude or Codex JSONL stream.

    Only names and counts are kept. Claude's final ``result`` record is read as
    a cross-check of the per-message totals and is never added to them.
    """
    calls, seen = {}, set()
    lean_calls = recall_calls = 0
    lean_by_kind = {}
    init = result = None
    harness = None
    with open(path,'rb') as stream:
        for raw in stream:
            try:
                record = json.loads(raw)
            except (ValueError, UnicodeError, RecursionError):
                continue
            if not isinstance(record,dict):
                continue
            kind = record.get('type')
            found = []
            if kind == 'system' and record.get('subtype') == 'init':
                harness = 'claude'
                init = {'model':record.get('model'),'permission_mode':record.get('permissionMode'),
                        'claude_code_version':record.get('claude_code_version'),
                        'tools':len(record.get('tools') or []),
                        'mcp_servers':sorted((s.get('name'),s.get('status')) for s in record.get('mcp_servers') or []
                                             if isinstance(s,dict))}
            elif kind == 'assistant' and isinstance(record.get('message'),dict):
                harness = 'claude'
                for block in record['message'].get('content') or []:
                    if isinstance(block,dict) and block.get('type') in ('tool_use','server_tool_use','mcp_tool_use'):
                        found.append((block.get('id'), str(block.get('name')), block.get('input')))
            elif kind == 'result':
                usage = record.get('usage') if isinstance(record.get('usage'),dict) else {}
                details = usage.get('output_tokens_details') if isinstance(usage.get('output_tokens_details'),dict) else {}
                result = {'num_turns':record.get('num_turns'),'duration_ms':record.get('duration_ms'),
                          'is_error':record.get('is_error'),'subtype':record.get('subtype'),
                          'usage':{k:usage.get(k) for k in ('input_tokens','cache_creation_input_tokens',
                                                             'cache_read_input_tokens','output_tokens')},
                          'thinking_tokens':details.get('thinking_tokens')}
            elif kind == 'item.completed' and isinstance(record.get('item'),dict):
                harness = 'codex'
                item = record['item']
                itype = item.get('type')
                if itype == 'command_execution':
                    found.append((item.get('id'),'shell',{'command':item.get('command')}))
                elif itype == 'mcp_tool_call':
                    found.append((item.get('id'),f"mcp:{item.get('server')}:{item.get('tool')}",
                                  {'arguments':item.get('arguments')}))
                elif itype in ('file_change','web_search','todo_list'):
                    found.append((item.get('id'),itype,None))
            for ident, name, payload in found:
                if ident is not None and ident in seen:
                    continue
                if ident is not None:
                    seen.add(ident)
                bucket = 'mcp' if name.startswith('mcp') else name
                calls[bucket] = calls.get(bucket,0)+1
                lean, recall = _tool_target(name, payload)
                if lean:
                    lean_calls += 1
                    kind_name = 'mcp' if name.startswith('mcp') else 'shell'
                    lean_by_kind[kind_name] = lean_by_kind.get(kind_name,0)+1
                if recall:
                    recall_calls += 1
    return {'harness':harness,'tool_calls':sum(calls.values()),'tool_calls_by_kind':dict(sorted(calls.items())),
            'leancontext_calls':lean_calls,'leancontext_calls_by_kind':dict(sorted(lean_by_kind.items())),
            'leancontext_recall_calls':recall_calls,'claude_init':init,'claude_result':result}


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
    if config.get('worktree_root'):
        # A neutral, arm-free path: agents must not learn their arm from cwd.
        neutral = Path(config['worktree_root'])/os.urandom(6).hex()
        neutral.mkdir(parents=True,mode=0o700)
        checkout = neutral/Path(config['repo']).name
        private = neutral/'harness'
    else:
        checkout = directory/'worktree'
        private = directory

    trial = {'pair':pair,'arm':arm,'agent_exit':None,'verify_exit':None,'passed':False,
             'wall_seconds':None,'agent_seconds':None,'verify_seconds':None,
             'observed_usage':None,'activity':None,'profile':None,'warnings':[],'cleanup_ok':False}
    created = False
    started = time.monotonic()
    try:
        _git(repo,'worktree','add','--detach',str(checkout),config['commit'])
        created = True
        _check_unintegrated(checkout)
        if private != directory:
            private.mkdir(mode=0o700)
        mcp_config = private/'no-mcp.json'
        if arm=='treatment':
            pinned = config.get('treatment_launcher')
            if pinned:
                # Use the pinned version's real installer so historical
                # v0.5.0 results remain reproducible, not redefined by this fix.
                setup_args = [*pinned,'setup','--root',str(checkout),'--agent',config['agent']]
                if config.get('profile'):
                    setup_args += ['--profile',config['profile']]
                if config.get('claude_hooks'):
                    setup_args += ['--hooks']
                if 'mcp' in config:
                    setup_args += ['--mcp' if config['mcp'] else '--no-mcp']
                setup_env, _ = _trial_env(private/'local-cache',config.get('env'))
                installed = subprocess.run(setup_args,cwd=checkout,env=setup_env,capture_output=True,
                                           text=True,encoding='utf-8',timeout=60)
                if installed.returncode:
                    raise ValueError('Pinned treatment setup failed: '+installed.stderr[:500])
            else:
                setup_project(checkout,config['agent'],launcher,hooks=config.get('claude_hooks',False),
                              profile=config.get('profile'),mcp=config.get('mcp',False))
            trial['profile'] = effective(checkout)['profile']
            if config['agent']=='claude' and (checkout/'.mcp.json').is_file():
                mcp_config = checkout/'.mcp.json'
            import tomllib
            if config['agent']=='claude':
                target=checkout/'.mcp.json'
                servers=json.loads(target.read_text(encoding='utf-8')).get('mcpServers',{}) if target.is_file() else {}
            else:
                target=checkout/'.codex/config.toml'
                servers=tomllib.loads(target.read_text(encoding='utf-8')).get('mcp_servers',{}) if target.is_file() else {}
            trial['mcp_enabled']='leancontext' in servers
        if mcp_config.parent == private:
            _atomic(mcp_config,b'{"mcpServers": {}}\n')
        # Harness capture is separate from the application's local ledger.
        capture = Store(checkout,directory/'harness-state')
        cache_home = private/'local-cache'
        cache_home.mkdir(mode=0o700)
        env, dropped = _trial_env(cache_home,config.get('env'))
        trial['dropped_host_env'] = dropped
        values = {'{prompt}':config['prompt'],'{worktree}':str(checkout),
                  '{mcp_config}':str(mcp_config),'{cache_home}':str(cache_home)}
        agent_argv = _substitute(config['agent_argv'],values,
                                 config.get('treatment_argv',()) if arm=='treatment' else ())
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
            verify_cwd = directory if config.get('verify_outside_worktree') else checkout
            verify = run_command(_substitute(config['verify_argv'],values),store=capture,cwd=verify_cwd,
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
            try:
                trial['activity'] = session_activity(session_paths[0])
            except OSError as exc:
                trial['warnings'].append(f'Session activity unavailable: {exc}')
        else:
            trial['warnings'].append('No recognized session sources supplied; provider usage remains unknown.')
        trial['local_ledger'] = usage_report(Store(checkout, Store.default_state_dir(checkout,cache_home=cache_home)))
        # Some hosts start MCP servers with a reduced environment, so their
        # ledger lands in the user's default cache. Each worktree path is new,
        # so that namespace belongs to this trial: move it into the trial.
        default_cache = Path(os.environ.get('XDG_CACHE_HOME') or Path.home()/'.cache')
        external = Store.global_state_dir(checkout,cache_home=default_cache)
        if external.is_dir() and not external.is_symlink():
            moved = directory/'external-cache'/'leancontext'/external.name
            moved.parent.mkdir(parents=True,mode=0o700)
            shutil.move(str(external),str(moved))
            trial['external_ledger'] = usage_report(Store(checkout,moved))
        workspace_state=checkout/'.leancontext/state'
        if workspace_state.is_dir() and not workspace_state.is_symlink():
            dest=directory/'workspace-cache'
            shutil.move(str(workspace_state),str(dest))
            trial['workspace_ledger']=usage_report(Store(checkout,dest))
        # Retain tracked diff and untracked path status for later inspection.
        # Record new files as intent-to-add so the retained patch includes them.
        run_command(['git','add','-A','--intent-to-add'],store=capture,cwd=checkout,timeout=30,
                    max_chars=1200,strategy='generic',env=env)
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
                if private != directory:
                    # Keep the agent-visible private files with the trial.
                    for name in ('no-mcp.json','local-cache'):
                        if (private/name).exists():
                            shutil.move(str(private/name),str(directory/name))
                    private.rmdir()
                    checkout.parent.rmdir()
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
        activity = [t.get('activity') or {} for t in rows]
        tools = [a.get('tool_calls') for a in activity]
        lean = [a.get('leancontext_calls') for a in activity]
        result[arm] = {'trials':len(rows),'passed':passed,
                       'tool_calls':sum(tools) if rows and all(type(v) is int for v in tools) else None,
                       'leancontext_calls':sum(lean) if rows and all(type(v) is int for v in lean) else None,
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
