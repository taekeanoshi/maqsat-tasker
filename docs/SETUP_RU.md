# Maqsat Tasker: восстановление и подключение Claude + Synthesia

Что делается руками (у Claude нет доступа к вашим аккаунтам Vercel, Supabase, Anthropic, Synthesia и BotFather).
Порядок важен: сначала поднять то, что было (шаги 1–5), потом подключить новое (6–9).

## 1. Проверить, что именно не работает

Откройте в браузере (вместо `BACKEND_URL` — адрес backend-проекта в Vercel, например `https://maqsat-tasker-backend.vercel.app`):

| Ссылка | Норма | Если не так |
|---|---|---|
| `BACKEND_URL/health` | `{"status":"ok"}` | backend не задеплоен или упал: шаг 3 |
| `BACKEND_URL/health/db` | `{"status":"ok", ...}` | база недоступна: шаг 2 |
| `https://api.telegram.org/bot<BOT_TOKEN>/getWebhookInfo` | `url` = `BACKEND_URL/telegram/webhook`, `last_error_message` пусто | шаг 4 |

## 2. Supabase (база)

1. Откройте проект: https://supabase.com/dashboard/project/wyrfuboromrzpsptcnfy
2. Если сверху написано **Project is paused** — нажмите **Restore project** и подождите 2–5 минут.
   Бесплатный проект засыпает, если неделю к базе никто не обращался (например, перестал работать cron из шага 5).
3. Примените новую миграцию: **SQL Editor** → **New query**
   (https://supabase.com/dashboard/project/wyrfuboromrzpsptcnfy/sql/new) → вставьте весь файл
   `backend/migrations/sql/0007_ai_synthesia.sql` → **Run**. Повторный запуск безопасен (`IF NOT EXISTS`).
   Если раньше не применяли `0006_reports.sql` — сначала его.
4. Если меняли пароль базы: **Project Settings → Database → Connection string → Transaction pooler** (порт 6543),
   скопируйте строку в `DATABASE_URL` в Vercel (шаг 3).

## 3. Vercel (backend)

1. https://vercel.com/dashboard → проект backend (Root Directory `backend`).
2. **Settings → Environment Variables** — добавьте (Environment: Production):

   | Переменная | Значение |
   |---|---|
   | `ANTHROPIC_API_KEY` | ключ из шага 6 |
   | `AI_MODEL_SMART` | `claude-sonnet-5-5` |
   | `AI_MODEL_FAST` | `claude-haiku-5-5` |
   | `AI_BUDGET_SOFT_USD` | `55` — после этой суммы за месяц бот переходит на дешёвую модель |
   | `AI_BUDGET_HARD_USD` | `70` — после этой суммы ИИ выключается до 1-го числа |
   | `SYNTHESIA_API_KEY` | ключ из шага 8 |

   Остальные переменные (`BOT_TOKEN`, `DATABASE_URL`, `WEBHOOK_SECRET`, `CRON_SECRET`, `ADMIN_CHAT_ID`, `DB_NULL_POOL=true`…)
   должны остаться как были. `GEMINI_API_KEY` можно оставить: он нужен, только если Claude не подключён.
3. **Deployments** → последний деплой → **⋯ → Redeploy**. Переменные подхватываются только после нового деплоя.
   Если ветка с изменениями ещё не влита в `main`, сначала влейте её (pull request в GitHub), Vercel задеплоит сам.
4. Проверьте `BACKEND_URL/health` и `BACKEND_URL/health/db`.

## 4. Webhook Telegram

Если `getWebhookInfo` показывает пустой `url` или ошибку — на своём компьютере в папке `backend`
с заполненным `.env` выполните:

```bash
python scripts/setup_bot.py webhook
```

Либо одной ссылкой в браузере (подставьте свои значения):
`https://api.telegram.org/bot<BOT_TOKEN>/setWebhook?url=<BACKEND_URL>/telegram/webhook&secret_token=<WEBHOOK_SECRET>&allowed_updates=["message","callback_query"]`

## 5. Cron раз в минуту (напоминания, отчёты, проверка Synthesia)

1. https://console.cron-job.org/jobs → найдите задание `…/internal/cron/tick` (или **Create cronjob**).
2. URL: `BACKEND_URL/internal/cron/tick`, расписание **Every minute**.
3. **Advanced → Headers**: `Authorization` = `Bearer <CRON_SECRET>`.
4. Убедитесь, что задание **Enabled**: cron-job.org сам отключает задание после серии ошибок —
   частая причина, почему «всё перестало работать».
5. Для контроля: второе задание раз в 10 минут на `BACKEND_URL/health/db` с уведомлением на почту при ошибке.

## 6. Ключ Anthropic (Claude)

1. Войдите в консоль: https://platform.claude.com (старый адрес console.anthropic.com перенаправляет туда).
2. **Settings → API Keys** (https://platform.claude.com/settings/keys) → **Create Key**, имя `maqsat-tasker`.
   Ключ показывается один раз — сразу вставьте его в Vercel (`ANTHROPIC_API_KEY`), в чат и в код его не пишите.
3. **Settings → Limits** (https://platform.claude.com/settings/limits): поставьте месячный лимит расходов **80 $** —
   вторая страховка поверх лимитов в самом боте (55/70 $).
4. Расход смотрите в **Usage** (https://platform.claude.com/usage) или командой `/aibudget` в боте.

Сколько это стоит: запрос `/ai` на Sonnet 5.5 — примерно 0,02–0,06 $ (зависит от объёма отчётов),
фото еды на Haiku 5.5 — доли цента, итог недели — около 0,02 $. Команда из 5–10 человек при 20–40 запросах в день
выходит на 20–60 $ в месяц. Лимит на человека — 40 запросов в сутки (`AI_DAILY_REQUESTS_PER_USER`).

## 7. BotFather

1. https://t.me/BotFather → `/mybots` → @maksatasker_bot → **Bot Settings → Group Privacy → Turn off**
   (иначе бот не видит обращения `@maksatasker_bot …` в группе). После изменения удалите бота из группы и добавьте снова.
2. Бот должен быть админом группы с правом «Удаление сообщений» (для отчётов и /clear).
3. Новые команды (`/ai`, `/videos`, `/aibudget`) появятся в меню сами после первого тика cron.

## 8. Synthesia API

1. Доступ к API есть не на всех тарифах (обычно Creator и Enterprise). Проверьте тариф: https://www.synthesia.io/pricing
2. В приложении https://app.synthesia.io откройте меню аккаунта (иконка профиля / название workspace) →
   **Settings → API** (на некоторых аккаунтах **Integrations → API**) → **Create API key** / скопируйте ключ.
   Если такого пункта нет — у тарифа нет API, напишите в поддержку Synthesia или администратору workspace.
3. Вставьте ключ в Vercel как `SYNTHESIA_API_KEY` и сделайте Redeploy.
4. Документация API: https://docs.synthesia.io/reference/introduction

## 9. Проверка

В группе:
- `/videos` — список последних видео Synthesia со статусами;
- `/videos on` (админ) — бот будет писать в группу, когда видео отрендерилось (проверка раз в 5 минут);
- `/ai отчёт команды за неделю в Excel` — бот пришлёт текст и файл `.xlsx`;
- `@maksatasker_bot что сделал @имя за 3 дня` — то же самое через упоминание;
- `/aibudget` — сколько потрачено на ИИ в этом месяце и в каком режиме он работает.

Если что-то не так, ошибки приходят в Telegram на `ADMIN_CHAT_ID` (узнать: написать боту `/id` в личке).
