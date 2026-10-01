import sys
from functools import lru_cache
from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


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


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as e:
        missing = ", ".join(str(err["loc"][0]).upper() for err in e.errors())
        sys.exit(f"Configuration error: missing or invalid env vars: {missing}")
