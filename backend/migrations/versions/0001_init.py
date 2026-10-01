"""init schema

Revision ID: 0001
Revises:
Create Date: 2026-10-01
"""
from pathlib import Path
from alembic import op

revision = "0001"
down_revision = None

_SQL = Path(__file__).resolve().parents[1] / "sql" / "0001_init.sql"


def upgrade() -> None:
    for stmt in _SQL.read_text().split(";\n"):
        if stmt.strip():
            op.execute(stmt)


def downgrade() -> None:
    for t in ("task_history", "notifications", "tasks", "group_members", "groups", "users"):
        op.execute(f"DROP TABLE IF EXISTS public.{t} CASCADE")
