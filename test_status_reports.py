from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from sc import open_db, sync, model, moment
from status_reports import publish, render_agents, render_projects

NOW=moment('2025-01-15T04:56:00Z')
def row(id,project,stamp,kind,data,task='test'):
    return dict(v=1,source='qa-source',event_id=id,at=stamp,project=project,task=task,kind=kind,basis='REPORTED',data=data)

class StatusReportTest(TestCase):
    def setUp(self):
        self.home=TemporaryDirectory();self.addCleanup(self.home.cleanup)
        self.path=Path(self.home.name); self.db=open_db(self.path/'fixture.sqlite');self.addCleanup(self.db.close)
    def import_rows(self,*rows):
        p=self.path/'fixture.jsonl';p.write_text('\n'.join(json.dumps(r) for r in rows),encoding='utf-8')
        return sync(self.db,p)
    def test_project_discovery_only_from_valid_receipts_even_before_task(self):
        self.import_rows(row('start','new-repo','2025-01-15T04:50:00Z','milestone',{'message':'confirmed'}))
        r=model(self.db,NOW)['projects']['new-repo']
        self.assertEqual(0,r['task_count'])
        self.assertIn('new-repo', render_projects(model(self.db,NOW),{}))
    def test_stale_running_never_listed_as_active(self):
        old='2025-01-15T04:04:00Z';recent='2025-01-15T04:50:00Z'
        self.import_rows(row('old','observed-agents',old,'task',{'title':'Old','status':'RUNNING'},'old'),
                         row('now','observed-agents',recent,'task',{'title':'New','status':'RUNNING'},'new'),
                         row('waiting','observed-agents',recent,'task',{'title':'Wait','status':'WAITING'},'wait'),
                         row('done','observed-agents',old,'task',{'title':'Done','status':'COMPLETED'},'done'))
        content=render_agents(model(self.db,NOW))
        active=content.split('## Ожидание')[0]
        self.assertIn('New',active)
        self.assertNotIn('Old',active)
        self.assertIn('Old',content.split('## Устарело')[1])
        self.assertIn('UNKNOWN',content)
    def test_writes_only_changes_and_crosses_freshness_barrier(self):
        self.import_rows(row('one','observed-agents','2025-01-15T04:50:00Z','task',{'title':'Near','status':'RUNNING'}))
        out=self.path/'out'
        first=publish(self.db,out,t=NOW)
        self.assertEqual(2,len(first))
        before=(out/'active-agents.md').stat().st_mtime_ns
        self.assertEqual([],publish(self.db,out,t=moment('2025-01-15T04:57:00Z')))
        self.assertEqual(before,(out/'active-agents.md').stat().st_mtime_ns)
        self.assertIn('active-agents.md',publish(self.db,out,t=moment('2025-01-15T05:21:00Z')))
        self.assertTrue('STALE' in (out/'active-agents.md').read_text(encoding='utf-8'))