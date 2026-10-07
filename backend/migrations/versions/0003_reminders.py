"""personal reminders + speed indexes

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-08
"""
from pathlib import Path
from alembic import op

revision = "0003"
down_revision = "0002"

_SQL = Path(__file__).resolve().parents[1] / "sql" / "0003_reminders.sql"


def upgrade() -> None:
    for stmt in _SQL.read_text().split(";\n"):
        if stmt.strip():
            op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS public.reminder_drafts CASCADE")
    op.execute("DROP TABLE IF EXISTS public.reminders CASCADE")
    op.execute("DROP INDEX IF EXISTS public.ix_tasks_group_status_deadline")
    op.execute("DROP INDEX IF EXISTS public.ix_tasks_assignee_status")
