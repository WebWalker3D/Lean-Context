"""Command-line interface shared by the package, zipapp, and host integrations."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from . import __version__
from .store import Store


def _location(parser):
    parser.add_argument('--root', type=Path, help='Project directory (default: nearest configured project or current directory)')
    parser.add_argument('--state-dir', type=Path, help='Dedicated artifact directory; default is private per-project cache')


def _session_options(parser):
    parser.add_argument('--session-id', help='Explicit local ledger session label')
    parser.add_argument('--epoch', help='Context epoch; reset after host compaction')


def _budget_options(parser):
    parser.add_argument('--adaptive', action=argparse.BooleanOptionalAction, default=None, help='Choose smaller discovery/success targets; allow progressive whole-block diagnostic recall')
    parser.add_argument('--token-budget', type=int, help='Soft returned-text token target; default measurement estimates UTF-8 bytes / 4')
    parser.add_argument('--encoding', choices=['o200k_base','cl100k_base'], help='Optional exact BPE count using installed metrics extra')


def _runner_options(parser):
    _budget_options(parser)
    _location(parser)
    parser.add_argument('--profile', choices=['conservative','balanced','aggressive'])
    parser.add_argument('--cwd', type=Path, help='Working directory inside project; relative to root')
    parser.add_argument('--compare-last', action=argparse.BooleanOptionalAction, default=None, help='Compare last qualified matching pytest run')
    _session_options(parser)
    parser.add_argument('--known-ref', action='append', default=[], help='Explicitly acknowledge an evidence receipt still in context')
    parser.add_argument('--timeout', type=float, default=120)
    parser.add_argument('--max-chars', type=int, default=6000,
                        help='Returned text target (minimum 1200); semantic diagnostics keep all IDs/whole representative traces even when larger')
    parser.add_argument('--strategy', choices=['auto', 'pytest', 'compiler', 'structured', 'source', 'generic'], default='auto',
                        help='Adaptive output format; generic restores the hard-bounded excerpt')
    parser.add_argument('--progressive', action=argparse.BooleanOptionalAction, default=None, help='Retain all recognized IDs; defer whole representative blocks that do not fit')
    parser.add_argument('--plain-small', action=argparse.BooleanOptionalAction, default=None, help='Emit unchanged short successful stdout without wrapper overhead; archive it normally')
    parser.add_argument('--max-output-mb', type=float, default=64, help='Kill on raw capture cap; report incomplete output')
    parser.add_argument('--json', action='store_true', help='Machine-readable result including usage and archive IDs')


def make_parser():
    p = argparse.ArgumentParser(prog='leancontext', description='Local evidence budgets for Codex and Claude Code. Zero model calls by default.')
    p.add_argument('--version', action='version', version=f'LeanContext {__version__}')
    sub = p.add_subparsers(dest='action', required=True)
    run = sub.add_parser('run', help='Capture a verbose command once; keep its exit code and full raw streams')
    _runner_options(run)
    run.add_argument('--compare-to', help='Explicit previous diagnostic snapshot; always executes the new command')
    run.add_argument('argv', nargs=argparse.REMAINDER, help='-- executable arg ...; use bash -lc explicitly for shell syntax')
    batch = sub.add_parser('batch', help='Run a JSON array of argv arrays and return bounded results')
    _runner_options(batch)
    batch.add_argument('manifest', type=Path)
    batch.add_argument('--jobs', type=int, default=1, help='1–8; parallel jobs must be independent')
    recall = sub.add_parser('recall', help='Retrieve archived output without rerunning the command')
    _location(recall)
    _session_options(recall)
    recall.add_argument('ref')
    recall.add_argument('--start', type=int, default=1)
    recall.add_argument('--lines', type=int, default=80)
    recall.add_argument('--offset', type=int, default=0, help='Character offset within --start line')
    recall.add_argument('--query', help='Literal text to find inside the artifact')
    recall.add_argument('--max-chars', type=int, default=6000)
    recall.add_argument('--raw', action='store_true', help='Emit exact original bytes with no limit; intended for file redirection')
    diagnostics = sub.add_parser('diagnostics', help='Index archived diagnostic output without rerunning it')
    many = sub.add_parser('recall-many', help='Recall whole failure details in one call by F/D IDs, G representatives, or exact test identifiers')
    for diagnostic_parser in (diagnostics, many):
        _location(diagnostic_parser)
        _session_options(diagnostic_parser)
        diagnostic_parser.add_argument('ref')
        diagnostic_parser.add_argument('--max-chars', type=int, default=6000, help='Soft target; complete requested evidence takes priority')
        diagnostic_parser.add_argument('--strategy', choices=['auto', 'pytest', 'compiler', 'structured'], default='auto')
        diagnostic_parser.add_argument('--json', action='store_true')
    diagnostics.add_argument('--progressive', action='store_true', help='Keep the full index and defer whole representative blocks')
    many.add_argument('selectors', nargs='+')
    delta = sub.add_parser('diff-diagnostics', help='Compare explicit diagnostic snapshots without rerunning either command')
    _location(delta)
    _session_options(delta)
    delta.add_argument('before')
    delta.add_argument('after')
    delta.add_argument('--max-chars', type=int, default=6000)
    delta.add_argument('--json', action='store_true')
    context = sub.add_parser('context', help='Read-only exact source retrieval')
    _location(context)
    context.add_argument('--json', action='store_true')
    context.add_argument('--profile', choices=['conservative','balanced','aggressive'])
    context.add_argument('--session-id')
    context.add_argument('--epoch')
    context.add_argument('--known-ref', action='append', dest='known_refs')
    _budget_options(context)
    ops = context.add_subparsers(dest='operation', required=True)
    files = ops.add_parser('files')
    files.add_argument('--glob', default='*')
    files.add_argument('--limit', type=int, default=100)
    search = ops.add_parser('search')
    search.add_argument('query')
    search.add_argument('--glob', default='*')
    search.add_argument('--limit', type=int, default=20)
    read = ops.add_parser('read')
    read.add_argument('path')
    read.add_argument('--start', type=int, default=1)
    read.add_argument('--end', type=int)
    read.add_argument('--max-chars', type=int, default=6000)
    outline = ops.add_parser('outline')
    outline.add_argument('path')
    inspect = ops.add_parser('inspect-symbol', help='Rank definitions, candidate callers, imports, references and tests in one request')
    inspect.add_argument('symbol')
    inspect.add_argument('--indexed', action=argparse.BooleanOptionalAction, default=None)
    index = ops.add_parser('index', help='Refresh a bounded page of the private content-hash symbol index')
    for paged in (inspect, index):
        paged.add_argument('--glob', default='*')
        paged.add_argument('--after')
        paged.add_argument('--page-files', type=int, default=250)
        paged.add_argument('--limit', type=int, default=30)
        paged.add_argument('--max-chars', type=int, default=6000)
    server = sub.add_parser('serve', help='Run the read-only MCP server over stdio')
    _location(server)
    setup = sub.add_parser('setup', help='Configure one project; preserve existing settings and make backups')
    setup.add_argument('--root', type=Path, default=Path.cwd())
    setup.add_argument('--agent', choices=['codex','claude','both'], default='both')
    setup.add_argument('--hooks', action=argparse.BooleanOptionalAction, default=None, help='Opt in to supported successful Claude Bash output filtering')
    setup.add_argument('--dry-run', action='store_true')
    setup.add_argument('--profile', choices=['conservative','balanced','aggressive'])
    setup.add_argument('--mcp', action=argparse.BooleanOptionalAction, default=False, help='Opt into project MCP; default is minimal wrapper-only integration')
    setup.add_argument('--cache-location', choices=['project','global'], default='project', help='Use Git-excluded workspace cache or legacy global cache')
    upgrade = sub.add_parser('upgrade', help='Refresh project integration to the current launcher; preserve other settings')
    upgrade.add_argument('--root', type=Path, default=Path.cwd())
    upgrade.add_argument('--agent', choices=['codex','claude','both'], default='both')
    upgrade.add_argument('--hooks', action=argparse.BooleanOptionalAction, default=None, help='Refresh the optional Claude hook too')
    upgrade.add_argument('--dry-run', action='store_true')
    upgrade.add_argument('--profile', choices=['conservative','balanced','aggressive'])
    upgrade.add_argument('--mcp', action=argparse.BooleanOptionalAction, default=False, help='Opt into project MCP; default is minimal wrapper-only integration')
    upgrade.add_argument('--cache-location', choices=['project','global'], default='project', help='Use Git-excluded workspace cache or legacy global cache')
    uninstall = sub.add_parser('uninstall', help='Remove managed project integration, keep artifacts and backups')
    uninstall.add_argument('--root', type=Path, default=Path.cwd())
    uninstall.add_argument('--agent', choices=['codex','claude','both'], default='both')
    uninstall.add_argument('--dry-run', action='store_true')
    hook = sub.add_parser('hook', help='Host adapter; expects hook JSON on stdin')
    hook.add_argument('host', choices=['claude'])
    hook.add_argument('--max-chars', type=int, default=6000)
    hook.add_argument('--state-dir', type=Path)
    hook.add_argument('--root', type=Path, help='Registered project root, even when Bash cwd is a subdirectory')
    profile = sub.add_parser('profile', help='Inspect or configure project optimization policy')
    _location(profile)
    profile.add_argument('name', nargs='?', choices=['conservative','balanced','aggressive'])
    profile.add_argument('--dry-run', action='store_true')
    session = sub.add_parser('session', help='Manage explicit local context epochs and active evidence protection')
    _location(session)
    session.add_argument('operation', choices=['start','status','list','reset','end'])
    session.add_argument('--id', dest='session_id')
    storage = sub.add_parser('storage', help='Inspect and explicitly maintain local evidence, ledger and index')
    _location(storage)
    storage.add_argument('operation', choices=['status','configure','clean','compact'])
    storage.add_argument('--max-mb', type=int)
    storage.add_argument('--retain-days', type=int)
    storage.add_argument('--index-days', type=int)
    storage.add_argument('--ledger-days', type=int)
    storage.add_argument('--to-limit', action='store_true', help='Select oldest eligible entries only until the configured size limit; respect retention')
    storage.add_argument('--apply', action='store_true', help='Apply cleanup/packing/configuration; default is review only')
    stats = sub.add_parser('stats', help='Local payload accounting; not provider cost or quota')
    _location(stats)
    report = sub.add_parser('report', help='Local net payload savings by command/strategy, plus optional observed session usage')
    _location(report)
    _session_options(report)
    report.add_argument('--session', type=Path, nargs='+', action='extend', default=[],
                        help='Explicit treatment session JSONL files (including subagents)')
    report.add_argument('--baseline-session', type=Path, nargs='+', action='extend', default=[],
                        help='Explicit comparable baseline session JSONL files; requires --session')
    dash = sub.add_parser('dashboard', help='Human-readable local savings, adoption, storage and optional observed usage')
    _location(dash)
    _session_options(dash)
    dash.add_argument('--json', action='store_true')
    dash.add_argument('--session', type=Path, nargs='+', action='extend', default=[])
    dash.add_argument('--baseline-session', type=Path, nargs='+', action='extend', default=[])
    audit = sub.add_parser('audit', help='Read explicit Codex/Claude session JSONL paths')
    audit.add_argument('paths', nargs='+', type=Path)
    compare = sub.add_parser('compare', help='Compare two audit JSON reports; never infer quota or money')
    compare.add_argument('before', type=Path)
    compare.add_argument('after', type=Path)
    bench = sub.add_parser('benchmark', help='Plan or explicitly run isolated paired coding-agent trials')
    bench.add_argument('manifest', type=Path)
    bench.add_argument('--output', type=Path, required=True)
    bench.add_argument('--apply', action='store_true', help='Execute commands in the trusted manifest; agent calls may be billed')
    worker = sub.add_parser('worker', help='Opt-in, bounded read-only request to an explicitly configured cheaper/local model')
    _location(worker)
    worker.add_argument('task')
    worker.add_argument('--config', type=Path, required=True)
    worker.add_argument('--file', action='append', dest='files', required=True)
    worker.add_argument('--max-input-chars', type=int)
    worker.add_argument('--json', action='store_true')
    doctor = sub.add_parser('doctor', help='Inspect compatibility without making any model calls')
    doctor.add_argument('--json', action='store_true')
    doctor.add_argument('--root', type=Path, help='Inspect one project configuration without changing it')
    doctor.add_argument('--canary', action='store_true', help='Run an isolated local capture/recall and MCP protocol check')
    doctor.add_argument('--full', action='store_true', help='Check project setup, local canary, policy, storage and observed local adoption')
    doctor.add_argument('--state-dir', type=Path)
    prune = sub.add_parser('prune', help='Explicitly delete old local archives (dry-run unless --apply)')
    _location(prune)
    prune.add_argument('--days', type=float, default=30)
    prune.add_argument('--apply', action='store_true')
    return p


def _json(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))


def _launcher() -> list[str]:
    current = Path(sys.argv[0])
    if current.suffix == '.pyz':
        return [sys.executable, str(current.resolve())]
    # Package installation uses its own interpreter. Source use is supported by
    # an absolute launcher so starting an MCP process in a different cwd works.
    source_launcher = Path(__file__).resolve().parents[1] / 'leancontext_launcher.py'
    if source_launcher.is_file():
        return [sys.executable, str(source_launcher)]
    return [sys.executable, '-m', 'leancontext']


def _doctor() -> dict:
    results = {'leancontext':__version__, 'python':sys.version.split()[0],
               'stdlib_runtime':True, 'models_called':0, 'platform':sys.platform}
    for name in ('codex','claude','git'):
        exe = shutil.which(name)
        if not exe:
            results[name] = {'installed':False}
            continue
        try:
            r = subprocess.run([exe,'--version'], capture_output=True, text=True, timeout=5)
            results[name] = {'installed':True,'version':(r.stdout or r.stderr).strip()[:300], 'exit_code':r.returncode}
        except (OSError, subprocess.TimeoutExpired) as exc:
            results[name] = {'installed':True,'error':str(exc)}
    results['notes'] = ['Codex uses project MCP plus instructions; no universal result interception.',
                        'Claude optional Bash hook requires updatedToolOutput support (documented from 2.1.121).',
                        'A host/version check does not substitute for a live compatibility canary.',
                        'Subprocess capture is intended for noninteractive foreground commands.']
    return results


def main(argv=None) -> int:
    args = make_parser().parse_args(argv)
    try:
        explicit_root = getattr(args,'root',None) is not None
        if hasattr(args,'root') and args.root is None and args.action not in ('hook','doctor'):
            from .policy import discover_root
            args.root = discover_root(Path.cwd())
        if args.action == 'hook':
            # Hooks always fail open. Never emit a permission decision or noisy traceback.
            try:
                from .hooks import handle_claude_hook
                raw = sys.stdin.read(8*1024*1024+1)
                if len(raw)>8*1024*1024:
                    raise ValueError('Hook payload too large')
                result = handle_claude_hook(json.loads(raw), max_chars=args.max_chars, state_dir=args.state_dir, root=args.root)
            except Exception:
                result = {}
            _json(result)
            return 0
        if args.action == 'doctor':
            result = _doctor()
            if args.full:
                from .policy import discover_root
                from .health import project_health
                result.update(project_health(args.root or discover_root(Path.cwd()),_launcher(),
                                             state_dir=args.state_dir,host_checks=result))
            elif args.root is not None:
                from .install import inspect_project
                result['project'] = inspect_project(args.root, _launcher())
            if args.canary or args.full:
                from .health import local_canary
                result['canary'] = local_canary(_launcher())
            _json(result)
            return 2 if (args.canary or args.full) and not result['canary']['passed'] else 0
        if args.action in ('setup', 'upgrade', 'uninstall'):
            from .install import setup_project, uninstall_project
            if args.action == 'uninstall':
                result = uninstall_project(args.root, args.agent, dry_run=args.dry_run)
            else:
                result = setup_project(args.root, args.agent, _launcher(), hooks=args.hooks, dry_run=args.dry_run,
                                       profile=args.profile, mcp=args.mcp, cache_location=args.cache_location)
            if args.dry_run:
                _json(result)
            else:
                # Do not repeat every installed instruction in the model context.
                printable = dict(result)
                printable['files'] = [{k:v for k,v in f.items() if k != 'content'} for f in result.get('files',[])]
                _json(printable)
            return 0
        if args.action == 'audit':
            from .audit import audit_paths
            _json(audit_paths(args.paths))
            return 0
        if args.action == 'compare':
            from .audit import compare_reports
            _json(compare_reports(json.loads(args.before.read_text()), json.loads(args.after.read_text())))
            return 0
        if args.action == 'benchmark':
            from .benchmark import benchmark
            result = benchmark(args.manifest, args.output, _launcher(), apply=args.apply)
            _json(result)
            return 0
        if args.action == 'storage' and args.operation == 'configure':
            from .policy import configure
            settings={k:v for k,v in vars(args).items() if k in ('max_mb','retain_days','index_days','ledger_days') and v is not None}
            if not settings:
                raise ValueError('Supply at least one storage policy setting')
            _json(configure(args.root,storage=settings,dry_run=not args.apply))
            return 0
        if args.action == 'profile':
            from .policy import configure, effective
            _json(configure(args.root,profile=args.name,dry_run=args.dry_run) if args.name else effective(args.root))
            return 0
        store = Store(args.root, args.state_dir)
        if args.action == 'storage':
            from .storage import storage_status,cleanup,compact_storage
            if any(getattr(args,k) is not None for k in ('max_mb','retain_days','index_days','ledger_days')):
                raise ValueError('Storage settings belong to storage configure')
            if args.operation=='status':
                result=storage_status(store)
            elif args.operation=='clean':
                result=cleanup(store,apply=args.apply,to_limit=args.to_limit)
            else:
                result=compact_storage(store,apply=args.apply)
            _json(result)
            return 2 if args.apply and result.get('blocked') else 0
        if args.action == 'session':
            from .sessions import change_session
            _json(change_session(store,args.operation,args.session_id))
            return 0
        if args.action in ('recall', 'recall-many', 'diagnostics', 'diff-diagnostics'):
            from .sessions import resolve_scope
            sid, epoch = resolve_scope(store,args.session_id,args.epoch)
            store = store.scoped(sid,epoch,origin='cli')
        if args.action in ('run', 'batch'):
            from .runner import run_batch, run_command
            working = (store.root / args.cwd).resolve() if args.cwd is not None else (store.root if explicit_root else Path.cwd().resolve())
            working.relative_to(store.root)
            if not working.is_dir():
                raise ValueError('Working directory must exist inside project root')
            kw = {'store':store, 'cwd':working, 'timeout':args.timeout,
                  'max_chars':args.max_chars, 'max_output_bytes':int(args.max_output_mb*1024*1024),
                  'strategy':args.strategy, 'progressive':args.progressive, 'plain_small':args.plain_small,
                  'adaptive':args.adaptive, 'token_budget':args.token_budget, 'encoding':args.encoding,
                  'session_id':args.session_id, 'epoch':args.epoch, 'known_refs':args.known_ref,
                  'compare_last':args.compare_last, 'profile':args.profile}
            if args.action == 'run':
                command = args.argv[1:] if args.argv and args.argv[0] == '--' else args.argv
                result = run_command(command, **kw, compare_to=args.compare_to)
                if args.json:
                    _json(asdict(result))
                elif result.strategy=='plain-small':
                    sys.stdout.buffer.write(result.text.encode('utf-8'))
                else:
                    print(result.text, end='' if result.text.endswith('\n') else '\n')
                return result.exit_code
            commands = json.loads(args.manifest.read_text(encoding='utf-8'))
            if not isinstance(commands,list) or any(not isinstance(c,list) for c in commands):
                raise ValueError('Batch manifest must be a JSON array of argv arrays')
            results = run_batch(commands, jobs=args.jobs, **kw)
            if args.json:
                _json([asdict(r) for r in results])
            else:
                for i,r in enumerate(results,1):
                    print(f'Check {i}/{len(results)}\n{r.text}')
            return 1 if any(r.exit_code for r in results) else 0
        if args.action == 'recall':
            if args.raw:
                raw = store.read_bytes(args.ref)
                sys.stdout.buffer.write(raw)
                store.record({'operation':'recall','ref':args.ref,'emitted_bytes':len(raw)})
            else:
                from .recall import recall
                print(recall(store,args.ref,start=args.start,limit=args.lines,offset=args.offset,
                             query=args.query,max_chars=args.max_chars)['text'],end='')
            return 0
        if args.action in ('diagnostics', 'recall-many'):
            if args.action == 'diagnostics':
                from .diagnostics import diagnose
                result = diagnose(store, args.ref, max_chars=args.max_chars, strategy=args.strategy, progressive=args.progressive)
            else:
                from .recall import recall_many
                result = recall_many(store, args.ref, selectors=args.selectors,
                                     max_chars=args.max_chars, strategy=args.strategy)
            _json(result) if args.json else print(result['text'], end='')
            return 0
        if args.action == 'diff-diagnostics':
            from .differential import compare_inventory
            result = compare_inventory(store, args.before, args.after, max_chars=args.max_chars)
            store.record({'operation':'diff_diagnostics','ref':result['ref'], 'emitted_bytes':len(result['text'].encode('utf-8'))})
            _json(result) if args.json else print(result['text'], end='')
            return 0
        if args.action == 'context':
            from .mcp import context_action, render_context
            parameters = {k:v for k,v in vars(args).items()
                          if k in ('path','query','glob','start','end','limit','max_chars','session_id','epoch','known_refs','symbol','indexed','after','page_files','adaptive','token_budget','encoding','profile') and v is not None}
            parameters['op'] = args.operation.replace('-', '_')
            from .policy import context_defaults
            parameters=context_defaults(store,parameters)
            result = context_action(store,parameters,origin='cli')
            # JSON mode reports the exact rendered evidence too; do not bypass
            # acknowledgement or count an unreturned full result as emitted.
            returned, evidence = render_context(store, parameters, result,origin='cli')
            result = {**result, 'text': returned, **evidence}
            _json(result) if args.json else print(returned)
            return 0
        if args.action == 'serve':
            from .mcp import serve
            serve(store)
            return 0
        if args.action == 'stats':
            _json(store.stats())
            return 0
        if args.action == 'dashboard':
            from .dashboard import dashboard,render_dashboard
            result=dashboard(store,session_id=args.session_id,epoch=args.epoch,
                             session_paths=args.session,baseline_paths=args.baseline_session)
            _json(result) if args.json else print(render_dashboard(result),end='')
            return 0
        if args.action == 'report':
            from .report import usage_report
            _json(usage_report(store, session_paths=args.session, baseline_paths=args.baseline_session,
                               session_id=args.session_id, epoch=args.epoch))
            return 0
        if args.action == 'worker':
            from .worker import ask_worker
            result = ask_worker(args.task,args.files,config_path=args.config,store=store,max_input_chars=args.max_input_chars)
            _json(result) if args.json else print(result['text'])
            return 0
        if args.action == 'prune':
            from .storage import cleanup
            result=cleanup(store,apply=args.apply,artifacts_only=True,days=args.days)
            _json(result)
            return 2 if args.apply and result.get('blocked') else 0
        return 0
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        print('LeanContext interrupted.',file=sys.stderr)
        return 130
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        print(f'LeanContext: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
