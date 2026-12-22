import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
import sc

def row(eid='start', task='test', project='demo', at='2025-01-15T04:04:00Z', kind='task', basis='REPORTED', data=None):
    if data is None: data={'title':'Local work','status':'RUNNING'}
    return dict(v=1,source='duty',event_id=eid,at=at,project=project,task=task,kind=kind,basis=basis,data=data)

class ShindoTest(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.p=Path(self.t.name)
        self.c=sc.open_db(self.p/'state.sqlite')
        self.addCleanup(self.c.close)
        self.f=self.p/'input.jsonl'
    def put(self,*rows):
        self.f.write_text('\n'.join(json.dumps(r) for r in rows),encoding='utf-8')
        return sc.sync(self.c,self.f)
    def test_duplicates_and_project_separation(self):
        a,b=row(),row(eid='span',project='elsewhere')
        self.assertEqual(self.put(a,b),(2,0))
        self.assertEqual(self.put(a,b),(0,2))
        self.assertEqual(len(sc.model(self.c)['tasks']),2)
    def test_atomic_collisions(self):
        self.put(row())
        with self.assertRaises(sc.InputError):
            self.put(row(eid='new'),row(data={'title':'tampered','status':'FAILED'}))
        self.assertEqual(len(sc.model(self.c)['timeline']),1)
    def test_unknown_and_freshness(self):
        task=row(basis='ESTIMATED',data={'title':'estimate','status':'RUNNING','pct':99})
        self.put(task)
        result=sc.model(self.c,datetime(2025,1,15,6,tzinfo=timezone.utc))['tasks'][0]
        self.assertEqual(result['freshness'],'STALE')
        self.assertIsNone(result.get('pct'))
    def test_activity_blockers_inbox_and_sorted_events(self):
        self.put(row(eid='late',at='2025-01-15T04:05:00Z',data={'title':'done','status':'DONE'}),
                 row(),
                 row(eid='r1',kind='activity',data={'metric':'sites','count':3,'message':'checked'}),
                 row(eid='r2',kind='activity',data={'metric':'sites','count':2,'message':'checked'}),
                 row(eid='b',kind='blocker',data={'id':'login','reason':'Auth','owner':'operator','next':'sign in'}),
                 row(eid='q',kind='inbox',data={'id':'approve','reason':'Approval','owner':'operator','next':'approve'}))
        m=sc.model(self.c)
        self.assertEqual(m['tasks'][0]['status'],'DONE')
        self.assertEqual(m['tasks'][0]['counters'],{'sites':5})
        self.assertEqual(len(m['blockers']),1)
        self.assertEqual(len(m['inbox']),1)
        self.assertEqual(m['timeline'][0]['event_id'],'late')
        self.put(row(eid='close',at='2025-01-15T04:06:00Z',kind='blocker',data={'id':'login','closed':True}))
        self.assertFalse(sc.model(self.c)['blockers'])
    def test_reject_raw_log_paths_and_redact(self):
        with self.assertRaises(sc.InputError):
            self.put(row(kind='error',data={'simple':'error','log_path':'private.log'}))
        self.put(row(kind='error',data={'simple':'API key=SECRET123 name@domain.pl','excerpt':'token=VERYSECRET', 'sanitized':True}))
        self.assertNotIn('SECRET',json.dumps(sc.model(self.c)))
        self.assertNotIn('name@domain.pl',json.dumps(sc.model(self.c)))

    def test_cli_sync_cli_real_view(self):
        import subprocess
        import sys
        self.f.write_text(json.dumps(row(data={'title':'Compiled','status':'DONE'})),encoding='utf-8')
        args=[sys.executable,'-B',str(Path(sc.__file__).resolve()),'--db',str(self.p/'cli.sqlite'),'--source',str(self.f)]
        receipt=subprocess.check_output([*args,'sync'],text=True,encoding='utf-8')
        self.assertIn('Imported 1',receipt)
        state=json.loads(subprocess.check_output([*args,'--json','ps'],text=True,encoding='utf-8'))
        self.assertEqual('Compiled',state['tasks'][0]['title'])
        self.assertIsNone(state['tasks'][0]['duration_s'])
        self.assertEqual('UNKNOWN',state['resource_limits']['quota'])

    def test_project_filter_and_error_depth(self):
        self.put(row(kind='error',data={'simple':'human readable','technical':'JVM diagnostic', 'excerpt':'a redacted excerpt',
                                       'sanitized':True, 'next':'read local report'}))
        from views import render
        from types import SimpleNamespace
        snap=sc.model(self.c)
        snap['local']={'projects':{},'release':None}
        snap['ingest']='fixture'
        a=SimpleNamespace(project='demo',search='',today=False,away=False,detail=0)
        self.assertIn('human readable',render(snap,'errors',a))
        self.assertNotIn('a redacted excerpt',render(snap,'errors',a))
        a.detail=2
        self.assertIn('a redacted excerpt',render(snap,'errors',a))
        a.project='elsewhere'
        self.assertNotIn('human readable',render(snap,'errors',a))