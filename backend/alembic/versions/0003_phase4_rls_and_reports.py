"""Phase 4 report encryption metadata, consent scoping, and strict RLS policies

Revision ID: 0003_phase4_rls_and_reports
Revises: 0002_phase3_auth_sessions
Create Date: 2026-12-18

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_phase4_rls_and_reports"
down_revision: Union[str, Sequence[str], None] = "0002_phase3_auth_sessions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CURRENT_USER_UUID = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
_OWNED_PATIENT_SUBQUERY = f"SELECT id FROM patient_profiles WHERE user_id = {_CURRENT_USER_UUID}"


def upgrade() -> None:
    # 1. Add encryption metadata & verification_status columns to reports
    op.add_column(
        "reports",
        sa.Column("encryption_algorithm", sa.String(length=32), nullable=False, server_default="AES-256-GCM"),
    )
    op.add_column(
        "reports",
        sa.Column("encryption_nonce", sa.String(length=64), nullable=False, server_default=""),
    )
    op.add_column(
        "reports",
        sa.Column("encryption_tag", sa.String(length=64), nullable=False, server_default=""),
    )
    op.add_column(
        "reports",
        sa.Column("verification_status", sa.String(length=64), nullable=False, server_default="pending_verification"),
    )
    op.create_index(op.f("ix_reports_verification_status"), "reports", ["verification_status"], unique=False)

    # 2. Add optional target_report_id scoping on consent_records (batch_alter_table supports both PG & SQLite)
    with op.batch_alter_table("consent_records") as batch_op:
        batch_op.add_column(sa.Column("target_report_id", sa.Uuid(), nullable=True))
        batch_op.create_index(op.f("ix_consent_records_target_report_id"), ["target_report_id"], unique=False)
        batch_op.create_foreign_key(
            op.f("fk_consent_records_target_report_id_reports"),
            "reports",
            ["target_report_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    # 3. Strengthen PostgreSQL RLS policies for ownership, consent-based read-only access,
    #    self-grant prevention, and tamper-evident audit logs
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Replace reports policies: owner full control + consent-based SELECT only
        op.execute("DROP POLICY IF EXISTS reports_owner_policy ON reports")
        op.execute(
            f"""
            CREATE POLICY reports_owner_select ON reports
            FOR SELECT
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY reports_consent_select ON reports
            FOR SELECT
            USING (
                deleted_at IS NULL
                AND EXISTS (
                    SELECT 1
                    FROM consent_records cr
                    JOIN family_access fa ON fa.consent_id = cr.id
                    WHERE cr.patient_id = reports.patient_id
                      AND cr.authorized_user_id = {_CURRENT_USER_UUID}
                      AND fa.patient_id = reports.patient_id
                      AND fa.family_user_id = {_CURRENT_USER_UUID}
                      AND fa.access_status = 'active'
                      AND cr.revoked_at IS NULL
                      AND (cr.expires_at IS NULL OR cr.expires_at > now())
                      AND cr.access_scope IN ('full', 'read_reports')
                      AND (cr.target_report_id IS NULL OR cr.target_report_id = reports.id)
                )
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY reports_owner_insert ON reports
            FOR INSERT
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY reports_owner_update ON reports
            FOR UPDATE
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY reports_owner_delete ON reports
            FOR DELETE
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        # Replace measurements policies: owner full control + consent-based SELECT only
        op.execute("DROP POLICY IF EXISTS measurements_owner_policy ON measurements")
        op.execute(
            f"""
            CREATE POLICY measurements_owner_select ON measurements
            FOR SELECT
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY measurements_consent_select ON measurements
            FOR SELECT
            USING (
                EXISTS (
                    SELECT 1
                    FROM consent_records cr
                    JOIN family_access fa ON fa.consent_id = cr.id
                    WHERE cr.patient_id = measurements.patient_id
                      AND cr.authorized_user_id = {_CURRENT_USER_UUID}
                      AND fa.patient_id = measurements.patient_id
                      AND fa.family_user_id = {_CURRENT_USER_UUID}
                      AND fa.access_status = 'active'
                      AND cr.revoked_at IS NULL
                      AND (cr.expires_at IS NULL OR cr.expires_at > now())
                      AND cr.access_scope IN ('full', 'read_measurements')
                      AND (cr.target_report_id IS NULL OR cr.target_report_id = measurements.report_id)
                )
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY measurements_owner_insert ON measurements
            FOR INSERT
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY measurements_owner_update ON measurements
            FOR UPDATE
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY measurements_owner_delete ON measurements
            FOR DELETE
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        # Strengthen consent_records: prevent self-grants and restrict writes to owner
        op.execute("DROP POLICY IF EXISTS consent_records_owner_policy ON consent_records")
        op.execute(
            f"""
            CREATE POLICY consent_records_select_policy ON consent_records
            FOR SELECT
            USING (
                patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                OR authorized_user_id = {_CURRENT_USER_UUID}
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY consent_records_owner_insert ON consent_records
            FOR INSERT
            WITH CHECK (
                patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                AND authorized_user_id <> {_CURRENT_USER_UUID}
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY consent_records_owner_update ON consent_records
            FOR UPDATE
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (
                patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                AND authorized_user_id <> {_CURRENT_USER_UUID}
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY consent_records_owner_delete ON consent_records
            FOR DELETE
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        # Strengthen family_access: prevent self-grants and restrict writes to owner
        op.execute("DROP POLICY IF EXISTS family_access_owner_policy ON family_access")
        op.execute(
            f"""
            CREATE POLICY family_access_select_policy ON family_access
            FOR SELECT
            USING (
                patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                OR family_user_id = {_CURRENT_USER_UUID}
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY family_access_owner_insert ON family_access
            FOR INSERT
            WITH CHECK (
                patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                AND family_user_id <> {_CURRENT_USER_UUID}
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY family_access_owner_update ON family_access
            FOR UPDATE
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (
                patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                AND family_user_id <> {_CURRENT_USER_UUID}
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY family_access_owner_delete ON family_access
            FOR DELETE
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        # Enable append-only, owner-readable RLS on audit_logs
        op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY audit_logs_insert_policy ON audit_logs
            FOR INSERT
            WITH CHECK (
                {_CURRENT_USER_UUID} IS NULL
                OR actor_user_id = {_CURRENT_USER_UUID}
            )
            """
        )
        op.execute(
            f"""
            CREATE POLICY audit_logs_select_own ON audit_logs
            FOR SELECT
            USING (actor_user_id = {_CURRENT_USER_UUID})
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS audit_logs_select_own ON audit_logs")
        op.execute("DROP POLICY IF EXISTS audit_logs_insert_policy ON audit_logs")
        op.execute("ALTER TABLE audit_logs NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY")

        for pol in (
            "family_access_owner_delete",
            "family_access_owner_update",
            "family_access_owner_insert",
            "family_access_select_policy",
        ):
            op.execute(f"DROP POLICY IF EXISTS {pol} ON family_access")
        op.execute(
            f"""
            CREATE POLICY family_access_owner_policy ON family_access
            USING (
                patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                OR family_user_id = {_CURRENT_USER_UUID}
            )
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        for pol in (
            "consent_records_owner_delete",
            "consent_records_owner_update",
            "consent_records_owner_insert",
            "consent_records_select_policy",
        ):
            op.execute(f"DROP POLICY IF EXISTS {pol} ON consent_records")
        op.execute(
            f"""
            CREATE POLICY consent_records_owner_policy ON consent_records
            USING (
                patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                OR authorized_user_id = {_CURRENT_USER_UUID}
            )
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        for pol in (
            "measurements_owner_delete",
            "measurements_owner_update",
            "measurements_owner_insert",
            "measurements_consent_select",
            "measurements_owner_select",
        ):
            op.execute(f"DROP POLICY IF EXISTS {pol} ON measurements")
        op.execute(
            f"""
            CREATE POLICY measurements_owner_policy ON measurements
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        for pol in (
            "reports_owner_delete",
            "reports_owner_update",
            "reports_owner_insert",
            "reports_consent_select",
            "reports_owner_select",
        ):
            op.execute(f"DROP POLICY IF EXISTS {pol} ON reports")
        op.execute(
            f"""
            CREATE POLICY reports_owner_policy ON reports
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

    with op.batch_alter_table("consent_records") as batch_op:
        batch_op.drop_constraint(op.f("fk_consent_records_target_report_id_reports"), type_="foreignkey")
        batch_op.drop_index(op.f("ix_consent_records_target_report_id"))
        batch_op.drop_column("target_report_id")

    op.drop_index(op.f("ix_reports_verification_status"), table_name="reports")
    op.drop_column("reports", "verification_status")
    op.drop_column("reports", "encryption_tag")
    op.drop_column("reports", "encryption_nonce")
    op.drop_column("reports", "encryption_algorithm")
