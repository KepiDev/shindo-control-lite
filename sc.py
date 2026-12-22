"""Local deterministic Shindo receipt store. No APIs or agent execution."""
import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parent
RECEIPTS = ROOT/'inbox'/'receipts.jsonl'
STATUS = set('RUNNING WAITING BLOCKED DONE FAILED COMPLETED PLANNED UNKNOWN'.split())
BASIS = {'MEASURED','REPORTED','ESTIMATED','UNKNOWN'}
FIELDS = {
    'task': set('title status owner model pct progress_verified stage last next started_at dependencies result work_project work_task parent_task'.split()),
    'activity': {'metric','count','message','result'},
    'estimate': {'estimate_pct','reason'},
    'blocker': {'id','reason','owner','next','closed'},
    'inbox': {'id','reason','owner','next','closed','outcome','deferred'},
    'error': {'simple','technical','severity','component','next','excerpt','sanitized'},
    'error_resolution': {'error_source','error_event_id','reason'},
    'milestone': {'message','result','next'},
}
KEY = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}\Z')
EMAIL = re.compile(r'\b[^\s@]+@[^\s@]+\.[^\s@]+\b')
SECRET = re.compile(r'(?i)\b(?:bearer\s+|(?:token|secret|passwd|password|api[ _-]*key|authorization)\s*[:=]\s*(?:bearer\s+)?)[^\s,;]+|https?://\S+[?&](?:access_token|token|key|secret|auth)=\S+')
IP = re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}\b')
CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]')

class InputError(ValueError):
    pass

def moment(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)',value):
        raise ValueError('invalid timestamp')
    return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)

def now():
    return datetime.now(timezone.utc)

def iso(t):
    return t.astimezone(timezone.utc).isoformat(timespec='microseconds').replace('+00:00','Z')

def clean(text,limit=800):
    if not isinstance(text,str) or len(text)>limit:
        raise InputError('field must be short text')
    text=CONTROL.sub(' ',text)
    return IP.sub('[IP]',EMAIL.sub('[EMAIL]',SECRET.sub('[REDACTED]',text)))

def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out:
            raise InputError('duplicate JSON key')
        out[k]=v
    return out

