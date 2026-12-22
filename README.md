# Shindo Control Lite

**A lightweight, local-first control panel for agent-assisted software development.**

Shindo turns structured development updates into a searchable dashboard, decision inbox, timeline and terminal view. It is designed to answer: What changed? What is blocked? What is waiting for me? What is actually verified?

It does not run agents, read provider conversations, consume AI tokens, or guess quota usage. Updates are imported from local files, and missing evidence remains unknown.

> Early release (Lite). The dashboard is currently Russian-language; this documentation and CLI are in English. No account, API key, server or package installation is needed.

![Shindo Control Lite overview with explicitly fictional demo data](docs/demo.png)

_Screenshot: synthetic demonstration only, not a real workspace._

## Quick start with your Dot (copy & paste)

> [!TIP]
> If you use ChatGPT Dots or another computer-enabled AI assistant, paste this prompt into your own assistant. It must have permission to access your computer and selected repositories. The dashboard reads real local receipts; it cannot automatically inspect private conversations, agent context, or limits.

<details open>
<summary><strong>🇷🇺 Готовый промпт для Dots</strong></summary>

```text
Установи и настрой Shindo Control Lite из репозитория
https://github.com/KepiDev/shindo-control-lite на моём компьютере.

1. Изучи README и исходники, проверь зависимости, установи и запусти панель.
2. Изучи мои текущие проекты и рабочие процессы. Адаптируй workflow, статусы задач, приоритеты, блокировки и Inbox под меня.
3. Настрой автоматическое обновление данных через локальные JSONL-отчёты агентов и интеграцию с Markdown-документацией и Git. Показывай только реальные данные, не выдумывай проценты или активность.
4. Оптимизируй синхронизацию без лишнего расхода AI-лимитов. Не переносить чужие приватные данные или токены.
5. Проверь работоспособность, запусти тесты и открой готовую панель.

Работай автономно. Цель: персональный центр управления моими проектами и AI-агентами, который не нужно обновлять вручную.
```

</details>

<details>
<summary><strong>🇬🇧 English prompt</strong></summary>

```text
Install and configure Shindo Control Lite from https://github.com/KepiDev/shindo-control-lite on my computer. Read the README and source, verify requirements, install and launch it. Inspect only my authorized projects and adapt the workflow, statuses, priorities, blockers and Inbox. Set up local JSONL agent receipts and authorized Markdown/Git metadata, using actual evidence only. Minimize redundant AI polling and never copy anyone else's private information, credentials or tokens. Run the tests and open the working dashboard. Work autonomously; the goal is a personalized control center that does not require manual data entry.
```

</details>

The assistant should use only the workspace you authorize. Keep the service loopback-only, do not mix demo data into real receipts, and mark unavailable provider telemetry as unknown.

---

## Quick start (Windows)

Requirements: Python 3.11+ (the standard library only) and a modern browser. Git is optional for local repository metadata. Tested on Windows with Python 3.14; portable Python entrypoints are supplied for other systems, but those platforms have not been independently verified.

1. Clone the public repository or download its source ZIP:

   ```powershell
   git clone https://github.com/KepiDev/shindo-control-lite.git
   cd shindo-control-lite
   python --version
   ```

2. Open the dashboard:

   ```powershell
   .\dashboard.cmd
   ```

   It opens http://127.0.0.1:17639/ locally (the command prints the actual address). Stop it with Ctrl+C. Use `python -B dashboard.py --help` for flags; `--no-open` starts the server without opening a browser, `--port 17640` selects another free loopback port, and `--once` writes a standalone local snapshot.

3. New installs show an empty workspace. To explore with **fictional demonstration data only**, run this command in a fresh checkout, then start the dashboard:

   ```powershell
   python -B examples/demo_receipts.py --output inbox/receipts.jsonl
   .\dashboard.cmd
   ```

   The example refuses to overwrite an existing receipt file. Do not mix demo data into your real workspace. Remove or isolate the demo checkout when done (its generated state is local and ignored by Git).

## What the interface shows

- **Overview:** work grouped into configurable directions, actionable decisions, recent changes, and a separate observed-agent panel. Expand the inspector for context and evidence.
- **Processes:** per-task status, reported progress and ownership; stale reports do not mean a currently running process.
- **Inbox:** open, deferred and resolved decisions. Browser review/snooze markers do not modify execution state or authorize a purchase or release.
- **Blockers, Errors, Timeline:** inspect the next action, sanitized error summaries, and chronological receipts. The checkpoint helps identify changes since your last review.
- **Projects:** project identities discovered from validated receipts and optional explicitly configured local repositories.
- **Resources:** evidence-channel freshness; one shared Work/Codex quota snapshot may be entered locally, but unknown quota, context windows, and unobserved agents are never invented. The optional release report adapter shows evidence from another system rather than rerunning QA.

## Connect your own task updates

Shindo's interchange format is UTF-8 JSON Lines (`JSONL`), one version-1 object per line. The default feed is `inbox/receipts.jsonl`. An agent, test wrapper or your own script **must emit the receipt**; there is no automatic integration with Codex, ChatGPT, GitHub or other AI APIs.

