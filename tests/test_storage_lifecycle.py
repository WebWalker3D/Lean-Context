"""Local storage safety, accounting and dashboard regressions."""
from __future__ import annotations
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

from leancontext.dashboard import dashboard,render_dashboard
from leancontext.ledger import iter_events
from leancontext.maintenance import maintenance_guard
from leancontext.policy import configure
from leancontext.report import usage_report
from leancontext.sessions import change_session
from leancontext.storage import storage_status,cleanup,compact_storage
from leancontext.store import Store


class StorageLifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.store=Store(self.root,self.root/'state')
        configure(self.root,storage={'retain_days':0,'index_days':0,'ledger_days':0,'max_mb':1})

    def test_managed_session_fences_prune_and_packing(self):
        ref=self.store.save('evidence to keep')
        self.store.record({'operation':'run','original_bytes':1000,'emitted_bytes':100,'ref':ref})
        change_session(self.store,'start','active')
        self.assertTrue(cleanup(self.store,apply=True)['blocked'])
        self.assertTrue(compact_storage(self.store,apply=True)['blocked'])
        self.assertEqual(self.store.read(ref),'evidence to keep')
        self.assertEqual(storage_status(self.store)['active_sessions'],1)
        change_session(self.store,'end','active')
        past=time.time()-3600
        for suffix in ('.json','.gz'):
            os.utime(self.store._path(ref,suffix),(past,past))
        result=cleanup(self.store,apply=True)
        self.assertFalse(result['blocked'])
        self.assertEqual(result['deleted_groups'],1)
        self.assertRaises(FileNotFoundError,self.store.read,ref)
        self.assertEqual(usage_report(self.store)['total']['captures'],1)

    def test_verified_event_packs_preserve_report_and_crash_duplicate(self):
        for i in range(10):
            self.store.record({'operation':'run','original_bytes':1000+i,'emitted_bytes':100,
                               'strategy':'generic','command_family':'pytest','session_id':'s','epoch':'e'})
        self.store.record({'operation':'recall','emitted_bytes':20})
        names=list((self.store.base/'events').glob('*.json'))
        past=time.time()-3600
        for name in names:
            os.utime(name,(past,past))
        duplicate=names[0]
        data=duplicate.read_bytes()
        before=usage_report(self.store)
        before_stats=self.store.stats()
        dry=compact_storage(self.store)
        self.assertEqual(dry['eligible_events'],11)
        self.assertFalse((self.store.base/'event-packs').exists())
        packed=compact_storage(self.store,apply=True)
        self.assertEqual(packed['removed_loose_events'],11)
        self.assertEqual(usage_report(self.store),before)
        self.assertEqual(self.store.stats(),before_stats)
        duplicate.write_bytes(data)
        self.assertEqual(usage_report(self.store),before)
        self.assertEqual(len(list(iter_events(self.store))),11)
        corrupt=next((self.store.base/'event-packs').glob('*.gz'))
        corrupt.write_bytes(b'broken')
        self.assertGreater(usage_report(self.store)['coverage']['unreadable_events'],0)

    def test_dry_run_respects_age_floor_and_advisory_limit(self):
        folder=self.store.base/'symbol-index-v1'
        folder.mkdir()
        p=folder/('a'*64+'.json')
        p.write_bytes(b'x'*(1100*1024))
        past=time.time()-3600
        os.utime(p,(past,past))
        self.assertTrue(storage_status(self.store)['over_limit'])
        dry=cleanup(self.store,to_limit=True)
        self.assertGreaterEqual(dry['selected_groups'],1)
        self.assertTrue(p.exists())
        configure(self.root,storage={'index_days':30})
        self.assertEqual(cleanup(self.store,to_limit=True)['selected_groups'],0)
        configure(self.root,storage={'index_days':0})
        result=cleanup(self.store,apply=True,to_limit=True)
        self.assertFalse(p.exists())
        self.assertFalse(result['actual_over_limit'])

    def test_maintenance_transition_guard_and_corrupt_session(self):
        with maintenance_guard(self.store):
            with self.assertRaises(ValueError):
                change_session(self.store,'start','blocked')
        self.assertFalse((self.store.base/'maintenance.guard').exists())
        folder=self.store.base/'sessions'
        folder.mkdir(exist_ok=True)
        (folder/'broken.json').write_text('bad')
        self.assertTrue(cleanup(self.store,apply=True)['blocked'])
        self.assertTrue(compact_storage(self.store,apply=True)['blocked'])

    def test_dashboard_separates_capture_source_and_unknown_provider_usage(self):
        self.store.record({'operation':'run','original_bytes':100,'emitted_bytes':120,'command_family':'pytest',
                           'strategy':'generic','origin':'runner'})
        self.store.record({'operation':'context_read','baseline_view_bytes':1000,'emitted_bytes':200,
                           'origin':'mcp','evidence_deduplicated':True})
        data=dashboard(self.store)
        self.assertEqual(data['report']['total']['net_bytes_avoided'],-20)
        self.assertEqual(data['report']['source_context']['total']['net_bytes_avoided'],800)
        text=render_dashboard(data)
        self.assertIn('-20.00%',text)
        self.assertIn('Source-view reuse',text)
        self.assertIn('Unknown; supply explicit session JSONL',text)
        self.assertIn('not provider bills',text)
