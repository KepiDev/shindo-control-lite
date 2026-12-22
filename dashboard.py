"""Self-contained local operator dashboard. No remote assets, scripts or providers."""
import argparse
import base64
import hashlib
import html
import os
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit, urlencode

from sc import ROOT, RECEIPTS, InputError, open_db, moment, now
from views import read_snapshot, event_change
from operator_view import add_operator, checkpoint, timeline_events
from shell import shell_html, shell_handler
from local_sync import ActiveSnapshot, local_signature

ESTIMATES = {}
ESTIMATE_LABEL = 'Estimated; not measured.'
ROADMAP = {}
DONES = {'DONE','COMPLETED'}
STATUSES = {'RUNNING':'В работе','WAITING':'Ожидание','BLOCKED':'Блокировка','DONE':'Готово','COMPLETED':'Готово',
            'FAILED':'Ошибка','PLANNED':'В плане','UNKNOWN':'Неизвестно'}
ORDER = {'BLOCKED':0,'RUNNING':1,'WAITING':2,'FAILED':3,'PLANNED':4,'UNKNOWN':5,'DONE':6,'COMPLETED':7}
JS = '\n(() => {\n  if (!window.fetch || !window.DOMParser) return;\n  const root=()=>document.querySelector("main.frame");\n  let interaction=0, working=false, seq=0;\n  ["input","change","pointerdown","keydown"].forEach(name => {\n    document.addEventListener(name, () => {interaction=Date.now();}, true);\n  });\n  const held=()=> {\n    const active=document.activeElement, selected=window.getSelection();\n    return document.hidden || Date.now()-interaction < 1900\n      || (active && active.matches("input,textarea,select,[contenteditable=true]"))\n      || (selected && !selected.isCollapsed);\n  };\n  const lookup=(where,attribute,value)=>Array.from(where.querySelectorAll("["+attribute+"]"))\n      .find(node=>node.getAttribute(attribute)===value);\n  async function update() {\n    if (working || held()) return;\n    working=true;\n    const started=interaction;\n    try {\n      const response=await fetch(location.pathname+location.search,{cache:"no-store",credentials:"same-origin",mode:"same-origin"});\n      if (!response.ok || held() || started!==interaction) return;\n      const parsed=new DOMParser().parseFromString(await response.text(),"text/html");\n      const next=parsed.querySelector("main.frame"), previous=root();\n      if (!next || !previous || held() || started!==interaction) return;\n      const x=window.scrollX, y=window.scrollY, probe=document.elementFromPoint(Math.min(innerWidth*.48,500),Math.min(innerHeight*.22,185));\n      const anchor=y>0 && probe && probe.closest("[data-view-anchor]");\n      const anchorKey=anchor && anchor.dataset.viewAnchor;\n      const top=anchor && anchor.getBoundingClientRect().top;\n      const details=Array.from(previous.querySelectorAll("details[data-detail-key]"));\n      for (const old of details) {\n        const match=lookup(next,"data-detail-key",old.dataset.detailKey);\n        if (match) match.open=old.open;\n      }\n      const active=document.activeElement;\n      const focusId=active && active.id;\n      const focusDetails=active && active.closest("details[data-detail-key]");\n      const focusKey=focusDetails && focusDetails.dataset.detailKey;\n      const focusLink=active && active.matches("a[href]") && active.getAttribute("href");\n      const buttonReview=active && active.dataset.reviewKey;\n      const buttonDefer=active && active.dataset.deferKey;\n      const copy=document.importNode(next,true);\n      copy.dataset.refreshSequence=String(++seq);\n      previous.replaceWith(copy);\n      paintReviews();\n      let focus=focusId && document.getElementById(focusId);\n      if (!focus && buttonReview) focus=lookup(copy,"data-review-key",buttonReview);\n      if (!focus && buttonDefer) focus=lookup(copy,"data-defer-key",buttonDefer);\n      if (!focus && focusKey) {\n        const panel=lookup(copy,"data-detail-key",focusKey);\n        focus=panel && panel.querySelector("summary");\n      }\n      if (!focus && focusLink) focus=lookup(copy,"href",focusLink);\n      if (focus) focus.focus({preventScroll:true});\n      const replacement=anchorKey && lookup(copy,"data-view-anchor",anchorKey);\n      window.scrollTo(x,replacement ? replacement.getBoundingClientRect().top+window.scrollY-top : y);\n    } catch (e) {\n      // Keep the readable last snapshot; the timestamp remains unchanged on failure.\n    } finally {working=false;}\n  }\n\n  const storageKey=(key)=>"shindo.review:"+key;\n  function paintReviews() {\n    try {\n      document.querySelectorAll("button[data-review-key]").forEach(node => {\n        const key=node.dataset.reviewKey;\n        const reviewed=localStorage.getItem(storageKey(key))==="1";\n        node.hidden=false;\n        node.textContent=reviewed ? "Снять отметку" : "Отметить просмотр";\n        const label=lookup(root(),"data-review-label",key);\n        if (label) label.textContent=reviewed ? "Просмотрено локально" : "";\n      });\n\n      document.querySelectorAll("button[data-defer-key]").forEach(node => {\n        const key=node.dataset.deferKey;\n        const defer=localStorage.getItem("shindo.defer:"+key)==="1";\n        node.hidden=false;\n        node.textContent=defer ? "Вернуть в активные" : "Локально отложить";\n        const card=node.closest("[data-inbox-key]");\n        const target=root().querySelector(defer ? "[data-inbox-deferred]" : "[data-inbox-active]");\n        if(card && target && card.parentElement!==target) {\n          const focused=document.activeElement===node;\n          target.append(card);\n          if(focused) node.focus({preventScroll:true});\n        }\n        const label=lookup(root(),"data-defer-label",key);\n        if(label) label.textContent=defer ? "Локально отложено" : "";\n        const banner=lookup(root(),"data-inbox-top-key",key);\n        if(banner) {\n          banner.classList.toggle("empty",defer);\n          banner.querySelector(".kicker").textContent=defer ? "Inbox · локально отложено" : "Inbox · приоритет оператора";\n        }\n      });\n    } catch (e) { /* Private browser storage can be disabled. */ }\n  }\n  document.addEventListener("click", event => {\n\n    const deferred=event.target.closest("button[data-defer-key]");\n    if (deferred) {\n      try {\n        const key="shindo.defer:"+deferred.dataset.deferKey;\n        if(localStorage.getItem(key)==="1") localStorage.removeItem(key); else localStorage.setItem(key,"1");\n        paintReviews();\n      } catch(e) {}\n      return;\n    }\n    const node=event.target.closest("button[data-review-key]");\n    if (!node) return;\n    try {\n      const key=storageKey(node.dataset.reviewKey);\n      if (localStorage.getItem(key)==="1") localStorage.removeItem(key);\n      else localStorage.setItem(key,"1");\n      paintReviews();\n    } catch (e) { /* Do not interpret storage failure as a decision. */ }\n  });\n  paintReviews();\n\n  window.setInterval(update,15000);\n})();\n'
JS_HASH = base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
CSS = r"""
*{box-sizing:border-box}html{overflow-anchor:none} :root{color-scheme:dark;--base:#0d0e10;--panel:#17181b;--stroke:#303036;--text:#f4f1ea;--muted:#a9a7a4;--accent:#f6bf55;--dim:#292219;--red:#ffac9d;--green:#94d4ad}
body{margin:0;background:radial-gradient(ellipse at 87% 2%,#21180d 0%,transparent 42%),var(--base);color:var(--text);font:14px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif}
.frame{max-width:1460px;margin:auto;padding:21px clamp(13px,3vw,44px) 34px}
header{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--stroke);gap:12px;padding-bottom:17px}
.brand{display:flex;gap:12px;align-items:center}.logo{height:42px;width:42px;display:grid;place-items:center;border:1px solid #6f522c;border-radius:12px;background:#282015;color:var(--accent);font:700 23px/1 ui-monospace,monospace}
.kicker,.sub,.meta,.fine{color:var(--muted)}.kicker{font-size:10px;font-weight:750;letter-spacing:.18em;text-transform:uppercase}.brand b{font-size:16px}
.pill,.tag{font-size:11px;font-weight:700;white-space:nowrap;display:inline-flex;align-items:center;border:1px solid #424148;padding:2px 8px;border-radius:20px;gap:6px;color:#d4d0cb}.pill{padding:4px 10px}.amber{color:var(--accent);border-color:#6f5027;background:#2c2317}.green{color:var(--green);border-color:#315645;background:#1a2a23}.red{color:var(--red);border-color:#6a4139;background:#331f1c}
.decision{margin:0 0 12px}.decision details,.flow details{margin:6px 0}.decision summary,.flow summary{cursor:pointer;color:var(--accent)}.gates{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:8px}.gates>div{border:1px solid var(--stroke);border-radius:8px;padding:5px 8px;display:flex;justify-content:space-between;align-items:center}.gates small{color:var(--muted)}.gates b{font-size:17px}.stalenote{color:var(--accent);margin-top:5px}.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:7px}.tablink{border:1px solid var(--stroke);border-radius:8px;padding:4px 8px;text-decoration:none}.tablink.current{border-color:#795526;background:#302418;color:#ffe1a4}.decision-group{margin:8px 0}.decision-group h3{color:var(--muted);font-size:12px}.decision-group div:empty::after{content:"Нет записей";color:var(--muted);font-size:12px}.headrow{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:end;gap:13px;margin:17px 0 15px}
h1,h2,h3,p{margin:0}h1{font-size:clamp(24px,4vw,36px);line-height:1.1;letter-spacing:-.04em}h2{font-size:18px;letter-spacing:-.02em}h3{font-size:14px} .headrow .sub{margin-top:5px}
.summary{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:12px}.summary article{border:1px solid var(--stroke);background:#161619;border-radius:12px;padding:10px 13px}.summary b{font-size:25px;line-height:1.2;display:block;font-variant-numeric:tabular-nums}.summary small{color:var(--muted)}
.action{margin:0 0 14px;padding:12px 15px;border:1px solid #76562b;border-radius:12px;background:linear-gradient(110deg,#352618,#211b14);display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px}.action.empty{background:#161619;border-color:var(--stroke)}.action h2{color:#ffe0a2}.action .meta{white-space:nowrap;text-align:right}
.layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(290px,32%);gap:13px;align-items:start}.stack{display:grid;gap:13px}
.panel{padding:14px 15px;background:var(--panel);border:1px solid var(--stroke);border-radius:14px;min-width:0}.sectionhead{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:10px}.sectionhead small{color:var(--muted)}
form{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:9px}input,select,button{background:#101114;color:var(--text);border:1px solid #464449;border-radius:8px;padding:7px 9px;font:inherit;min-width:0}input{flex:1 1 155px}button{background:#302418;color:#ffd782;border-color:#785323;cursor:pointer}a{color:var(--accent)}a:focus-visible,input:focus-visible,select:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid #ffce75;outline-offset:2px}
.task{padding:10px 0;border-top:1px solid #303036;display:grid;grid-template-columns:minmax(0,1fr) 114px;gap:8px;align-items:start}.task:first-of-type{border-top:none}.task h3,.flow .item,.meta,.summary,.tag{overflow-wrap:anywhere}.task .sub{font-size:12px;margin:3px 0 0}.task .next{color:#f4d293}.task details{margin-top:4px}.task details>summary{cursor:pointer;color:var(--muted);font-size:11px}.measure{text-align:right;font-size:12px;color:#f8ce81}.measure strong{font-size:14px}.measure small{font-size:9px;display:block;letter-spacing:.045em}
progress{width:100%;height:5px;display:block;margin:4px 0;border:0;border-radius:10px;background:#34303a;appearance:none}progress::-webkit-progress-bar{background:#373135;border-radius:10px}progress::-webkit-progress-value{background:#dca44b;border-radius:10px}progress::-moz-progress-bar{background:#dca44b;border-radius:10px}
.item{border-top:1px solid #303036;padding:9px 0}.item:first-of-type{border-top:none}.flow .item:last-child{padding-bottom:0}.item p{margin-top:2px}.item .meta,.task .meta{font-size:11px}.mono{font-family:ui-monospace,monospace}.small{font-size:11px}.agent{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px;font-size:12px}.nav{color:var(--muted);margin:0 0 11px;display:flex;gap:11px}.nav a{text-decoration:none}.emptytext{color:var(--muted);padding:4px 0}.sep{margin-top:10px}
footer{padding-top:16px;color:var(--muted);font-size:11px;display:flex;justify-content:space-between;gap:10px}
@media(min-width:1080px){.frame{padding-top:16px}.headrow{margin-top:12px}.summary{margin-bottom:10px}.panel{padding:12px 14px}.action{margin-bottom:12px}}
@media(max-width:850px){.layout{grid-template-columns:1fr}.frame{padding:15px}.summary{grid-template-columns:repeat(2,1fr)}}
@media(max-width:495px){.headrow{align-items:flex-start}.action{grid-template-columns:1fr}.action .meta{text-align:left}.task{grid-template-columns:minmax(0,1fr) 75px}.shellmeta{display:none}.summary b{font-size:20px}}
"""

