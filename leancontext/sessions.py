"""Explicit local session lifecycle; never implicitly acknowledge evidence."""
from __future__ import annotations
import json
import os
import time
import uuid

from .evidence import fingerprint, validate_scope
from .store import _atomic, _private_dir


def _path(store,session_id,create=False):
    validate_scope(session_id,'validate',[])
    folder=store.base/'sessions'
    if folder.is_symlink():
        raise ValueError('Refusing symlink session directory')
    if create:
        _private_dir(folder)
    path=folder/(fingerprint(session_id)+'.json')
    if path.is_symlink():
        raise ValueError('Refusing symlink session record')
    return path


def _load(path):
    if not path.is_file():
        return None
    if path.stat().st_size>16384:
        raise ValueError('Oversize session record')
    value=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value,dict) or value.get('version')!=1:
        raise ValueError('Invalid session record')
    validate_scope(value.get('id'),value.get('epoch'),[])
    if value.get('state') not in ('active','ended'):
        raise ValueError('Invalid session state')
    return value


def get_session(store,sid):
    value=_load(_path(store,sid))
    if value is not None and value['id']!=sid:
        raise ValueError('Session identity mismatch')
    return value


def list_sessions(store):
    folder=store.base/'sessions'
    if folder.is_symlink():
        raise ValueError('Refusing symlink session directory')
    rows,invalid=[],0
    for path in sorted(folder.glob('*.json')):
        try:
            if path.is_symlink():
                raise ValueError('Symlink')
            row=_load(path)
            if row is None or path.name!=fingerprint(row['id'])+'.json':
                raise ValueError('Invalid session path')
            rows.append(row)
        except (OSError,ValueError,TypeError,KeyError,RecursionError):
            invalid+=1
    return {'sessions':rows,'active':sum(s['state']=='active' for s in rows),'invalid_records':invalid}


def change_session(store,action,session_id=None):
    if action in ('list','status'):
        return _change_session(store,action,session_id)
    from .maintenance import maintenance_guard
    with maintenance_guard(store):
        return _change_session(store,action,session_id)


def _change_session(store,action,session_id=None):
    if action=='list':
        return list_sessions(store)
    if session_id is None:
        session_id=('lc-'+uuid.uuid4().hex if action=='start' else os.environ.get('LEANCONTEXT_SESSION_ID'))
    if not session_id:
        raise ValueError('Provide --id or set LEANCONTEXT_SESSION_ID')
    path=_path(store,session_id,create=action!='status')
    old=get_session(store,session_id)
    if action=='status':
        if old is None:
            raise ValueError('Unknown managed session')
        return old
    if action=='start':
        if old is not None:
            raise ValueError('Session ID already exists; choose a new ID or reset an active session')
        value={'version':1,'id':session_id,'epoch':uuid.uuid4().hex,'state':'active','created_at':time.time()}
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as stream:
            stream.write((json.dumps(value,sort_keys=True)+'\n').encode())
            stream.flush()
            os.fsync(stream.fileno())
    else:
        if old is None or old['state']!='active':
            raise ValueError('Expected an active managed session')
        if action not in ('reset','end'):
            raise ValueError('Unknown session action')
        value={**old,'updated_at':time.time()}
        if action=='reset':
            value['epoch']=uuid.uuid4().hex
        else:
            value['state']='ended'
        _atomic(path,(json.dumps(value,sort_keys=True)+'\n').encode())
    return {**value,'usage':f'Use --session-id {session_id} or explicitly set LEANCONTEXT_SESSION_ID.',
            'note':'No evidence is acknowledged automatically. Reset the epoch after host compaction.'}


def resolve_scope(store,session_id=None,epoch=None,*,environ=None):
    env=os.environ if environ is None else environ
    if session_id is None and epoch is None:
        session_id=env.get('LEANCONTEXT_SESSION_ID') or None
        epoch=env.get('LEANCONTEXT_EPOCH') or None
    if session_id is None and epoch is None:
        return None,None
    if session_id is None:
        raise ValueError('Session epoch requires a session ID')
    record=get_session(store,session_id)
    if record:
        if record['state']!='active':
            raise ValueError('Managed session has ended; start a new session')
        if epoch is not None and epoch!=record['epoch']:
            raise ValueError('Stale managed session epoch; re-read the current epoch')
        epoch=record['epoch']
    validate_scope(session_id,epoch,[])
    return session_id,epoch
