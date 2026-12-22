"""Read-only local adapters and low-cost keyboard console views."""
import hashlib
import json
import os
import re
import select
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime, timezone

from sc import (ROOT, InputError, clean, iso, model, moment, now, sync, config_local)
DOCS=('plan.md','progress.md','spec.md','AGENTS.md')
TABS=('status','ps','blockers','inbox','errors','logs','resources','projects')
LABELS=('Overview','Processes','Blockers','Inbox','Errors','Timeline','Resources','Projects')
DONE={'DONE','COMPLETED','FAILED'}
OAMBER='\x1b[38;5;214m'; BG='\x1b[48;5;232m'; RESET='\x1b[0m'
CACHE={}

def allowed_file(root, rel, cap):
    p=root.joinpath(*rel.split('/'))
    try:
        if p.resolve()!=p or not p.is_file() or p.stat().st_size>cap: return None
        return p
    except OSError:
        return None

def repos():
    # Only the checkout itself is scanned by default. Users may explicitly opt in
    # to additional repos via a local JSON map; no drive or home-folder scanning.
    result={'shindo-control-lite':ROOT}
    try:
        extra=json.loads(os.environ.get('SHINDO_PROJECTS','{}'))
        if isinstance(extra,dict):
            for ident,path in extra.items():
                if isinstance(ident,str) and re.fullmatch(r'[a-z0-9][a-z0-9_.-]{0,63}',ident) and isinstance(path,str):
                    p=Path(path).expanduser()
                    if p.is_absolute() and p.resolve()==p and p.is_dir():
                        result[ident]=p
    except (ValueError,OSError,RuntimeError): pass
    return result


def git(root):
    data={'basis':'MEASURED','branch':None,'commit':None,'dirty':None,'changes':None}
    if not (root/'.git').exists(): return data
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_OPTIONAL_LOCKS='0',GIT_TERMINAL_PROMPT='0')
    def run(*cmd):
        return subprocess.check_output(
            ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(root),*cmd],
            env=env,stderr=subprocess.DEVNULL,timeout=3,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)
        ).decode('utf-8','replace').strip()
    try:
        ident=run('rev-parse','--verify','HEAD')
        branch=run('rev-parse','--abbrev-ref','HEAD')
        status=run('status','--porcelain=v1','--untracked-files=normal','--ignore-submodules=all').splitlines()
        data.update(commit=ident if re.fullmatch(r'[a-f0-9]{40,64}',ident) else None,
                    branch=clean(branch,120) if re.fullmatch(r'[a-zA-Z0-9._/-]{1,120}',branch) else None,
                    dirty=bool(status),changes=len(status),
                    documented_changes=[d for d in DOCS if any(s[3:]==d for s in status)])
    except (OSError,ValueError,subprocess.SubprocessError): pass
    return data

def adapters(force=False):
    age=time.monotonic() - CACHE.get('at',-1e9)
    if not force and age<15: return CACHE['snapshot']
    out={'projects':{},'release':None,'captured_at':iso(now())}
    for ident,root in repos().items():
        if not root.is_dir() or root.resolve()!=root: continue
        docs=[]
        for name in DOCS:
            if p:=allowed_file(root,name,4*1024*1024):
                try:
                    with p.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
                    docs.append({'name':name,'sha256':digest,'mtime':iso(datetime.fromtimestamp(p.stat().st_mtime,timezone.utc))})
                except OSError: pass
        out['projects'][ident]={'git':git(root),'docs':docs}
        if ident==os.environ.get('SHINDO_RELEASE_PROJECT') and (p:=allowed_file(root,'release-control/out/report.json',2*1024*1024)):
            try:
                entry=json.loads(p.read_bytes())
                stamp=moment(entry['generated_utc'])
                state=entry['recommendation']
                if state not in ('GO','NO-GO'): state='UNKNOWN'
                if entry.get('schema')==1:
                    fresh=0 <= (now()-stamp).total_seconds() <= 660
                    out['release']={'status':state,'at':iso(stamp),'freshness':'FRESH' if fresh else 'STALE',
                                    'basis':'REPORTED','source':'release-control/out/report.json',
                                    'has_qa_metrics':isinstance(entry.get('metrics'),dict)}
            except (OSError,ValueError,KeyError,TypeError): pass
    CACHE.update(at=time.monotonic(),snapshot=out)
    return out

