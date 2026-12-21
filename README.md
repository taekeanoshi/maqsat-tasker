# Maqsat Tasker

> Восстановление после простоя и подключение Claude + Synthesia: **[docs/SETUP_RU.md](docs/SETUP_RU.md)**.

Управление задачами команды внутри Telegram: бот **@maksatasker_bot** + Telegram Mini App + FastAPI + Supabase PostgreSQL.
Бот и Mini App — два интерфейса одной системы: общий backend, общие сервисы, одна база.

```
Telegram group ─► Bot (aiogram, webhook/polling) ─┐
                                                  ├─► Service layer ─► SQLAlchemy ─► Supabase PostgreSQL
Telegram Mini App (React) ─► FastAPI REST /api/v1 ┘        ▲
                                         Scheduler (DB-backed, restart-safe) ─► Telegram notifications
```

## Структура

```
backend/
  app/main.py                 FastAPI: REST API, /telegram/webhook, /internal/cron/tick, /health
  app/api/                    auth (initData), users, groups, tasks, dashboard, setup (errors → HTTP)
  app/bot/                    handlers (start, help, tasks, app), middlewares (user/group/membership), setup
  app/services/               task, notification, permission, group, access, task_query, telegram
  app/scheduler/              deadline_scheduler.py (SKIP LOCKED, retry/backoff, OVERDUE)
  app/database/models/        users, groups, group_members, tasks, notifications, task_history
  app/core/                   config, security (initData), timeutils, errors
  migrations/                 Alembic; sql/0001_init.sql — та же схема, что применена в Supabase
  scripts/setup_bot.py        команды бота, кнопка меню, webhook/polling
  run_polling.py              long polling + scheduler (локально / Docker worker)
  api/index.py, vercel.json   вход для Vercel (serverless)
  tests/                      pytest: 38 тестов
frontend/
  src/pages/                  Dashboard, Tasks, TaskDetails, MyTasks, Team, Profile, CreateTask
  src/components/             TaskCard, TaskForm, Filters, BottomNavigation (+Sidebar), WorkspaceSelector …
  src/api, hooks, telegram, types, utils
  Dockerfile, nginx.conf, vercel.json (SPA fallback)
docker-compose.yml            api + worker + frontend (PostgreSQL — только в Supabase)
```

## Что реализовано

**Бот:** `/start` (регистрация, включение личных уведомлений, кнопка Mini App), `/help`, `/task` (ответом на
сообщение исполнителя или `@username`), `/tasks`, `/mytasks`, `/done`, `/cancel`, `/deadline`, `/assign` (ответом),
`/taskinfo`, `/timezone` (только админы), `/app`. Пользователи, группы и роли (владелец/админ/участник) регистрируются
автоматически по сообщениям в группе. Номер задачи — первые 8 символов UUID (`#ab12cd34`).

**Уведомления и scheduler:** назначение, за 24 ч / 3 ч / 30 мин, просрочка (исполнителю и в группу). Каждое
уведомление содержит кнопку «Открыть задачу» → `t.me/maksatasker_bot/app?startapp=task_<id>` → экран задачи.
Дедупликация — UNIQUE(task_id, user_id, notification_type). Атомарный захват `FOR UPDATE SKIP LOCKED`, по одному
уведомлению на транзакцию. Временные ошибки — retry с backoff (до 5 попыток), `Forbidden` — сразу FAILED без цикла.
Всё состояние в БД — после рестарта работа продолжается. Выполнение/отмена/переназначение/смена дедлайна
отменяют или перепланируют напоминания.

**REST API** (`/docs` — OpenAPI): `GET /me`, `GET /groups`, `GET /groups/{id}`, `GET|POST /groups/{id}/tasks`
(фильтры status, assignee_id, priority, q, due_from, due_to), `GET /groups/{id}/members|dashboard|stats`,
`GET|PATCH /tasks/{id}`, `POST /tasks/{id}/complete|assign|deadline|cancel`.

