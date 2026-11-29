"""Immutable verified event packs; packed and loose events share the same IDs."""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import time

from .store import _atomic, _private_dir

_PACK_LIMIT=8*1024*1024
_ROW_LIMIT=512
_PACK_NAME=re.compile(r'pack-([0-9a-f]{64})\.jsonl\.gz\Z')
_EVENT_NAME=re.compile(r'[A-Za-z0-9_.-]{1,250}\.json\Z')


def _event(data):
    value=json.loads(data)
    if not isinstance(value,dict):
        raise ValueError('Event must be an object')
    return value


def read_pack(path):
    match=_PACK_NAME.fullmatch(path.name)
    if not match or path.is_symlink():
        raise ValueError('Invalid event pack')
    with gzip.open(path,'rb') as stream:
        raw=stream.read(_PACK_LIMIT+1)
    if len(raw)>_PACK_LIMIT or hashlib.sha256(raw).hexdigest()!=match[1]:
        raise ValueError('Event pack hash or size mismatch')
    rows=[]
    seen=set()
    for line in raw.splitlines():
        item=json.loads(line)
        if (not isinstance(item,dict) or set(item)!={'name','event'}
                or not isinstance(item['name'],str) or not _EVENT_NAME.fullmatch(item['name'])
                or not isinstance(item['event'],dict) or item['name'] in seen):
            raise ValueError('Invalid event pack entry')
        seen.add(item['name'])
        rows.append((item['name'],item['event']))
        if len(rows)>_ROW_LIMIT:
            raise ValueError('Too many events in pack')
    if not rows:
        raise ValueError('Empty event pack')
    return rows


def iter_events(store):
    """Yield unique (event ID, object or None for unreadable data).

    Loose valid files take precedence over duplicate packed IDs, so a crash
    after pack creation but before unlink is idempotent. Corrupt packs are
    disclosed rather than silently interpreted as zero events.
    """
    seen=set()
    bad=set()
    folder=store.base/'events'
    if folder.is_symlink():
        yield 'events-directory',None
        return
    for path in sorted(folder.glob('*.json')):
        try:
            if path.is_symlink() or path.stat().st_size>_PACK_LIMIT:
                raise ValueError('Invalid event file')
            obj=_event(path.read_bytes())
        except (OSError,ValueError,TypeError,RecursionError):
            bad.add(path.name)
            continue
        seen.add(path.name)
        yield path.name,obj
    packs=store.base/'event-packs'
    if packs.is_symlink():
        yield 'event-packs-directory',None
    else:
        for path in sorted(packs.glob('*.jsonl.gz')):
            try:
                rows=read_pack(path)
            except (OSError,ValueError,TypeError,KeyError,EOFError,RecursionError):
                yield 'pack:'+path.name,None
                continue
            for name,obj in rows:
                if name not in seen:
                    seen.add(name)
                    yield name,obj
    for name in sorted(bad-seen):
        yield name,None


def compact_events(store, *, days=7, apply=False):
    """Pack old valid loose events; remove originals only after verified write."""
    if type(days) is not int or not 0<=days<=36500:
        raise ValueError('Ledger days must be an integer 0–36500')
    cutoff=time.time()-days*86400
    result={'dry_run':not apply,'eligible_events':0,'packs_planned':0,'skipped_invalid':0,
            'packed_events':0,'removed_loose_events':0,'changed_during_apply':0,
            'bytes_before':0,'pack_bytes':0}

    def finish(group):
        if not group:
            return
        result['eligible_events']+=len(group)
        result['packs_planned']+=1
        raw=b''.join(line for _,_,line in group)
        packed=gzip.compress(raw,compresslevel=5,mtime=0)
        result['bytes_before']+=sum(len(data) for _,data,_ in group)
        result['pack_bytes']+=len(packed)
        if not apply:
            return
        directory=store.base/'event-packs'
        _private_dir(directory)
        dest=directory/('pack-'+hashlib.sha256(raw).hexdigest()+'.jsonl.gz')
        if dest.is_symlink():
            raise ValueError('Refusing symlink event pack')
        if not dest.exists():
            _atomic(dest,packed)
        verified=read_pack(dest)
        if [name for name,_ in verified]!=[path.name for path,_,_ in group]:
            raise ValueError('Packed event verification failed')
        result['packed_events']+=len(group)
        for path,data,_ in group:
            try:
                if path.is_symlink() or path.read_bytes()!=data:
                    result['changed_during_apply']+=1
                    continue
                path.unlink()
                result['removed_loose_events']+=1
            except OSError:
                result['changed_during_apply']+=1

    current=[]
    used=0
    for path in sorted((store.base/'events').glob('*.json')):
        try:
            if path.is_symlink() or not _EVENT_NAME.fullmatch(path.name):
                raise ValueError('Unsafe event')
            info=path.stat()
            if info.st_mtime>=cutoff:
                continue
            if info.st_size>_PACK_LIMIT:
                raise ValueError('Oversize event')
            raw=path.read_bytes()
            obj=_event(raw)
            line=(json.dumps({'name':path.name,'event':obj},ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8')
            if len(line)>_PACK_LIMIT:
                raise ValueError('Oversize packed row')
        except (OSError,ValueError,TypeError,RecursionError):
            result['skipped_invalid']+=1
            continue
        if current and (used+len(line)>_PACK_LIMIT or len(current)>=_ROW_LIMIT):
            finish(current)
            current=[]
            used=0
        current.append((path,raw,line))
        used+=len(line)
    finish(current)
    return result
