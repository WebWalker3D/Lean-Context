"""Small stdio MCP server. One tool; local read-only operations only."""
from __future__ import annotations

import json
import sys

from . import __version__
from .recall import recall, recall_many
from .store import Store

PROTOCOLS = ('2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25')
TOOL = {
    'name': 'context',
    'description': 'Optional archived evidence and batched symbol inspection. Prefer native source tools for ordinary reads/searches. recall_many: G representatives or F/D details. Oversized max_chars requests are clamped; required diagnostic evidence may exceed target.',
    'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False},
    'inputSchema': {'type': 'object', 'required': ['op'], 'additionalProperties': False,
        'properties': {
            'op': {'type': 'string', 'enum': ['files', 'search', 'read', 'outline', 'recall', 'diagnostics', 'recall_many', 'stats', 'diff_diagnostics', 'inspect_symbol', 'index']},
            'path': {'type': 'string'}, 'query': {'type': 'string'}, 'glob': {'type': 'string'},
            'before_ref': {'type': 'string'}, 'after_ref': {'type': 'string'},
            'symbol': {'type': 'string'}, 'after': {'type': 'string'},
            'indexed': {'type': 'boolean'}, 'page_files': {'type': 'integer', 'minimum': 1, 'maximum': 1000},
            'profile': {'type':'string','enum':['conservative','balanced','aggressive']},
            'adaptive': {'type': 'boolean'}, 'token_budget': {'type': 'integer', 'minimum': 64, 'maximum': 100000},
            'encoding': {'type': 'string', 'enum': ['o200k_base','cl100k_base']},
            'session_id': {'type': 'string'}, 'epoch': {'type': 'string'},
            'known_refs': {'type': 'array', 'maxItems': 32, 'items': {'type': 'string'}},
            'ref': {'type': 'string'}, 'start': {'type': 'integer', 'minimum': 1},
            'end': {'type': 'integer', 'minimum': 1}, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 1000},
            'offset': {'type': 'integer', 'minimum': 0},
            'selectors': {'type': 'array', 'minItems': 1, 'maxItems': 100,
                          'items': {'type': 'string', 'minLength': 1, 'maxLength': 2000}},
            'strategy': {'type': 'string', 'enum': ['auto', 'pytest', 'compiler', 'structured', 'source', 'generic']},
            'progressive': {'type': 'boolean', 'description': 'Diagnostics only: retain the complete recognized index; defer whole representatives'},
            'max_chars': {'type': 'integer', 'description': 'Returned character target, clamped to 512–12000; diagnostic minimum may exceed target'}
        }}
}


def render_result(result: dict, max_chars: int = 6000) -> str:
    if type(max_chars) is not int or not 512 <= max_chars <= 12000:
        raise ValueError('max_chars must be 512–12000')
    # Repository text already includes source/method/scope/continuation labels.
    # Do not duplicate structured metadata or append past the final budget.
    text = result['text'] if 'text' in result else json.dumps(result, ensure_ascii=False, separators=(',', ':'))
    if result.get('budget_policy') in ('semantic-minimum', 'source-continuation'):
        # A second truncation here would recreate the missing-failure bug. Only
        # locally constructed diagnostic results carry this marker.
        return text
    if len(text) <= max_chars:
        return text
    notice = ('\n[Partial: final response budget reached. Narrow the query/range '
              'or increase max_chars; omitted content remains available.]\n')
    lines=[]
    used=0
    for line in text.splitlines(keepends=True):
        if used+len(line)+len(notice)>max_chars:
            break
        lines.append(line)
        used+=len(line)
    return ''.join(lines)+notice


def _request_budget(arguments):
    requested = arguments.get('max_chars', 6000)
    if type(requested) is not int:
        raise ValueError('max_chars must be an integer')
    cap = max(512, min(12000, requested))
    notice = '' if cap == requested else f'\n[max_chars clamped to {cap}; use continuation if needed.]\n'
    return max(512, cap-len(notice)), notice, cap


