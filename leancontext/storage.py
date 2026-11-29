"""Explicit, reviewable state lifecycle with a conservative active-session fence."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import time

from .ledger import compact_events
from .maintenance import maintenance_guard
from .policy import effective
from .sessions import list_sessions

_REF=re.compile(r'[0-9a-f]{24}\Z')
_HEX=re.compile(r'[0-9a-f]{64}\.json\Z')
_CATEGORIES={'artifacts':'artifacts','events':'loose_events','event-packs':'packed_events',
             'symbol-index-v1':'symbol_index','baselines-v1':'baselines','sessions':'sessions'}


def storage_status(store):
    policy=effective(store.root)['storage']
    buckets={k:{'files':0,'bytes':0} for k in (*_CATEGORIES.values(),'other')}
    skipped=0
    pending=[store.base]
    while pending:
        path=pending.pop()
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            skipped+=1
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            rel=Path(entry.path).relative_to(store.base)
                            bucket=buckets[_CATEGORIES.get(rel.parts[0],'other')]
                            bucket['files']+=1
                            bucket['bytes']+=entry.stat(follow_symlinks=False).st_size
                        else:
                            skipped+=1
                    except OSError:
                        skipped+=1
        except OSError:
            skipped+=1
    sessions=list_sessions(store)
    total=sum(b['bytes'] for b in buckets.values())
    limit=policy['max_mb']*1024*1024
    return {'state_dir':str(store.base),'total_bytes':total,'limit_bytes':limit,
            'over_limit':total>limit,'excess_bytes':max(0,total-limit),'categories':buckets,
            'policy':policy,'active_sessions':sessions['active'],'invalid_session_records':sessions['invalid_records'],
            'maintenance_guard_present':(store.base/'maintenance.guard').exists(),
            'skipped_unsafe_or_unreadable':skipped,
            'note':'Limits are advisory until explicit cleanup. Active managed sessions protect all artifacts; stop unregistered clients before maintenance.'}


def _file(path):
    if path.is_symlink():
        return None
    try:
        info=path.stat()
        if not stat.S_ISREG(info.st_mode):
            return None
        return info
    except OSError:
        return None


def _candidates(store,policy,*,artifacts_only=False,days=None):
    now=time.time()
    out=[]
    folder=store.base/'artifacts'
    if folder.is_symlink():
        raise ValueError('Refusing symlink artifact directory')
    cutoff=now-(policy['retain_days'] if days is None else days)*86400
    for meta in folder.glob('*.json'):
        ref=meta.stem
        if not _REF.fullmatch(ref):
            continue
        paths=(meta,folder/(ref+'.gz'))
        if any(p.is_symlink() for p in paths):
            continue
        info=[(p,_file(p)) for p in paths]
        if info[0][1] is None:
            continue
        info=[(p,s) for p,s in info if s is not None]
        age=max(s.st_mtime for _,s in info)
        if age<cutoff:
            out.append((age,'artifacts',ref,info))
    if not artifacts_only:
        for dirname,category,retention in (('symbol-index-v1','symbol_index',policy['index_days']),
                                           ('baselines-v1','baselines',policy['retain_days'])):
            directory=store.base/dirname
            if directory.is_symlink():
                raise ValueError('Refusing symlink cache directory')
            for path in directory.glob('*.json'):
                if not _HEX.fullmatch(path.name):
                    continue
                info=_file(path)
                if info and info.st_mtime<now-retention*86400:
                    out.append((info.st_mtime,category,path.name,[(path,info)]))
    return sorted(out,key=lambda item:(item[0],item[1],item[2]))


def _fence(store):
    state=list_sessions(store)
    if state['active'] or state['invalid_records']:
        return 'Active managed sessions or invalid session records; no destructive maintenance is allowed'
    return None


def cleanup(store, *, apply=False, to_limit=False, artifacts_only=False, days=None):
    if days is not None and (isinstance(days,bool) or not isinstance(days,(int,float)) or not 0<=days<=36500):
        raise ValueError('days must be 0–36500')
    def execute():
        status=storage_status(store)
        blocked=_fence(store)
        candidates=_candidates(store,status['policy'],artifacts_only=artifacts_only,days=days)
        selected=[]
        planned=0
        target=status['excess_bytes']
        # Keep age floors even when the size budget cannot be reached.
        for entry in candidates:
            if to_limit and planned>=target:
                break
            selected.append(entry)
            planned+=sum(s.st_size for _,s in entry[3])
        result={'dry_run':not apply,'blocked':blocked,'eligible_groups':len(candidates),
                'selected_groups':len(selected),'selected_bytes':planned,'deleted_groups':0,
                'deleted_bytes':0,'changed_or_failed_groups':0,'artifacts':sum(x[1]=='artifacts' for x in selected),
                'days':days if days is not None else status['policy']['retain_days'],
                'state_dir':str(store.base),'total_bytes_before':status['total_bytes'],
                'projected_bytes':max(0,status['total_bytes']-planned),
                'limit_bytes':status['limit_bytes'],
                'warning':'Pruned references cannot be recalled. Keep clients idle; managed active sessions block deletion.'}
        if apply and not blocked:
            for _,category,ref,files in selected:
                # Recheck each file against the plan; never follow symlinks.
                fresh=[_file(p) for p,_ in files]
                if any(s is None or (s.st_size,s.st_mtime_ns)!=(old.st_size,old.st_mtime_ns)
                       for s,(_,old) in zip(fresh,files)):
                    result['changed_or_failed_groups']+=1
                    continue
                ok=True
                for path,info in files:
                    try:
                        path.unlink()
                        result['deleted_bytes']+=info.st_size
                    except OSError:
                        ok=False
                if ok:
                    result['deleted_groups']+=1
                else:
                    result['changed_or_failed_groups']+=1
        result['projected_over_limit']=result['projected_bytes']>result['limit_bytes']
        if apply:
            actual=storage_status(store)
            result['actual_total_bytes']=actual['total_bytes']
            result['actual_over_limit']=actual['over_limit']
        return result
    if not apply:
        return execute()
    with maintenance_guard(store):
        return execute()


def compact_storage(store,*,apply=False):
    def execute():
        blocked=_fence(store)
        days=effective(store.root)['storage']['ledger_days']
        result=compact_events(store,days=days,apply=apply and not blocked)
        result.update(blocked=blocked,requested_apply=apply)
        return result
    if not apply:
        return execute()
    with maintenance_guard(store):
        return execute()