def esc(value):
    return html.escape(str(value) if value is not None else 'UNKNOWN',quote=True)

def clock_label(stamp):
    try:
        return moment(stamp).astimezone().strftime('%d.%m %H:%M')
    except (ValueError,TypeError):
        return 'UNKNOWN'

def duration(seconds):
    if type(seconds) is not int: return 'UNKNOWN'
    if seconds < 60: return f'{seconds} с'
    if seconds < 3600: return f'{seconds//60} мин'
    return f'{seconds//3600} ч {seconds%3600//60} мин'

def names(value):
    return STATUSES.get(value,value or 'UNKNOWN')

def tone(status):
    return {'RUNNING':'green','BLOCKED':'red','FAILED':'red','WAITING':'amber','DONE':'green','COMPLETED':'green',
            'NO-GO':'red','GO':'green','PASS':'green','FAIL':'red','FRESH':'green','STALE':'amber','MIXED':'amber'}.get(status,'')

def tag(label,kind=''):
    return f'<span class="tag {tone(kind)}">{esc(label)}</span>'

def progress(item):
    num=item.get('pct')
    basis=item.get('basis')
    if type(num) is int and 0<=num<=100 and basis in ('MEASURED','REPORTED'):
        return num,basis
    estimate=item.get('estimate') or {}
    n=estimate.get('pct')
    if estimate.get('basis')=='ESTIMATED' and type(n) is int and 0<=n<=100:
        return n,'ESTIMATED'
    return None,'UNKNOWN'