def validate(r):
    if not isinstance(r,dict) or set(r)!=set('v source event_id at project task kind basis data'.split()) or type(r['v']) is not int or r['v']!=1:
        raise InputError('invalid v1 envelope')
    for k in ('source','event_id','project','task'):
        if not isinstance(r[k],str) or not KEY.fullmatch(r[k]):
            raise InputError('invalid structured ID')
    t=moment(r['at'])
    if t>now()+timedelta(minutes=5):
        raise InputError('future receipt')
    r['at']=iso(t)
    kind,basis,d=r['kind'],r['basis'],r['data']
    if not isinstance(kind,str) or kind not in FIELDS or not isinstance(basis,str) or basis not in BASIS or not isinstance(d,dict) or not set(d)<=FIELDS[kind]:
        raise InputError('unknown event kind, basis or payload field')
    required={'task':('title','status'),'activity':('metric','count','message'),'blocker':('id',),'inbox':('id',),
              'error':('simple',),'error_resolution':('error_source','error_event_id','reason'),'milestone':('message',),'estimate':('estimate_pct','reason')}
    if any(k not in d for k in required[kind]):
        raise InputError('missing event field')
    if {'work_project','work_task'} & d.keys():
        if kind!='task' or r['project']!='observed-agents' or 'work_project' not in d:
            raise InputError('agent work links require an observed-agent task and work_project')
        if any(not isinstance(d[k],str) or not KEY.fullmatch(d[k]) for k in ('work_project','work_task') if k in d):
            raise InputError('invalid agent work link ID')
        if d['work_project']=='observed-agents':
            raise InputError('agent work links must identify a product project')
    if 'parent_task' in d and (kind!='task' or r['project']=='observed-agents' or
          not isinstance(d['parent_task'],str) or not KEY.fullmatch(d['parent_task']) or d['parent_task']==r['task']):
        raise InputError('parent_task must be a different task in the same product project')
    if kind=='task' and (not isinstance(d['status'],str) or d['status'] not in STATUS):
        raise InputError('invalid task status')
    if kind in ('blocker','inbox'):
        if not isinstance(d['id'],str) or not KEY.fullmatch(d['id']):
            raise InputError('invalid blocker/inbox ID')
        if not d.get('closed') and any(k not in d for k in ('reason','owner','next')):
            raise InputError('open blocker/inbox needs reason, owner, next')
    if 'outcome' in d and (d.get('closed') is not True or d['outcome'] not in ('accepted','declined','withdrawn')):
        raise InputError('inbox outcome requires closed:true and supported outcome')
    if kind=='activity' and (type(d['count']) is not int or not 0<=d['count']<=1000000000 or not isinstance(d['metric'],str) or not KEY.fullmatch(d['metric'])):
        raise InputError('invalid activity metric')
    if kind=='estimate' and (basis!='ESTIMATED' or r['project']=='observed-agents' or
          type(d['estimate_pct']) is not int or not 0<=d['estimate_pct']<=100 or
          not isinstance(d['reason'],str) or not d['reason'].strip()):
        raise InputError('estimate requires only an estimated product percentage and its reason')
    if 'pct' in d and (type(d['pct']) is not int or not 0<=d['pct']<=100):
        raise InputError('invalid percentage')
    if 'pct' in d and (basis not in ('MEASURED','REPORTED') or d.get('progress_verified') is not True):
        d.pop('pct')
    if kind=='error_resolution' and (basis not in ('REPORTED','MEASURED') or
          any(not isinstance(d[k],str) or not KEY.fullmatch(d[k]) for k in ('error_source','error_event_id')) or
          not isinstance(d['reason'],str) or not d['reason'].strip() or
          (d['error_source'],d['error_event_id'])==(r['source'],r['event_id'])):
        raise InputError('resolution requires a verified different error ID and nonempty reason')
    if 'excerpt' in d and d.get('sanitized') is not True:
        raise InputError('raw errors are not accepted: sanitized:true required')
    if 'severity' in d and d['severity'] not in ('INFO','WARN','ERROR','CRITICAL'):
        raise InputError('invalid error severity')
    if 'started_at' in d:
        d['started_at']=iso(moment(d['started_at']))
    for k in d:
        if k in ('count','pct','estimate_pct'): continue
        if k in ('closed','sanitized','progress_verified','deferred'):
            if type(d[k]) is not bool: raise InputError('flag must be boolean')
        elif k=='dependencies':
            if not isinstance(d[k],list) or len(d[k])>12 or any(not isinstance(i,str) or not re.fullmatch(r'[a-z0-9_.-]{1,64}(?:/[a-z0-9_.-]{1,64})?',i) for i in d[k]):
                raise InputError('invalid dependency IDs')
        else:
            d[k]=clean(d[k])
    return r

