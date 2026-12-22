"""Cache and conditional HTTP regressions without a shared production feed."""
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
from threading import Thread
from unittest import TestCase

from local_sync import ActiveSnapshot, local_signature
from dashboard import Loopback
from shell import shell_handler


class SyncCandidateTest(TestCase):
    def test_idle_avoids_rebuilding_but_changed_inputs_and_age_do(self):
        time=[120.0]; version=['input-a']; builds=[]
        def build():
            builds.append(time[0]); return {'built':len(builds)}
        feed=ActiveSnapshot({'built':0}, build,lambda:version[0], lambda:time[0])
        for now in (120.1,121,125,133,134.99):
            time[0]=now
            self.assertEqual(feed.get(),{'built':0})
        version[0]='quota-replaced'; time[0]=135.0
        self.assertEqual(feed.get(),{'built':1})
        version[0]='new-receipt'; time[0]=136.0
        self.assertEqual(feed.get(),{'built':2})
        time[0]=150.9
        self.assertEqual(feed.get(),{'built':2})
        time[0]=151.0
        self.assertEqual(feed.get(),{'built':3})
        self.assertEqual(builds,[135,136,151])

    def test_file_change_and_external_db_commit_are_distinct_signals(self):
        with TemporaryDirectory() as d:
            root=Path(d).resolve()
            source=root/"receipts.jsonl"
            a=sqlite3.connect(root/"local.sqlite")
            b=sqlite3.connect(root/"local.sqlite")
            try:
                a.execute("CREATE TABLE sample(value TEXT)")
                a.commit()
                first=local_signature(source,root,a)
                source.write_text("test-only",encoding="utf-8")
                second=local_signature(source,root,a)
                self.assertNotEqual(first,second)
                b.execute("INSERT INTO sample VALUES ('x')")
                b.commit()
                third=local_signature(source,root,a)
                self.assertEqual(second[:-1],third[:-1])
                self.assertNotEqual(second[-1],third[-1])
            finally:
                a.close(); b.close()

    def test_writer_racing_build_still_triggers_next_request(self):
        version=[1]; tested=[]
        def build():
            tested.append(version[0])
            if version[0]==2: version[0]=3
            return {'version':tested[-1]}
        feed=ActiveSnapshot({'version':1},build,lambda:version[0])
        version[0]=2
        self.assertEqual(feed.get(),{'version':2})
        self.assertEqual(feed.get(),{'version':3})

    def test_conditional_snapshot_no_body_and_new_snapshot_uses_refresh(self):
        source={'tasks':[],'timeline':[]}
        ref={'snapshot':source}
        def refresh():
            ref['snapshot']=source
        ref['refresh']=refresh
        with Loopback(('127.0.0.1',0),shell_handler(ref)) as server:
            worker=Thread(target=server.serve_forever,daemon=True); worker.start()
            peer=HTTPConnection('127.0.0.1',server.server_port,timeout=3)
            try:
                peer.request('GET','/snapshot')
                r=peer.getresponse(); tag=r.getheader('ETag'); first=r.read()
                self.assertEqual(r.status,200); self.assertTrue(tag); self.assertTrue(first)
                peer.request('GET','/snapshot',headers={'If-None-Match':tag})
                r=peer.getresponse(); self.assertEqual(r.status,304); self.assertEqual(r.read(),b'')
                source={'tasks':[],'timeline':[],'marker':'changed'}
                peer.request('GET','/snapshot',headers={'If-None-Match':tag})
                r=peer.getresponse(); self.assertEqual(r.status,200)
                self.assertNotEqual(r.getheader('ETag'),tag)
                self.assertIn(b'"marker":"changed"',r.read())
            finally:
                peer.close(); server.shutdown(); worker.join(timeout=3)
