import sys
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DROP_QUERY = {"sslmode", "pgbouncer", "supa", "connect_timeout"}  # libpq-only options asyncpg rejects


def normalize_database_url(url: str) -> str:
    """Accept the URL as copied from Supabase (postgresql://...) and make it use the asyncpg driver."""
    url = url.strip().strip("'\"")
    for prefix in ("postgresql+psycopg2://", "postgresql+psycopg://", "postgresql://", "postgres://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix):]
            break
    if url.startswith("postgresql+asyncpg://") and "?" in url:
        parts = urlsplit(url)
        query = [(k, v) for k, v in parse_qsl(parts.query) if k not in _DROP_QUERY]
        url = urlunsplit(parts._replace(query=urlencode(query)))
    return url


def normalize_public_url(url: str) -> str:
    """'maqsat-tasker.vercel.app/' -> 'https://maqsat-tasker.vercel.app' (Telegram requires HTTPS)."""
    url = url.strip().strip("'\"").rstrip("/")
    if url and not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bot_token: str
    database_url: str
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    default_timezone: str = "Asia/Almaty"
    backend_url: str = ""
    mini_app_url: str = ""
    environment: str = "development"
    initdata_max_age_seconds: int = 3600
    bot_username: str = "maksatasker_bot"
    miniapp_short_name: str = "app"
    webhook_secret: str = ""
    cron_secret: str = ""
    db_null_pool: bool = False  # set true on serverless hosts / Supabase transaction pooler
    admin_chat_id: str = ""  # Telegram id that receives failure alerts (get it with /id)
    db_size_alert_mb: int = 350  # Supabase Free = 500 MB; alert at ~70%
    gemini_api_key: str = ""  # free Google AI Studio key: calories from a meal photo
    gemini_model: str = "gemini-3.1-flash-lite"
    food_ai_daily_limit: int = 10  # photos per user per day (keeps the free quota for everybody)
    sheets_webhook_url: str = ""  # Google Apps Script web app that appends report rows to the team sheet
    sheets_webhook_token: str = ""
    anthropic_api_key: str = ""  # Claude: /ai requests, files, weekly summaries, food photos
    ai_model_smart: str = "claude-sonnet-5-5"  # reports, files, answers in chat
    ai_model_fast: str = "claude-haiku-5-5"  # cheap jobs and everything after the soft budget
    ai_budget_soft_usd: float = 55.0  # this month's spend after which only the fast model is used
    ai_budget_hard_usd: float = 70.0  # this month's spend after which AI stops until the 1st
    ai_daily_requests_per_user: int = 40  # /ai requests per person per day
    synthesia_api_key: str = ""  # Synthesia API key (Creator plan or higher)
    quiet_hours: str = "22:30-07:00"  # automatic notifications are held in this window (local time); "" = off

    @field_validator("bot_token")
    @classmethod
    def _strip_token(cls, v: str) -> str:
        return v.strip().strip("'\"")

    @field_validator("backend_url", "mini_app_url")
    @classmethod
    def _public_url(cls, v: str) -> str:
        return normalize_public_url(v)

    @field_validator("database_url")
    @classmethod
    def _async_driver(cls, v: str) -> str:
        return normalize_database_url(v)


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as e:
        missing = ", ".join(str(err["loc"][0]).upper() for err in e.errors())
        sys.exit(f"Configuration error: missing or invalid env vars: {missing}")