Example fictional task (replace the timestamp with the actual UTC time and use unique event IDs):

```json
{"v":1,"source":"build-agent","event_id":"build-001","at":"2025-01-15T12:00:00Z","project":"sample-app","task":"compile","kind":"task","basis":"REPORTED","data":{"title":"Compile sample app","status":"RUNNING","owner":"operator","next":"Run unit tests"}}
```

| Field | Meaning |
| --- | --- |
| `v` | Must be integer 1 |
| `source`, `event_id`, `project`, `task` | Stable lowercase IDs (letters, digits, dot, underscore or hyphen; max 64 characters, start alphanumeric) |
| `at` | ISO 8601 timestamp with timezone; emit actual UTC time, not a future time |
| `kind` | `task`, `activity`, `blocker`, `inbox`, `error` or `milestone` |
| `basis` | `MEASURED`, `REPORTED`, `ESTIMATED` or `UNKNOWN` |
| `data` | Kind-specific object; unsupported fields are rejected |

- Task: required `title`, `status` (RUNNING, WAITING, BLOCKED, DONE, FAILED, COMPLETED, PLANNED, UNKNOWN); optional owner, stage, next, model, dependencies, result. To display `pct`, supply a confirmed integer 0–100 with `progress_verified:true` and measured/reported basis.
- Activity: `metric`, nonnegative integer `count`, `message`. This is a declared increment, not a live system measurement.
- Blocker/Inbox: `id`, `reason`, `owner`, `next`; later close the same ID with `closed:true`. Inbox can use `deferred:true` or a closed outcome accepted, declined or withdrawn. The owner label `operator` is recognized for attention items.
- Error: `simple`; optional `technical`, `severity`, `next`, etc. Only deliberately sanitized excerpts with `sanitized:true` are accepted; never send raw logs or secrets.
- Milestone: `message`, optional `result`, `next`.

Emit once per meaningful state change. Write the feed atomically (temporary file and same-volume replacement); preserve prior receipts when appending. The import is bounded to 4 MiB and transactional. Repeated identical `(source,event_id)` records are ignored; conflicting records with the same identity are rejected. The dashboard periodically rereads changed local receipts, not an external server.

## CLI and local repository adapters

```powershell
.\sc.cmd status
.\sc.cmd ps
.\sc.cmd inbox
.\sc.cmd errors --detail 1
.\sc.cmd logs --today
.\sc.cmd mark
.\sc.cmd logs --away
.\sc.cmd sync inbox\receipts.jsonl
.\sc.cmd --json projects
.\sc.cmd reports
```

On Linux/macOS, substitute `python3 -B sc.py` or `python3 -B dashboard.py`. Use `--help` for all options. Terminal commands work without starting the browser server.

To opt in to local Git and Markdown file metadata for an additional repo, set a JSON map in the dashboard/CLI process environment. Only these explicitly listed roots and the Shindo checkout are inspected; no drive or home-folder scanning.

```powershell
$env:SHINDO_PROJECTS = '{"sample-app":"C:/projects/sample-app"}'
.\dashboard.cmd
```

Use a real absolute path. Git reports commit/branch/dirty status, and selected Markdown files provide hashes and last-modified timestamps, not content. Optionally point the release view at a compatible, explicitly selected local `release-control/out/report.json` with `SHINDO_RELEASE_REPORT`; for CLI release status set `SHINDO_RELEASE_PROJECT` to the corresponding configured project ID. This is a schema-specific adapter, not a generic build or deployment service.

`state/` contains local SQLite data, HTML snapshots and generated Markdown reports (`active-agents.md`, `projects-status.md`); `inbox/` is the input feed. These folders are ignored by Git. Back them up privately if necessary.

## Usage / Использование

### Directions
The default config contains only fictional sample project selectors. For your workspace, create config/directions.local.json (ignored by Git) with version 1 and 3–5 directions, each with a unique id, title and match list:

```json
{"v":1,"groups":[
  {"id":"build","title":"Build","match":["sample-app/build"]},
  {"id":"review","title":"Review","match":["sample-app/review"]},
  {"id":"other-work","title":"Other work","match":["another-project/*"]}
]}
```

Exact selectors take precedence over a project wildcard. Unmatched tasks stay in the automatic fallback direction. Optional task data.parent_task links a child to an existing task in the same project. Invalid config falls back safely; validate with:

```powershell
python -B workspace_data.py validate-directions
```

### Observed agents and shared quota
An observed agent is an explicit task receipt with project "observed-agents". Optional data.work_project and data.work_task associate it with actual work IDs; the task ID is never inferred from a title. Running/waiting counts only include fresh measured/reported observations less than 30 minutes old; stale and unknown observations remain visibly separate. This does not discover live agents or poll a provider.

Record a shared Work/Codex usage snapshot only if you have actually observed it. Replace the placeholder timestamp/percentage with real evidence; omit unavailable windows or reset dates.

```powershell
python -B workspace_data.py quota --at "<actual UTC timestamp>" --five-hour <observed percent> --source codex-usage --basis REPORTED
```

