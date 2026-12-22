"""Read-only Release Control reader and local operator checkpoint for the HTML UI."""
import hashlib
import json
import os
import re
from pathlib import Path
from datetime import datetime, timezone

from sc import clean, config_local, iso, moment, now

SOURCE = 'configured release-control report'
STATES = ('PASS','FAIL','BLOCKED','UNKNOWN')
PREFERRED = []
GATE = re.compile(r'[a-z][a-z0-9_]{0,40}\Z')
HASH = re.compile(r'[a-fA-F0-9]{64}\Z')
PATH = re.compile(r'[a-zA-Z0-9_./-]{1,140}\Z')
ESTIMATES_AT=None

def obj(value):
    return value if isinstance(value,dict) else {}

def safe(value,length=160):
    return clean(value)[:length] if isinstance(value,str) and len(value)<=800 else ''

def sha(value):
    return value.lower() if isinstance(value,str) and HASH.fullmatch(value) else None

def checked_time(t):
    try: return iso(moment(t))
    except (ValueError,TypeError): return None

def channel_age(t,stamp,limit):
    at=checked_time(stamp)
    if not at: return None,'UNKNOWN'
    delta=int((t-moment(at)).total_seconds())
    if delta< -60: return None,'UNKNOWN'
    return max(0,delta),'FRESH' if delta<=limit else 'STALE'

def release_evidence(raw, t=None):
    raw=obj(raw); t=t or now()
    stamp=checked_time(raw.get('generated_utc'))
    age,health=channel_age(t,stamp,660)
    if type(raw.get('schema')) is not int or raw['schema']!=1 or raw.get('registry_valid') is not True:
        health='UNKNOWN'
    counts=dict.fromkeys(STATES,0)
    all_gates=[]; pins=[]
    for component,row in obj(raw.get('components')).items():
        if not isinstance(component,str) or not GATE.fullmatch(component): continue
        row=obj(row)
        a=obj(row.get('artifact'))
        if a:
            pin,actual=sha(a.get('expected_sha256')),sha(a.get('actual_sha256'))
            check=('match' if pin and actual and pin==actual and a.get('check')=='match' else
                   'mismatch' if pin and actual and pin!=actual or a.get('check')=='mismatch' else 'unknown')
            pins.append(dict(component=component,expected=pin,actual=actual,check=check,
                             stage=a.get('state') if a.get('state') in ('candidate','verified') else None,
                             version=safe(a.get('version'),55)))
        for gate,value in obj(row.get('gates')).items():
            if not isinstance(gate,str) or not GATE.fullmatch(gate): continue
            value=obj(value)
            state=value.get('state')
            state=state if state in STATES else 'UNKNOWN'
            ve=obj(value.get('evidence'))
            confirmed=ve.get('verified') is True
            path=ve.get('path')
            if not (isinstance(path,str) and PATH.fullmatch(path) and not path.startswith('/') and '..' not in path.split('/')
                    and path.lower().endswith(('.md','.json'))):
                path=None
            line=ve.get('line')
            line=line if type(line) is int and line>0 else None
            reason=safe(value.get('reason'),135)
            if state=='PASS' and not (confirmed and path and line):
                state='UNKNOWN'; reason='Нет закреплённой строки подтверждения.'
            counts[state]+=1
            all_gates.append(dict(component=component,gate=gate,state=state,reason=reason,
                    evidence={'path':path,'line':line,'at':checked_time(ve.get('timestamp_utc')),'verified':confirmed}))
    fingerprint=sha(raw.get('release_fingerprint'))
    expected={a['component']:a['expected'] for a in pins}
    expected_fp=hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest() if expected and all(expected.values()) else None
    fp_match=None if not fingerprint or not expected_fp else fingerprint==expected_fp
    advertised=raw.get('recommendation') if raw.get('recommendation') in ('GO','NO-GO') else 'UNKNOWN'
    issue=any(a['check']!='match' for a in pins) or fp_match is not True
    decision=advertised if health=='FRESH' else 'UNKNOWN'
    if decision=='GO' and (issue or not all_gates or any(counts[k] for k in STATES if k!='PASS')):
        decision='UNKNOWN'
    ranks={'FAIL':0,'BLOCKED':1,'UNKNOWN':2,'PASS':3}
    top=sorted(all_gates,key=lambda x:(ranks[x['state']], PREFERRED.index((x['component'],x['gate']))
           if (x['component'],x['gate']) in PREFERRED else len(PREFERRED),x['component'],x['gate']))[:6]
    return dict(decision=decision,advertised=advertised,health=health,age_s=age,at=stamp,source=SOURCE,
                fingerprint=fingerprint,fingerprint_match=fp_match,pins=pins,counts=counts,top=top,
                metrics_present=isinstance(raw.get('metrics'),dict))

def load_release():
    # The only QA source read by this panel. Never follow links to evidence or read raw logs.
    configured=os.environ.get('SHINDO_RELEASE_REPORT')
    p=Path(configured).expanduser() if configured else None
    try:
        if p is not None and p.resolve()==p and p.is_file() and p.stat().st_size<=1024*1024:
            report=release_evidence(json.loads(p.read_bytes()))
            return report
    except (OSError,ValueError,TypeError): pass
    return release_evidence({})