def counts(items):
    result={'running':0,'waiting':0,'done':0,'unconfirmed':0}
    for r in items:
        if r.get('project')=='observed-agents': continue
        s=r.get('status')
        if s in DONES: result['done']+=1
        elif r.get('freshness')!='FRESH': result['unconfirmed']+=1
        elif s=='RUNNING': result['running']+=1
        elif s in ('WAITING','BLOCKED','FAILED'): result['waiting']+=1
        else: result['unconfirmed']+=1
    return result

def matches(item,q,project,status):
    if project and item.get('project')!=project: return False
    if status and item.get('status')!=status: return False
    s=' '.join(str(item.get(k,'')) for k in ('project','task','title','owner','stage','last','next'))
    return q.casefold() in s.casefold()

def local_host(host,port):
    return host==f'127.0.0.1:{port}'


def release_panel(s):
    op=s.get('operator') or {}
    r=op.get('release') or {}
    if not r:
        return '<section class="panel decision"><h2>Допуск к выпуску</h2><p class="sub">Нет валидной локальной сводки Release Control.</p></section>'
    counts_r=r['counts']
    old=(op.get('checkpoint') or {}).get('fingerprint')
    current=r.get('fingerprint')
    pin_health=('Совпадает с набором pin' if r.get('fingerprint_match') is True else
                'Отпечаток не совпадает с набором pin' if r.get('fingerprint_match') is False else 'Отпечаток не подтверждён')
    if not old or not current: compared='База сравнения не сохранена: отметьте просмотр.'
    elif old!=current: compared=f'Версия изменилась: {old[:12]} → {current[:12]}. Проверьте тесты на новых байтах.'
    else: compared='Та же закреплённая версия, что при прошлом просмотре.'
    actual_mismatch=sum(p.get('check')=='mismatch' for p in r.get('pins',[]))
    parts=[f'<section class="panel decision" id="release" data-view-anchor="release"><div class="sectionhead"><h2>Допуск к выпуску {tag(r["decision"],r["decision"])}</h2><small>{tag(r["health"],r["health"])} · {esc(clock_label(r["at"]))} · {esc(duration(r["age_s"]))} назад</small></div>',
           '<div class="gates">'+''.join(f'<div><small>{esc(k)}</small><b>{v}</b></div>' for k,v in counts_r.items())+'</div>',
           f'<p class="meta">Источник: {esc(r["source"])} · отпечаток <code title="{esc(current)}">{esc(current[:16] if current else None)}</code> · {esc(pin_health)}</p>',
           f'<p class="sub">{esc(compared)}'+(f' Несовпадающих SHA: {actual_mismatch}.' if actual_mismatch else '')+'</p>']
    if r['health']!='FRESH':
        parts.append(f'<p class="stalenote">Старая или неполная сводка. Последний записанный вердикт: {esc(r["advertised"])}. Обновите Release Control перед решением.</p>')
    def gate_line(entry):
        ev=entry['evidence']
        receipt=(f'{ev["path"]}:{ev["line"] or "?"}' if ev.get('path') else 'Нет закреплённого подтверждения')
        return (f'<article class="item"><div>{tag(entry["state"],entry["state"])} <b>{esc(entry["component"]+"/"+entry["gate"])}</b> {esc(entry["reason"])}</div>'
                f'<p class="meta mono">{esc(receipt)} · {esc(clock_label(ev.get("at")))} · {esc("подтверждено" if ev.get("verified") else "не подтверждено")}</p></article>')
    if r['top']:
        parts.extend(gate_line(item) for item in r['top'][:2])
        if len(r['top'])>2:
            parts.append('<details data-detail-key="release-gates"><summary>Остальные приоритетные гейты и сравнение SHA</summary>')
            parts.extend(gate_line(item) for item in r['top'][2:])
        else:
            parts.append('<details data-detail-key="release-gates"><summary>Сравнение SHA</summary>')
    else:
        parts.append('<details data-detail-key="release-gates"><summary>Сравнение SHA</summary>')
    for item in r.get('pins',[]):
        pin=item.get('expected'); actual=item.get('actual')
        parts.append(f'<p class="meta"> {esc(item["component"])} · {esc(item["version"] or item["stage"])} · {esc(item["check"])}: '
                     f'<code title="{esc(pin)}">{esc(pin[:12] if pin else None)}</code> → <code title="{esc(actual)}">{esc(actual[:12] if actual else None)}</code></p>')
    parts.append('</details><p class="meta">Учитываются только релизные гейты. Dev-наблюдения не улучшают этот допуск.</p></section>')
    return ''.join(parts)