Optional --weekly, --five-reset and --weekly-reset record other independently observed values. This stores only the snapshot in ignored state/work-quota.json, not account/session information. Missing values are unknown, old snapshots are stale after 30 minutes, and passing a reset time does not invent a refreshed balance.

### Кратко по-русски
1. Windows: запустите dashboard.cmd; консоль: sc.cmd status. Linux/macOS: python3 -B dashboard.py / python3 -B sc.py status.
2. Для примера в новой папке запустите python -B examples/demo_receipts.py --output inbox/receipts.jsonl. Это вымышленные данные, не текущие процессы.
3. Подключайте только свои явно выбранные репозитории через SHINDO_PROJECTS и добавляйте структурированные JSONL-отчёты в локальный inbox.
4. Группы работы задаются в config/directions.local.json; родитель задачи указывается через parent_task. Блок наблюдаемых агентов показывает подтверждённые отчёты, а не угадывает количество работающих процессов.
5. Общий лимит Work/Codex записывается только вручную из фактически наблюдавшихся значений командой workspace_data.py quota. Неизвестные/устаревшие данные отмечены явно. Реальные конфигурации, квоты и отчёты не публикуются.

### Fast local sync / Быстрое локальное обновление

The visible modern dashboard checks local `/snapshot` approximately every 2.5 seconds. Unchanged snapshots use HTTP 304 with no body. A changed receipt feed, directions config, quota snapshot or external SQLite commit is picked up on the next active request. No background provider polling; inactive tabs and editing/selection avoid refresh, and the backend does no active work when the dashboard is closed. Ordinary age/Git/release caching is refreshed at approximately 15 seconds on request. Classic mode and TUI are unchanged by fast sync. This improves the display of **already recorded** evidence, not agent telemetry or quota refresh.

Видимая вкладка проверяет локальный `/snapshot` примерно каждые 2,5 секунды. Неизменившийся ответ возвращается как HTTP 304 без тела. Новые локальные квитанции, настройки группировки, квота и внешние изменения SQLite подхватываются при следующем активном запросе. Скрытая вкладка, редактирование и выделение текста сохраняют защиту фокуса. Это не ускоряет получение данных от AI-провайдеров.

### Explicit estimates and error resolutions / Оценки и закрытие ошибок

To record a separate estimated percentage for an existing task, use `kind=estimate`, `basis=ESTIMATED`, integer `estimate_pct` from 0 to 100 and a nonempty reason. Measured or reported progress is not overwritten; estimates cannot create tasks or change execution state. An error is closed only by a matching `error_resolution` identifying the original source/event ID in the same project/task at or after the error timestamp, with `REPORTED` or `MEASURED` basis. Age does not close an error, and resolving an entry does not complete the task. The original remains in history.

Пример — только вымышленные данные. Замените дату, идентификаторы и основание фактической квитанцией, импортируйте проверенный JSONL через `sc.cmd push <file>`. Для завершения ошибки должны совпадать проект, задача, исходные `source`/`event_id`, а дата закрытия не раньше исходной. Оценка не заменяет измерения, не меняет статус и не создаёт задачу.

```json
{"v":1,"source":"demo-review","event_id":"estimate-001","at":"2026-01-02T03:04:05Z","project":"demo-local","task":"build","kind":"estimate","basis":"ESTIMATED","data":{"estimate_pct":60,"reason":"Sample build is done; review remains."}}
{"v":1,"source":"demo-review","event_id":"resolution-001","at":"2026-01-02T03:04:06Z","project":"demo-local","task":"build","kind":"error_resolution","basis":"REPORTED","data":{"error_source":"demo-source","error_event_id":"error-001","reason":"Reviewed sample fix."}}
```

Restart backend after updating to import these event kinds. No DB migration or history rewrites. Older versions do not understand these new kinds; preserve a compatible backup feed if rolling back. / После обновления перезапустите backend; миграция БД не нужна. Старый импортёр не понимает новые типы, поэтому при откате используйте резервную совместимую ленту, не удаляя историю.

## Security and limits

- Loopback-only: the built-in HTTP server is intended for a trusted local machine, not the public internet. No authentication or multi-user access control is supplied. Do not expose it through a proxy, tunnel or public network.
- The dashboard uses local assets, rejects mismatched Host headers, applies CSP, and sanitizes/escapes displayed receipt data. Redaction is a safeguard, **not** a guarantee that arbitrary secret material is safe. Producers must sanitize receipts.
- No AI API calls, account tokens, telemetry or paid dependencies. No remote agent discovery, shell command execution from receipt data, or Git writes.
- User-supplied statuses, percentages and timestamps are not independent proof, even when marked measured by a producer. Freshness labels expose evidence age; this is not a process supervisor.

## Development and tests

```powershell
python -B -m unittest discover -v
```

Tests cover validation, duplicate handling, atomic imports, concurrent SQLite writers, dashboard HTML escaping and loopback/CSP, evidence freshness, and Markdown projections. If Node is installed, check frontend syntax with `node --check shell.js` (not a runtime dependency).

## License

MIT. See [LICENSE](LICENSE).
