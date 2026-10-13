"""bot message journal for /clear, health: water and meals

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-13
"""
from pathlib import Path
from alembic import op

revision = "0005"
down_revision = "0004"

_SQL = Path(__file__).resolve().parents[1] / "sql" / "0005_health_clear.sql"


def upgrade() -> None:
    for stmt in _SQL.read_text().split(";\n"):
        if stmt.strip():
            op.execute(stmt)


def downgrade() -> None:
    for t in ("ai_usage", "meals", "water_logs", "health_settings", "bot_messages"):
        op.execute(f"DROP TABLE IF EXISTS public.{t} CASCADE")