def health_panel(s):
    channels=(s.get('operator') or {}).get('channels',[])
    rows=[]
    for r in channels:
        rows.append(f'<article class="item"><h3>{esc(r["name"])} {tag(r["health"],r["health"])}</h3>'
                    f'<p class="meta">{esc(r["basis"])} · {esc(clock_label(r["at"]))} · {esc(duration(r["age_s"]))} назад</p>'
                    f'<p class="sub">{esc(r["need"])}</p></article>')
    return '<section class="panel flow" id="health" data-view-anchor="health"><div class="sectionhead"><h2>Каналы данных</h2><small>Происхождение и свежесть</small></div>'+''.join(rows)+'</section>'

def timeline_panel(s,q,project,status,window,scope,refresh):
    op=s.get('operator') or {}
    note=op.get('checkpoint')
    rows=timeline_events(s,window,scope)
    parts=['<section class="panel flow" id="timeline" data-view-anchor="timeline"><div class="sectionhead"><h2>Хронология</h2>',
           f'<small>{len(rows)} событий · {esc("важные" if scope=="material" else "все")}</small></div>']
    if refresh:
        def make(name,w,sc,active):
            href='/?'+urlencode({'q':q,'project':project,'status':status,'window':w,'scope':sc})+'#timeline'
            return f'<a class="tablink{" current" if active else ""}" href="{esc(href)}">{esc(name)}</a>'
        parts.append('<nav class="tabs" aria-label="Фильтр истории">'
                     +make('С прошлого просмотра','since',scope,window=='since')
                     +make('Сегодня','today',scope,window=='today')
                     +make('Вся история','all',scope,window=='all')
                     +make('Важные',window,'material',scope=='material')
                     +make('Все события',window,'all',scope=='all')+'</nav>')
    if note:
        parts.append(f'<p class="meta">Отметка просмотра: {esc(clock_label(note.get("at")))} · новых квитанций после отметки: {len(op.get("new_ids",[]))}</p>')
    else:
        parts.append('<p class="meta">Отметки просмотра пока нет. Показаны доступные события, а не утверждение, что все они новые.</p>')
    parts.append('<details data-detail-key="timeline-help"><summary>Как отметить просмотр</summary><p class="sub">В PowerShell: <code>.\\dashboard.cmd --mark</code>. Только локальная отметка, ни статусы, ни проект не меняются.</p></details>')
    parts.append(history(rows)+ '</section>')
    return ''.join(parts)

