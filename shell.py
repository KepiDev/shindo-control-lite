"""Local Shindo app shell; snapshot-only transport, no remote assets."""
import base64
import hashlib
import json
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
from agent_activity import project as observed_activity
from workspace_data import directions, load_quota, project_board

ROOT = Path(__file__).resolve().parent
CSS_FILE = ROOT/'shell.css'
JS_FILE = ROOT/'shell.js'

def payload(snapshot):
    s=dict(snapshot)
    s['agent_activity']=observed_activity(s.get('tasks', []))
    groups, health = directions()
    s['workspace'] = {"directions": project_board(s.get('tasks', []),s['agent_activity']['rows'],groups),
                      "direction_input": health, "quota": load_quota()}
    history=[r for r in s.get('timeline', []) if r.get('kind')=='inbox']
    rows={}
    for r in reversed(history):
        d=r.get('data', {})
        k=(r.get('project'),r.get('task'),d.get('id'))
        previous=rows.get(k, {})
        epoch=previous.get('since')
        if not epoch or previous.get('closed') and not d.get('closed'):
            epoch=r.get('at')
        rows[k]={**previous,**d,'project':k[0],'task':k[1],'since':epoch,'at':r.get('at'),
                 'basis':r.get('basis'),'source':r.get('source')}
    for r in s.get('inbox', []):
        k=(r.get('project'),r.get('task'),r.get('id'))
        rows[k]={**rows.get(k,{}),**r,'closed':False}
    s['decisions']=sorted(rows.values(),key=lambda r:r.get('at') or '',reverse=True)
    s['estimate_meta']={}
    return s

def safe_json(data):
    return json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('&',r'\u0026').replace('<',r'\u003c').replace('>',r'\u003e')

def script():
    return JS_FILE.read_text(encoding='utf-8') if JS_FILE.is_file() else ''

def csp():
    digest=base64.b64encode(hashlib.sha256(script().encode()).digest()).decode()
    return f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

def shell_html(snapshot,offline=False):
    style=CSS_FILE.read_text(encoding='utf-8') if CSS_FILE.is_file() else ''
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Shindo Control Lite</title><style>{style}</style></head>
<body data-offline="{str(offline).lower()}"><div class="shell" id="app">
<aside id="sidebar" aria-label="Навигация"></aside>
<header id="topbar"><div id="crumb"></div><div id="tools"></div></header>
<main id="work" tabindex="-1" aria-live="off"><noscript>Для интерактивного интерфейса нужен локальный JavaScript.</noscript></main>
<aside id="inspector" aria-label="Подробности" hidden></aside>
<footer id="statusbar" aria-live="polite"></footer>
</div><dialog id="palette" aria-label="Командная палитра"><header><input id="palette-query" type="search" autocomplete="off" placeholder="Поиск задач и команд…" aria-label="Поиск команд"><kbd>Esc</kbd></header><div id="palette-results"></div></dialog>
<script id="snapshot-data" type="application/json">{safe_json(payload(snapshot))}</script><script>{script()}</script></body></html>"""

def shell_handler(ref):
    encoded={}
    class AppRequest(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}':
                self.send_error(403)
                return
            try: url=urlsplit(self.path)
            except ValueError:
                self.send_error(400)
                return
            if url.scheme or url.netloc:
                self.send_error(404)
                return
            etag=None
            if url.path in ('/','/snapshot') and ref.get('refresh'):
                ref['refresh']()
            if url.path=='/':
                data=shell_html(ref['snapshot']).encode()
                kind='text/html; charset=utf-8'
            elif url.path=='/snapshot':
                snapshot=ref['snapshot']
                if not encoded or encoded['snapshot'] is not snapshot:
                    body=safe_json(payload(snapshot)).encode()
                    encoded.update(snapshot=snapshot,body=body,
                                   etag='"'+hashlib.sha256(body).hexdigest()+'"')
                data,etag=encoded['body'],encoded['etag']
                if self.headers.get('If-None-Match')==etag:
                    self.send_response(304)
                    self.send_header('ETag',etag)
                    self.send_header('Cache-Control','no-store')
                    self.end_headers()
                    return
                kind='application/json; charset=utf-8'
            elif url.path=='/favicon.ico':
                self.send_response(204)
                self.end_headers()
                return
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type',kind)
            if etag: self.send_header('ETag',etag)
            self.send_header('Content-Security-Policy',csp())
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            try: self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError): pass
        def log_message(self,*ignored): pass
    return AppRequest