**Безопасность:** Mini App авторизуется заголовком `Authorization: tma <initData>`; backend проверяет HMAC-подпись
и возраст `auth_date` (по умолчанию 1 ч). `telegram_id` от клиента не принимается. Любой запрос к задаче проходит
цепочку task → group → group_members → пользователь; чужая и несуществующая задача дают одинаковый 404 (IDOR).
Права на запись проверяет backend. Ошибки — без stack trace. На всех таблицах включён RLS без политик: через
публичный API Supabase данные недоступны, backend ходит в Postgres напрямую. Секреты — только в `.env`
(в `.gitignore`), во frontend попадают только `VITE_API_URL` и `VITE_BOT_USERNAME`.

**Время:** в БД всё в TIMESTAMPTZ/UTC. Ввод «05.10.2026 18:00» трактуется в часовом поясе группы
(по умолчанию Asia/Almaty) и показывается обратно в нём же.

**Mini App:** тема Telegram (светлая/тёмная из `themeParams`), BackButton, haptics, нативные диалоги подтверждения,
переключение групп, дашборд, список с пресетами («Все / Мои / Сегодня / Просрочено / Выполнено»), доп. фильтрами и
поиском, карточка задачи с действиями по правам, создание задачи, «Мои задачи» по разделам, команда со счётчиками,
профиль. Мобильная нижняя навигация и боковая панель на десктопе. Deep link открывает задачу и сам переключает группу.

## Переменные окружения (`.env` в корне, шаблон — `.env.example`)

| Переменная | Где | Назначение |
|---|---|---|
| `BOT_TOKEN` | backend | токен от @BotFather. Без него приложение завершится с понятной ошибкой |
| `DATABASE_URL` | backend | `postgresql+asyncpg://postgres.<ref>:<пароль>@<pooler-host>:5432/postgres` |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | backend | зарезервированы, сейчас не нужны; service_role — никогда во frontend |
| `DEFAULT_TIMEZONE` | backend | пояс новых групп (`Asia/Almaty`) |
| `BACKEND_URL` | backend | публичный HTTPS-адрес API (для webhook) |
| `MINI_APP_URL` | backend | HTTPS-адрес Mini App (CORS, кнопка меню, кнопка в ЛС) |
| `BOT_USERNAME`, `MINIAPP_SHORT_NAME` | backend | `maksatasker_bot`, `app` — для deep links |
| `WEBHOOK_SECRET` | backend | случайная строка, проверяется в заголовке Telegram |
| `CRON_SECRET` | backend | случайная строка для `/internal/cron/tick` |
| `DB_NULL_POOL` | backend | `true` на serverless или с transaction pooler (порт 6543) |
| `ANTHROPIC_API_KEY` | backend | ключ Claude: `/ai`, файлы, итоги недели, фото еды |
| `AI_MODEL_SMART`, `AI_MODEL_FAST` | backend | `claude-sonnet-5-5` и `claude-haiku-5-5` |
| `AI_BUDGET_SOFT_USD`, `AI_BUDGET_HARD_USD` | backend | месячный бюджет ИИ: 55 $ — переход на дешёвую модель, 70 $ — стоп |
| `SYNTHESIA_API_KEY` | backend | ключ API Synthesia: `/videos`, уведомления о готовых видео |
| `VITE_API_URL`, `VITE_BOT_USERNAME` | frontend | публичные настройки сборки |

Секреты: `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

## База данных

Проект Supabase **maqsat-tasker** (`wyrfuboromrzpsptcnfy`, ap-south-1), схема уже применена
(`backend/migrations/sql/0001_init.sql`). `DATABASE_URL`: Supabase → Project Settings → Database → Connection
string → Session pooler, схему замените на `postgresql+asyncpg://`.

Схема создана через Supabase, поэтому для Alembic один раз выполните `cd backend && alembic stamp head`.
На новой базе вместо этого — `alembic upgrade head`.

## Запуск локально

