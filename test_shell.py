from unittest import TestCase
from shell import shell_html, payload

class AppShellTest(TestCase):
    def test_shell_is_a_real_split_layout(self):
        h=shell_html({'tasks':[],'timeline':[]})
        for piece in ('id="sidebar"','id="topbar"','id="work"','id="inspector"','id="statusbar"','id="palette"'):
            self.assertIn(piece,h)
        self.assertNotIn('http-equiv="refresh"',h)
    def test_embedded_receipts_cannot_escape_script(self):
        h=shell_html({'tasks':[{'title':'</script><img src=x onerror=alert(1)>'}],'timeline':[]})
        self.assertIn(r'\u003c/script\u003e',h)
        self.assertNotIn('<img src=x onerror=alert(1)>',h)
    def test_decision_is_not_a_completed_task(self):
        s={'inbox':[],'tasks':[{'project':'n','task':'choice','status':'WAITING'}],
           'timeline':[{'source':'owner','event_id':'1','project':'n','task':'choice','at':'2025-01-15T04:24:00Z','kind':'inbox',
                        'basis':'REPORTED','data':{'id':'defer','closed':True,'outcome':'accepted','reason':'Defer, no purchase'}}]}
        p=payload(s)
        self.assertEqual('WAITING',p['tasks'][0]['status'])
        self.assertEqual('accepted',p['decisions'][0]['outcome'])
        self.assertTrue(p['decisions'][0]['closed'])
    def test_http_serves_snapshot_and_hash_pinned_shell(self):
        from dashboard import Loopback
        from http.client import HTTPConnection
        from shell import shell_handler
        from threading import Thread
        s={'tasks':[{'task':'purchase','status':'PLANNED'}],'timeline':[]}
        with Loopback(('127.0.0.1',0),shell_handler({'snapshot':s})) as server:
            worker=Thread(target=server.serve_forever,daemon=True)
            worker.start()
            peer=HTTPConnection('127.0.0.1',server.server_port,timeout=2)
            try:
                peer.request('GET','/')
                reply=peer.getresponse()
                self.assertEqual(200,reply.status)
                self.assertIn("script-src 'sha256-",reply.getheader('Content-Security-Policy'))
                self.assertIsNone(reply.getheader('Access-Control-Allow-Origin'))
                self.assertIn('id="sidebar"',reply.read().decode())
                peer.request('GET','/snapshot')
                reply=peer.getresponse()
                self.assertIn('"status":"PLANNED"',reply.read().decode())
                peer.request('GET','/snapshot',headers={'Host':'a.example'})
                reply=peer.getresponse()
                self.assertEqual(403,reply.status)
                reply.read()
            finally:
                peer.close()
                server.shutdown()
                worker.join(timeout=3)