def checkpoint(c,release):
    rowid=c.execute('SELECT COALESCE(MAX(rowid),0) FROM events').fetchone()[0]
    note={'at':iso(now()),'rowid':rowid,
          'fingerprint':release.get('fingerprint') if release.get('health')=='FRESH' else None,
          'release_at':release.get('at') if release.get('health')=='FRESH' else None}
    with c:
        c.execute('INSERT OR REPLACE INTO local VALUES(?,?)',('html_checkpoint',json.dumps(note)))
    return note

def add_operator(s,c):
    release=load_release()
    note=config_local(c,'html_checkpoint')
    ids=[]
    if isinstance(note,dict) and type(note.get('rowid')) is int:
        ids=[list(r) for r in c.execute('SELECT source,id FROM events WHERE rowid>?',(note['rowid'],))]
    s['operator']={'release':release,'checkpoint':note,'new_ids':ids,'channels':source_health(s,release)}
    return s

def timeline_events(s,window='all',scope='material',t=None):
    t=t or now()
    data=s.get('timeline',[])
    info=obj(s.get('operator'))
    if scope=='material':
        filtered=[]; seen={}
        for r in reversed(data):
            d=obj(r.get('data'))
            kind=r.get('kind')
            if kind not in ('task','blocker','inbox','milestone','error','error_resolution','activity','estimate'): continue
            if kind=='activity' and (type(d.get('count')) is not int or d['count']<=0 or r.get('basis') not in ('MEASURED','REPORTED')):
                continue
            if kind in ('task','blocker','inbox','estimate'):
                k=(r.get('project'),r.get('task'),kind,d.get('id'))
                payload={a:b for a,b in d.items() if a not in ('started_at',)}
                signature=json.dumps(payload,sort_keys=True,ensure_ascii=False)
                if seen.get(k)==signature: continue
                seen[k]=signature
            filtered.append(r)
        data=list(reversed(filtered))
    if window=='today':
        local_day=t.astimezone().date()
        data=[r for r in data if checked_time(r.get('at')) and moment(r['at']).astimezone().date()==local_day]
    elif window=='since' and info.get('checkpoint'):
        ids={tuple(a) for a in info.get('new_ids',[])}
        data=[r for r in data if (r.get('source'),r.get('event_id')) in ids]
    return data

def source_health(s,release,t=None):
    t=t or now()
    product=[r.get('at') for r in s.get('timeline',[]) if r.get('project') not in ('observed-agents','shindo-control-lite')
             and r.get('basis') in ('REPORTED','MEASURED')]
    agent=[r.get('at') for r in s.get('timeline',[]) if r.get('project')=='observed-agents' and r.get('basis')=='REPORTED']
    product=max((checked_time(i) for i in product if checked_time(i)),default=None)
    agent=max((checked_time(i) for i in agent if checked_time(i)),default=None)
    local=obj(s.get('local'))
    git_available=any(obj(v.get('git')).get('commit') for v in obj(local.get('projects')).values())
    rows=[]
    def add(key,name,basis,stamp,limit,need,actual=None):
        age,health=channel_age(t,stamp,limit)
        rows.append(dict(key=key,name=name,basis=basis,at=checked_time(stamp),age_s=age,health=actual or health,need=need))
    add('receipts','Отчёты о задачах','REPORTED',product,1800,
        'Нужна новая квитанция при изменении этапа, блокировки или следующего действия.')
    add('agents','Наблюдавшиеся агенты','REPORTED',agent,1800,
        'Обновить список из подтверждённого наблюдения; это не живой мониторинг.')
    estimate_at=max((r['at'] for r in s.get('timeline',[]) if r.get('kind')=='estimate'
                     and r.get('basis')=='ESTIMATED' and checked_time(r.get('at'))),default=ESTIMATES_AT)
    add('estimates','Оценки готовности','ESTIMATED',estimate_at,3600,
        'Пересмотреть оценку после проверяемого результата; не использовать как замер.')
    add('git','Локальный Git','MEASURED',local.get('captured_at') if git_available else None,120,
        'Если канал отстал, проверьте доступ к разрешённым локальным рабочим копиям.')
    add('release','Release Control','REPORTED',release.get('at'),660,
        'Если отчёт устарел, обновите локальный Release Control и закрепите подтверждения.',release.get('health'))
    add('performance','Performance metrics','MEASURED',None,0,
        'Нужен фактический отчёт нагрузочного теста, не dev bootstrap.',
        'REPORTED' if release.get('metrics_present') else 'UNKNOWN')
    add('qa_processes','Активные процессы QA','UNKNOWN',None,0,
        'Текущие QA-процессы не проверены: потребуется подтверждённое соответствие PID и рабочего каталога. Не выводим чужие процессы.')
    add('provider','Квота / контекст AI','UNKNOWN',None,0,
        'Проверять в самом провайдере. Панель не может подтвердить лимит.')
    return rows
