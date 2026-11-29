"""Conservative comparable pytest history, never cached execution."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import time

from .diagnostics import _load_report
from .evidence import fingerprint
from .store import _atomic, _private_dir

_CONFIGS=('pytest.ini','.pytest.ini','pyproject.toml','tox.ini','setup.cfg','conftest.py')
_VOLATILE={'PWD','OLDPWD','SHLVL','_'}
_REF=re.compile(r'[0-9a-f]{24}\Z')


def baseline_key(store,argv,cwd,env,strategy,session_id):
    """Only known direct pytest invocations. Exact selectors/env, bounded config.

    Source edits are expected. A matching invocation does not establish identical
    collection or prove an absent test passed.
    """
    if strategy not in ('auto','pytest'):
        return None
    try:
        name=PureWindowsPath(argv[0]).name.lower().removesuffix('.exe')
        if name in ('pytest','py.test'):
            args=argv[1:]
        elif re.fullmatch(r'python(?:3(?:\.\d+)?)?',name) and argv[1:3]==['-m','pytest']:
            args=argv[3:]
        else:
            return None
        if any(a in ('-c','-o','--rootdir','--confcutdir','--override-ini','--pyargs')
               or a.startswith(('--rootdir=','--confcutdir=','--override-ini='))
               or (a.startswith(('-c','-o')) and not a.startswith('--')) for a in args):
            return None
        cwd=Path(cwd).resolve(strict=True)
        cwd.relative_to(store.root)
        actual_env=dict(os.environ if env is None else env)
        command=Path(argv[0])
        if command.is_absolute() or command.parent!=Path('.'):
            executable=(cwd/command).resolve(strict=True)
        else:
            search=actual_env.get('PATH',os.defpath)
            if any(not part or not Path(part).is_absolute() for part in search.split(os.pathsep)):
                return None
            found=shutil.which(argv[0],path=search)
            if not found:
                return None
            executable=Path(found).resolve(strict=True)
        info=executable.stat()
        configs=[]
        folder=cwd
        while True:
            for name in _CONFIGS:
                p=folder/name
                if p.is_symlink():
                    return None
                if p.exists():
                    if not p.is_file() or p.stat().st_size>2*1024*1024:
                        return None
                    configs.append((str(p.relative_to(store.root)),hashlib.sha256(p.read_bytes()).hexdigest()))
            if folder==store.root:
                break
            folder=folder.parent
        env_digest=fingerprint(sorted((k,v) for k,v in actual_env.items()
                                     if k not in _VOLATILE and not k.startswith('LEANCONTEXT_')))
        return fingerprint([str(store.root),str(cwd),argv,str(executable),info.st_size,
                            info.st_mtime_ns,configs,env_digest,strategy,session_id])
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        return None


def _path(store,key,create=False):
    folder=store.base/'baselines-v1'
    if folder.is_symlink():
        raise ValueError('Refusing symlink baseline directory')
    if create:
        _private_dir(folder)
    path=folder/(key+'.json')
    if path.is_symlink():
        raise ValueError('Refusing symlink baseline record')
    return path


def qualified(report):
    return (report is not None and report.strategy in ('pytest-failures','test-success')
            and report.inventory_complete is True and not report.summary.startswith('Ran '))


def previous_baseline(store,key):
    if key is None:
        return None
    try:
        path=_path(store,key)
        if path.stat().st_size>16384:
            return None
        value=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(value,dict) or value.get('key')!=key or value.get('version')!=1:
            return None
        ref=value.get('ref')
        if not isinstance(ref,str) or not _REF.fullmatch(ref):
            return None
        if store.info(ref).get('kind')!='diagnostic-snapshot':
            return None
        report,raw_ref=_load_report(store,ref)
        if not qualified(report) or not store._path(raw_ref,'.gz').is_file():
            return None
        return ref
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        return None


def save_baseline(store,key,ref):
    if key is None:
        return
    try:
        obj={'version':1,'key':key,'ref':ref,'completed_at':time.time()}
        _atomic(_path(store,key,create=True),(json.dumps(obj,sort_keys=True)+'\n').encode())
    except (OSError,ValueError):
        pass
