"""Claude budget, /ai requests, Synthesia watch

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-19
"""
from pathlib import Path
from alembic import op

revision = "0007"
down_revision = "0006"

_SQL = Path(__file__).resolve().parents[1] / "sql" / "0007_ai_synthesia.sql"


def upgrade() -> None:
    for stmt in _SQL.read_text().split(";\n"):
        if stmt.strip():
            op.execute(stmt)


def downgrade() -> None:
    for t in ("synthesia_seen", "synthesia_watch", "ai_requests", "ai_spend"):
        op.execute(f"DROP TABLE IF EXISTS public.{t} CASCADE")
