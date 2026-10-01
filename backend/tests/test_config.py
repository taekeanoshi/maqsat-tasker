from app.core.config import Settings, normalize_database_url


def test_supabase_url_gets_asyncpg_driver():
    raw = "postgresql://postgres.abc:pw@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
    assert normalize_database_url(raw) == raw.replace("postgresql://", "postgresql+asyncpg://")


def test_other_prefixes_and_quotes():
    assert normalize_database_url(' "postgres://u:p@h:5432/db" ').startswith("postgresql+asyncpg://u:p@h")
    assert normalize_database_url("postgresql+psycopg2://u:p@h/db").startswith("postgresql+asyncpg://")


def test_libpq_only_query_params_removed():
    out = normalize_database_url("postgresql://u:p@h:6543/db?sslmode=require&pgbouncer=true")
    assert out == "postgresql+asyncpg://u:p@h:6543/db"


def test_asyncpg_and_sqlite_urls_untouched():
    assert normalize_database_url("postgresql+asyncpg://u:p@h/db") == "postgresql+asyncpg://u:p@h/db"
    assert normalize_database_url("sqlite+aiosqlite://") == "sqlite+aiosqlite://"


def test_settings_applies_normalization():
    s = Settings(bot_token=" 1:abc ", database_url="postgresql://u:p@h:6543/db")
    assert s.database_url.startswith("postgresql+asyncpg://") and s.bot_token == "1:abc"


def test_public_urls_get_https_and_lose_trailing_slash():
    from app.core.config import normalize_public_url
    assert normalize_public_url("maqsat-tasker.vercel.app") == "https://maqsat-tasker.vercel.app"
    assert normalize_public_url(" https://maqsat-tasker.vercel.app/ ") == "https://maqsat-tasker.vercel.app"
    assert normalize_public_url("") == ""
    s = Settings(bot_token="1:a", database_url="sqlite+aiosqlite://", mini_app_url="app.example.com",
                 backend_url="api.example.com/")
    assert s.mini_app_url == "https://app.example.com" and s.backend_url == "https://api.example.com"
