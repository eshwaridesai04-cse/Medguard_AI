"""MedGuard AI Phase 2 complete schema and PostgreSQL RLS policies

Revision ID: 0001_medguard_phase2_schema
Revises:
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0001_medguard_phase2_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_RLS_TABLES = (
    "patient_profiles",
    "reports",
    "report_extractions",
    "measurements",
    "verification_results",
    "verification_evidence",
    "consent_records",
    "family_access",
    "reminders",
)

_CURRENT_USER_UUID = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
_OWNED_PATIENT_SUBQUERY = f"SELECT id FROM patient_profiles WHERE user_id = {_CURRENT_USER_UUID}"


def upgrade() -> None:
    # 1. USERS
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("account_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_index(op.f("ix_users_account_status"), "users", ["account_status"], unique=False)
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    # 2. PATIENT_PROFILES
    op.create_table(
        "patient_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(length=32), nullable=True),
        sa.Column("preferred_language", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_patient_profiles_user_id_users"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_profiles")),
    )
    op.create_index(op.f("ix_patient_profiles_user_id"), "patient_profiles", ["user_id"], unique=True)

    # 3. REPORTS
    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("file_checksum", sa.String(length=64), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("processing_status", sa.String(length=32), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profiles.id"], name=op.f("fk_reports_patient_id_patient_profiles"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reports")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_reports_storage_key")),
    )
    op.create_index(op.f("ix_reports_file_checksum"), "reports", ["file_checksum"], unique=False)
    op.create_index("ix_reports_patient_checksum", "reports", ["patient_id", "file_checksum"], unique=False)
    op.create_index(op.f("ix_reports_patient_id"), "reports", ["patient_id"], unique=False)
    op.create_index(op.f("ix_reports_processing_status"), "reports", ["processing_status"], unique=False)
    op.create_index(op.f("ix_reports_uploaded_at"), "reports", ["uploaded_at"], unique=False)

    # 4. REPORT_EXTRACTIONS
    op.create_table(
        "report_extractions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("extracted_text_storage_key", sa.String(length=512), nullable=False),
        sa.Column("extraction_status", sa.String(length=32), nullable=False),
        sa.Column("ocr_engine", sa.String(length=64), nullable=True),
        sa.Column("extraction_timestamp", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], name=op.f("fk_report_extractions_report_id_reports"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_extractions")),
        sa.UniqueConstraint("extracted_text_storage_key", name=op.f("uq_report_extractions_extracted_text_storage_key")),
    )
    op.create_index(op.f("ix_report_extractions_extraction_status"), "report_extractions", ["extraction_status"], unique=False)
    op.create_index(op.f("ix_report_extractions_report_id"), "report_extractions", ["report_id"], unique=False)

    # 5. MEASUREMENTS
    op.create_table(
        "measurements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("test_name", sa.String(length=255), nullable=False),
        sa.Column("numerical_value", sa.Float(), nullable=True),
        sa.Column("original_value_text", sa.String(length=255), nullable=False),
        sa.Column("unit", sa.String(length=64), nullable=True),
        sa.Column("reference_min", sa.Float(), nullable=True),
        sa.Column("reference_max", sa.Float(), nullable=True),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("extraction_confidence", sa.Float(), nullable=True),
        sa.Column("patient_confirmed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profiles.id"], name=op.f("fk_measurements_patient_id_patient_profiles"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], name=op.f("fk_measurements_report_id_reports"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_measurements")),
    )
    op.create_index(op.f("ix_measurements_measured_at"), "measurements", ["measured_at"], unique=False)
    op.create_index(op.f("ix_measurements_patient_confirmed"), "measurements", ["patient_confirmed"], unique=False)
    op.create_index(op.f("ix_measurements_patient_id"), "measurements", ["patient_id"], unique=False)
    op.create_index("ix_measurements_patient_test_measured", "measurements", ["patient_id", "test_name", "measured_at"], unique=False)
    op.create_index(op.f("ix_measurements_report_id"), "measurements", ["report_id"], unique=False)
    op.create_index(op.f("ix_measurements_test_name"), "measurements", ["test_name"], unique=False)

    # 6. VERIFICATION_RESULTS
    op.create_table(
        "verification_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("verification_status", sa.String(length=64), nullable=False),
        sa.Column("duplicate_detected", sa.Boolean(), nullable=False),
        sa.Column("inconsistency_detected", sa.Boolean(), nullable=False),
        sa.Column("modification_indicators", sa.JSON(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], name=op.f("fk_verification_results_report_id_reports"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_results")),
    )
    op.create_index(op.f("ix_verification_results_report_id"), "verification_results", ["report_id"], unique=True)
    op.create_index(op.f("ix_verification_results_verification_status"), "verification_results", ["verification_status"], unique=False)

    # 7. VERIFICATION_EVIDENCE
    op.create_table(
        "verification_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("verification_id", sa.Uuid(), nullable=False),
        sa.Column("check_type", sa.String(length=64), nullable=False),
        sa.Column("finding", sa.String(length=255), nullable=False),
        sa.Column("supporting_evidence", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["verification_id"], ["verification_results.id"], name=op.f("fk_verification_evidence_verification_id_verification_results"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_evidence")),
    )
    op.create_index(op.f("ix_verification_evidence_check_type"), "verification_evidence", ["check_type"], unique=False)
    op.create_index(op.f("ix_verification_evidence_verification_id"), "verification_evidence", ["verification_id"], unique=False)

    # 8. CONSENT_RECORDS
    op.create_table(
        "consent_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("authorized_user_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(length=255), nullable=True),
        sa.Column("access_scope", sa.String(length=64), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["authorized_user_id"], ["users.id"], name=op.f("fk_consent_records_authorized_user_id_users"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profiles.id"], name=op.f("fk_consent_records_patient_id_patient_profiles"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consent_records")),
    )
    op.create_index(op.f("ix_consent_records_authorized_user_id"), "consent_records", ["authorized_user_id"], unique=False)
    op.create_index("ix_consent_records_patient_authorized", "consent_records", ["patient_id", "authorized_user_id"], unique=False)
    op.create_index(op.f("ix_consent_records_patient_id"), "consent_records", ["patient_id"], unique=False)

    # 9. FAMILY_ACCESS
    op.create_table(
        "family_access",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("family_user_id", sa.Uuid(), nullable=False),
        sa.Column("consent_id", sa.Uuid(), nullable=False),
        sa.Column("access_status", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["consent_id"], ["consent_records.id"], name=op.f("fk_family_access_consent_id_consent_records"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["family_user_id"], ["users.id"], name=op.f("fk_family_access_family_user_id_users"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profiles.id"], name=op.f("fk_family_access_patient_id_patient_profiles"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_family_access")),
    )
    op.create_index(op.f("ix_family_access_access_status"), "family_access", ["access_status"], unique=False)
    op.create_index(op.f("ix_family_access_consent_id"), "family_access", ["consent_id"], unique=True)
    op.create_index(op.f("ix_family_access_family_user_id"), "family_access", ["family_user_id"], unique=False)
    op.create_index(op.f("ix_family_access_patient_id"), "family_access", ["patient_id"], unique=False)
    op.create_index("ix_family_access_patient_user", "family_access", ["patient_id", "family_user_id"], unique=False)

    # 10. REMINDERS
    op.create_table(
        "reminders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("reminder_type", sa.String(length=64), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profiles.id"], name=op.f("fk_reminders_patient_id_patient_profiles"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminders")),
    )
    op.create_index(op.f("ix_reminders_patient_id"), "reminders", ["patient_id"], unique=False)
    op.create_index(op.f("ix_reminders_reminder_type"), "reminders", ["reminder_type"], unique=False)
    op.create_index(op.f("ix_reminders_scheduled_at"), "reminders", ["scheduled_at"], unique=False)
    op.create_index(op.f("ix_reminders_status"), "reminders", ["status"], unique=False)

    # 11. AUDIT_LOGS
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name=op.f("fk_audit_logs_actor_user_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
    )
    op.create_index(op.f("ix_audit_logs_action"), "audit_logs", ["action"], unique=False)
    op.create_index(op.f("ix_audit_logs_actor_user_id"), "audit_logs", ["actor_user_id"], unique=False)
    op.create_index(op.f("ix_audit_logs_outcome"), "audit_logs", ["outcome"], unique=False)
    op.create_index(op.f("ix_audit_logs_resource_id"), "audit_logs", ["resource_id"], unique=False)
    op.create_index(op.f("ix_audit_logs_resource_type"), "audit_logs", ["resource_type"], unique=False)
    op.create_index(op.f("ix_audit_logs_timestamp"), "audit_logs", ["timestamp"], unique=False)

    # PostgreSQL Row-Level Security (RLS) policies on patient-owned tables
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in _RLS_TABLES:
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")

        op.execute(
            f"""
            CREATE POLICY patient_profiles_owner_policy ON patient_profiles
            USING (user_id = {_CURRENT_USER_UUID})
            WITH CHECK (user_id = {_CURRENT_USER_UUID})
            """
        )
        op.execute(
            f"""
            CREATE POLICY reports_owner_policy ON reports
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY report_extractions_owner_policy ON report_extractions
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            WITH CHECK (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )
        op.execute(
            f"""
            CREATE POLICY measurements_owner_policy ON measurements
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )
        op.execute(
            f"""
            CREATE POLICY verification_results_owner_policy ON verification_results
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            WITH CHECK (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )
        op.execute(
            f"""
            CREATE POLICY verification_evidence_owner_policy ON verification_evidence
            USING (
                verification_id IN (
                    SELECT vr.id FROM verification_results vr
                    JOIN reports r ON r.id = vr.report_id
                    WHERE r.patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                )
            )
            WITH CHECK (
                verification_id IN (
                    SELECT vr.id FROM verification_results vr
                    JOIN reports r ON r.id = vr.report_id
                    WHERE r.patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                )
            )
            """
        )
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
        op.execute(
            f"""
            CREATE POLICY reminders_owner_policy ON reminders
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        policies = (
            ("reminders", "reminders_owner_policy"),
            ("family_access", "family_access_owner_policy"),
            ("consent_records", "consent_records_owner_policy"),
            ("verification_evidence", "verification_evidence_owner_policy"),
            ("verification_results", "verification_results_owner_policy"),
            ("measurements", "measurements_owner_policy"),
            ("report_extractions", "report_extractions_owner_policy"),
            ("reports", "reports_owner_policy"),
            ("patient_profiles", "patient_profiles_owner_policy"),
        )
        for tbl, pol in policies:
            op.execute(f"DROP POLICY IF EXISTS {pol} ON {tbl}")
            op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    op.drop_index(op.f("ix_audit_logs_timestamp"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_resource_type"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_resource_id"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_outcome"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_actor_user_id"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_action"), table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index(op.f("ix_reminders_status"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_scheduled_at"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_reminder_type"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_patient_id"), table_name="reminders")
    op.drop_table("reminders")

    op.drop_index("ix_family_access_patient_user", table_name="family_access")
    op.drop_index(op.f("ix_family_access_patient_id"), table_name="family_access")
    op.drop_index(op.f("ix_family_access_family_user_id"), table_name="family_access")
    op.drop_index(op.f("ix_family_access_consent_id"), table_name="family_access")
    op.drop_index(op.f("ix_family_access_access_status"), table_name="family_access")
    op.drop_table("family_access")

    op.drop_index(op.f("ix_consent_records_patient_id"), table_name="consent_records")
    op.drop_index("ix_consent_records_patient_authorized", table_name="consent_records")
    op.drop_index(op.f("ix_consent_records_authorized_user_id"), table_name="consent_records")
    op.drop_table("consent_records")

    op.drop_index(op.f("ix_verification_evidence_verification_id"), table_name="verification_evidence")
    op.drop_index(op.f("ix_verification_evidence_check_type"), table_name="verification_evidence")
    op.drop_table("verification_evidence")

    op.drop_index(op.f("ix_verification_results_verification_status"), table_name="verification_results")
    op.drop_index(op.f("ix_verification_results_report_id"), table_name="verification_results")
    op.drop_table("verification_results")

    op.drop_index(op.f("ix_measurements_test_name"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_report_id"), table_name="measurements")
    op.drop_index("ix_measurements_patient_test_measured", table_name="measurements")
    op.drop_index(op.f("ix_measurements_patient_id"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_patient_confirmed"), table_name="measurements")
    op.drop_index(op.f("ix_measurements_measured_at"), table_name="measurements")
    op.drop_table("measurements")

    op.drop_index(op.f("ix_report_extractions_report_id"), table_name="report_extractions")
    op.drop_index(op.f("ix_report_extractions_extraction_status"), table_name="report_extractions")
    op.drop_table("report_extractions")

    op.drop_index(op.f("ix_reports_uploaded_at"), table_name="reports")
    op.drop_index(op.f("ix_reports_processing_status"), table_name="reports")
    op.drop_index(op.f("ix_reports_patient_id"), table_name="reports")
    op.drop_index("ix_reports_patient_checksum", table_name="reports")
    op.drop_index(op.f("ix_reports_file_checksum"), table_name="reports")
    op.drop_table("reports")

    op.drop_index(op.f("ix_patient_profiles_user_id"), table_name="patient_profiles")
    op.drop_table("patient_profiles")

    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_index(op.f("ix_users_account_status"), table_name="users")
    op.drop_table("users")
