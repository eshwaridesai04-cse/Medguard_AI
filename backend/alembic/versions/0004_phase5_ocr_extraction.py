"""Phase 5 OCR extraction metadata, measurement confirmation fields, and extraction RLS

Revision ID: 0004_phase5_ocr_extraction
Revises: 0003_phase4_rls_and_reports
Create Date: 2026-12-18

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_phase5_ocr_extraction"
down_revision: Union[str, Sequence[str], None] = "0003_phase4_rls_and_reports"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CURRENT_USER_UUID = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
_OWNED_PATIENT_SUBQUERY = f"SELECT id FROM patient_profiles WHERE user_id = {_CURRENT_USER_UUID}"


def upgrade() -> None:
    with op.batch_alter_table("report_extractions") as batch_op:
        batch_op.add_column(sa.Column("extracted_text_nonce", sa.String(length=64), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("extracted_text_tag", sa.String(length=64), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("extracted_text_checksum", sa.String(length=64), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("page_count", sa.Integer(), nullable=False, server_default="1"))
        batch_op.add_column(sa.Column("average_confidence", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("error_message", sa.String(length=512), nullable=True))

    with op.batch_alter_table("measurements") as batch_op:
        batch_op.add_column(sa.Column("reference_range_text", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("page_number", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "needs_manual_confirmation",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(sa.Column("confirmation_notes", sa.String(length=255), nullable=True))
        batch_op.create_index(
            op.f("ix_measurements_needs_manual_confirmation"),
            ["needs_manual_confirmation"],
            unique=False,
        )

    # Extend report_extractions RLS to allow read-only SELECT for active read_reports/full consent
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS report_extractions_owner_policy ON report_extractions")
        op.execute(
            f"""
            CREATE POLICY report_extractions_owner_select ON report_extractions
            FOR SELECT
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )
        op.execute(
            f"""
            CREATE POLICY report_extractions_consent_select ON report_extractions
            FOR SELECT
            USING (
                EXISTS (
                    SELECT 1
                    FROM reports r
                    JOIN consent_records cr ON cr.patient_id = r.patient_id
                    JOIN family_access fa ON fa.consent_id = cr.id
                    WHERE r.id = report_extractions.report_id
                      AND r.deleted_at IS NULL
                      AND cr.authorized_user_id = {_CURRENT_USER_UUID}
                      AND fa.family_user_id = {_CURRENT_USER_UUID}
                      AND fa.access_status = 'active'
                      AND cr.revoked_at IS NULL
                      AND (cr.expires_at IS NULL OR cr.expires_at > now())
                      AND cr.access_scope IN ('full', 'read_reports')
                      AND (cr.target_report_id IS NULL OR cr.target_report_id = r.id)
                )
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY report_extractions_owner_insert ON report_extractions
            FOR INSERT
            WITH CHECK (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )
        op.execute(
            f"""
            CREATE POLICY report_extractions_owner_update ON report_extractions
            FOR UPDATE
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            WITH CHECK (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )
        op.execute(
            f"""
            CREATE POLICY report_extractions_owner_delete ON report_extractions
            FOR DELETE
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for pol in (
            "report_extractions_owner_delete",
            "report_extractions_owner_update",
            "report_extractions_owner_insert",
            "report_extractions_consent_select",
            "report_extractions_owner_select",
        ):
            op.execute(f"DROP POLICY IF EXISTS {pol} ON report_extractions")
        op.execute(
            f"""
            CREATE POLICY report_extractions_owner_policy ON report_extractions
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            WITH CHECK (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )

    with op.batch_alter_table("measurements") as batch_op:
        batch_op.drop_index(op.f("ix_measurements_needs_manual_confirmation"))
        batch_op.drop_column("confirmation_notes")
        batch_op.drop_column("needs_manual_confirmation")
        batch_op.drop_column("page_number")
        batch_op.drop_column("reference_range_text")

    with op.batch_alter_table("report_extractions") as batch_op:
        batch_op.drop_column("error_message")
        batch_op.drop_column("average_confidence")
        batch_op.drop_column("page_count")
        batch_op.drop_column("extracted_text_checksum")
        batch_op.drop_column("extracted_text_tag")
        batch_op.drop_column("extracted_text_nonce")