def read_snapshot(c,a,force=False):
    ingest='Source missing. Feed is local, not live Dot.'
    if a.source.is_file():
        try:
            st=a.source.stat()
            cached=config_local(c,'sync')
            key=str(a.source.resolve())
            gate=(key,st.st_size,st.st_mtime_ns)
            if (not cached or cached.get('input_mtime_ns')!=st.st_mtime_ns or cached.get('input_size')!=st.st_size
                    or cached.get('path_key')!=hashlib.sha256(key.encode()).hexdigest() or CACHE.get('feed') not in (None,gate)):
                inserted,dupes=sync(c,a.source)
                ingest=f'Local file refreshed: +{inserted} ({dupes} duplicate receipts).'
            else: ingest='Local receipt file unchanged.'
            CACHE['feed']=gate
        except (InputError,OSError,sqlite3.Error) as exc:
            ingest=f'Local sync blocked: {exc if isinstance(exc,InputError) else "I/O issue"}; previous state preserved.'
    m=model(c)
    local=adapters(force)
    from status_reports import publish_default
    m.update(local=local,ingest=ingest,reports=publish_default(c,local),
             resource_limits={'provider':'UNKNOWN','context_window':'UNKNOWN','quota':'UNKNOWN','basis':'UNKNOWN'},
             state_at=iso(now()))
    return m

def filter_list(items,a):
    out=[]
    for row in items:
        if a.project and row.get('project')!=a.project: continue
        if a.search and a.search.casefold() not in json.dumps(row,ensure_ascii=False).casefold(): continue
        out.append(row)
    return out

def age(secs):
    if secs is None: return '?'
    if secs<60: return f'{secs}s'
    if secs<3600: return f'{secs//60}m'
    return f'{secs//3600}h{secs%3600//60:02}m'

def show(value):
    return str(value) if value not in (None,'',[]) else 'UNKNOWN'