def open_db(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(path,timeout=4)
    c.executescript('CREATE TABLE IF NOT EXISTS events(source TEXT, id TEXT, stamp TEXT, body TEXT, digest TEXT, PRIMARY KEY(source,id));'
                    'CREATE INDEX IF NOT EXISTS chron ON events(stamp,source,id);'
                    'CREATE TABLE IF NOT EXISTS local(key TEXT PRIMARY KEY, value TEXT);')
    return c

def sync(c,path):
    path=Path(path)
    try:
        if not path.is_file() or path.suffix.lower()!='.jsonl' or path.stat().st_size>4*1024*1024:
            raise InputError('expected .jsonl file up to 4 MiB')
        # Stable read; producers should rename temp files atomically.
        st=path.stat()
        lines=path.read_text(encoding='utf-8-sig').splitlines()
        end=path.stat()
        if (st.st_size,st.st_mtime_ns)!=(end.st_size,end.st_mtime_ns):
            raise InputError('receipt file changed during import; retry')
    except (OSError,UnicodeError):
        raise InputError('receipt file could not be read as UTF-8') from None
    added=duplicate=0
    with c:
        # Serialize check-then-insert across concurrent CLI/dashboard writers.
        c.execute('BEGIN IMMEDIATE')
        for i,line in enumerate(lines,1):
            if not line.strip(): continue
            try:
                if len(line)>8192: raise InputError('receipt too long')
                item=json.loads(line,object_pairs_hook=unique)
                digest=hashlib.sha256(json.dumps(item,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                r=validate(item)
                k=r['source'],r['event_id']
                prev=c.execute('SELECT digest FROM events WHERE source=? AND id=?',k).fetchone()
                if prev:
                    if prev[0]!=digest: raise InputError('source/event_id reused with different content')
                    duplicate+=1
                else:
                    c.execute('INSERT INTO events VALUES(?,?,?,?,?)',(*k,r['at'],json.dumps(r,ensure_ascii=False,sort_keys=True),digest))
                    added+=1
            except (ValueError,TypeError) as e:
                reason=str(e) if isinstance(e,InputError) else 'invalid JSON or values'
                raise InputError(f'line {i}: {reason}') from None
        meta={'at':iso(now()), 'input_mtime':iso(datetime.fromtimestamp(end.st_mtime,timezone.utc)),
              'input_size':end.st_size,'input_mtime_ns':end.st_mtime_ns,'path_key':hashlib.sha256(str(path.resolve()).encode()).hexdigest(),'name':clean(path.name,256),'added':added,'duplicate':duplicate}
        c.execute('INSERT OR REPLACE INTO local VALUES(?,?)',('sync',json.dumps(meta)))
    return added,duplicate

def config_local(c,key):
    r=c.execute('SELECT value FROM local WHERE key=?',(key,)).fetchone()
    return json.loads(r[0]) if r else None

def elapsed(t,stamp):
    return max(0,int((t-moment(stamp)).total_seconds())) if stamp else None

def model_errors(timeline):
    originals={(r['source'],r['event_id']):r for r in timeline if r['kind']=='error'}
    resolutions={}
    for r in timeline:
        if r['kind']!='error_resolution' or r['basis'] not in ('REPORTED','MEASURED'):
            continue
        d=r['data']
        key=(d['error_source'],d['error_event_id'])
        original=originals.get(key)
        if original and (original['project'],original['task'])==(r['project'],r['task']) and original['at']<=r['at']:
            resolutions[key]={k:r[k] for k in ('source','event_id','basis','at')}|{'reason':d['reason']}
    return [{**r,'state':'RESOLVED' if key in resolutions else 'OPEN','resolution':resolutions.get(key)}
            for key,r in reversed(originals.items())]


def model(c,t=None):
    t=t or now()
    timeline=[json.loads(r[0]) for r in c.execute('SELECT body FROM events ORDER BY stamp,source,id')]
    tasks,counts,blockers,inbox,first,origins,estimates={},{},{},{},{},{},{}
    for r in timeline:
        key=r['project'],r['task']
        d=r['data']
        if r['kind']=='estimate':
            estimates[key]={'pct':d['estimate_pct'],'reason':d['reason'],'at':r['at'],
                            'basis':'ESTIMATED','source':r['source']}
            continue
        if r['kind']=='error_resolution': continue
        first.setdefault(key,r['at'])
        if r['kind']=='task':
            tasks[key]={**d,'project':r['project'],'task':r['task'],'at':r['at'],'basis':r['basis'],'source':r['source']}
        elif r['kind']=='activity' and r['basis'] in ('MEASURED','REPORTED'):
            counter=counts.setdefault(key,{})
            counter[d['metric']]=counter.get(d['metric'],0)+d['count']
            task=tasks.get(key)
            if task is not None and r['at']>=task['at']:
                task['activity_at']=r['at']; task['activity_basis']=r['basis']
                task['activity_source']=r['source']; task['activity_last']=d['message']
        elif r['kind'] in ('blocker','inbox'):
            kk=(*key,d['id'])
            target=blockers if r['kind']=='blocker' else inbox
            origin=(r['kind'],*kk)
            if d.get('closed'):
                target.pop(kk,None)
                origins.pop(origin,None)
            else:
                origin_at=origins.setdefault(origin,r['at'])
                target[kk]={**d,'project':key[0],'task':key[1],'at':r['at'],'basis':r['basis'],'source':r['source'],
                            'since':origin_at,'wait_s':elapsed(t,origin_at)}
    for key,task in tasks.items():
        task['counters']=counts.get(key,{})
        if key in estimates: task['estimate']=estimates[key]
        task['freshness']='STALE' if elapsed(t,task['at'])>1800 else 'FRESH'
        task['duration_s']=elapsed(t,task.get('started_at'))
        if task.get('started_at') and task.get('status') in ('DONE','COMPLETED','FAILED'):
            task['duration_s']=elapsed(moment(task['at']),task['started_at'])
        task['first_receipt']=first[key]
    projects={}
    for receipt in timeline:
        key=receipt['project']
        item=projects.setdefault(key,{'id':key,'receipt_count':0,'task_count':0})
        item.update(at=receipt['at'],source=receipt['source'],basis=receipt['basis'])
        item['receipt_count']+=1
    for project,task in tasks:
        projects[project]['task_count']+=1
    return dict(projects=projects,tasks=sorted(tasks.values(),key=lambda x:(x['at'],x['project'],x['task']),reverse=True),
                blockers=sorted(blockers.values(),key=lambda x:(x['since'],x['task'])),
                inbox=sorted(inbox.values(),key=lambda x:(x['since'],x['task'])),
                errors=model_errors(timeline),timeline=list(reversed(timeline)),
                sync=config_local(c,'sync'),cursor=config_local(c,'cursor'))

def cli(argv=None):
    from views import render, filter_list, tui, read_snapshot, adapters
    from status_reports import publish_default
    p=argparse.ArgumentParser(description='Shindo Control Lite: local receipt monitor')
    p.add_argument('--db',type=Path,default=ROOT/'state'/'lite.sqlite')
    p.add_argument('--source',type=Path,default=RECEIPTS)
    p.add_argument('--json',action='store_true',help='show structured output')
    p.add_argument('--project',help='filter by project ID')
    p.add_argument('--search',default='',help='search displayed receipt fields')
    p.add_argument('--today',action='store_true',help='timeline/overview local day')
    p.add_argument('--away',action='store_true',help='timeline after saved cursor')
    p.add_argument('--detail',type=int,default=0,choices=(0,1,2),help='errors: plain, technical, sanitized excerpt')
    p.add_argument('--once',action='store_true',help='render a single dashboard frame')
    p.add_argument('command',nargs='?',choices='status ps top errors blockers inbox sync push logs brief resources projects mark reports'.split())
    p.add_argument('file',nargs='?',type=Path)
    a=p.parse_args(argv)
    if a.file and a.command not in ('sync','push'): p.error('receipt file only supported by sync/push')
    try:
        c=open_db(a.db)
        try:
            if a.command in ('sync','push'):
                print('Source is local; no Dot API. Imported %d, duplicates %d.' % sync(c,a.file or a.source))
                if a.db.resolve()==ROOT/'state'/'lite.sqlite':
                    publish_default(c,adapters())
                return 0
            if a.command=='mark':
                mark=iso(now())
                with c: c.execute('INSERT OR REPLACE INTO local VALUES(?,?)',('cursor',json.dumps(mark)))
                print('Saved away cursor:',mark)
                return 0
            if not a.json and (a.command=='top' or (not a.command and sys.stdout.isatty())) and not a.once:
                return tui(c,a)
            snap=read_snapshot(c,a)
            if a.command=='reports':
                result=snap.get('reports')
                if not result or result['status']!='OK':
                    print('Markdown reports are unavailable for this database.')
                    return 2
                print('Local Markdown: state/active-agents.md, state/projects-status.md')
                return 0
            mode=a.command or 'status'
            if a.json:
                for key in ('tasks','blockers','inbox','errors','timeline'):
                    snap[key]=filter_list(snap[key],a)
                if a.today:
                    snap['timeline']=[r for r in snap['timeline'] if moment(r['at']).astimezone().date()==now().astimezone().date()]
                if a.away:
                    snap['timeline']=[r for r in snap['timeline'] if snap['cursor'] and r['at']>snap['cursor']]
                print(json.dumps(snap,ensure_ascii=False,indent=2))
            else:
                print(render(snap,mode,a,ansi=a.once and sys.stdout.isatty()))
            return 0
        finally:
            c.close()
    except (InputError,OSError,sqlite3.Error) as e:
        print(f'Shindo Control: {e if isinstance(e,InputError) else "local storage unavailable"}',file=sys.stderr)
        return 2

if __name__=='__main__':
    sys.modules.setdefault('sc', sys.modules[__name__])
    if not sys.stdout.isatty() and hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(cli())
