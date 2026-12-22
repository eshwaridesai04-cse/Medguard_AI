"""Add universal report classification metadata columns to reports table.

Revision ID: 0010_universal_reports
Revises: 0009_auto_followup_reminders
Create Date: 2026-12-21
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_universal_reports"
down_revision: Union[str, None] = "0009_auto_followup_reminders"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "reports",
        sa.Column("report_category", sa.String(length=48), nullable=False, server_default="unknown"),
    )
    op.add_column(
        "reports",
        sa.Column("report_subtype", sa.String(length=64), nullable=False, server_default="unknown"),
    )
    op.add_column(
        "reports",
        sa.Column("classification_confidence", sa.Float(), nullable=True),
    )
    op.add_column(
        "reports",
        sa.Column("classification_method", sa.String(length=48), nullable=True),
    )
    op.add_column(
        "reports",
        sa.Column(
            "classification_confirmed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "reports",
        sa.Column("report_date_text", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_reports_report_category", "reports", ["report_category"], unique=False)
    op.create_index("ix_reports_report_subtype", "reports", ["report_subtype"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_reports_report_subtype", table_name="reports")
    op.drop_index("ix_reports_report_category", table_name="reports")
    op.drop_column("reports", "report_date_text")
    op.drop_column("reports", "classification_confirmed")
    op.drop_column("reports", "classification_method")
    op.drop_column("reports", "classification_confidence")
    op.drop_column("reports", "report_subtype")
    op.drop_column("reports", "report_category")
