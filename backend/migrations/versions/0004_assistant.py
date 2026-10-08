"""personal assistant: recurring reminders, personal lists/items, day plans, focus sessions

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-08
"""
from pathlib import Path
from alembic import op

revision = "0004"
down_revision = "0003"

_SQL = Path(__file__).resolve().parents[1] / "sql" / "0004_assistant.sql"


def upgrade() -> None:
    for stmt in _SQL.read_text().split(";\n"):
        if stmt.strip():
            op.execute(stmt)


def downgrade() -> None:
    for t in ("focus_sessions", "day_plans", "personal_items", "personal_lists"):
        op.execute(f"DROP TABLE IF EXISTS public.{t} CASCADE")
    for c in ("repeat", "anchor_day", "tz", "occurrences"):
        op.execute(f"ALTER TABLE public.reminders DROP COLUMN IF EXISTS {c}")
    for c in ("repeat", "anchor_day"):
        op.execute(f"ALTER TABLE public.reminder_drafts DROP COLUMN IF EXISTS {c}")