def format_progress(r):
    n,b=progress(r)
    if n is None: return '<div class="measure"><span>—</span><small>UNKNOWN</small></div>'
    tip=ESTIMATE_LABEL if b=='ESTIMATED' else 'Подтверждённое значение из квитанции.'
    if b=='ESTIMATED' and r.get('estimate'):
        a=r['estimate']
        tip=f"Оценка, не замер. {a['reason']} · {a['source']} · {clock_label(a['at'])}"
    return f'<div class="measure" title="{esc(tip)}"><strong>{n}%</strong><progress value="{n}" max="100" aria-label="{esc(r.get("title"))}"></progress><small>{b}</small></div>'

def task_card(r,blockers):
    ascribed=tag(names(r.get('status')),r.get('status'))+tag(r.get('freshness', 'UNKNOWN'),r.get('freshness'))
    key=(r.get('project'),r.get('task'))
    issue=next((x for x in blockers if (x.get('project'),x.get('task'))==key),None)
    next_step=(r.get('next') if issue and r.get('at','') >= issue.get('at','') else (issue or {}).get('next')) or r.get('next')
    extras=r.get('counters') or {}
    counter_labels={'tariffs_detailed_at_least':'Тарифов не менее','unique_mc_sites_screened':'Площадок изучено',
                    'local_tests_passed':'Тестов прошло','local_backup_tests_passed':'Проверок бэкапа',
                    'rollback_targets_passed':'Проверок отката'}
    counters=' · '.join(f'{counter_labels.get(k,str(k).replace("_"," "))}: {v}' for k,v in sorted(extras.items()))
    return (f'<article class="task" data-view-anchor="task:{esc(r.get('project'))}/{esc(r.get('task'))}"><div><h3>{esc(r.get("title") or r.get("task"))}</h3>{ascribed}'
        f' <span class="meta">{esc(r.get("owner"))} · {esc(r.get("stage"))}</span>'
        + (f'<p class="sub">{esc((issue or {}).get("reason") or r.get("activity_last") or r["last"])}</p>' if (issue or {}).get('reason') or r.get('activity_last') or r.get('last') else '')
        + (f'<p class="sub next"><b>Далее:</b> {esc(next_step)}</p>' if next_step else '')
        + (f'<p class="meta">{esc(counters)} · по квитанциям</p>' if counters else '')
        + f'<details data-detail-key="task:{esc(r.get('project'))}/{esc(r.get('task'))}"><summary>Источник и детали</summary>'
        + f'<p class="sub">Срок: {esc(duration(r.get("duration_s")))} · Модель: {esc(r.get("model"))} · {esc(r.get("basis"))}'
        + f' · {esc(clock_label(r.get("at")))} · {esc(r.get("source"))}</p>'
        + (f'<p class="sub">Зависит от: {esc(", ".join(r["dependencies"]))}</p>' if r.get('dependencies') else '')
        + (f'<p class="sub mono">{esc(r["result"])}</p>' if r.get('result') else '')
        + '</details></div>'+format_progress(r)+'</article>')



def inbox_key(r):
    return 'inbox:'+str(r.get('project'))+'/'+str(r.get('task'))+'/'+str(r.get('id'))+'/'+str(r.get('since'))

