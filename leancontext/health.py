"""Isolated, offline self-checks; never execute project-provided config commands."""
from __future__ import annotations

import json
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
            result = run_command([sys.executable, '-c', 'import os; os.write(1, b"canary\\n")'],
                                 store=store, plain_small=True)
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
                                   text=True, encoding='utf-8', capture_output=True, timeout=10)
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
