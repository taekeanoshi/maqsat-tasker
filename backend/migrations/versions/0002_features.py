"""wizard drafts, recurring tasks, subtasks, digests

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-02
"""
from pathlib import Path
from alembic import op

revision = "0002"
down_revision = "0001"

_SQL = Path(__file__).resolve().parents[1] / "sql" / "0002_features.sql"


def upgrade() -> None:
    for stmt in _SQL.read_text().split(";\n"):
        if stmt.strip():
            op.execute(stmt)


def downgrade() -> None:
    for t in ("scheduled_deletions", "digest_log", "subtasks", "recurring_tasks", "task_drafts"):
        op.execute(f"DROP TABLE IF EXISTS public.{t} CASCADE")
    op.execute("ALTER TABLE public.users DROP COLUMN IF EXISTS digest_dm")
    op.execute("ALTER TABLE public.groups DROP COLUMN IF EXISTS digest_enabled")