def context_action(store: Store, args: dict, *, origin='mcp') -> dict:
    if not isinstance(args, dict):
        raise ValueError('arguments must be an object')
    unknown = set(args) - set(TOOL['inputSchema']['properties'])
    if unknown:
        raise ValueError('Unknown arguments: ' + ', '.join(sorted(unknown)))
    op = args.get('op')
    if op not in TOOL['inputSchema']['properties']['op']['enum']:
        raise ValueError('Unsupported read-only operation')
    from .policy import context_defaults
    args = context_defaults(store,args)
    for field in ('path', 'query', 'glob', 'ref', 'strategy'):
        if field in args and (not isinstance(args[field], str) or len(args[field]) > 2000):
            raise ValueError(f'{field} must be a bounded string')
    for field in ('start', 'end', 'limit', 'offset', 'max_chars'):
        if field in args and (not isinstance(args[field], int) or isinstance(args[field], bool)):
            raise ValueError(f'{field} must be an integer')
    max_chars, _, _ = _request_budget(args)
    from .budget import TokenBudget
    meter = TokenBudget(args.get('token_budget'), args.get('encoding'), args.get('adaptive', False))
    max_chars = meter.char_limit(max_chars, operation=op)
    if 'progressive' in args and (type(args['progressive']) is not bool or op != 'diagnostics'):
        raise ValueError('progressive is a boolean for diagnostics only')
    from .evidence import validate_scope
    scope = validate_scope(args.get('session_id'), args.get('epoch'), args.get('known_refs'))
    if scope and op in ('files','search','read','outline','inspect_symbol','index'):
        max_chars = max(512, max_chars-150)
    store = store.scoped(args.get('session_id'), args.get('epoch'),origin=origin)
    if op == 'stats':
        return store.stats()
    if op == 'diff_diagnostics':
        from .differential import compare_inventory
        result = compare_inventory(store, args.get('before_ref', ''), args.get('after_ref', ''), max_chars=max_chars)
        store.record({'operation':'diff_diagnostics','ref':result['ref'],'emitted_bytes':len(result['text'].encode('utf-8'))})
        return result
    if op == 'recall':
        return recall(store, args.get('ref', ''), start=args.get('start', 1),
                      limit=args.get('limit', 80), query=args.get('query'),
                      max_chars=max_chars, offset=args.get('offset', 0))
    if op == 'diagnostics':
        from .diagnostics import diagnose
        return diagnose(store, args.get('ref', ''), max_chars=max_chars,
                        strategy=args.get('strategy', 'auto'), progressive=args.get('progressive', meter.adaptive and args.get('profile')!='balanced'))
    if op == 'recall_many':
        return recall_many(store, args.get('ref', ''), selectors=args.get('selectors'),
                           max_chars=max_chars, strategy=args.get('strategy', 'auto'))
    if op in ('inspect_symbol', 'index'):
        from .symbols import inspect_symbols
        if 'indexed' in args and type(args['indexed']) is not bool:
            raise ValueError('indexed must be a boolean')
        return inspect_symbols(store, args.get('symbol'), glob=args.get('glob', '*'),
                               after=args.get('after'), page_files=args.get('page_files', 250),
                               limit=args.get('limit', 30), max_chars=max_chars,
                               indexed=args.get('indexed', False), refresh_only=op == 'index')
    from .repository import Repository
    repo = Repository(store.root)
    if op == 'files':
        return repo.files(glob=args.get('glob', '*'), limit=args.get('limit', 100))
    if op == 'search':
        return repo.search(args.get('query', ''), glob=args.get('glob', '*'), limit=args.get('limit', 20))
    if op == 'read':
        return repo.read(args.get('path', ''), start=args.get('start', 1), end=args.get('end'), max_chars=max_chars)
    return repo.outline(args.get('path', ''))


