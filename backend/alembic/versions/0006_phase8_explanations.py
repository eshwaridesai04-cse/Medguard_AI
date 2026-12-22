"""Phase 8 multilingual report explanation provenance table and RLS

Revision ID: 0006_phase8_explanations
Revises: 0005_phase6_verification_ml
Create Date: 2026-12-18

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0006_phase8_explanations"
down_revision: Union[str, Sequence[str], None] = "0005_phase6_verification_ml"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CURRENT_USER_UUID = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
_OWNED_PATIENT_SUBQUERY = f"SELECT id FROM patient_profiles WHERE user_id = {_CURRENT_USER_UUID}"


def upgrade() -> None:
    op.create_table(
        "report_explanations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("explanation_version", sa.String(length=32), nullable=False),
        sa.Column("knowledge_base_version", sa.String(length=32), nullable=False),
        sa.Column("source_measurement_ids_json", sa.JSON(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient_profiles.id"],
            name=op.f("fk_report_explanations_patient_id_patient_profiles"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["report_id"],
            ["reports.id"],
            name=op.f("fk_report_explanations_report_id_reports"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_explanations")),
        sa.UniqueConstraint("report_id", "language", name="uq_report_explanations_report_lang"),
    )
    op.create_index(op.f("ix_report_explanations_language"), "report_explanations", ["language"], unique=False)
    op.create_index(op.f("ix_report_explanations_patient_id"), "report_explanations", ["patient_id"], unique=False)
    op.create_index(op.f("ix_report_explanations_report_id"), "report_explanations", ["report_id"], unique=False)

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE report_explanations ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE report_explanations FORCE ROW LEVEL SECURITY")

        op.execute(
            f"""
            CREATE POLICY report_explanations_owner_select ON report_explanations
            FOR SELECT
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY report_explanations_consent_select ON report_explanations
            FOR SELECT
            USING (
                EXISTS (
                    SELECT 1
                    FROM reports r
                    JOIN consent_records cr ON cr.patient_id = r.patient_id
                    JOIN family_access fa ON fa.consent_id = cr.id
                    WHERE r.id = report_explanations.report_id
                      AND r.deleted_at IS NULL
                      AND cr.authorized_user_id = {_CURRENT_USER_UUID}
                      AND fa.patient_id = r.patient_id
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
            CREATE POLICY report_explanations_owner_write ON report_explanations
            FOR ALL
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medguard_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE report_explanations TO medguard_app;
                END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for pol in (
            "report_explanations_owner_write",
            "report_explanations_consent_select",
            "report_explanations_owner_select",
        ):
            op.execute(f"DROP POLICY IF EXISTS {pol} ON report_explanations")
        op.execute("ALTER TABLE report_explanations NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE report_explanations DISABLE ROW LEVEL SECURITY")

    op.drop_index(op.f("ix_report_explanations_report_id"), table_name="report_explanations")
    op.drop_index(op.f("ix_report_explanations_patient_id"), table_name="report_explanations")
    op.drop_index(op.f("ix_report_explanations_language"), table_name="report_explanations")
    op.drop_table("report_explanations")
