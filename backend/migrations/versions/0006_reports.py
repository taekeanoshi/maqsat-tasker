"""reports (stand-ups)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-11
"""
from pathlib import Path
from alembic import op

revision = "0006"
down_revision = "0005"

_SQL = Path(__file__).resolve().parents[1] / "sql" / "0006_reports.sql"


def upgrade() -> None:
    for stmt in _SQL.read_text().split(";\n"):
        if stmt.strip():
            op.execute(stmt)


def downgrade() -> None:
    for t in ("report_sessions", "reports", "report_subscribers"):
        op.execute(f"DROP TABLE IF EXISTS public.{t} CASCADE")