def decisions(s):
    active=[]; later=[]; closed=[]
    for r in s.get('inbox',[]):
        key=inbox_key(r)
        deferred=r.get('deferred') is True
        label='Отложено / ожидание' if deferred else 'Ожидает решения'
        card=(f'<details class="item" data-inbox-key="{esc(key)}" data-detail-key="{esc(key)}" open><summary><b>{esc(r.get("task"))}</b> {tag(label,"" if deferred else "WAITING")} '
              f'<span class="meta" data-review-label="{esc(key)}"></span> <span class="meta" data-defer-label="{esc(key)}"></span></summary>'
              f'<p>{esc(r.get("reason"))}</p><p class="meta">{esc(r.get("owner"))} · {esc(duration(r.get("wait_s")))} · {esc(r.get("basis"))}</p>'
              f'<p class="sub"><b>Далее:</b> {esc(r.get("next"))}</p>'
              f'<button type="button" class="review-control" data-review-key="{esc(key)}" hidden>Отметить просмотр</button>'
              +(f' <button type="button" class="review-control" data-defer-key="{esc(key)}" hidden>Локально отложить</button>' if not deferred else '')+
              '</details>')
        (later if deferred else active).append(card)
    seen=set()
    for r in s.get('timeline',[]):
        d=r.get('data',{})
        if r.get('kind')!='inbox': continue
        key=(r.get('project'),r.get('task'),d.get('id'))
        if key in seen: continue
        seen.add(key)
        if not d.get('closed') or d.get('outcome') not in ('accepted','declined','withdrawn'): continue
        label={'accepted':'Решение принято','declined':'Решение отклонено','withdrawn':'Запрос отозван'}[d['outcome']]
        closed.append(f'<details class="item" data-detail-key="{esc("decision-"+str(r.get("event_id")))}"><summary>{esc(key[1])} {tag(label,"DONE")}</summary><p class="meta">{esc(clock_label(r.get("at")))} · {esc(r.get("source"))}. Статус исполнения не изменён.</p></details>')
    return ('<div class="decision-group"><h3>Активные решения</h3><div data-inbox-active>'+''.join(active)+'</div></div>'
            '<div class="decision-group"><h3>Отложено / ожидание</h3><div data-inbox-deferred>'+''.join(later)+'</div></div>'
            +('<div class="decision-group"><h3>Зафиксированные решения</h3>'+''.join(closed)+'</div>' if closed else ''))

def issue_card(r):
    return (f'<article class="item"><h3>{esc(r.get("task"))}</h3><p>{esc(r.get("reason"))}</p>'
            f'<p class="meta">{esc(r.get("owner"))} · ждёт {esc(duration(r.get("wait_s")))}'
            f' · {esc(clock_label(r.get("since")))} · {esc(r.get("basis"))}</p>'
            f'<p class="sub"><b>Далее:</b> {esc(r.get("next"))}</p></article>')

def history(rows):
    chosen=[r for r in rows if r.get('kind') in ('milestone','task','blocker','inbox','error','activity')][:9]
    return ''.join(f'<article class="item"><div class="meta mono">{esc(clock_label(r.get("at")))} · {esc(r.get("source"))} · {esc(r.get("basis"))}</div>'
        f'<h3>{esc(r.get("task"))}</h3><p>{esc(event_change(r))}</p>'
        + (f'<p class="sub">Далее: {esc(r["data"]["next"])}</p>' if r.get('data',{}).get('next') else '')
        + '</article>' for r in chosen) or '<p class="emptytext">Пока нет событий.</p>'

def git_panel(local):
    release=local.get('release')
    out='<section class="panel flow"><div class="sectionhead"><h2>Локальные адаптеры</h2></div>'
    if release:
        out+=f'<article class="item"><h3>Release Control {tag(release.get("status"),release.get("status"))}</h3><p class="meta">{esc(release.get("freshness"))} · {esc(clock_label(release.get("at")))} · TPS/MSPT: {"есть QA" if release.get("has_qa_metrics") else "UNKNOWN"}</p></article>'
    else: out+='<p class="emptytext">Release Control: UNKNOWN</p>'
    for ident,row in local.get('projects',{}).items():
        git=row.get('git',{})
        out+=f'<article class="item"><h3>{esc(ident)}</h3><p class="meta mono">{esc(git.get("branch"))} @ {esc((git.get("commit") or "")[:8] or None)} · {_dirty(git)}</p>'
        out+=''.join(f'<p class="meta mono">{esc(doc.get("name"))} · {esc((doc.get("sha256") or "")[:12])} · {esc(clock_label(doc.get("mtime")))}</p>' for doc in row.get('docs',[]))+'</article>'
    return out+'</section>'

def error_panel(errors):
    open_errors=[r for r in errors if r.get('state')!='RESOLVED']
    resolved=[r for r in errors if r.get('state')=='RESOLVED']
    result='<section class="panel flow"><div class="sectionhead"><h2>Открытые записи об ошибках</h2></div>'
    for r in open_errors[:3]:
        d=r.get('data',{})
        result+=f'<article class="item"><div class="meta">{esc(clock_label(r.get("at")))} · {esc(d.get("severity"))}</div><h3>{esc(d.get("component"))}</h3><p>{esc(d.get("simple"))}</p>'
        if d.get('next'): result+=f'<p class="sub">Далее: {esc(d["next"])}</p>'
        if d.get('technical') or d.get('excerpt'): result+=f'<details><summary>Санитизированные детали</summary><p>{esc(d.get("technical"))}</p><p>{esc(d.get("excerpt"))}</p></details>'
        result+='</article>'
    if not open_errors: result+='<p class="emptytext">Открытых записей нет.</p>'
    if resolved:
        result+=f'<details data-detail-key="resolved-errors"><summary>Закрытые записи ({len(resolved)})</summary>'
        for r in resolved[:3]:
            a=r.get('resolution') or {}
            result+=f'<p><b>{esc(r["data"].get("simple"))}</b> · {esc(a.get("reason"))} · {esc(clock_label(a.get("at")))}</p>'
        result+='</details>'
    return result+'</section>'

