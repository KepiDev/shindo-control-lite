"""Deterministic local Markdown projections of validated receipt history."""
import os
import sqlite3
import tempfile
from pathlib import Path
from sc import ROOT, model, now

FILES=('active-agents.md','projects-status.md')

def esc(v):
    value=str(v or 'UNKNOWN').replace('\n',' ').replace('\r',' ')
    value=value.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
    return ''.join(('\\' if c in '\\`*_[]!|' else '')+c for c in value)[:240]

def known_at(t):
    return str(t or 'UNKNOWN')[:26].split('.')[0]+('Z' if t and '.' in t else '')

def row(t):
    result=f"- **{esc(t.get('title') or t.get('task'))}** · {esc(t.get('status'))} · {esc(t.get('freshness'))} · {esc(t.get('basis'))} · {known_at(t.get('at'))} UTC · источник `{esc(t.get('source'))}`"
    if t.get('owner'):
        result+=' · '+esc(t['owner'])
    if t.get('stage') or t.get('next'):
        result+='\n  '+((f"Этап: {esc(t['stage'])}. " if t.get('stage') else '')+(f"Далее: {esc(t['next'])}" if t.get('next') else '')).rstrip()
    return result

def render_agents(s):
    agents=[t for t in s.get('tasks',[]) if t['project']=='observed-agents']
    verified=lambda t:t.get('basis') in ('MEASURED','REPORTED')
    groups=[
        ('Активны · RUNNING',[t for t in agents if t['status']=='RUNNING' and t['freshness']=='FRESH' and verified(t)]),
        ('Ожидание · WAITING / BLOCKED',[t for t in agents if t['status'] in ('WAITING','BLOCKED') and t['freshness']=='FRESH' and verified(t)]),
        ('Завершены · COMPLETED / DONE',[t for t in agents if t['status'] in ('COMPLETED','DONE') and verified(t)]),
        ('Устарело · не считаются активными',[t for t in agents if t['status'] in ('RUNNING','WAITING','BLOCKED') and (t['freshness']!='FRESH' or not verified(t))]),
        ('Другие статусы',[t for t in agents if t['status'] not in ('RUNNING','WAITING','BLOCKED','COMPLETED','DONE') or t['status'] in ('COMPLETED','DONE') and not verified(t)]),
    ]
    stamp=max((t['at'] for t in agents),default=None)
    parts=['# Наблюдавшиеся агенты',
        'Источник: подтверждённые локальные JSONL/SQLite-квитанции. Это не полный список агентов и не live-статус провайдера.',
        f'Последняя квитанция агента: {known_at(stamp)} UTC. После 30 минут RUNNING/WAITING не считаются текущим состоянием.',
        'Живые квоты, API провайдера и не наблюдавшиеся агенты: **UNKNOWN**.']
    for label,rows in groups:
        parts.append('## '+label)
        parts.append('\n'.join(row(t) for t in rows) or '— Нет записей.')
    return '\n\n'.join(parts)+'\n'

def render_projects(s,local):
    approved=local.get('projects',{}) if local else {}
    registry={k:v for k,v in s.get('projects',{}).items() if k!='observed-agents'}
    tasks=s.get('tasks',[])
    labels={'RUNNING':'в работе','WAITING':'в ожидании','BLOCKED':'заблокированы','COMPLETED':'завершены',
            'DONE':'завершены','PLANNED':'не начаты','FAILED':'ошибка','UNKNOWN':'неизвестно'}
    parts=['# Проекты и задачи',
           'Новые IDs обнаруживаются по валидным квитанциям. Без разрешённого локального корня Git и документы не читаются.']
    for ident in sorted(set(registry)|set(approved)):
        item=registry.get(ident,{})
        rows=[t for t in tasks if t['project']==ident]
        parts.append('## '+esc(ident))
        parts.append(f"Квитанции: {item.get('receipt_count',0)}, задач: {len(rows)} · последнее изменение: {known_at(item.get('at'))} UTC · {esc(item.get('source'))}")
        counts={}
        for t in rows:
            group=labels.get(t['status'],'неизвестно')
            if t['freshness']!='FRESH' and t['status'] in ('RUNNING','WAITING','BLOCKED'):
                group='устарело'
            counts[group]=counts.get(group,0)+1
        if counts:
            parts.append(' · '.join(f'{name}: {n}' for name,n in sorted(counts.items())))
        git=approved.get(ident,{}).get('git',{})
        if git.get('commit'):
            parts.append(f"Git: `{esc(git.get('branch'))} @ {esc(git['commit'])}` · {'dirty' if git.get('dirty') else 'clean'}")
        else: parts.append('Git и локальный корень: UNKNOWN либо не разрешены.')
        for d in approved.get(ident,{}).get('docs',[]):
            parts.append(f"- `{esc(d['name'])}` · SHA-256 `{esc(d['sha256'])}` · {known_at(d.get('mtime'))} UTC")
        if rows:
            parts.append('\n'.join(row(t) for t in rows))
    return '\n\n'.join(parts)+'\n'

def overwrite(path, text):
    content=text.encode('utf-8')
    try:
        if path.read_bytes()==content:
            return False
    except FileNotFoundError: pass
    with tempfile.NamedTemporaryFile(mode='wb',dir=path.parent,delete=False) as handle:
        scratch=Path(handle.name)
        handle.write(content)
    try: os.replace(scratch,path)
    finally: scratch.unlink(missing_ok=True)
    return True

def publish(c, target, local=None, t=None):
    target=Path(target)
    target.mkdir(parents=True,exist_ok=True)
    changed=[]
    with c:
        # Project from the current committed DB while serializing other report writers/imports.
        c.execute('BEGIN IMMEDIATE')
        s=model(c,t or now())
        for name,value in zip(FILES,(render_agents(s),render_projects(s,local or {})),strict=True):
            path=target/name
            if path.resolve()!=path:
                raise OSError('redirected report path')
            if overwrite(path,value):
                changed.append(name)
    return changed

def publish_default(c, local):
    target=ROOT/'state'
    filename=c.execute('PRAGMA database_list').fetchone()[2]
    if not filename or Path(filename).resolve()!=target/'lite.sqlite' or target.resolve()!=target:
        return None
    try:
        return {'files':list(FILES),'changed':publish(c,target,local),'status':'OK'}
    except (OSError, sqlite3.Error):
        return {'files':list(FILES),'changed':[],'status':'UNAVAILABLE'}