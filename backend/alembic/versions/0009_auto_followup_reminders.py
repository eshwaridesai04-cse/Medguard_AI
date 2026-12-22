"""Add automatic follow-up metadata columns to reminders table

Revision ID: 0009_auto_followup_reminders
Revises: 0008_phase10_health_assistant
Create Date: 2026-12-20

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_auto_followup_reminders"
down_revision: Union[str, Sequence[str], None] = "0008_phase10_health_assistant"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("reminders", sa.Column("source_report_id", sa.Uuid(), nullable=True))
    op.add_column(
        "reminders",
        sa.Column("source_type", sa.String(length=32), nullable=False, server_default="manual"),
    )
    op.add_column("reminders", sa.Column("source_instruction", sa.Text(), nullable=True))
    op.add_column("reminders", sa.Column("related_test", sa.String(length=128), nullable=True))
    op.add_column("reminders", sa.Column("doctor_or_department", sa.String(length=255), nullable=True))
    op.add_column("reminders", sa.Column("extraction_confidence", sa.Float(), nullable=True))
    op.add_column(
        "reminders",
        sa.Column("needs_confirmation", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("reminders", sa.Column("instruction_fingerprint", sa.String(length=64), nullable=True))

    op.create_index(op.f("ix_reminders_source_report_id"), "reminders", ["source_report_id"], unique=False)
    op.create_index(op.f("ix_reminders_source_type"), "reminders", ["source_type"], unique=False)
    op.create_index(
        op.f("ix_reminders_instruction_fingerprint"),
        "reminders",
        ["instruction_fingerprint"],
        unique=False,
    )

    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("reminders") as batch_op:
            batch_op.create_foreign_key(
                "fk_reminders_source_report_id_reports",
                "reports",
                ["source_report_id"],
                ["id"],
                ondelete="SET NULL",
            )
    else:
        op.create_foreign_key(
            op.f("fk_reminders_source_report_id_reports"),
            "reminders",
            "reports",
            ["source_report_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("reminders") as batch_op:
            batch_op.drop_constraint("fk_reminders_source_report_id_reports", type_="foreignkey")
    else:
        op.drop_constraint(op.f("fk_reminders_source_report_id_reports"), "reminders", type_="foreignkey")

    op.drop_index(op.f("ix_reminders_instruction_fingerprint"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_source_type"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_source_report_id"), table_name="reminders")

    op.drop_column("reminders", "instruction_fingerprint")
    op.drop_column("reminders", "needs_confirmation")
    op.drop_column("reminders", "extraction_confidence")
    op.drop_column("reminders", "doctor_or_department")
    op.drop_column("reminders", "related_test")
    op.drop_column("reminders", "source_instruction")
    op.drop_column("reminders", "source_type")
    op.drop_column("reminders", "source_report_id")
