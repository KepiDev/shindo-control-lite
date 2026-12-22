from unittest import TestCase
import hashlib
import json
from sc import moment
from operator_view import release_evidence, timeline_events, source_health

STAMP='2025-01-15T04:20:00Z'
NOW=moment('2025-01-15T04:22:00Z')
PIN='a'*64

def report():
    return {'schema':1,'registry_valid':True,'generated_utc':STAMP,'recommendation':'NO-GO',
            'release_fingerprint':hashlib.sha256(json.dumps({'pack':PIN},sort_keys=True).encode()).hexdigest(),
            'components':{'pack':{'artifact':{'expected_sha256':PIN,'actual_sha256':PIN,'state':'candidate','check':'match'},
            'gates':{
                'test':{'state':'PASS','reason':'Dedicated','evidence':{'verified':True,'path':'qa/progress.md','line':12}},
                'later':{'state':'UNKNOWN','category':'coverage','reason':'Not run','evidence':{}},
                'wrong':{'state':'FAIL','category':'compatibility','reason':'Need exact version','evidence':{}}
            },'observations':{'stage_a':{'state':'PASS'}}}}}

class OperatorTest(TestCase):
    def test_release_counts_exclude_dev_observations(self):
        r=release_evidence(report(),NOW)
        self.assertEqual({'PASS':1,'FAIL':1,'BLOCKED':0,'UNKNOWN':1},r['counts'])
        self.assertEqual('FRESH',r['health'])
        self.assertEqual('wrong',r['top'][0]['gate'])
        self.assertEqual('match',r['pins'][0]['check'])
    def test_release_wrong_pin_and_unbacked_pass_fail_closed(self):
        raw=report(); raw['recommendation']='GO'
        raw['components']['pack']['artifact']['actual_sha256']='b'*64
        raw['components']['pack']['gates']['test']['evidence']['verified']=False
        r=release_evidence(raw,NOW)
        self.assertNotEqual('GO',r['decision'])
        self.assertEqual('mismatch',r['pins'][0]['check'])
        self.assertEqual(0,r['counts']['PASS'])
        raw['release_fingerprint']='f'*64
        self.assertFalse(release_evidence(raw,NOW)['fingerprint_match'])
    def test_stale_report_is_not_fresh_release_decision(self):
        r=release_evidence(report(),moment('2025-01-15T05:10:00Z'))
        self.assertEqual('STALE',r['health'])
        self.assertEqual('UNKNOWN',r['decision'])
    def test_material_receipts_after_checkpoint_use_ingest_not_event_time(self):
        def event(id,kind='task',data=None):
            return {'source':'verified','event_id':id,'project':'p','task':'a','kind':kind,'at':STAMP,
                    'basis':'REPORTED','data':data if data is not None else {'title':'x','status':'WAITING'}}
        rows=[event('new-late','blocker',{'id':'g','closed':True}),event('duplicate'),event('old')]
        current={'timeline':rows,'operator':{'checkpoint':{'at':STAMP},'new_ids':[['verified','new-late'],['verified','duplicate']]}}
        selected=timeline_events(current,'since','material',NOW)
        self.assertEqual(['new-late'],[e['event_id'] for e in selected])
    def test_health_distinguishes_report_and_agent_telemetry(self):
        s={'timeline':[{'project':'observed-agents','at':'2025-01-15T03:00:00Z','basis':'REPORTED'},
                       {'project':'p','at':STAMP,'basis':'REPORTED'}], 'local':{'captured_at':STAMP,'projects':{}},'sync':{'at':STAMP}}
        h={r['key']:r for r in source_health(s,release_evidence(report(),NOW),NOW)}
        self.assertEqual('FRESH',h['receipts']['health'])
        self.assertEqual('STALE',h['agents']['health'])
        self.assertEqual('UNKNOWN',h['provider']['health'])
        self.assertEqual('ESTIMATED',h['estimates']['basis'])
    def test_checkpoint_counts_late_events_without_touching_user_db(self):
        import tempfile
        from pathlib import Path
        from sc import open_db, sync
        from operator_view import checkpoint, add_operator
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            c=open_db(p/'fixture.sqlite')
            try:
                def receipt(id):
                    return dict(v=1,source='unit',event_id=id,at=STAMP,project='fake',task='test',
                                kind='milestone',basis='REPORTED',data={'message':id})
                f=p/'fixture.jsonl'
                f.write_text(json.dumps(receipt('old')),encoding='utf-8')
                self.assertEqual((1,0),sync(c,f))
                release=release_evidence(report(),NOW)
                mark=checkpoint(c,release)
                self.assertEqual(1,mark['rowid'])
                self.assertEqual(release['fingerprint'],mark['fingerprint'])
                f.write_text(json.dumps(receipt('late')),encoding='utf-8')
                self.assertEqual((1,0),sync(c,f))
                with patch('operator_view.load_release',return_value=release):
                    snapshot=add_operator({'timeline':[],'local':{}},c)
                self.assertEqual([['unit','late']],snapshot['operator']['new_ids'])
            finally:
                c.close()