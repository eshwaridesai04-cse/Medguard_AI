"""Persist encrypted full report explanation payload and metadata in report_explanations.

Revision ID: 0011_persist_full_explanations
Revises: 0010_universal_reports
Create Date: 2026-12-22
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011_persist_full_explanations"
down_revision: Union[str, None] = "0010_universal_reports"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "report_explanations",
        sa.Column("report_category", sa.String(length=48), nullable=True),
    )
    op.add_column(
        "report_explanations",
        sa.Column("report_subtype", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "report_explanations",
        sa.Column("examination_date_text", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "report_explanations",
        sa.Column("explanation_storage_key", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "report_explanations",
        sa.Column("explanation_nonce", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "report_explanations",
        sa.Column("explanation_tag", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "report_explanations",
        sa.Column("explanation_checksum", sa.String(length=128), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("report_explanations", "explanation_checksum")
    op.drop_column("report_explanations", "explanation_tag")
    op.drop_column("report_explanations", "explanation_nonce")
    op.drop_column("report_explanations", "explanation_storage_key")
    op.drop_column("report_explanations", "examination_date_text")
    op.drop_column("report_explanations", "report_subtype")
    op.drop_column("report_explanations", "report_category")