```bash
cp .env.example .env            # заполнить BOT_TOKEN, DATABASE_URL и т.д.
cd backend
pip install -r requirements.txt
python scripts/setup_bot.py polling
python run_polling.py           # бот + scheduler
uvicorn app.main:app --reload   # API (в соседнем терминале), http://localhost:8000/docs
pytest -q                       # тесты

cd ../frontend
cp .env.example .env.local      # VITE_API_URL=http://localhost:8000
npm install && npm run dev
```
Mini App открывается только из Telegram и только по HTTPS: для локальной проверки пробросьте фронтенд
через туннель (ngrok, cloudflared) и укажите этот адрес в BotFather и `MINI_APP_URL`.

## Docker

```bash
docker compose up --build -d    # api :8000, worker (polling + scheduler), frontend :8080
```
PostgreSQL в compose нет — база в Supabase. Перед деплоем поставьте HTTPS-прокси (Caddy/nginx) перед `api`
и `frontend`.

## Деплой

Mini App требует HTTPS. Два варианта, архитектура не привязана к хостингу.

**A. Serverless (Vercel):** два проекта из этого репозитория — `frontend` (Root Directory `frontend`, переменные
`VITE_API_URL`, `VITE_BOT_USERNAME`) и `backend` (Root Directory `backend`, все backend-переменные,
`DB_NULL_POOL=true`, `DATABASE_URL` — transaction pooler, порт 6543). Затем
`python scripts/setup_bot.py webhook`. Scheduler вызывается cron-ом раз в минуту:
`GET {BACKEND_URL}/internal/cron/tick` с заголовком `Authorization: Bearer <CRON_SECRET>` — Vercel Cron на платном
плане или бесплатный внешний cron (cron-job.org и т.п.). Hobby-план Vercel позволяет cron только раз в сутки.

**B. Постоянный сервер (VPS, Railway, Fly.io, Render):** `docker compose up -d`; бот работает через polling,
scheduler — внутри worker, cron не нужен. Только не включайте webhook одновременно с polling.

## Настройка @maksatasker_bot в BotFather

1. `/mybots` → @maksatasker_bot → **Bot Settings → Allow Groups** → Turn on.
2. **Bot Settings → Group Privacy** → Turn off. Без этого бот не видит обычные сообщения группы и не узнаёт
   участников, которые не вызывали команды. После смены удалите и заново добавьте бота в группы.
3. `/newapp` → выберите бота → название, описание, картинка 640×360 → **Web App URL** = `MINI_APP_URL` →
   **short name** = `app`. Это включает ссылки `t.me/maksatasker_bot/app?startapp=…` из уведомлений.
4. Команды и кнопку меню выставляет `python scripts/setup_bot.py webhook|polling`.
5. Добавьте бота в группу, участники пишут боту `/start` в ЛС, чтобы получать личные уведомления.
6. Если токен куда-то утёк — `/revoke` и обновите `BOT_TOKEN`.

## Тесты

`cd backend && pytest -q` → **38 passed** (SQLite in-memory): валидация initData (подпись, подмена пользователя,
чужой токен, истечение), конвертация дедлайнов, создание/выполнение/отмена/переназначение, права, изоляция групп
и IDOR по всем эндпоинтам, переход в OVERDUE, создание и дедупликация уведомлений, retry с backoff, Forbidden без
цикла, сообщение в группу о просрочке, фильтры и поиск, отсутствие stack trace в ответах.
`cd frontend && npm run build` — строгая проверка TypeScript и production-сборка проходят.

## Известные ограничения

- Тесты идут на SQLite: `SKIP LOCKED` и JSONB на реальном PostgreSQL проверяются при первом запуске на Supabase.
- Бот и Mini App не запускались с настоящим токеном: хендлеры бота не покрыты автотестами.
- Telegram не даёт получить `telegram_id` по `@username`: назначение по `@username` работает только для тех, кто
  уже писал в группе; надёжные способы — ответ на сообщение или выбор участника в Mini App.
- Участники, которые ни разу не писали в группе, не видны боту (ограничение Bot API).
- Номер задачи в боте — префикс UUID, а не последовательное число.
- Этап 3 (канбан, real-time, комментарии, вложения, повторяющиеся задачи, подзадачи) не реализован;
  история изменений пишется в `task_history`, но в интерфейсе пока не показывается.
