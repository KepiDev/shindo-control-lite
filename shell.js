
(() => {
'use strict';
const $=id=>document.getElementById(id);
const app=$('app'), main=$('work'), detail=$('inspector'), palette=$('palette');
let data=JSON.parse($('snapshot-data').textContent);
const offline=document.body.dataset.offline==='true';
const svg=(d)=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+d+'</svg>';
const icons={
 home:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
 list:'<path d="M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1"/>',
 inbox:'<path d="M4 13l2-8h12l2 8v6H4zM4 13h5l1 2h4l1-2h5"/>',
 stop:'<path d="m8 3-5 5v8l5 5h8l5-5V8l-5-5zM8 12h8"/>',
 error:'<path d="M12 3 2 20h20zM12 10v4m0 3h.01"/>',
 time:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
 resource:'<path d="M3 16h4l3-9 4 12 3-7h4"/>',
 project:'<path d="M3 7l2-3h5l2 3h9v12H3z"/>',
 search:'<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 5 5"/>',
 refresh:'<path d="M20 6v5h-5M4 18v-5h5m-4-3a7 7 0 0 1 11-5l4 6M4 13l4 6a7 7 0 0 0 11-5"/>',
 chevron:'<path d="m9 6 6 6-6 6"/>', split:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
 close:'<path d="m6 6 12 12M18 6 6 18"/>', check:'<path d="m5 12 4 4L19 6"/>',
 wait:'<circle cx="12" cy="12" r="7"/><path d="M12 8v4h3"/>', work:'<circle cx="12" cy="12" r="7"/><path d="M12 5a7 7 0 0 1 7 7"/>',
 pause:'<circle cx="12" cy="12" r="7"/><path d="M10 9v6m4-6v6"/>', blank:'<circle cx="12" cy="12" r="6"/>',
 release:'<path d="M6 4h12v16H6zM9 8h6m-6 4h6m-6 4h3"/>',
 arrow:'<path d="M4 12h16m-6-6 6 6-6 6"/>',
 compact:'<path d="M4 5h16M4 9h16M4 15h16M4 19h16"/>'
};
const ico=k=>svg(icons[k]||icons.blank);
const views={overview:['Обзор','home'],processes:['Процессы','list'],inbox:['Inbox','inbox'],blockers:['Блокировки','stop'],
 errors:['Ошибки','error'],timeline:['Хронология','time'],resources:['Ресурсы','resource'],projects:['Проекты','project']};
const groups={running:'В работе',blocked:'Блокировки',waiting:'Ожидание',planned:'Не начато',completed:'Завершено',unknown:'Неизвестно'};
const badges={RUNNING:'В работе',WAITING:'Ожидание',BLOCKED:'Заблокировано',DONE:'Завершено',COMPLETED:'Завершено',FAILED:'Ошибка',PLANNED:'Не начато',UNKNOWN:'Неизвестно'};
const inboxTabs={open:'Открытые',snoozed:'Отложенные',resolved:'Решённые',history:'История'};
const e=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const text=(v,f='Не указано')=>v ? e(v) : f;
const localAt=v=>v && !isNaN(Date.parse(v))?new Date(v).toLocaleString('ru-RU',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}):'—';
const staleAge=v=>v && !isNaN(Date.parse(v))?Math.max(0,Date.now()-Date.parse(v)):Infinity;
const fresh=(v,limit)=>staleAge(v)<=limit;
const storeKey='shindo.shell.v1';
let saved={}; try{saved=JSON.parse(localStorage.getItem(storeKey)||'{}')||{}}catch{}
const state={view:'overview',tab:'open',project:'',filter:'',sort:'priority',timelineWindow:'all',timelineScope:'material',
  collapsed:{completed:true},compact:false,slim:false,selected:null,inspector:false,inboxPanel:true,simple:true,notify:{},agentOverview:'current',agentResource:'all',directionFilters:{},errorTab:'open',...saved};
if(typeof saved.simple==='undefined'){state.selected=null;state.inspector=false;}
if(!Object.hasOwn(views,state.view))state.view='overview';
state.notify=state.notify&&typeof state.notify==='object'?state.notify:{};
state.collapsed={completed:true,...(state.collapsed||{})};
const url=new URL(location.href);
if(url.searchParams.has('view')&&Object.hasOwn(views,url.searchParams.get('view')))state.view=url.searchParams.get('view');
const save=()=>{try{localStorage.setItem(storeKey,JSON.stringify(state));}catch{}};
let rowSet=[], pItems=[], pFocus=0, syncState='', activity=0, busy=false, freshSeq=0, lastPoll=null, snapshotTag=null;
const SNAPSHOT_INTERVAL_MS=2500;
const taskId=t=>'t:'+t.project+'/'+t.task;
const decId=d=>'d:'+d.project+'/'+d.task+'/'+d.id+'/'+d.since;
const errorId=r=>'e:'+r.source+'/'+r.event_id;
const eventId=r=>'v:'+r.source+'/'+r.event_id;
const taskList=()=>data.tasks||[];
const product=()=>taskList().filter(t=>t.project!=='observed-agents');
const projectIds=()=>[...new Set([...Object.keys(data.projects||{}),...Object.keys(data.local?.projects||{}),
    ...product().map(x=>x.project)])].filter(x=>x!=='observed-agents').sort();
const projectName=id=>({'shindo-control-lite':'Shindo Control Lite'}[id]||id);
const related=(a,b)=>a.project===b.project&&a.task===b.task;
const blocked=t=>(data.blockers||[]).find(b=>related(b,t));
const classify=t=>({
 RUNNING:'running',BLOCKED:'blocked',FAILED:'blocked',WAITING:'waiting',PLANNED:'planned',DONE:'completed',COMPLETED:'completed'
}[t.status]||'unknown');
const certain=t=>['MEASURED','REPORTED'].includes(t.basis)&&t.freshness==='FRESH'&&fresh(t.at,1800000);
const dot=(kind)=>'<i class="dot '+e(kind)+'" aria-hidden="true"></i>';
const ik=t=>({running:'work',blocked:'stop',waiting:'wait',planned:'blank',completed:'check',unknown:'blank'}[classify(t)]);
const taskName=(project,task)=>taskList().find(x=>x.project===project&&x.task===task)?.title||task;
const fmtCount=n=>String(n);
const prio={blocked:0,running:1,waiting:2,planned:3,unknown:4,completed:5};
const sectionName=()=>views[state.view][0];
const value=(q,v)=>q.toLocaleLowerCase().includes(v);
const searched=(s,...fields)=>!s||fields.some(f=>value(String(f||''),s.trim().toLocaleLowerCase()));
const tasksFiltered=()=>product().filter(t=>(!state.project||t.project===state.project)&&
 (!state.filter||classify(t)===state.filter)&&searched(state.query||'',t.title,t.next,t.stage,t.owner,t.task));
const relevant=(r)=>!state.project||r.project===state.project;
const currentTask=()=>taskList().find(x=>taskId(x)===state.selected);
const currentDecision=()=>(data.decisions||[]).find(x=>decId(x)===state.selected);
const currentError=()=>(data.errors||[]).find(x=>errorId(x)===state.selected);
const currentEvent=()=>(data.timeline||[]).find(x=>eventId(x)===state.selected);
const progress=(t)=>{
 if(Number.isInteger(t.pct)&&t.pct>=0&&t.pct<=100&&['MEASURED','REPORTED'].includes(t.basis))return [t.pct,t.basis];
 const explicit=t.estimate;
 if(explicit?.basis==='ESTIMATED'&&Number.isInteger(explicit.pct)&&explicit.pct>=0&&explicit.pct<=100)return [explicit.pct,'ESTIMATED'];
 return [null,'UNKNOWN'];
};
function local(d){return state.notify[decId(d)]||{};}
function inboxClass(d){
  if(d.closed)return 'resolved';
  const n=local(d);
  if(n.state==='resolved')return 'resolved';
  if((n.wake||0)>Date.now() || (d.deferred&&n.state!=='open'))return 'snoozed';
  return 'open';
}
function inboxList(tab=state.tab){
 return (data.decisions||[]).filter(d=>relevant(d)&&searched(state.query||'', d.reason,d.owner,d.task,d.next)&&
      (tab==='history'||inboxClass(d)===tab));
}
function label(d){
 if(d.closed)return {accepted:'Решение принято',declined:'Решение отклонено',withdrawn:'Запрос отозван'}[d.outcome]||'Закрыто по квитанции';
 if(inboxClass(d)==='resolved')return 'Обработано локально';
 if(inboxClass(d)==='snoozed')return d.deferred&&local(d).state!=='open'?'Ожидание из источника':'Отложено локально';
 return 'Требует решения';
}
function badge(s,css=''){return '<span class="token '+e(css)+'">'+e(s)+'</span>'}
function button(label,command,ic,style='btn'){
 return '<button type="button" class="'+style+'" data-go="'+e(command)+'">'+(ic?ico(ic):'')+e(label)+'</button>';
}
const decisionCount=()=>(data.decisions||[]).filter(x=>inboxClass(x)==='open').length;
function navigation(){
 $('sidebar').innerHTML='<div class="brand"><div class="brand-mark">S</div><div><strong>Shindo Control</strong><small>LOCAL / LITE</small></div></div><div class="nav-label">Рабочая область</div><nav>'+
 Object.entries(views).map(([v,[s,i]])=>'<button type="button" class="nav-item" data-go="view:'+v+'" aria-current="'+(state.view===v?'page':'false')+'" title="'+s+'">'+ico(i)+'<span>'+s+'</span>'+(v==='inbox'&&decisionCount()?'<span class="badge">'+decisionCount()+'</span>':'')+'</button>').join('')+
 '</nav><div class="sidebottom"><button type="button" class="nav-item" data-go="compact" title="Компактный режим">'+ico('compact')+'<span>Компактный режим</span></button><button type="button" class="nav-item" data-go="slim" title="Свернуть навигацию">'+ico('split')+'<span>Свернуть навигацию</span></button></div>';
}
function topbar(initial){
 $('crumb').innerHTML='<small class="crumb-project">'+e(state.project||'Рабочая область')+'</small><span class="sep">/</span><b>'+sectionName()+'</b>';
 if(initial) $('tools').innerHTML='<button type="button" data-go="palette" class="ico-btn search-trigger" aria-label="Поиск и команды">'+ico('search')+'<span class="desktop">Поиск и команды</span><kbd>Ctrl K</kbd></button><button type="button" class="ico-btn" data-go="sync" title="Сверить локальные источники" aria-label="Синхронизация">'+ico('refresh')+'<span id="sync-label">Синхр.</span></button>';
 $('sync-label').textContent=syncState||'Синхр.';
}
function footer(){
 const rc=data.operator?.release||{};
 const local=data.local||{}, health=(data.operator?.channels||[]).find(r=>r.key==='receipts')?.health||'UNKNOWN';
 $('statusbar').innerHTML='<div class="status-group"><span class="statusbit"><i class="live-dot '+(health==='FRESH'?'':'stale')+'"></i>'+(offline?'Локальный снимок':'Локально')+'</span><span class="media" title="Локальные квитанции JSONL, не поток Dots">JSONL: '+e(health)+'</span><span class="media">Git: '+localAt(local.captured_at)+'</span></div><div class="status-group"><span class="media" title="Локальный отчёт Release Control">Release: '+localAt(rc.at)+'</span><span title="Последний успешный импорт JSONL">Импорт: '+localAt(data.sync?.at)+'</span><span class="media" id="poll-health" title="Этот браузер читает локальный /snapshot примерно каждые 2,5 секунды в видимой вкладке; пользовательский отчёт об агенте не является live">'+(offline?'Снимок':syncState==='Нет связи'?'Опрос: нет связи':lastPoll?'Опрос: '+localAt(lastPoll):'Опрос: ожидается')+'</span><span class="media">J K · Esc</span></div>';
}
const heading=(name,sub,tools='')=>'<div class="heading"><div><div class="eyebrow">Рабочая область</div><h1>'+e(name)+'</h1><p>'+e(sub)+'</p></div><div class="toolrow">'+tools+'</div></div>';
const empty=(title,desc='')=>'<div class="empty inline">'+ico('blank')+'<strong>'+e(title)+'</strong>'+(desc?'<p>'+e(desc)+'</p>':'')+'</div>';
function selectButton(id,classes,content,attrs=''){
 return '<button type="button" class="'+classes+'" data-select="'+e(id)+'" aria-selected="'+(state.selected===id&&state.inspector)+'" '+attrs+'>'+content+'</button>';
}
function pretty(t){
 return '<span class="row-icon">'+ico(ik(t))+'</span><span class="name"><strong>'+e(t.title||t.task)+'</strong><span class="twoline">'+text(blocked(t)?.reason||t.last||t.project)+'</span></span><span class="twoline owner-col">'+text(t.owner,'—')+'</span><span class="twoline stage-col">'+text(t.stage,'—')+'</span>'+pct(t);
}
function pct(t){
 const [p,b]=progress(t);
 return '<span class="pct" title="'+(b==='ESTIMATED'?e(t.estimate?'Оценка, не замер · '+t.estimate.source+' · '+localAt(t.estimate.at):'Архивная оценка из чата, не замер'):e(b))+'">'+(p===null?'—':p+'%'+(b==='ESTIMATED'?'<em> ≈</em>':''))+(p===null?'':'<progress max="100" value="'+p+'" aria-label="Прогресс"></progress>')+'</span>';
}
function grouped(rows){
 const order=['running','blocked','waiting','planned','unknown','completed'];
 return order.filter(g=>rows.some(t=>classify(t)===g)).map(g=>{
   const set=rows.filter(t=>classify(t)===g);
   return '<details class="group" data-group="'+g+'" '+(state.collapsed[g]?'':'open')+'><summary>'+ico('chevron')+e(groups[g])+' <span class="n">'+set.length+'</span></summary>'+set.map(t=>selectButton(taskId(t),'taskrow',pretty(t))).join('')+'</details>';
 }).join('');
}
function projectFilter(){
 const projects=projectIds();
 return '<select class="filter" data-setting="project" aria-label="Проект"><option value="">Все проекты</option>'+projects.map(p=>'<option value="'+e(p)+'" '+(p===state.project?'selected':'')+'>'+e(projectName(p))+'</option>').join('')+'</select>';
}
function overview(){
 const t=product(), all=[
  ['В работе',t.filter(x=>classify(x)==='running'&&certain(x)).length,'running'],
  ['Заблокировано',t.filter(x=>classify(x)==='blocked').length,'blocked'],
  ['Ожидание',t.filter(x=>classify(x)==='waiting').length,'waiting'],
  ['Завершено сегодня',t.filter(x=>classify(x)==='completed'&&new Date(x.at).toDateString()===new Date().toDateString()).length,'completed']
 ];
 const r=data.operator?.release||{};
 const actions=(data.decisions||[]).filter(x=>inboxClass(x)==='open').slice(0,3);
 const history=material(data.timeline||[]).slice(0,5);
 return heading('Контроль задач','Короткий срез по реальным квитанциям и локальному Release Control.',simpleMode())+
 '<div class="kpis">'+all.map(([l,n,g])=>'<button type="button" class="metric" data-go="filter:'+g+'"><small>'+l+'</small><b>'+n+'</b></button>').join('')+'</div>'+
 quotaCard()+agentPanel()+
 '<div class="overview-grid"><section><div class="box-head"><h2>Последние события</h2>'+button('Хронология','view:timeline','', 'plain-link')+'</div>'+
 (history.length?history.map(eventRow).join(''):empty('Событий пока нет'))+'</section><section><div class="box-head"><h2>Требуют внимания</h2>'+button('Открыть Inbox','view:inbox','', 'plain-link')+'</div>'+
 (actions.length?actions.map(decisionRow).join(''):'<div class="notice"><strong>Нет срочных решений</strong><br><span>Отложенные и решённые записи остаются в Inbox.</span></div>')+
 '<button type="button" class="releasebar" data-go="release"><span><small>Допуск к выпуску</small><br><b>'+e(r.decision||'UNKNOWN')+'</b></span>'+ico('arrow')+'</button>'+
 '<p class="secondary">'+(r.health==='FRESH'?'Свежий локальный отчёт · ':'Состояние источника не подтверждено · ')+localAt(r.at)+'</p></section></div>';
}
function processes(){
 let rows=tasksFiltered().slice();
 rows.sort((a,b)=>state.sort==='name'?(a.title||a.task).localeCompare(b.title||b.task,'ru'):
   state.sort==='recent'?String(b.at).localeCompare(String(a.at)):
   (prio[classify(a)]-prio[classify(b)] || Number(certain(b))-Number(certain(a))));
 return heading('Процессы','Задачи проектов; наблюдавшиеся агенты находятся в «Ресурсах».',simpleMode())+
 '<div class="toolbar"><div class="toolrow">'+projectFilter()+
 '<input id="process-search" class="filter" data-setting="query" type="search" value="'+e(state.query||'')+'" placeholder="Поиск по задачам" aria-label="Поиск по задачам">'+
 '<select class="filter" data-setting="filter" aria-label="Статус"><option value="">Все состояния</option>'+
 Object.entries(groups).map(([k,v])=>'<option value="'+k+'" '+(state.filter===k?'selected':'')+'>'+v+'</option>').join('')+'</select></div>'+
 '<select class="filter" data-setting="sort" aria-label="Сортировка"><option value="priority" '+(state.sort==='priority'?'selected':'')+'>По приоритету</option><option value="recent" '+(state.sort==='recent'?'selected':'')+'>По новизне</option><option value="name" '+(state.sort==='name'?'selected':'')+'>По названию</option></select></div>'+
 '<div class="rowhead"><span></span><span>Задача</span><span class="owner-col">Ответственный</span><span class="stage-col">Этап</span><span>Прогресс</span></div>'+
 (rows.length?grouped(rows):empty('Нет задач по фильтру','Выберите другой статус или проект.'));
}
function titleDecision(d){return d.reason||taskName(d.project,d.task);}
function decisionRow(d){
 const st=inboxClass(d), meta=local(d);
 return selectButton(decId(d),'listrow',dot(st==='open'?(meta.read?'':'work'):st==='resolved'?'good':'wait')+
 '<span><strong>'+e(titleDecision(d))+'</strong><p>'+e(label(d))+' · '+text(d.owner,'—')+'</p></span><span class="minor">'+localAt(d.at)+'</span>');
}
function inbox(){
 const rows=inboxList();
 return heading('Inbox','Решения отдельно от исполнения. Стрелки или J/K переключают записи.')+
 '<div class="tabs" role="tablist" aria-label="Папки Inbox">'+Object.entries(inboxTabs).map(([key,title])=>
 '<button type="button" class="tab" role="tab" aria-selected="'+(state.tab===key)+'" data-go="tab:'+key+'">'+title+' <span class="n">'+inboxList(key).length+'</span></button>').join('')+'</div>'+
 (rows.length?rows.map(decisionRow).join(''):empty('Здесь пока пусто',state.tab==='open'?'Проверьте «Отложенные» или «Решённые».':'Новые записи появятся после квитанции либо локальной отметки.'));
}
function blockers(){
 const rows=(data.blockers||[]).filter(relevant);
 return heading('Блокировки','Что мешает, кто ждёт и какой следующий шаг.')+
 (rows.length?rows.map(b=>selectButton('b:'+b.project+'/'+b.task+'/'+b.id,'listrow',
  dot('bad')+'<span><strong>'+e(taskName(b.project,b.task))+'</strong><p>'+text(b.reason)+' · '+text(b.owner,'—')+'</p></span><span class="minor">'+localAt(b.since)+'</span>')).join(''):empty('Блокировок не видно'));
}
const wasResolved=r=>r.state==='RESOLVED';
const oldError=r=>!fresh(r.at,1800000);
function errors(){
 const all=(data.errors||[]).filter(relevant);
 const groups={open:all.filter(r=>!wasResolved(r)),resolved:all.filter(wasResolved)};
 const active=state.errorTab==='resolved'?'resolved':'open';
 const rows=groups[active];
 return heading('Ошибки','Записи из отчётов. Возраст не закрывает ошибку и не подтверждает, что она всё ещё происходит.')+
 '<div class="direction-tabs" aria-label="Состояние ошибок">'+Object.entries({open:'Открытые',resolved:'Закрытые'}).map(([k,label])=>
 '<button type="button" class="direction-filter" data-go="error-tab:'+k+'" aria-pressed="'+(k===active)+'">'+label+' · '+groups[k].length+'</button>').join('')+'</div>'+
 (rows.length?rows.map(r=>selectButton(errorId(r),'listrow',dot(wasResolved(r)||oldError(r)?'':r.data.severity==='CRITICAL'?'bad':'wait')+
 '<span><strong>'+text(r.data.simple)+'</strong><p>'+e(taskName(r.project,r.task))+' · '+
 (wasResolved(r)?'Закрыто по отчёту':oldError(r)?'Старая открытая запись':'Открытая запись')+
 '</p></span><span class="minor">'+localAt(wasResolved(r)?r.resolution?.at:r.at)+'</span>')).join(''):
 empty(active==='open'?'Открытых записей нет':'Закрытых записей нет'));
}
function change(r){
 const x=r.data||{};
 if(r.kind==='error_resolution')return 'Отчёт о закрытии ошибки: '+x.reason;
 if(r.kind==='estimate')return 'Оценка '+x.estimate_pct+'%: '+x.reason;
 if(x.closed)return x.reason||('Закрыта запись: '+(x.id||'—'));
 return x.message||x.reason||x.last||x.title||x.simple||r.kind;
}
function material(rows){
 const seen=new Map(), list=[];
 for(const r of rows.slice().reverse()){
  if(r.kind==='activity'&&!(Number(r.data?.count)>0&&['MEASURED','REPORTED'].includes(r.basis)))continue;
  if(['task','inbox','blocker','estimate'].includes(r.kind)){
   const k=[r.project,r.task,r.kind,r.data?.id].join('/'), x=JSON.stringify(r.data);
   if(seen.get(k)===x)continue; seen.set(k,x);
  }
  list.push(r);
 }
 return list.reverse();
}
function eventRow(r){
 return selectButton(eventId(r),'listrow',dot(r.kind==='error'?'bad':r.kind==='blocker'?'wait':'')+'<span><strong>'+e(change(r))+'</strong><p>'+e(taskName(r.project,r.task))+'</p></span><span class="minor">'+localAt(r.at)+'</span>');
}
function timeline(){
 const raw=(data.timeline||[]).filter(relevant), op=data.operator||{};
 const newer=new Set((op.new_ids||[]).map(x=>x.join('/')));
 const rows=(state.timelineScope==='all'?raw:material(raw)).filter(r=>state.timelineWindow==='today'?new Date(r.at).toDateString()===new Date().toDateString():
   state.timelineWindow==='since'&&op.checkpoint?newer.has(r.source+'/'+r.event_id):true);
 return heading('Хронология','Квитанции реальных изменений. Не сырой журнал чата.')+
 '<div class="toolbar"><div class="toolrow"><select class="filter" aria-label="Период" data-setting="timelineWindow">'+
 [['all','Всё время'],['today','Сегодня'],['since','С прошлого просмотра']].map(([k,v])=>'<option value="'+k+'" '+(k===state.timelineWindow?'selected':'')+'>'+v+'</option>').join('')+
 '</select><select class="filter" aria-label="Важность" data-setting="timelineScope"><option value="material" '+(state.timelineScope==='material'?'selected':'')+'>Важные</option><option value="all" '+(state.timelineScope==='all'?'selected':'')+'>Все квитанции</option></select></div><span class="secondary">'+rows.length+' событий</span></div>'+
 (state.timelineWindow==='since'&&!op.checkpoint?'<p class="notice">Отметка ещё не сохранена: <code>dashboard.cmd --mark</code>.</p>':'')+
 (rows.length?rows.map(eventRow).join(''):empty('Нет событий в этом периоде'));
}
const agentLabels={running:'Работают',waiting:'Ждут',completed:'Завершили',stale:'Устарели',unknown:'Неизвестно'};
const agentNotes={running:'Работа подтверждена',waiting:'Ожидание подтверждено',completed:'Завершено по отчёту',stale:'Устаревший статус',unknown:'Статус не подтверждён'};
function agentRowsNow(){
 const a=data.agent_activity||{}, limit=(a.max_age_s||1800)*1000;
 return (a.rows||[]).map(r=>['running','waiting'].includes(r.group)&&!fresh(r.at,limit)?
  {...r,group:'stale',freshness:'STALE'}:r);
}
function agentAge(at){
 const n=staleAge(at);
 if(!Number.isFinite(n))return 'время неизвестно';
 const m=Math.floor(n/60000);
 return m<1?'только что':m<60?m+' мин назад':m<1440?Math.floor(m/60)+' ч назад':Math.floor(m/1440)+' д назад';
}
function agentBasis(r){
 return {REPORTED:'по отчёту',MEASURED:'по измеренному сигналу',ESTIMATED:'оценка, не сигнал'}[r.basis]||'без подтверждения';
}
function agentLink(r){
 return r.work_project&&r.work_task?product().find(t=>t.project===r.work_project&&t.task===r.work_task):null;
}
function agentRow(r){
 const linked=agentLink(r);
 const work=r.work_project?projectName(r.work_project)+(r.work_task?' · '+(linked?plainName(linked):r.work_task):''):'';
 const context=[work,r.stage||r.activity_last||r.last].filter(Boolean).join(' · ');
 return selectButton(taskId(r),'agent-row listrow',
  '<span class="agent-mark '+e(r.group)+'">'+ico(({running:'work',waiting:'wait',completed:'check',stale:'time'})[r.group]||'blank')+'</span>'+
  '<span class="agent-task"><strong>'+text(r.title||r.task)+'</strong><p>'+text(context,'Этап и задача не указаны в отчёте')+'</p>'+
   '<small>'+text(r.source,'источник не указан')+' · '+e(agentBasis(r))+'</small></span>'+
  '<span class="agent-meta"><time datetime="'+e(r.at||'')+'" title="'+e(r.at||'')+'">'+e(agentAge(r.at))+'</time>'+
   '<small>'+e(agentNotes[r.group])+'</small></span>');
}
function agentPanel(full=false){
 const rows=agentRowsNow(), f=full?state.agentResource:state.agentOverview;
 const counts=Object.fromEntries(Object.keys(agentLabels).map(k=>[k,rows.filter(r=>r.group===k).length]));
 const current=rows.filter(r=>r.group==='running').concat(rows.filter(r=>r.group==='waiting'));
 const view=f==='current'?current:f==='all'?rows:rows.filter(r=>r.group===f);
 const length=full?view.length:Math.min(view.length,5);
 const last=data.agent_activity?.at;
 const empty=!rows.length?'Нет агентских отчётов. Сколько агентов реально работает, неизвестно.':
   f==='current'?'Нет свежих сообщений о работе или ожидании. Устаревшие записи не считаются активными.':'В этой категории нет записей.';
 const scope=full?'resources':'overview';
 const filter=(key,label,count)=>'<button type="button" class="agent-filter" data-go="agent:'+scope+':'+key+
  '" aria-pressed="'+(f===key)+'">'+(count===null?'':'<b data-count="'+e(key)+'">'+count+'</b>')+
  '<span>'+e(label)+'</span></button>';
 return '<section class="agent-card" id="agent-activity" aria-labelledby="agents-title">'+
  '<div class="agent-head"><div><h2 id="agents-title">Работа агентов</h2><p>Подтверждено последним отчётом или сигналом. Это не полный live-список.</p></div>'+
  (full?'':button('Все записи','agent:resources:all','arrow','plain-link'))+'</div>'+
  '<div class="agent-filters" aria-label="Статус агентов">'+
  Object.entries(agentLabels).map(([k,label])=>filter(k,label,counts[k])).join('')+'</div>'+
  '<div class="agent-controls">'+filter(full?'all':'current',full?'Все категории':'Работа и ожидание',null)+
  '<span>Последний подтверждённый сигнал: '+(last?localAt(last)+' · '+e(agentAge(last)):'не поступал')+'</span></div>'+
  (view.length?'<div class="agent-list">'+view.slice(0,length).map(agentRow).join('')+'</div>':'<p class="agent-empty">'+e(empty)+'</p>')+
  (view.length>length?button('Показать ещё '+(view.length-length),'agent:resources:'+f,'arrow','plain-link'):'')+
  (full?'<p class="agent-empty">После 30 минут работа и ожидание переходят в «Устарели». Завершения остаются в истории. Покрытие провайдеров неизвестно.</p>':'')+'</section>';
}
function resources(){
 return heading('Ресурсы','Достоверность и свежесть отдельно для каждого источника.')+
 '<div class="box-head"><h2>Каналы данных</h2></div>'+ (data.operator?.channels||[]).map(c=>'<div class="stack-row"><div class="topline"><b>'+e(c.name)+'</b><span>'+badge(c.health,c.health==='FRESH'?'good':c.health==='STALE'?'amber':'')+'</span></div><p>'+e(c.need)+'</p><div class="meta">'+e(c.basis)+' · '+localAt(c.at)+'</div></div>').join('')+
  agentPanel(true);
}
function projects(){
 const r=data.operator?.release||{};
 return heading('Проекты','IDs появляются из валидных квитанций. Git и документы читаются только в разрешённых корнях.')+
 '<div class="box-head"><h2>Release Control</h2>'+button('Подробности','release','release','btn')+'</div>'+
 '<div class="stack-row"><div class="topline"><b>'+e(r.decision||'UNKNOWN')+'</b>'+badge(r.health||'UNKNOWN')+'</div><p>'+e(r.source||'Нет точного источника')+'</p><p class="mono">'+e(r.fingerprint||'—')+'</p><p>'+Object.entries(r.counts||{}).map(([k,v])=>e(k)+': '+v).join(' · ')+'</p></div>'+
 '<div class="box-head" style="margin-top:16px"><h2>Реестр проектов</h2><small>state/projects-status.md</small></div>'+projectIds().map(id=>{
   const meta=data.projects?.[id]||{}, local=data.local?.projects?.[id];
   return selectButton('p:'+id,'listrow',ico('project')+'<span><strong>'+e(projectName(id))+'</strong><p>'+e(id)+' · '+(meta.task_count||0)+' задач · '+(local?'Git-метаданные доступны':'только квитанции')+'</p></span><span class="minor">'+localAt(meta.at)+'</span>');
 }).join('');
}
function projectInspector(id){
 const p=data.projects?.[id]||{}, local=data.local?.projects?.[id]||{}, git=local.git||{};
 const tasks=product().filter(x=>x.project===id);
 return inspectHead('Проект')+'<div class="pane-content"><h2>'+e(projectName(id))+'</h2><p class="subhead mono">'+e(id)+'</p>'+
 '<dl class="facts">'+fact('Источник',text(p.source))+fact('Квитанции',e(p.receipt_count||0))+fact('Последняя',localAt(p.at))+'</dl>'+
 section('Состояние Git',git.commit?'<p class="mono">'+e(git.branch)+' @ '+e(git.commit)+'</p><p>'+(git.dirty?'Есть изменения':'Рабочая копия чистая')+'</p>':'<p>UNKNOWN: корень не разрешён или не подтверждён.</p>')+
 section('Локальные документы',(local.docs||[]).map(d=>'<p class="mono" title="'+e(d.sha256)+'">'+e(d.name)+' · '+e(d.sha256?.slice(0,12))+' · '+localAt(d.mtime)+'</p>').join('')||'<p>Подтверждённых документов нет.</p>')+
 section('Задачи',tasks.map(t=>button(t.title||t.task,'task:'+taskId(t),'arrow','plain-link')).join('')||'<p>Проект найден; квитанций задач ещё нет.</p>')+'</div>';
}

const plainNames={};
const plainName=t=>plainNames[t.project+'/'+t.task]||t.title||t.task;
const changedKey=r=>r.source+'/'+r.event_id;
let incoming=[];
function belongsToOwner(d){
 const owner=String(d.owner||'').toLocaleLowerCase();
 return /(?:^|[\s/+,])(?:owner|operator|владелец|оператор)(?:$|[\s/+,])/.test(owner);
}
function ownerActions(){
 return (data.decisions||[]).filter(d=>inboxClass(d)==='open'&&belongsToOwner(d));
}
function when(at){
 const m=Math.floor(staleAge(at)/60000);
 if(!Number.isFinite(m))return 'Время неизвестно';
 if(m<1)return 'Только что';
 if(m<60)return m+' мин назад';
 return localAt(at);
}
function beginnerTasks(){
 let rows=product().filter(t=>(!state.project||t.project===state.project)&&
 searched(state.query||'',plainName(t),t.next,t.stage,t.owner,t.task));
 if(state.sort==='name')rows.sort((a,b)=>plainName(a).localeCompare(plainName(b),'ru'));
 else rows.sort((a,b)=>String(b.at||'').localeCompare(String(a.at||'')));
 return rows;
}
function beginnerRow(t){
 const b=blocked(t);
 const [n,basis]=progress(t);
 const step=b&&String(t.at)<String(b.at)?b.next:(t.next||b?.next);
 const k=classify(t);
 const status=k==='running'&&!certain(t)?'Активность не подтверждена':badges[t.status]||'Неизвестно';
 return selectButton(taskId(t),'easy-row listrow',
  dot(k==='running'&&certain(t)?'work':k==='completed'?'good':'wait')+
  '<span><span class="easy-meta">'+e(projectName(t.project))+' · '+e(status)+'</span><strong>'+e(plainName(t))+'</strong>'+
  (step?'<p>'+e(step)+'</p>':t.last?'<p>'+e(t.last)+'</p>':'')+'</span>'+
  '<span class="ease-right">'+e(when(t.at))+
  (n!==null&&basis!=='ESTIMATED'?'<br><small>'+n+'%</small>':'')+'</span>');
}
function simpleMode(){
 return '<button type="button" class="btn mode-switch" data-go="mode" aria-label="Переключить простой и подробный вид">'+
 ico('split')+(state.simple?'Подробный вид':'Простой вид')+'</button>';
}
function actionStrip(){
 const items=ownerActions();
 const body=items.length?items.map(d=>{
   const linked=taskList().find(t=>related(t,d));
   const title=linked?plainName(linked):titleDecision(d);
   const nameChange=taskList().find(t=>t.project===d.project&&t.task==='username'&&classify(t)==='completed'&&['MEASURED','REPORTED'].includes(t.basis));
   const login=d.task==='profile-repo-rename'&&nameChange?.result?.match(/^New account name ([a-z0-9-]{1,39})$/i)?.[1];
   const context=login?'Логин аккаунта уже изменён на '+login+'. Для репозитория нужно отдельное согласие.':d.reason;
   return selectButton(decId(d),'easy-action listrow',ico('inbox')+
    '<span><span class="easy-meta">'+e(projectName(d.project))+' · Решает: '+text(d.owner,'вы')+'</span><strong>'+e(title)+'</strong><p>'+text(context)+'</p><p class="easy-step">'+text(d.next)+'</p></span>'+
    '<span class="ease-right">'+e(when(d.at))+' '+ico('chevron')+'</span>');
 }).join(''):'<p class="easy-empty">Нет решений, которые сейчас нужно принять.</p>';
 return '<section class="easy-section easy-attention"><div class="easy-heading"><h2>Нужен ваш ответ</h2>'+
 (items.length?'<span class="easy-count">'+items.length+'</span>':'')+'</div>'+body+'</section>';
}
function relatedOpen(t){
 return ownerActions().some(r=>related(r,t));
}
function updatesStrip(){
 const pool=[...incoming,...material(data.timeline||[])].filter(r=>r.project!=='observed-agents'&&
  ['task','milestone','error','blocker'].includes(r.kind));
 const seen=new Set(), freshUpdates=[];
 for(const r of pool){
  const key=r.project+'/'+r.task;
  if(seen.has(key))continue;
  if(staleAge(r.at)>12*3600000&&!incoming.some(x=>changedKey(x)===changedKey(r)))continue;
  seen.add(key);freshUpdates.push(r);if(freshUpdates.length>=3)break;
 }
 return freshUpdates.length?'<section class="easy-section easy-updates"><div class="easy-heading"><h2>Что изменилось</h2>'+
  (incoming.length?'<span class="easy-count">Новых: '+incoming.length+'</span>':'')+
  button('Хронология','view:timeline','','plain-link')+'</div>'+freshUpdates.map(r=>{
    const t=taskList().find(x=>related(x,r));
    let label=change(r);
    const title=t?plainName(t):r.task;
    return selectButton(eventId(r),'easy-row listrow',dot('')+'<span><span class="easy-meta">'+e(projectName(r.project))+'</span><strong>'+e(title)+'</strong><p>'+e(label)+'</p></span><span class="ease-right">'+e(when(r.at))+'</span>');
  }).join('')+'</section>':'';
}
const boardLabels={running:'В работе',waiting:'Ждут',completed:'Готово',unknown:'Неясно',planned:'Не начато'};
const quotaClock=(q)=>q?.at?localAt(q.at)+' · '+agentAge(q.at):'нет снимка';
function quotaCard(){
 const q=data.workspace?.quota||{};
 function period(key,label){
   const w=q.windows?.[key]||{}, n=w.remaining_pct;
   const good=w.state==='FRESH'&&Number.isInteger(n)&&fresh(q.at,1800000)&&
     (!w.reset_at||Date.parse(w.reset_at)>Date.now());
   const resetPassed=w.reset_at&&Date.parse(w.reset_at)<=Date.now();
   return '<div class="quota-window" data-window="'+key+'"><span>'+label+'</span>'+
     '<b data-quota-current="'+key+'">'+(good?n+'%':'—')+'</b>'+
     '<small>'+(good?'Осталось':Number.isInteger(n)?'Последний снимок: '+n+'%':'Остаток неизвестен')+'</small>'+
     '<small>'+(!w.reset_at?'Сброс неизвестен':resetPassed?'Время сброса прошло; остаток не проверен':'Сброс: '+localAt(w.reset_at))+'</small></div>';
 }
 return '<section class="quota-card" id="work-quota" aria-labelledby="quota-title"><div class="quota-title"><h2 id="quota-title">Общий лимит Work / Codex</h2>'+
   '<p>Один пул, не расходы отдельных агентов.</p></div><div class="quota-windows">'+period('five_hour','5 часов')+
   period('weekly','Неделя')+'</div><p class="quota-meta">'+
   (q.state==='INVALID_FILE'?'Файл снимка не принят.':q.at?'Снимок '+e(quotaClock(q))+' · '+text(q.source)+' · '+text(q.basis):'Локальный снимок ещё не записан.')+'</p></section>';
}
function boardTaskStatus(t){
 if(!['MEASURED','REPORTED'].includes(t.basis))return 'unknown';
 if(t.status==='RUNNING')return certain(t)?'running':'unknown';
 if(['DONE','COMPLETED'].includes(t.status))return 'completed';
 if(['WAITING','BLOCKED','FAILED'].includes(t.status))return certain(t)?'waiting':'unknown';
 return t.status==='PLANNED'?'planned':'unknown';
}
function boardRow(t,sub=false){
 const k=boardTaskStatus(t);
 const summary=t.activity_last||t.stage||t.last;
 const basis=({REPORTED:'по отчёту',MEASURED:'по измеренному сигналу',ESTIMATED:'оценка'})[t.basis]||'без подтверждения';
 return selectButton(taskId(t),'direction-task listrow'+(sub?' subtask':''),
  '<span class="direction-dot">'+(sub?'↳':dot(k))+'</span><span class="direction-name"><strong>'+e(plainName(t))+
  '</strong><p>'+text(summary,'Этап не указан')+'</p>'+
  (t.next?'<p class="direction-next">Дальше: '+e(t.next)+'</p>':'')+
  '<small>'+text(t.source,'источник не указан')+' · '+e(basis)+' · '+e(agentAge(t.at))+'</small></span>'+
  '<span class="direction-state">'+e(boardLabels[k])+
  (t.estimate&&progress(t)[1]==='ESTIMATED'?'<br><small title="'+e(t.estimate.source+' · '+localAt(t.estimate.at))+'">≈'+e(t.estimate.pct)+'% · оценка</small>':'')+
  '</span>');
}
function boardNow(){
 const running=agentRowsNow().filter(a=>a.group==='running');
 const agent=running.find(a=>agentLink(a))||running[0];
 const task=agent?agentLink(agent):product().find(t=>boardTaskStatus(t)==='running');
 const signal=agent||task;
 if(!signal)return '<div class="workspace-now empty-now"><b>Сейчас</b><span>Нет свежего подтверждения активной работы.</span></div>';
 const title=task?plainName(task):signal.title||signal.task;
 const step=agent?.stage||task?.stage||agent?.activity_last||agent?.last||task?.activity_last||task?.last;
 const next=agent?.next||task?.next;
 return '<section class="workspace-now" aria-labelledby="workspace-now-title"><h2 id="workspace-now-title">Сейчас в работе</h2>'+
   '<button type="button" class="workspace-live listrow" data-go="select:'+e(taskId(signal))+'">'+dot('running')+'<span><strong>'+e(title)+'</strong><p>'+
   (agent&&task?e(agent.title||agent.task)+' · ':'')+text(step,'Этап не указан')+'</p>'+
   '<p class="direction-next">Дальше: '+text(next,'не указано')+'</p></span><span class="workspace-now-age"><small>'+
   text(signal.source,'источник не указан')+'</small><small>'+e(agentAge(signal.at))+'</small></span></button></section>';
}
function board(){
 const workspace=data.workspace||{};
 const groups=workspace.directions||[];
 const tasks=product(), byWork=new Map(tasks.map(t=>[t.project+'/'+t.task,t]));
 const byAgent=new Map(agentRowsNow().map(t=>[t.task,t]));
 const rows=groups.map(g=>({
   ...g,tasks:g.tasks.map(x=>({record:byWork.get(x.project+'/'+x.task),parent:x.parent})).filter(x=>x.record),
   agents:g.agents.map(id=>byAgent.get(id)).filter(Boolean)
 }));
 const firstOpen=(rows.find(g=>g.agents.some(a=>a.group==='running')||g.tasks.some(t=>boardTaskStatus(t.record)==='running'))||
   rows.find(g=>g.tasks.length||g.agents.length))?.id;
 function group(g){
   const counts=Object.fromEntries(Object.keys(boardLabels).map(k=>[k,g.tasks.filter(x=>boardTaskStatus(x.record)===k).length]));
   const agents=g.agents.slice().sort((a,b)=>['running','waiting','completed','stale','unknown'].indexOf(a.group)-['running','waiting','completed','stale','unknown'].indexOf(b.group));
   const ar=agents.filter(x=>x.group==='running').length, ac=agents.filter(x=>x.group==='completed').length;
   const lead=agents.find(x=>x.group==='running')||g.tasks.find(x=>boardTaskStatus(x.record)==='running')?.record;
   const opened=Object.hasOwn(state.collapsed,'dir.'+g.id)?!state.collapsed['dir.'+g.id]:g.id===firstOpen;
   const filter=state.directionFilters?.[g.id]||'all';
   const displayed=g.tasks.filter(x=>filter==='all'||boardTaskStatus(x.record)===filter);
   const id=x=>x.record.project+'/'+x.record.task;
   const selected=new Set(displayed.map(id));
   const roots=displayed.filter(x=>!x.parent||!selected.has(x.record.project+'/'+x.parent));
   const children=new Map();
   for(const x of displayed)if(x.parent){const key=x.record.project+'/'+x.parent;
     children.set(key,[...(children.get(key)||[]),x]);}
   const prefs=['all','running','waiting','completed','unknown','planned'].filter(k=>k==='all'||counts[k]||filter===k);
   const tabs=prefs.map(k=>'<button type="button" class="direction-filter" data-go="direction:'+e(g.id)+':'+k+
    '" aria-pressed="'+(k===filter)+'">'+(k==='all'?'Все задачи':e(boardLabels[k]))+'</button>').join('');
   return '<details class="direction" data-group="dir.'+e(g.id)+'" '+(opened?'open':'')+'><summary id="dir-head-'+e(g.id)+'" aria-label="'+e(g.title)+'">'+
    ico('chevron')+'<span class="direction-title"><strong>'+e(g.title)+'</strong><small>'+
    (lead?'Сейчас: '+e(lead.stage||lead.activity_last||lead.title||lead.task):'Нет подтверждённой работы сейчас')+'</small></span>'+
    '<span class="direction-summary"><span><b>'+counts.running+'</b> в работе · <b>'+counts.waiting+'</b> ждут · <b>'+counts.completed+'</b> готово</span>'+
    '<small>'+(agents.length?'Агенты: '+ar+' работают · '+ac+' завершили':'Нет привязанных сигналов агентов')+'</small></span></summary>'+
    '<div class="direction-content"><div class="direction-tabs" aria-label="Фильтр задач">'+tabs+'</div>'+
    (displayed.length?roots.map(x=>boardRow(x.record,Boolean(x.parent))+(children.get(id(x))||[]).map(c=>boardRow(c.record,true)).join('')).join(''):'<p class="direction-empty">В этом срезе нет задач.</p>')+
    (agents.length?'<h3 class="direction-agents-title">Агенты по отчётам</h3>'+agents.slice(0,8).map(agentRow).join('')+
      (agents.length>8?button('Все наблюдения','agent:resources:all','arrow','btn'):''):'')+'</div></details>';
 }
 return '<section class="direction-board" id="directions-board" aria-labelledby="directions-title"><div class="direction-heading"><div><h2 id="directions-title">Направления</h2>'+
   '<p>Откройте направление, чтобы увидеть задачи, исполнителей и следующий шаг.</p></div><div class="direction-links">'+
   button('Все задачи','view:processes','list','plain-link')+button('Все агенты','agent:resources:all','resource','plain-link')+'</div></div>'+
   (String(workspace.direction_input||'').startsWith('INVALID')?'<p class="notice">Настройка направлений не принята; показана безопасная группировка.</p>':'')+
   rows.map(group).join('')+'</section>';
}
function beginnerOverview(){
 const r=data.operator?.release||{};
 return '<div class="easy-page">'+heading('Главное сейчас','Что идёт, где нужен ваш ответ и чего мы ждём.',simpleMode())+
  (decisionCount()?actionStrip():'')+boardNow()+quotaCard()+board()+
  '<button type="button" class="releasebar" data-go="release"><span><small>Проверки перед выпуском</small><br><b>'+
   e(r.decision==='NO-GO'?'Выпуск пока не готов':r.decision==='GO'?'Можно выпускать':'Готовность не подтверждена')+'</b></span>'+ico('arrow')+'</button></div>';
}

function simpleGroup(name,rows,emptyText,collapse=false){
 const show=rows.length?rows.map(beginnerRow).join(''):'<p class="easy-empty">'+e(emptyText)+'</p>';
 if(collapse)return '<details class="group easy-complete" data-group="completed" '+(state.collapsed.completed?'':'open')+'><summary>'+ico('chevron')+'<b>'+e(name)+'</b><span class="n">'+rows.length+'</span></summary>'+show+'</details>';
 return '<section class="easy-section"><div class="easy-heading"><h2>'+e(name)+'</h2><span class="easy-count">'+rows.length+'</span></div>'+show+'</section>';
}
function beginnerProcesses(){
 const rows=beginnerTasks().filter(t=>!relatedOpen(t));
 const active=rows.filter(t=>t.status==='RUNNING'&&certain(t));
 const done=rows.filter(t=>classify(t)==='completed');
 const waiting=rows.filter(t=>['waiting','blocked','planned'].includes(classify(t)));
 const uncertain=rows.filter(t=>!active.includes(t)&&!done.includes(t)&&!waiting.includes(t));
 const matches=k=>!state.filter||state.filter===k||(k==='waiting'&&['blocked','planned','unknown'].includes(state.filter));
 const clear=state.filter?button('Все задачи','clear-easy','','btn'):'';
 return '<div class="easy-page">'+heading('Задачи без лишнего','Сначала решения, затем работа. Источник и доказательства открываются по строке.',simpleMode())+
 actionStrip()+'<div class="toolbar easy-toolbar"><div class="toolrow">'+projectFilter()+
 '<input id="process-search" class="filter" data-setting="query" type="search" value="'+e(state.query||'')+'" placeholder="Найти задачу" aria-label="Поиск по задачам">'+clear+'</div>'+
 (state.filter?'<span class="secondary">Фильтр: '+e(groups[state.filter]||state.filter)+'</span>':'')+'</div>'+
 (matches('running')?simpleGroup('Сейчас',active,'Нет подтверждённых задач в работе.'):'')+
 (matches('waiting')?simpleGroup('Ждём внешнее',waiting,'Внешних ожиданий не видно.'):'')+
 (uncertain.length&&(!state.filter||state.filter==='unknown')?simpleGroup('Статус не подтверждён',uncertain,''):'')+
 updatesStrip()+
 (matches('completed')?simpleGroup('Готово',done,'Готовых задач пока нет.',true):'')+'</div>';
}

const renderer={overview:()=>state.simple?beginnerOverview():overview(),processes:()=>state.simple?beginnerProcesses():processes(),inbox,blockers,errors,timeline,resources,projects};
function inspectHead(title){
 return '<div class="inspect-head"><span class="label">'+ico('split')+e(title)+'</span><button type="button" class="ico-btn" data-go="close" title="Закрыть панель (Esc)" aria-label="Закрыть подробности">'+ico('close')+'</button></div>';
}
const section=(label,content)=>'<section class="d-section"><h3>'+e(label)+'</h3>'+content+'</section>';
const fact=(name,value)=>'<dt>'+e(name)+'</dt><dd>'+value+'</dd>';
const controls=(...buttons)=>'<div class="toolrow">'+buttons.join('')+'</div>';
function agentInspector(t){
 const r=agentRowsNow().find(row=>row.task===t.task);
 if(!r)return inspectHead('Агент')+'<div class="pane-content">'+empty('Нет наблюдения')+'</div>';
 const linked=agentLink(r);
 return inspectHead('Агент')+'<div class="pane-content"><h2>'+e(r.title||r.task)+'</h2>'+
  '<p class="subhead">'+badge(agentNotes[r.group]||'Статус не подтверждён',r.group==='running'?'good':'')+' · '+text(r.status)+'</p>'+
  '<dl class="facts">'+fact('Проект',r.work_project?e(projectName(r.work_project)):'Не связан в отчёте')+
  fact('Задача',linked?e(plainName(linked)):text(r.work_task,'Не связана в отчёте'))+
  fact('Этап',text(r.stage))+fact('Модель',text(r.model))+fact('Сигнал',localAt(r.at)+' · '+e(agentAge(r.at)))+
  fact('Источник',text(r.source))+fact('Основание',e(agentBasis(r))+' · '+text(r.basis))+
  fact('Свежесть',e({FRESH:'Свежее наблюдение',STALE:'Устарело',UNKNOWN:'Неизвестно'}[r.freshness]||'Неизвестно'))+'</dl>'+
  section('Последнее действие','<p>'+text(r.activity_last||r.last,'Нет отдельной записи о последнем действии')+'</p>'+
  (r.activity_last?'<p><small>'+text(r.activity_source,'')+' · '+text(r.activity_basis,'')+' · '+localAt(r.activity_at)+'</small></p>':''))+
  section('Следующий шаг','<p>'+text(r.next,'Следующий шаг не указан в отчёте')+'</p>')+
  (linked?section('Связанная работа',button('Открыть задачу','task:'+taskId(linked),'arrow')):'')+
  '<p class="localnote">Показан последний сигнал, а не наблюдение процесса в реальном времени.</p></div>';
}
function taskInspector(t){
 const b=blocked(t), p=progress(t), deps=t.dependencies||[], events=(data.timeline||[]).filter(r=>related(r,t)).slice(0,7);
 const errors=(data.errors||[]).filter(r=>related(r,t)).slice(0,4);
 const next=b&&String(t.at)<String(b.at)?b.next:(t.next||b?.next);
 const wait=t.status==='WAITING'||t.status==='BLOCKED';
 const counters=Object.entries(t.counters||{});
 return inspectHead('Задача')+'<div class="pane-content"><h2>'+e(t.title||t.task)+'</h2><p class="subhead mono">'+e(t.project+'/'+t.task)+'</p>'+
 '<dl class="facts">'+fact('Статус',badge(badges[t.status]||t.status,classify(t)==='blocked'?'bad':''))+
 fact('Ответствен.',text(t.owner))+fact('Этап',text(t.stage))+fact('Процент',p[0]===null?'Неизвестно':p[0]+'% <small>'+e(p[1])+'</small>')+
 (wait?fact(state.simple?'Чего ждём':'Waiting for',text(b?.reason||t.stage,'Причина ожидания не указана')):'')+fact('Обновлено',localAt(t.at))+
 (t.duration_s!=null?fact('Длительность',e(Math.floor(t.duration_s/60))+' мин'):'')+'</dl>'+
 section('Последнее действие','<p>'+text(t.activity_last||t.last,'Квитанции не содержат действий')+'</p>')+
 section('Следующий шаг','<p>'+text(next,'Следующий шаг не указан')+'</p>')+
 (t.estimate?section('Оценка, не замер','<p>≈'+e(t.estimate.pct)+'% · '+text(t.estimate.reason)+'</p><p>'+
   text(t.estimate.source)+' · '+localAt(t.estimate.at)+' · ESTIMATED</p>'):'')+
 section('Зависимости и подзадачи',deps.length?'<ul>'+deps.map(d=>'<li>'+e(d)+'</li>').join('')+'</ul><p>Подзадачи отдельно не зарегистрированы.</p>':'<p>В квитанциях не указаны.</p>')+
 (counters.length?section('Счётчики квитанций','<ul>'+counters.map(([k,n])=>'<li>'+e(k.replaceAll('_',' '))+': '+e(n)+'</li>').join('')+'</ul>'):'')+
 section('История',events.length?'<ol>'+events.map(r=>'<li><small>'+localAt(r.at)+'</small> · '+e(change(r))+'</li>').join('')+'</ol>':'<p>История отсутствует.</p>')+
 section('Логи и ошибки', errors.length?errors.map(r=>button((wasResolved(r)?'Закрыто: ':oldError(r)?'История: ':'')+r.data.simple,'select:'+errorId(r),'error','plain-link')).join(''):'<p>Только санитизированные квитанции. Сырые журналы не читаются.</p>')+
 section('Источник и доказательство','<p>'+text(t.activity_source||t.source)+' · '+text(t.basis)+' · '+(certain(t)?'свежая квитанция':'устарела или не подтверждена')+'</p>'+
 (t.model?'<p>Модель: '+e(t.model)+'</p>':'')+(t.result?'<p class="mono">'+e(t.result)+'</p>':'<p>Артефакт в квитанции не указан.</p>'))+'</div>';
}
function decisionInspector(d){
 const ini=decId(d), n=local(d);
 const rel=taskList().find(t=>related(t,d));
 const events=(data.timeline||[]).filter(r=>r.kind==='inbox'&&related(r,d)&&r.data?.id===d.id).slice(0,7);
 const log=(n.log||[]).slice(-6).reverse();
 let actions='';
 if(!d.closed){
  actions=controls(button(n.read?'Пометить непрочитанным':'Пометить прочитанным','review:'+ini,'check'),
   button('Отложить на час','snooze:'+ini,'time'),
   inboxClass(d)==='resolved'?button('Вернуть в Inbox','return:'+ini,'inbox','btn strong'):button('Решённым локально','resolve:'+ini,'check','btn strong'),
   inboxClass(d)==='snoozed'?button('Вернуть в Inbox','return:'+ini,'inbox'):'');
 }
 const acceptance=d.closed&&d.outcome==='accepted';
 return inspectHead('Решение')+'<div class="pane-content"><h2>'+e(titleDecision(d))+'</h2>'+
 '<p class="subhead">'+badge(label(d),d.closed?'good':'')+'</p>'+
 '<dl class="facts">'+fact('Ответствен.',text(d.owner))+fact('Обновлено',localAt(d.at))+fact('Источник',text(d.source))+
 (fact('Исполнение',rel?text(badges[rel.status]||rel.status):'Статус задачи не указан'))+'</dl>'+
 (acceptance?'<p class="notice">Решение касается только указанного действия. Оно не означает оплату, выкладку или завершение исполнения.</p>':'')+
 section('Следующий шаг','<p>'+text(d.next,'Не указан в квитанции')+'</p>')+
 (actions?section('Локальные действия',actions+'<p class="localnote">Отметка меняет только ваш Inbox. Факты, разрешения и выполнение не изменятся.</p>'):'')+
 section('Связанная работа',(rel?button('Открыть задачу','task:'+taskId(rel),'arrow','btn'):'<p>Задача не найдена в квитанциях.</p>'))+
 section('История решения',(events.length||log.length?'<ol>'+events.map(r=>'<li><small>'+localAt(r.at)+'</small> · '+e(change(r))+'</li>').join('')+
 log.map(r=>'<li><small>'+localAt(r.at)+'</small> · '+e(r.label)+' <small>(только браузер)</small></li>').join('')+'</ol>':'<p>Нет событий.</p>'))+'</div>';
}
function errorInspector(r){
 const x=r.data, done=r.resolution;
 return inspectHead('Ошибка')+'<div class="pane-content"><h2>'+text(x.simple)+'</h2><p class="subhead">'+text(x.component,'')+' · '+localAt(r.at)+'</p>'+
 (done?section('Закрыто по отчёту','<p>'+text(done.reason)+'</p><p>'+e(done.source)+' · '+e(done.basis)+' · '+localAt(done.at)+'</p>'):
 section('Открытая запись','<p>'+(oldError(r)?'Исторический сигнал; текущая ошибка не подтверждена. Нет отдельного отчёта о закрытии.':'Нет отдельного отчёта о закрытии.')+'</p>'))+
 (done?(x.next?section('Следующий шаг на момент ошибки','<p>'+text(x.next)+'</p>'):''):section('Следующий шаг','<p>'+text(x.next)+'</p>'))+
 section('Технические детали','<p>'+text(x.technical)+'</p>')+
 section('Санитизированная выдержка',x.excerpt?'<pre>'+e(x.excerpt)+'</pre>':'<p>Безопасная выдержка не приложена.</p>')+
 section('Источник оригинала','<p>'+e(r.source)+' · '+e(r.basis)+'</p>')+'</div>';
}
function eventInspector(r){
 return inspectHead('Событие')+'<div class="pane-content"><h2>'+e(change(r))+'</h2><p class="subhead">'+localAt(r.at)+' · '+e(r.source)+' · '+e(r.basis)+'</p>'+
 section('Следующий шаг','<p>'+text(r.data?.next)+'</p>')+
 (r.data?.result?section('Артефакт','<p class="mono">'+e(r.data.result)+'</p>'):'')+
 section('Объект','<p>'+e(taskName(r.project,r.task))+'</p>'+button('Перейти к задаче','task:t:'+r.project+'/'+r.task,'arrow'))+'</div>';
}
function blockerInspector(b){
 return inspectHead('Блокировка')+'<div class="pane-content"><h2>'+e(taskName(b.project,b.task))+'</h2><p class="subhead">'+text(b.owner)+' · с '+localAt(b.since)+'</p>'+
 section('Waiting for','<p>'+text(b.reason)+'</p>')+section('Далее','<p>'+text(b.next)+'</p>')+
 section('Источник','<p>'+text(b.source)+' · '+text(b.basis)+'</p>'+button('Открыть задачу','task:t:'+b.project+'/'+b.task,'arrow'))+'</div>';
}
function releaseInspector(){
 const r=data.operator?.release||{}, o=data.operator||{};
 const parts=[inspectHead('Допуск к выпуску'),'<div class="pane-content"><h2>'+e(r.decision||'UNKNOWN')+'</h2><p class="subhead">'+e(r.health||'UNKNOWN')+' · '+localAt(r.at)+'</p>',
 section('Релизные гейты','<p>'+Object.entries(r.counts||{}).map(([k,v])=>e(k)+': '+v).join(' · ')+'</p>'),
 section('Источник и отпечаток','<p class="mono">'+text(r.source)+'</p><p class="mono">'+text(r.fingerprint)+'</p><p>'+
 (r.fingerprint_match===true?'Закреплённый набор совпал.':r.fingerprint_match===false?'Отпечаток не совпадает.':'Версия не подтверждена.')+'</p>'+
 (o.checkpoint?.fingerprint?'<p>'+(o.checkpoint.fingerprint===r.fingerprint?'Тот же набор, что при отметке.':'Набор отличается от отметки просмотра.')+'</p>':'<p>Для базы сравнения: dashboard.cmd --mark.</p>'))];
 parts.push(section('Ближайшие проверки',(r.top||[]).map(g=>'<p>'+badge(g.state,g.state==='FAIL'||g.state==='BLOCKED'?'bad':'')+' <b>'+e(g.component+'/'+g.gate)+'</b>: '+e(g.reason)+'</p><p class="mono">'+text(g.evidence?.path,'Нет закреплённого отчёта')+':'+e(g.evidence?.line||'—')+'</p>').join('')||'<p>Нет подтверждений.</p>'));
 parts.push(section('Проверка SHA',(r.pins||[]).map(p=>'<p>'+e(p.component)+' · '+e(p.check)+' · '+text(p.version,'')+'</p><p class="mono" title="'+e(p.expected)+' / '+e(p.actual)+'">'+text(p.expected?.slice(0,12),'—')+' → '+text(p.actual?.slice(0,12),'—')+'</p>').join('')||'<p>Нет закреплённых отпечатков.</p>'));
 return parts.join('')+'</div>';
}
function inspectorBody(){
 if(state.selected==='release')return releaseInspector();
 if(state.selected?.startsWith('p:')&&projectIds().includes(state.selected.slice(2)))return projectInspector(state.selected.slice(2));
 const t=currentTask(); if(t)return t.project==='observed-agents'?agentInspector(t):taskInspector(t);
 const d=currentDecision();if(d)return decisionInspector(d);
 const r=currentError();if(r)return errorInspector(r);
 const v=currentEvent();if(v)return eventInspector(v);
 const b=(data.blockers||[]).find(x=>'b:'+x.project+'/'+x.task+'/'+x.id===state.selected);
 if(b)return blockerInspector(b);
 return inspectHead('Детали')+'<div class="pane-content">'+empty('Выберите запись','Здесь будут причина, источник и следующий шаг.')+'</div>';
}
function mutableStore(action,key){
 const x=(data.decisions||[]).find(d=>decId(d)===key);
 if(!x||x.closed)return;
 const n=local(x), event={at:new Date().toISOString()};
 if(action==='review'){n.read=!n.read;event.label=n.read?'Просмотрено':'Отметка чтения снята';}
 if(action==='snooze'){n.wake=Date.now()+3600000;n.state='snoozed';event.label='Отложено на час';}
 if(action==='resolve'){n.state='resolved';n.wake=0;n.read=true;event.label='Inbox: обработано локально';}
 if(action==='return'){n.state='open';n.wake=0;event.label='Возвращено в локальный Inbox';}
 n.log=[...(n.log||[]),event].slice(-30);
 state.notify[key]=n;
 const cat=inboxClass(x);
 if(state.view==='inbox'&&action!=='review')state.tab=cat;
 save(); draw({detail:true});
}
function focusMatch(p){
 if(!p)return;
 if(p.id){$(p.id)?.focus({preventScroll:true});return;}
 const k=p.dataset.select?'select':p.dataset.go?'go':p.dataset.setting?'setting':'';
 if(!k)return;
 const value=p.dataset[k];
 Array.from(document.querySelectorAll('[data-'+k+']')).find(n=>n.dataset[k]===value)?.focus({preventScroll:true});
}
function draw(options={}){
 const previous=document.activeElement, selectedDetails=[...detail.querySelectorAll('details')].map(d=>d.open);
 const y=main.scrollTop, iy=detail.scrollTop;
 app.classList.toggle('slim',Boolean(state.slim)); app.classList.toggle('compact',Boolean(state.compact));
 const displayed=state.inspector||(state.view==='inbox'&&state.inboxPanel);
 detail.hidden=!displayed; app.classList.toggle('has-detail',displayed);
 navigation(); topbar(options.initial);
 main.innerHTML='<div class="page">'+renderer[state.view]()+'</div>';
 refreshRows();
 if(displayed)detail.innerHTML=inspectorBody();
 if(!options.reset)main.scrollTop=y; else main.scrollTop=0;
 if(displayed){
   if(!options.detail)detail.scrollTop=iy; else detail.scrollTop=0;
   if(!options.detail)detail.querySelectorAll('details').forEach((d,i)=>{if(selectedDetails[i])d.open=true;});
 }
 footer();if(!options.reset)focusMatch(previous);
}
function refreshRows(){rowSet=[...main.querySelectorAll('[data-select]')].filter(n=>!n.closest('details:not([open])'));}
function pick(id,{jump=false}={}){
 state.selected=id; state.inspector=true;
 if(jump){state.view='processes';state.filter='';state.project='';state.query='';
  const t=taskList().find(x=>taskId(x)===id); if(t)state.collapsed[classify(t)]=false;
 }
 save();draw({detail:true,reset:jump});
 if(jump)rowSet.find(n=>n.dataset.select===id)?.scrollIntoView({block:'nearest'});
}
function route(view){
 state.view=view;state.inspector=false;state.selected=null;if(view==='inbox')state.inboxPanel=true;
 save(); draw({reset:true,detail:true}); main.focus({preventScroll:true});
}
function selectIndex(offset){
 if(!rowSet.length)return;
 let index=rowSet.findIndex(n=>n.dataset.select===state.selected);
 index=index<0?(offset<0?rowSet.length-1:0):Math.max(0,Math.min(rowSet.length-1,index+offset));
 const id=rowSet[index]?.dataset.select; if(!id)return;
 pick(id);
 const node=rowSet.find(n=>n.dataset.select===id);
 node?.focus({preventScroll:true}); node?.scrollIntoView({block:'nearest'});
}
function closeInspector(){
 state.inspector=false;state.selected=null;if(state.view==='inbox')state.inboxPanel=false;save();draw({detail:true}); main.focus({preventScroll:true});
}
function command(action){
  const dp=action.match(/^direction:([a-z0-9][a-z0-9_.-]{0,63}):(all|running|waiting|completed|unknown|planned)$/);
 if(dp){
  state.directionFilters={...state.directionFilters,[dp[1]]:dp[2]};
  state.collapsed['dir.'+dp[1]]=false;save();draw();return;
 }
 const ap=action.match(/^agent:(overview|resources):(current|all|running|waiting|completed|stale|unknown)$/);
  if(ap){
   state[ap[1]==='overview'?'agentOverview':'agentResource']=ap[2];
   if(state.view!==ap[1]){route(ap[1]);$('agent-activity')?.scrollIntoView({block:'nearest'});}
   else{save();draw();}
   return;
  }
  if(action.startsWith('view:')){const v=action.slice(5);if(Object.hasOwn(views,v))route(v);return;}
 if(action.startsWith('filter:')){state.filter=action.slice(7);state.project='';route('processes');return;}
 if(action==='error-tab:open'||action==='error-tab:resolved'){
  state.errorTab=action.slice(10);save();draw();return;
 }
 if(action.startsWith('tab:')){state.tab=action.slice(4);state.selected=null;state.inspector=false;save();draw({reset:true,detail:true});return;}
 if(action.startsWith('task:')){pick(action.slice(5),{jump:true});return;}
 if(action.startsWith('select:')){pick(action.slice(7));return;}
 const m=action.match(/^(review|return|snooze|resolve):(.+)$/);
 if(m){mutableStore(m[1],m[2]);return;}
 if(action==='mode'){state.simple=!state.simple;save();draw();return;}
 if(action==='clear-easy'){state.filter='';save();draw();return;}
 if(action==='release'){pick('release');return;}
 if(action==='close'){closeInspector();return;}
 if(action==='slim'||action==='compact'){state[action]=!state[action];save();draw();return;}
 if(action==='palette'){showPalette();return;}
 if(action==='sync'){sync(true);return;}
}
function showPalette(){
 $('palette-query').value='';pFocus=0;paintPalette();
 if(!palette.open)palette.showModal();$('palette-query').focus();
}
function paintPalette(){
 const q=$('palette-query').value.trim().toLocaleLowerCase();
 const sectionItems=Object.entries(views).filter(([k,[v]])=>searched(q,k,v)).map(([k,[v]])=>({title:v,kind:'Раздел',go:'view:'+k}));
 const taskItems=taskList().filter(t=>searched(q,t.title,t.project,t.stage,t.owner,t.task)).slice(0,12).map(t=>({title:t.title||t.task,kind:t.project,go:t.project==='observed-agents'?'select:'+taskId(t):'task:'+taskId(t)}));
 pItems=[...sectionItems,...taskItems].slice(0,18);
 pFocus=Math.min(Math.max(0,pFocus),Math.max(0,pItems.length-1));
 $('palette-results').innerHTML=pItems.map((r,i)=>'<button type="button" class="cmd" data-palette="'+i+'" aria-selected="'+(pFocus===i)+'"><span>'+e(r.title)+'</span><small>'+e(r.kind)+'</small></button>').join('')||empty('Не найдено');
}
function pickPalette(index){
 const p=pItems[index];if(!p)return; palette.close();command(p.go);
}
function editing(){
 const active=document.activeElement;
 return palette.open||active?.matches('input,select,textarea,[contenteditable=true]')||Date.now()-activity<1100||
        (window.getSelection()&&!window.getSelection().isCollapsed);
}
async function sync(force=false){
 if(offline){syncState='Снимок';topbar(false);return;}
 if(document.hidden&&!force||busy||(!force&&editing()))return;
 busy=true;const stamp=activity;if(force){syncState='Сверяю…';topbar(false);}
 try{
  const headers=snapshotTag&&!force?{'If-None-Match':snapshotTag}:{};
  const response=await fetch('/snapshot',{mode:'same-origin',credentials:'same-origin',cache:'no-store',headers});
  if(response.status===304){
   if(!force&&(stamp!==activity||editing()))return;
   syncState='';lastPoll=new Date().toISOString();footer();return;
  }
  if(!response.ok)throw Error('Local snapshot');
  const next=await response.json();
  if(!force&&(stamp!==activity||editing()))return;
  snapshotTag=response.headers.get('ETag');
  const previous=new Set((data.timeline||[]).map(changedKey));
  const arrivals=(next.timeline||[]).filter(r=>r.project!=='observed-agents'&&!previous.has(changedKey(r)));
  if(arrivals.length)incoming=[...arrivals,...incoming].slice(0,20);
  data=next;syncState='';lastPoll=new Date().toISOString();freshSeq++;
  app.dataset.refreshSequence=String(freshSeq);draw();
}catch{syncState='Нет связи';if(['overview','resources'].includes(state.view)&&!editing())draw();else{topbar(false);footer();}}
 finally{busy=false;}
}
document.addEventListener('click',ev=>{
 const a=ev.target.closest('[data-go],[data-select],[data-palette]');
 if(!a)return;activity=Date.now();
 if(a.dataset.palette!==undefined)pickPalette(Number(a.dataset.palette));
 else if(a.dataset.select)pick(a.dataset.select);
 else command(a.dataset.go);
});
document.addEventListener('change',ev=>{
 const k=ev.target.dataset.setting;if(!k)return;
 state[k]=ev.target.value;save();draw({reset:true});
});
document.addEventListener('toggle',ev=>{const g=ev.target.dataset?.group;if(!g||ev.target.isConnected===false)return;state.collapsed[g]=!ev.target.open;save();refreshRows();},true);
document.addEventListener('input',ev=>{
 const el=ev.target;if(el.id!=='process-search')return;
 state.query=el.value;
 const at=el.value.length;
 save();draw();
 const replacement=$('process-search');
 replacement?.focus({preventScroll:true});
 try{replacement?.setSelectionRange(at,at);}catch{}
});
$('palette-query').addEventListener('input',()=>{pFocus=0;paintPalette();});
document.addEventListener('keydown',ev=>{
 activity=Date.now();
 if((ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==='k'){ev.preventDefault();showPalette();return;}
 if(palette.open){
  if(['ArrowDown','ArrowUp'].includes(ev.key)){ev.preventDefault();pFocus+=ev.key==='ArrowDown'?1:-1;paintPalette();$('palette-results').querySelector('[aria-selected=true]')?.scrollIntoView({block:'nearest'});}
  if(ev.key==='Enter'){ev.preventDefault();pickPalette(pFocus);}return;
 }
 if(ev.target.matches('input,select,textarea,[contenteditable=true]'))return;
 const k=ev.key.toLowerCase();
 if(k==='escape'){ev.preventDefault();closeInspector();return;}
 if(['arrowdown','arrowup','j','k'].includes(k)&&rowSet.length){ev.preventDefault();selectIndex(['j','arrowdown'].includes(k)?1:-1);return;}
 if(k==='enter'&&ev.target===main&&rowSet.length){ev.preventDefault();pick(state.selected||rowSet[0].dataset.select);}
});
document.addEventListener('pointerdown',()=>{activity=Date.now();},true);
draw({initial:true,detail:true});
if(!offline){
 window.setInterval(()=>sync(),SNAPSHOT_INTERVAL_MS);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)sync();});
}
})();