def render_context(store, arguments, value, *, origin='mcp'):
    from .policy import context_defaults
    arguments = context_defaults(store,arguments)
    from .evidence import validate_scope, context_evidence
    from .budget import TokenBudget
    op = arguments['op']
    meter = TokenBudget(arguments.get('token_budget'), arguments.get('encoding'), arguments.get('adaptive', False))
    requested_budget, clamp_notice, cap = _request_budget(arguments)
    max_chars = meter.char_limit(requested_budget, operation=op)
    scope = validate_scope(arguments.get('session_id'), arguments.get('epoch'), arguments.get('known_refs'))
    source_op = op in ('files','search','read','outline','inspect_symbol','index')
    returned = render_result(value, max(512,max_chars-150) if scope and source_op else max_chars)
    extra = {}
    if op in ('files', 'search', 'read', 'outline', 'inspect_symbol', 'index'):
        baseline = len(returned.encode('utf-8'))
        try:
            returned, receipt, response, dedup = context_evidence(store, scope, op, value, returned, max_chars=max_chars)
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            receipt = response = None
            dedup = False
        if scope:
            extra = {'evidence_receipt': receipt, 'evidence_response_ref': response, 'evidence_deduplicated': dedup}
        returned, measurement = meter.finish(returned + clamp_notice)
        if measurement:
            extra['token_measurement'] = measurement
        store.record({'operation':'context_'+op, 'emitted_chars':len(returned),
                      'emitted_bytes':len(returned.encode('utf-8')), 'baseline_view_bytes':baseline,
                      'session_id':arguments.get('session_id'), 'epoch':arguments.get('epoch'),
                      'evidence_deduplicated':dedup, 'artifact_refs':[response,receipt,*(arguments.get('known_refs') or [])],
                      'origin':origin, 'profile':arguments.get('profile'),
                      'token_measurement':measurement})
    elif meter.active or clamp_notice:
        original_returned = returned
        returned, measurement = meter.finish(returned + clamp_notice)
        if measurement:
            extra['token_measurement'] = measurement
        # The recovery handler already records its payload; account only the
        # extra token-budget notice bytes as another local event, not another recall.
        store.scoped(arguments.get('session_id'), arguments.get('epoch'),origin=origin).record({
            'operation':'budget_measurement', 'emitted_bytes':max(0,len(returned.encode('utf-8'))-len(original_returned.encode('utf-8'))),
            'token_measurement':measurement})
    if clamp_notice:
        extra['budget_clamped'] = {'requested':arguments['max_chars'],'effective':cap}
    return returned, extra


def dispatch(message, store: Store):
    if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str):
        return {'jsonrpc': '2.0', 'id': message.get('id') if isinstance(message, dict) else None,
                'error': {'code': -32600, 'message': 'Invalid request'}}
    if 'id' not in message:
        return None
    request_id = message['id']
    if isinstance(request_id, (dict, list, bool)):
        return {'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Invalid request id'}}
    method = message['method']
    params = message.get('params', {})
    response = {'jsonrpc': '2.0', 'id': request_id}
    if not isinstance(params, dict):
        return {**response, 'error': {'code': -32602, 'message': 'params must be an object'}}
    if method == 'initialize':
        requested = params.get('protocolVersion')
        result = {'protocolVersion': requested if requested in PROTOCOLS else PROTOCOLS[-1],
                  'capabilities': {'tools': {'listChanged': False}},
                  'serverInfo': {'name': 'leancontext', 'version': __version__}}
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': [TOOL]}
    elif method == 'tools/call':
        try:
            if params.get('name') != 'context':
                raise ValueError('Unknown tool')
            arguments=params.get('arguments', {})
            if not isinstance(arguments,dict):
                raise ValueError('arguments must be an object')
            from .policy import context_defaults
            arguments=context_defaults(store,arguments)
            value = context_action(store, arguments)
            returned, _ = render_context(store, arguments, value)
            result = {'content': [{'type': 'text', 'text': returned}]}
        except (ValueError, OSError, TypeError, KeyError) as exc:
            result = {'isError': True, 'content': [{'type': 'text', 'text': f'LeanContext: {exc}'}]}
    else:
        return {**response, 'error': {'code': -32601, 'message': 'Method not found'}}
    return {**response, 'result': result}


def serve(store: Store, source=None, sink=None) -> None:
    source = source or sys.stdin
    sink = sink or sys.stdout
    while True:
        line = source.readline(1024*1024+1)
        if not line:
            break
        if len(line) > 1024*1024:
            response = {'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Request exceeds 1 MiB'}}
            while line and not line.endswith('\n'):
                line = source.readline(1024*1024+1)
        else:
            try:
                message = json.loads(line)
                response = dispatch(message, store)
            except (ValueError, UnicodeError):
                response = {'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
        if response is not None:
            sink.write(json.dumps(response, ensure_ascii=False, separators=(',', ':'))+'\n')
            sink.flush()