def _dirty(git):
    if git.get('dirty') is None: return 'Git UNKNOWN'
    return 'dirty: '+esc(git.get('changes')) if git['dirty'] else 'clean'

def controls(projects,q,project,status):
    prjs=''.join(f'<option value="{esc(p)}"{" selected" if p==project else ""}>{esc(p)}</option>' for p in projects)
    labels=''.join(f'<option value="{s}"{" selected" if s==status else ""}>{esc(label)}</option>' for s,label in STATUSES.items())
    return (f'<form method="get" action="/"><input name="q" value="{esc(q)}" maxlength="80" placeholder="Поиск по задаче, этапу или владельцу" aria-label="Поиск">'
            f'<select name="project" aria-label="Проект"><option value="">Все проекты</option>{prjs}</select>'
            f'<select name="status" aria-label="Статус"><option value="">Все статусы</option>{labels}</select>'
            '<button type="submit">Фильтр</button></form>')

def render(snapshot,q='',project='',status='',refresh=True,window='all',scope='material'):
    tasks=snapshot.get('tasks',[])
    selected=[r for r in tasks if r.get('project')!='observed-agents' and matches(r,q,project,status)]
    selected.sort(key=lambda r:(ORDER.get(r.get('status'),9),r.get('freshness')!='FRESH',r.get('task','')))
    st=counts(tasks); blockers=snapshot.get('blockers',[]); inbox=snapshot.get('inbox',[])
    agents=[r for r in tasks if r.get('project')=='observed-agents']
    products=[r for r in tasks if r.get('project')!='observed-agents']
    projects=sorted({r['project'] for r in products})
    feed='STALE' if products and not any(r.get('freshness')=='FRESH' for r in products) else ('FRESH' if products else 'UNKNOWN')
    fresh_used=sum(r.get('freshness')=='FRESH' for r in products)
    top=next((r for r in inbox if r.get('deferred') is not True),None)
    waiting_inbox=sum(r.get('deferred') is True for r in inbox)
    local=snapshot.get('local') or {}; release=local.get('release')
    generated=clock_label(snapshot.get('state_at')); sync_at=clock_label((snapshot.get('sync') or {}).get('at'))
    parts=['<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
           '<title>Shindo Control Lite</title><style>',CSS,'</style></head><body><main class="frame">',
           '<header><div class="brand"><div class="logo" aria-hidden="true">S</div><div><div class="kicker">LOCAL / OPERATOR CONSOLE</div><b>Shindo Control Lite</b></div></div>',
           f'<div class="shellmeta"><span class="pill">LOCAL</span> {tag(feed,feed)} <span class="fine">{esc(generated)}</span></div></header>',
           '<div class="headrow"><div><h1>Пульт проектов</h1><p class="sub">Данные агентов не в реальном времени. Источник: локальные квитанции.</p></div>',
           f'<div>{tag("Release " + release.get("status"),release.get("status")) if release else tag("Release UNKNOWN")} {tag("JSONL "+feed,feed)}</div></div>']
    parts+=['<div class="summary">']+[f'<article><small>{esc(k)}</small><b>{v}</b></article>' for k,v in (
            ('В работе',st['running']),('Ожидание / стоп',st['waiting']),('Готово',st['done']),('Статус не подтверждён',st['unconfirmed']))]+['</div>']
    if top:
        parts.append(f'<section class="action" data-inbox-top-key="{esc(inbox_key(top))}"><div><div class="kicker">Inbox · приоритет оператора</div><h2>{esc(top.get("reason"))}</h2><p>{esc(top.get("next"))}</p></div>'
                     f'<div class="meta">{esc(top.get("owner"))}<br>с {esc(clock_label(top.get("since")))} · {esc(duration(top.get("wait_s")))}<br><a href="#inbox">Все решения · {len(inbox)}</a></div></section>')
    else: parts.append(f'<section class="action empty"><div><div class="kicker">Inbox</div><h2>Нет срочных решений</h2><p class="sub">Отложено / ожидание: {waiting_inbox}. <a href="#inbox">Посмотреть Inbox</a></p></div></section>')
    parts.append(release_panel(snapshot))
    parts.append('<nav class="nav" aria-label="Разделы"><a href="#work">Задачи</a><a href="#inbox">Inbox</a><a href="#blockers">Блокировки</a><a href="#timeline">Хронология</a><a href="#health">Каналы</a></nav>')
    parts+=['<div class="layout"><div class="stack"><section class="panel" id="work" data-view-anchor="work"><div class="sectionhead"><h2>Задачи проектов</h2><small>ESTIMATED = оценка</small></div>',
            controls(projects,q,project,status) if refresh else '<p class="sub">Статичный снимок. Фильтры доступны через dashboard.cmd.</p>',
            ''.join(task_card(r,blockers) for r in selected) or '<p class="emptytext">Нет задач с таким фильтром.</p>']
    parts+=['</section>', timeline_panel(snapshot,q,project,status,window,scope,refresh), '</div><aside class="stack">',
             f'<section class="panel flow" id="inbox" data-view-anchor="inbox"><div class="sectionhead"><h2>Inbox</h2><small>{len(inbox)} открыто</small></div>',
             decisions(snapshot),'</section>',
             f'<section class="panel flow" id="blockers" data-view-anchor="blockers"><div class="sectionhead"><h2>Блокировки</h2><small>{len(blockers)} открыто</small></div>',
             ''.join(issue_card(r) for r in blockers) or '<p class="emptytext">Нет записей.</p>','</section>',
             '<section class="panel flow"><div class="sectionhead"><h2>Наблюдавшиеся агенты</h2><small>Не входят в счётчик задач</small></div>']
    parts.extend(f'<div class="item agent"><span>{esc(r.get("title"))}</span><span>{tag(names(r.get("status")),r.get("status"))} {tag(r.get("freshness"),r.get("freshness"))}</span></div>' for r in agents)
    if not agents: parts.append('<p class="emptytext">Нет квитанций.</p>')
    parts+=['<p class="meta small">Лимиты, провайдер и окно контекста: UNKNOWN</p></section>',
            health_panel(snapshot), error_panel(snapshot.get('errors',[])), git_panel(local),'</aside></div>',
            f'<footer><span>Git и файлы локально · no AI/API · {fresh_used}/{len(products)} задач со свежей квитанцией</span><span>Импорт: {esc(sync_at)}</span></footer></main>', (f'<script>{JS}</script>' if refresh else ''), '</body></html>']
    return ''.join(parts)