def render(snap,mode,a,ansi=False,selected=-1,interactive=False):
    mode={'top':'status','brief':'status'}.get(mode,mode)
    tasks=filter_list(snap['tasks'],a); blockers=filter_list(snap['blockers'],a)
    inbox=filter_list(snap['inbox'],a); errors=filter_list(snap['errors'],a); timeline=filter_list(snap['timeline'],a)
    local=snap['local']; width=max(44,shutil.get_terminal_size((110,30)).columns-1)
    if a.today:
        timeline=[r for r in timeline if moment(r['at']).astimezone().date()==now().astimezone().date()]
    if a.away:
        timeline=[r for r in timeline if snap['cursor'] and r['at']>snap['cursor']]
    title=LABELS[TABS.index(mode)] if mode in TABS else mode
    lines=[f'SHINDO CONTROL LITE   /   {title.upper()}',
           '1 Home  2 Processes  3 Blocks  4 Inbox  5 Errors  6 Time  7 AI  8 Projects']
    if interactive: lines.append('↑↓ select  / filter  d depth  t today  a away  m mark  r refresh  q quit')
    if a.project or a.search: lines.append(f'Filter: {show(a.project)} / {a.search}')
    lines.append('─'*min(width,100))
    active=[r for r in tasks if r['status'] not in DONE]
    reserve=17 if mode in ('ps','errors','inbox','blockers') else 13
    display_limit=max(3,min(20,shutil.get_terminal_size((110,30)).lines-reserve)) if interactive else 50
    def taskrow(r):
        pct=f"{r['pct']}%" if r.get('pct') is not None else 'pct UNKNOWN'
        return f"{r['status']:<9} [{r['basis']}/{r['freshness']}] {pct} · {r['project']}/{r['task']} · {r['title']}"
    def issuetext(r):
        return f"{r['project']}/{r['task']} · {r['owner']} · wait {age(r['wait_s'])} · {r['reason']}"
    def rows(items,line):
        if not items: lines.append('— None'); return
        start=max(0,selected-display_limit+1)
        for i,r in enumerate(items[start:start+display_limit],start):
            lines.append(('> ' if i==selected else '  ')+line(r))
    if mode=='status':
        today=now().astimezone().date()
        completed=sum(r['status'] in {'COMPLETED','DONE'} and moment(r['at']).astimezone().date()==today for r in tasks)
        critical=sum(r['data'].get('severity')=='CRITICAL' and r.get('state')!='RESOLVED' for r in errors)
        lines.append(f'{len(active)} active · {completed} completed today · {len(blockers)} blockers · {len(inbox)} operator decisions · {critical} open critical error records')
        if local['release']:
            ret=local['release']; lines.append(f"Release Control: {ret['status']} [{ret['freshness']}]")
        lines.append(snap['ingest'])
        if inbox:
            lines.append('YOUR NEXT ACTION: '+issuetext(inbox[0]))
        if blockers:
            lines.append('TOP BLOCKER: '+issuetext(blockers[0]))
        lines.append('ACTIVE'); rows(active,taskrow)
        summary={}
        for r in tasks:
            p=summary.setdefault(r['project'],[0,0]); p[0]+=1; p[1]+=r['status'] in {'DONE','COMPLETED'}
        if summary: lines.append('PROJECTS (recorded task completion, not scope %): ' + ' · '.join(f'{k} {v[1]}/{v[0]}' for k,v in summary.items()))
        if timeline and not interactive:
            lines.append('LATEST: ' + eventline(timeline[0]))
    elif mode=='ps':
        rows(tasks,taskrow)
        if tasks:
            i=selected if 0<=selected<len(tasks) else 0; r=tasks[i]
            lines.extend(('',f"DETAILS / {r['project']}/{r['task']} · {show(r.get('owner'))} · model {show(r.get('model'))}",
                          f"Stage: {show(r.get('stage'))}  |  Age / duration: {r['at']} / {age(r.get('duration_s'))}",
                          f"Last: {show(r.get('activity_last') or r.get('last'))}",f"Next: {show(r.get('next'))}",
                          'Blocker: '+show(next((b['reason'] for b in blockers if (b['project'],b['task'])==(r['project'],r['task'])),None)),
                          'Dependencies: '+show(', '.join(r.get('dependencies',[]))), 'Counts from receipts: '+show(r.get('counters') or None),
                          f"Source: {r['source']} [{r['basis']}/{r['freshness']}]",
                          f"Result: {show(r.get('result'))}"))
    elif mode in ('blockers','inbox'):
        entries=blockers if mode=='blockers' else inbox
        rows(entries,issuetext)
        if entries:
            r=entries[selected] if 0<=selected<len(entries) else entries[0]
            lines.extend(('',f"DETAILS / {r['project']}/{r['task']}",
                          f"Reason: {r['reason']}",f"Next: {r['next']}",
                          f"Owner: {r['owner']} · Since: {r['since']} · {r['basis']}"))
    elif mode=='errors':
        rows(errors,lambda r:f"{r.get('state','OPEN')} {r['data'].get('severity','UNKNOWN')} {r['project']}/{r['task']} · {r['data']['simple']}")
        if errors:
            r=errors[selected] if 0<=selected<len(errors) else errors[0]
            d=r['data']; lines.extend((f"Component: {show(d.get('component'))} · {r['at']} · {r['source']} [{r['basis']}]",
                                      f"{'Historical next' if r.get('state')=='RESOLVED' else 'Next'}: {show(d.get('next'))}"))
            if r.get('resolution'):
                x=r['resolution']
                lines.append(f"Resolved: {x['reason']} · {x['at']} · {x['source']} [{x['basis']}]")
            if a.detail>=1: lines.append('Technical: '+show(d.get('technical')))
            if a.detail>=2: lines.append('Original sanitized excerpt: '+show(d.get('excerpt')))
    elif mode=='logs':
        lines.append('AWAY: '+show(snap['cursor']) if a.away else ('TODAY' if a.today else 'RECEIPT HISTORY'))
        rows(timeline,eventline)
        if timeline:
            r=timeline[selected] if 0<=selected<len(timeline) else timeline[0]
            lines.extend(('',f"EVENT / {r['project']}/{r['task']} · {r['at']}",
                          f"Source: {r['source']} [{r['basis']}]",
                          f"Change: {event_change(r)}",
                          f"Next: {show(r['data'].get('next'))}",
                          f"Result: {show(r['data'].get('result'))}"))
    elif mode=='resources':
        lines.extend(('Provider usage: UNKNOWN','Context: UNKNOWN','Available quota/reset: UNKNOWN',
                      'No AI API calls; Git and local receipt adapters only.',snap['ingest']))
        if snap['sync']:
            lines.append('Last completed import: '+snap['sync']['at']+' · '+snap['sync']['name'])
    elif mode=='projects':
        for name,proj in local['projects'].items():
            if a.project and a.project!=name: continue
            g=proj['git']; lines.append(f"{name} · {show(g['branch'])} @ {show(g['commit'])} · dirty={show(g['dirty'])} · {show(g['changes'])} changes")
            for doc in proj['docs']:
                lines.append(f"  {doc['name']:<14} SHA {doc['sha256'][:16]}… · {doc['mtime']}")
            if g.get('documented_changes'): lines.append('  Tracked docs changed: '+', '.join(g['documented_changes']))
        if local['release']:
            r=local['release']; lines.append(f"  Release Control: {r['status']} [{r['basis']}/{r['freshness']}] @ {r['at']}")
    if interactive:
        import textwrap
        lines=[piece for line in lines for piece in (
            textwrap.wrap(line,width,subsequent_indent='  ',break_long_words=True,break_on_hyphens=False)
            if line.startswith(('Reason:', 'Next:', 'YOUR NEXT ACTION:', 'TOP BLOCKER:', 'Technical:', 'Original sanitized')) else [line[:width]]
        )]
    if ansi:
        return BG+OAMBER+'\n'.join(lines)+RESET
    return '\n'.join(lines)

