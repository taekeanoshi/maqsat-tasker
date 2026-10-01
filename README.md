# Maqsat Tasker

Telegram Bot (`@maksatasker_bot`) + Telegram Mini App + FastAPI backend + Supabase PostgreSQL.

## Status

- [x] Repo scaffold, env config, SQLAlchemy models
- [x] Database schema applied to Supabase project `maqsat-tasker` (migration `0001_init`)
- [ ] Bot, services, scheduler
- [ ] REST API + initData validation
- [ ] React Mini App

## Setup

```bash
cp .env.example .env   # fill in values locally; never commit .env
cd backend && pip install -r requirements.txt
alembic upgrade head   # or apply backend/migrations/sql/0001_init.sql in Supabase
```

`DATABASE_URL` format: `postgresql+asyncpg://USER:PASSWORD@HOST:PORT/postgres` (Supabase Session pooler for the backend).