def handler(ref):
    class DashboardRequest(BaseHTTPRequestHandler):
        def do_GET(self):
            if not local_host(self.headers.get('Host'),self.server.server_port):
                self.send_error(403)
                return
            try:
                u=urlsplit(self.path)
            except ValueError:
                self.send_error(400)
                return
            if u.path!='/' or u.scheme or u.netloc:
                self.send_error(404)
                return
            try:
                query=parse_qs(u.query,max_num_fields=12)
            except ValueError:
                self.send_error(400)
                return
            val=lambda k:query.get(k,[''])[0][:80]
            w=val('window'); f=val('scope')
            doc=render(ref['snapshot'],val('q'),val('project'),val('status'),
                       window=w if w in ('all','today','since') else 'all',
                       scope='all' if f=='all' else 'material').encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Security-Policy',f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{JS_HASH}'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Length',str(len(doc)))
            self.end_headers()
            try: self.wfile.write(doc)
            except (BrokenPipeError,ConnectionResetError): pass
        def log_message(self,*ignored): pass
    return DashboardRequest

class Loopback(HTTPServer):
    def get_request(self):
        sock,peer=super().get_request()
        sock.settimeout(2)
        return sock,peer

def main(argv=None):
    p=argparse.ArgumentParser(description='Shindo local read-only operator dashboard')
    p.add_argument('--port',type=int,default=17639,help='localhost port, 0 chooses a free one')
    p.add_argument('--classic',action='store_true',help='use the previous local report layout')
    p.add_argument('--no-open',action='store_true',help='do not open a browser')
    p.add_argument('--mark',action='store_true',help='save local review checkpoint and exit')
    p.add_argument('--once',action='store_true',help='write standalone HTML preview; no server or browser')
    a=p.parse_args(argv)
    if not 0<=a.port<=65535: p.error('port must be 0..65535')
    c=open_db(ROOT/'state'/'lite.sqlite')
    read_args=SimpleNamespace(source=RECEIPTS)
    try:
        modern=not (a.classic or a.mark or a.once)
        signature=lambda:local_signature(read_args.source,ROOT,c)
        initial=signature() if modern else None
        ref={'snapshot':add_operator(read_snapshot(c,read_args,force=True),c)}
        if modern:
            feed=ActiveSnapshot(ref['snapshot'],lambda:add_operator(read_snapshot(c,read_args),c),signature,initial=initial)
            def refresh():
                ref['snapshot']=feed.get()
            ref['refresh']=refresh
        if a.mark:
            mark=checkpoint(c,ref['snapshot']['operator']['release'])
            print('Local dashboard checkpoint saved:', mark['at'])
            return 0
        if a.once:
            out=ROOT/'state'/'dashboard.html'
            tmp=out.with_suffix('.tmp')
            tmp.write_text(render(ref['snapshot'],refresh=False) if a.classic else shell_html(ref['snapshot'],offline=True),encoding='utf-8')
            os.replace(tmp,out)
            print(out)
            return 0
        with Loopback(('127.0.0.1',a.port),handler(ref) if a.classic else shell_handler(ref)) as server:
            server.timeout=1
            url=f'http://127.0.0.1:{server.server_port}/'
            print(f'Shindo Control Lite | {url} | Ctrl+C to stop.',flush=True)
            if not a.no_open:
                webbrowser.open(url)
            tick=time.monotonic()+3
            while True:
                server.handle_request()
                if a.classic and time.monotonic()>=tick:
                    ref['snapshot']=add_operator(read_snapshot(c,read_args),c)
                    tick=time.monotonic()+3
    except KeyboardInterrupt:
        return 0
    except (OSError,InputError):
        print('Dashboard could not start or refresh locally.')
        return 2
    finally:
        c.close()

if __name__=='__main__':
    raise SystemExit(main())
