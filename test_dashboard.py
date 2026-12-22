from unittest import TestCase
import dashboard as d

def item(task='guardian', project='sample-project', status='WAITING', freshness='FRESH'):
    return {'project':project,'task':task,'title':'<script>unsafe</script>','status':status,'freshness':freshness,'basis':'REPORTED','at':'2025-01-15T04:05:00Z'}

def snapshot():
    return {'tasks':[item(),item('agent-a','observed-agents','RUNNING'),item('backup','work','DONE')],
      'blockers':[],'inbox':[],'timeline':[],'errors':[],'local':{'projects':{},'release':None},
      'state_at':'2025-01-15T04:10:00Z','sync':None,'ingest':'Local JSONL'}

class DashboardTest(TestCase):
    def test_escape_and_estimated_progress_not_telemetry(self):
        page=d.render(snapshot())
        self.assertIn('ESTIMATED',page)
        self.assertNotIn('85%',page)
        self.assertIn('&lt;script&gt;unsafe&lt;/script&gt;',page)
        self.assertNotIn('<script>unsafe',page)
        self.assertIn('Данные агентов не в реальном времени',page)
    def test_estimate_never_replaces_verified_pct(self):
        self.assertEqual(d.progress({**item(),'pct':7,'basis':'MEASURED'}),(7,'MEASURED'))
        self.assertEqual(d.progress(item('deployment')),(None,'UNKNOWN'))
        self.assertEqual(d.progress(item('random')),(None,'UNKNOWN'))
    def test_agent_statuses_do_not_pollute_task_totals(self):
        self.assertEqual(d.counts(snapshot()['tasks']),{'running':0,'waiting':1,'done':1,'unconfirmed':0})
        self.assertEqual(d.counts([item(status='RUNNING',freshness='STALE')])['unconfirmed'],1)
    def test_filter_known_fields_and_untracked_scope(self):
        self.assertTrue(d.matches(item(),'guardian','sample-project','WAITING'))
        self.assertFalse(d.matches(item(),'guardian','sample-project','RUNNING'))
        self.assertFalse(d.matches(item(),'qwerty','',''))
    def test_loopback_authority(self):
        self.assertTrue(d.local_host('127.0.0.1:8123',8123))
        self.assertFalse(d.local_host('attacker.test:8123',8123))
        self.assertFalse(d.local_host('localhost:8123',8123))
    def test_http_get_real_loopback_and_headers(self):
        from http.client import HTTPConnection
        from threading import Thread
        with d.Loopback(('127.0.0.1',0),d.handler({'snapshot':snapshot()})) as server:
            self.assertEqual('127.0.0.1',server.server_address[0])
            worker=Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                peer=HTTPConnection('127.0.0.1',server.server_port,timeout=3)
                peer.request('GET','/?q=guardian&status=WAITING')
                response=peer.getresponse()
                self.assertEqual(200,response.status)
                self.assertIn("default-src 'none'",response.getheader('Content-Security-Policy'))
                self.assertIsNone(response.getheader('Access-Control-Allow-Origin'))
                body=response.read().decode()
                self.assertNotIn('http-equiv="refresh"',body)
                self.assertIn('data-detail-key=',body)
                self.assertIn('preventScroll:true',body)
                self.assertIn("connect-src 'self'",response.getheader('Content-Security-Policy'))
                self.assertNotIn('85%',body)
                peer.close()
            finally:
                server.shutdown()
                worker.join(timeout=3)
    def test_decisions_are_not_task_completion_or_purchase(self):
        snap=snapshot()
        snap['inbox']=[dict(project='sample-project',task='hosting',id='choice',deferred=True,since='2025-01-15T04:05:00Z',
                           reason='wait for teammate',owner='operator',next='discuss',basis='REPORTED')]
        snap['timeline']=[{'source':'owner','event_id':'old-closure','project':'p','task':'host','kind':'inbox',
                           'at':'2025-01-15T04:20:00Z','basis':'REPORTED','data':{'closed':True,'id':'old'}}]
        page=d.render(snap)
        self.assertIn('Нет срочных решений',page)
        self.assertIn('Отложено / ожидание',page)
        self.assertIn('Отметить просмотр',page)
        self.assertNotIn('Решение принято',page)
        snap['timeline'][0]['data']['outcome']='accepted'
        page=d.render(snap)
        self.assertIn('Решение принято',page)
        self.assertIn('Статус исполнения не изменён',page)