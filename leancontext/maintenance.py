"""Nonblocking guard for explicit maintenance and managed session transitions.

Ordinary capture/retrieval does not acquire a lock. Maintenance apply requires
clients to be idle; registered active sessions are an additional safety fence.
"""
from contextlib import contextmanager
import os


@contextmanager
def maintenance_guard(store):
    path=store.base/'maintenance.guard'
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    except FileExistsError:
        raise ValueError('Maintenance/session transition already in progress; inspect maintenance.guard if stale') from None
    try:
        with os.fdopen(fd,'w') as stream:
            stream.write(str(os.getpid())+'\n')
        yield
    finally:
        path.unlink()