def event_change(r):
    d=r['data']
    if r['kind']=='error_resolution': return 'Error resolution receipt: '+d['reason']
    if r['kind']=='estimate': return f"Estimate {d['estimate_pct']}%: {d['reason']}"
    if d.get('closed'): return 'Closed ' + r['kind'] + ' ' + d['id']
    return show(d.get('last') or d.get('message') or d.get('reason') or d.get('simple') or d.get('title'))

def eventline(r):
    d=r['data']
    step=' → '+d['next'] if d.get('next') else ''
    return f"{r['at'][:16].replace('T',' ')}Z {r['project']}/{r['task']} [{r['basis']}] {r['kind']}: {event_change(r)}{step}"


class Keys:
    def __enter__(self):
        if os.name=='nt':
            import msvcrt
            self.win=msvcrt
            from ctypes import windll,c_uint,byref
            self.kernel=windll.kernel32
            self.handle=self.kernel.GetStdHandle(-11)
            mode=c_uint()
            self.oldmode=mode.value if self.kernel.GetConsoleMode(self.handle,byref(mode)) else None
            self.oldmode=mode.value if self.oldmode is not None else self.oldmode
            if self.oldmode is not None: self.kernel.SetConsoleMode(self.handle,self.oldmode|4)
        else:
            import termios,tty
            self.term=termios
            self.fd=sys.stdin.fileno()
            self.cfg=termios.tcgetattr(self.fd); tty.setcbreak(self.fd)
        return self
    def __exit__(self,kind,value,tb):
        if os.name=='nt':
            if self.oldmode is not None: self.kernel.SetConsoleMode(self.handle,self.oldmode)
        else: self.term.tcsetattr(self.fd,self.term.TCSADRAIN,self.cfg)
    def get(self):
        if os.name=='nt':
            if not self.win.kbhit(): time.sleep(.15); return ''
            key=self.win.getwch()
            if key in ('\x00','\xe0'): return {'H':'UP','P':'DOWN'}.get(self.win.getwch(),'')
            return key
        if not select.select([sys.stdin],[],[],.15)[0]: return ''
        data=os.read(self.fd,32).decode('utf-8',errors='replace')
        return {'\x1b[A':'UP','\x1b[B':'DOWN'}.get(data,data)

def tui(c,a):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print(render(read_snapshot(c,a),'status',a)); return 0
    tab=0; row=0; tick=0; searching=False; snap=None
    try:
        with Keys() as keys:
            while True:
                if time.monotonic()>tick:
                    snap=read_snapshot(c,a)
                    text=render(snap,TABS[tab],a,ansi=True,selected=row,interactive=True)
                    if searching: text+='\nSearch > '+a.search
                    print('\x1b[H\x1b[2J'+text,flush=True)
                    tick=time.monotonic()+3
                key=keys.get()
                if not key: continue
                if searching:
                    if key in ('\r','\n','\x1b'): searching=False
                    elif key in ('\x7f','\b'): a.search=a.search[:-1]
                    elif key.isprintable(): a.search=(a.search+key)[:80]
                elif key in ('q','Q','\x1b'): break
                elif len(key)==1 and key in '12345678': tab=int(key)-1; row=0
                elif key=='UP': row=max(0,row-1)
                elif key=='DOWN':
                    groups={1:'tasks',2:'blockers',3:'inbox',4:'errors',5:'timeline',0:'tasks'}
                    size=len(filter_list(snap[groups[tab]],a)) if tab in groups else 1
                    row=min(max(0,size-1),row+1)
                elif key=='/': searching=True; a.search=''; row=0
                elif key in ('d','\r','\n'): a.detail=(a.detail+1)%3
                elif key=='t': a.today=not a.today; row=0
                elif key=='a': a.away=not a.away; row=0
                elif key=='r': adapters(True)
                elif key=='m':
                    with c: c.execute('INSERT OR REPLACE INTO local VALUES(?,?)',('cursor',json.dumps(iso(now()))))
                tick=0
    except KeyboardInterrupt: pass
    finally: print(RESET,end='',flush=True)
    return 0
