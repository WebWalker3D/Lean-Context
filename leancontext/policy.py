"""Project-only optimization policy; never accepts commands or permissions."""
from __future__ import annotations
import json
from pathlib import Path

PROFILES = ('conservative', 'balanced', 'aggressive')
CONFIG = '.leancontext/config.json'
DEFAULT_STORAGE = {'max_mb': 1024, 'retain_days': 30, 'index_days': 30, 'ledger_days': 7}
_PRESETS = {
    'conservative': dict(adaptive=False, plain_small=False, compare_last=False, indexed=False, token_budget=None),
    'balanced': dict(adaptive=True, plain_small=True, compare_last=True, indexed=True, token_budget=None),
    'aggressive': dict(adaptive=True, plain_small=True, compare_last=True, indexed=True, token_budget=1000),
}


def parse_config(text=''):
    if len(text.encode('utf-8')) > 65536:
        raise ValueError('LeanContext config exceeds 64 KiB')
    value = json.loads(text) if text.strip() else {}
    if not isinstance(value, dict) or set(value) - {'version','profile','storage'}:
        raise ValueError('LeanContext config accepts only version, profile and storage')
    if type(value.get('version',1)) is not int or value.get('version',1) != 1:
        raise ValueError('Unsupported LeanContext config version')
    profile = value.get('profile','conservative')
    if profile not in PROFILES:
        raise ValueError('Unknown LeanContext profile')
    storage = value.get('storage',{})
    if not isinstance(storage,dict) or set(storage)-set(DEFAULT_STORAGE):
        raise ValueError('Unknown LeanContext storage setting')
    storage = {**DEFAULT_STORAGE, **storage}
    for key,val in storage.items():
        low,high = (1,1048576) if key=='max_mb' else (0,36500)
        if type(val) is not int or not low <= val <= high:
            raise ValueError(f'Storage {key} must be an integer {low}–{high}')
    return {'version':1,'profile':profile,'storage':storage}


def load_config(root):
    from .install import _checked_path
    path = _checked_path(Path(root).resolve(),CONFIG)
    if not path.exists():
        return parse_config()
    if path.stat().st_size > 65536:
        raise ValueError('LeanContext config exceeds 64 KiB')
    return parse_config(path.read_text(encoding='utf-8'))


def effective(root, profile=None):
    config=load_config(root)
    name=config['profile'] if profile is None else profile
    if name not in PROFILES:
        raise ValueError('Unknown LeanContext profile')
    return {'profile':name, **_PRESETS[name], 'storage':config['storage']}


def merged_config(text, *, profile=None, storage=None):
    value=parse_config(text)
    if profile is not None:
        value['profile']=profile
    if storage:
        value['storage'].update(storage)
    return json.dumps(parse_config(json.dumps(value)),indent=2,sort_keys=True)+'\n'


def configure(root, *, profile=None, storage=None, dry_run=False):
    from .install import _edit_project
    root=Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Project root must be a directory')
    return _edit_project(root,'leancontext',dry_run,lambda plan: plan(
        CONFIG,lambda text,_: merged_config(text,profile=profile,storage=storage)))


def context_defaults(store,args):
    from .sessions import resolve_scope
    result=dict(args)
    policy=effective(store.root,result.get('profile'))
    result.setdefault('profile',policy['profile'])
    op=result.get('op')
    if op in ('files','search','outline','inspect_symbol','index','diagnostics'):
        result.setdefault('adaptive',policy['adaptive'])
        if policy['token_budget'] is not None:
            result.setdefault('token_budget',policy['token_budget'])
    if op=='inspect_symbol':
        result.setdefault('indexed',policy['indexed'])
    sid,epoch=resolve_scope(store,result.get('session_id'),result.get('epoch'))
    if sid is not None:
        result.update(session_id=sid,epoch=epoch)
    return result


def discover_root(cwd):
    """Find the nearest configured project without crossing a nested Git root."""
    cwd=Path(cwd).resolve()
    for root in (cwd,*cwd.parents):
        marker=root/CONFIG
        if marker.exists() or marker.is_symlink() or marker.parent.is_symlink():
            return root
        if (root/'.git').exists() or (root/'.git').is_symlink():
            break
    return cwd
