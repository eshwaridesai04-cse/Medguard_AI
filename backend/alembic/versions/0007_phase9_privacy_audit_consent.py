"""Phase 9 privacy dashboard, consent action scope, and owner-resource audit RLS

Revision ID: 0007_phase9_privacy_consent
Revises: 0006_phase8_explanations
Create Date: 2026-12-18

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_phase9_privacy_consent"
down_revision: Union[str, Sequence[str], None] = "0006_phase8_explanations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CURRENT_USER_UUID = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
_OWNED_PATIENT_SUBQUERY = f"SELECT id FROM patient_profiles WHERE user_id = {_CURRENT_USER_UUID}"


def upgrade() -> None:
    with op.batch_alter_table("consent_records") as batch_op:
        batch_op.add_column(
            sa.Column(
                "permitted_actions",
                sa.String(length=64),
                nullable=False,
                server_default="read",
            )
        )
        batch_op.add_column(sa.Column("relationship_label", sa.String(length=64), nullable=True))

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Allow owning patients to read non-sensitive audit events targeting their own
        # reports, profile, measurements, or consent records while preserving isolation.
        op.execute(
            f"""
            CREATE POLICY audit_logs_select_resource_owner ON audit_logs
            FOR SELECT
            USING (
                (
                    resource_type IN ('reports', 'report')
                    AND resource_id IN (
                        SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                    )
                )
                OR (
                    resource_type IN ('measurements', 'patient_profiles')
                    AND resource_id IN ({_OWNED_PATIENT_SUBQUERY})
                )
                OR (
                    resource_type = 'consent_records'
                    AND resource_id IN (
                        SELECT id FROM consent_records WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                    )
                )
                OR (
                    resource_type = 'report_explanations'
                    AND resource_id IN (
                        SELECT id FROM report_explanations WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                    )
                )
                OR (
                    resource_type = 'verification_results'
                    AND resource_id IN (
                        SELECT vr.id
                        FROM verification_results vr
                        JOIN reports r ON r.id = vr.report_id
                        WHERE r.patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                    )
                )
            )
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS audit_logs_select_resource_owner ON audit_logs")

    with op.batch_alter_table("consent_records") as batch_op:
        batch_op.drop_column("relationship_label")
        batch_op.drop_column("permitted_actions")
