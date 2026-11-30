"""Isolated, offline self-checks; never execute project-provided config commands."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .runner import run_command
from .store import Store


def local_canary(launcher: list[str]) -> dict:
    checks = {}
    try:
        with tempfile.TemporaryDirectory(prefix='leancontext-canary-') as tmp:
            root = Path(tmp)
            store = Store(root, root / 'state')
            env={k:v for k,v in os.environ.items() if k not in ('LEANCONTEXT_SESSION_ID','LEANCONTEXT_EPOCH')}
            result = run_command([sys.executable, '-c', 'import os; os.write(1, b"canary\\n")'],
                                 store=store, plain_small=True,env=env,profile='conservative')
            checks['capture_recall'] = (result.exit_code == 0 and result.text == 'canary\n'
                                        and store.read_bytes(result.stdout_ref) == b'canary\n')
            (root / 'canary.txt').write_text('leancontext-canary\n', encoding='utf-8')
            requests = [
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                 'params': {'protocolVersion': '2025-11-25', 'capabilities': {},
                            'clientInfo': {'name': 'local-canary', 'version': '1'}}},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                 'params': {'name': 'context', 'arguments': {'op': 'read', 'path': 'canary.txt'}}},
            ]
            child = subprocess.run(launcher + ['serve', '--root', str(root), '--state-dir', str(store.base)],
                                   input=''.join(json.dumps(req) + '\n' for req in requests),
                                   text=True, encoding='utf-8', capture_output=True, timeout=10,env=env)
            if child.returncode:
                raise RuntimeError('Local MCP launcher exited unsuccessfully')
            responses = {r['id']: r for r in map(json.loads, child.stdout.splitlines())}
            checks['mcp_initialize'] = responses[1]['result']['serverInfo']['name'] == 'leancontext'
            tools = responses[2]['result']['tools']
            checks['read_only_tool'] = len(tools) == 1 and tools[0]['annotations']['readOnlyHint'] is True
            result = responses[3]['result']
            checks['mcp_exact_read'] = (not result.get('isError', False) and
                                        'leancontext-canary' in result['content'][0]['text'])
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, IndexError, subprocess.TimeoutExpired) as exc:
        return {'passed': False, 'checks': checks, 'error': str(exc), 'live_host_verified': False}
    return {'passed': all(checks.values()) and len(checks) == 4, 'checks': checks,
            'live_host_verified': False, 'models_called': 0}


def project_health(root,launcher,*,state_dir=None,host_checks=None):
    """Inspect real configuration and observed local events, not live model adoption."""
    from .install import inspect_project
    from .policy import effective
    from .report import usage_report
    from .storage import storage_status
    root=Path(root).resolve(strict=True)
    project=inspect_project(root,launcher)
    store=Store(root,state_dir)
    report=usage_report(store)
    storage=storage_status(store)
    host_checks=host_checks or {}
    origins=report['by_origin']
    checks={}
    for agent in ('codex','claude'):
        configuration=project['agents'][agent]
        installed=host_checks.get(agent,{}).get('installed')
        notes=[]
        if installed is False:
            notes.append(f'{agent} CLI not found on PATH')
        if configuration['status']!='configured':
            notes.append(f'Project integration: {configuration["status"]}')
        if configuration.get('mcp')=='configured' and not origins.get('mcp'):
            notes.append('No local MCP tool calls observed; check live project trust only if using optional MCP')
        if configuration.get('integration')=='wrapper-only' and not origins.get('runner'):
            notes.append('No wrapped command captures observed; native short commands need no wrapper')
        if agent=='claude' and configuration.get('optional_hook')=='configured' and not origins.get('claude_hook'):
            notes.append('No compressed Claude hook output observed; short or unsupported outputs pass through')
        checks[agent]={'installed':installed,'configuration':configuration['status'], 'integration':configuration.get('integration'),
                       'host_adoption_verified':False,'notes':notes}
    return {'project':project,'policy':effective(root),'storage':storage,
            'observed_local_adoption':{'events_by_origin':origins,'events_by_profile':report['by_profile'],
                                      'scope':'Shared project ledger; MCP events do not identify the authenticated host.',
                                      'automatic_baselines':report['automatic_baseline_events'],
                                      'deduplicated_events':report['deduplicated_events']},
            'host_integration':checks,'live_host_verified':False,
            'models_called':0}
