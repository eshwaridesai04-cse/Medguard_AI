"""Phase 6 verification evidence, fingerprints, rule versions, and ML model registry

Revision ID: 0005_phase6_verification_ml
Revises: 0004_phase5_ocr_extraction
Create Date: 2026-12-18

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005_phase6_verification_ml"
down_revision: Union[str, Sequence[str], None] = "0004_phase5_ocr_extraction"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CURRENT_USER_UUID = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
_OWNED_PATIENT_SUBQUERY = f"SELECT id FROM patient_profiles WHERE user_id = {_CURRENT_USER_UUID}"


def upgrade() -> None:
    # 1. Create verification_rule_versions
    op.create_table(
        "verification_rule_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("version_tag", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("rules_manifest_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_rule_versions")),
    )
    op.create_index(op.f("ix_verification_rule_versions_is_active"), "verification_rule_versions", ["is_active"], unique=False)
    op.create_index(op.f("ix_verification_rule_versions_version_tag"), "verification_rule_versions", ["version_tag"], unique=True)

    # 2. Create document_fingerprints
    op.create_table(
        "document_fingerprints",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column("perceptual_hash", sa.String(length=64), nullable=True),
        sa.Column("page_hashes_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patient_profiles.id"], name=op.f("fk_document_fingerprints_patient_id_patient_profiles"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["report_id"], ["reports.id"], name=op.f("fk_document_fingerprints_report_id_reports"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_fingerprints")),
    )
    op.create_index(op.f("ix_document_fingerprints_patient_id"), "document_fingerprints", ["patient_id"], unique=False)
    op.create_index(op.f("ix_document_fingerprints_perceptual_hash"), "document_fingerprints", ["perceptual_hash"], unique=False)
    op.create_index(op.f("ix_document_fingerprints_report_id"), "document_fingerprints", ["report_id"], unique=True)
    op.create_index(op.f("ix_document_fingerprints_sha256_hash"), "document_fingerprints", ["sha256_hash"], unique=False)

    # 3. Enhance verification_results and verification_evidence
    with op.batch_alter_table("verification_results") as batch_op:
        batch_op.add_column(sa.Column("rule_version_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column("manual_review_status", sa.String(length=32), nullable=False, server_default="not_required")
        )
        batch_op.add_column(sa.Column("manual_review_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_by_user_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index(op.f("ix_verification_results_manual_review_status"), ["manual_review_status"], unique=False)
        batch_op.create_index(op.f("ix_verification_results_rule_version_id"), ["rule_version_id"], unique=False)
        batch_op.create_foreign_key(
            op.f("fk_verification_results_rule_version_id_verification_rule_versions"),
            "verification_rule_versions",
            ["rule_version_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            op.f("fk_verification_results_reviewed_by_user_id_users"),
            "users",
            ["reviewed_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("verification_evidence") as batch_op:
        batch_op.add_column(sa.Column("check_id", sa.String(length=64), nullable=False, server_default="CHECK"))
        batch_op.add_column(sa.Column("severity", sa.String(length=32), nullable=False, server_default="info"))
        batch_op.add_column(sa.Column("recommended_action", sa.String(length=255), nullable=True))
        batch_op.create_index(op.f("ix_verification_evidence_check_id"), ["check_id"], unique=False)
        batch_op.create_index(op.f("ix_verification_evidence_severity"), ["severity"], unique=False)

    # 4. Create model_registry and model_evaluations
    op.create_table(
        "model_registry",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("model_name", sa.String(length=128), nullable=False),
        sa.Column("model_type", sa.String(length=64), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("dataset_version", sa.String(length=128), nullable=False),
        sa.Column("dataset_source", sa.String(length=255), nullable=False),
        sa.Column("dataset_license", sa.String(length=128), nullable=False),
        sa.Column("artifact_storage_key", sa.String(length=512), nullable=True),
        sa.Column("feature_config_json", sa.JSON(), nullable=False),
        sa.Column("training_config_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("status_reason", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_registry")),
    )
    op.create_index(op.f("ix_model_registry_is_active"), "model_registry", ["is_active"], unique=False)
    op.create_index(op.f("ix_model_registry_model_name"), "model_registry", ["model_name"], unique=False)
    op.create_index(op.f("ix_model_registry_model_type"), "model_registry", ["model_type"], unique=False)
    op.create_index(op.f("ix_model_registry_status"), "model_registry", ["status"], unique=False)

    op.create_table(
        "model_evaluations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("model_registry_id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_dataset_version", sa.String(length=128), nullable=False),
        sa.Column("split_strategy", sa.String(length=128), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["model_registry_id"], ["model_registry.id"], name=op.f("fk_model_evaluations_model_registry_id_model_registry"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_evaluations")),
    )
    op.create_index(op.f("ix_model_evaluations_model_registry_id"), "model_evaluations", ["model_registry_id"], unique=False)

    # 5. PostgreSQL RLS & least-privilege grants
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE document_fingerprints ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE document_fingerprints FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY document_fingerprints_owner_policy ON document_fingerprints
            USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
            """
        )

        # Allow consent-backed SELECT on verification_results & verification_evidence
        op.execute("DROP POLICY IF EXISTS verification_results_owner_policy ON verification_results")
        op.execute(
            f"""
            CREATE POLICY verification_results_owner_select ON verification_results
            FOR SELECT
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )
        op.execute(
            f"""
            CREATE POLICY verification_results_consent_select ON verification_results
            FOR SELECT
            USING (
                EXISTS (
                    SELECT 1
                    FROM reports r
                    JOIN consent_records cr ON cr.patient_id = r.patient_id
                    JOIN family_access fa ON fa.consent_id = cr.id
                    WHERE r.id = verification_results.report_id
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
            CREATE POLICY verification_results_owner_write ON verification_results
            FOR ALL
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            WITH CHECK (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )

        op.execute("DROP POLICY IF EXISTS verification_evidence_owner_policy ON verification_evidence")
        op.execute(
            f"""
            CREATE POLICY verification_evidence_owner_select ON verification_evidence
            FOR SELECT
            USING (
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
            CREATE POLICY verification_evidence_consent_select ON verification_evidence
            FOR SELECT
            USING (
                EXISTS (
                    SELECT 1
                    FROM verification_results vr
                    JOIN reports r ON r.id = vr.report_id
                    JOIN consent_records cr ON cr.patient_id = r.patient_id
                    JOIN family_access fa ON fa.consent_id = cr.id
                    WHERE vr.id = verification_evidence.verification_id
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
            CREATE POLICY verification_evidence_owner_write ON verification_evidence
            FOR ALL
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

        # Grant least-privilege permissions on new tables to medguard_app if it exists
        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medguard_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE document_fingerprints TO medguard_app;
                    GRANT SELECT, INSERT, UPDATE ON TABLE verification_rule_versions TO medguard_app;
                    GRANT SELECT, INSERT, UPDATE ON TABLE model_registry TO medguard_app;
                    GRANT SELECT, INSERT ON TABLE model_evaluations TO medguard_app;
                END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for pol in (
            "verification_evidence_owner_write",
            "verification_evidence_consent_select",
            "verification_evidence_owner_select",
        ):
            op.execute(f"DROP POLICY IF EXISTS {pol} ON verification_evidence")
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

        for pol in (
            "verification_results_owner_write",
            "verification_results_consent_select",
            "verification_results_owner_select",
        ):
            op.execute(f"DROP POLICY IF EXISTS {pol} ON verification_results")
        op.execute(
            f"""
            CREATE POLICY verification_results_owner_policy ON verification_results
            USING (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            WITH CHECK (report_id IN (SELECT id FROM reports WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})))
            """
        )

        op.execute("DROP POLICY IF EXISTS document_fingerprints_owner_policy ON document_fingerprints")
        op.execute("ALTER TABLE document_fingerprints NO FORCE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE document_fingerprints DISABLE ROW LEVEL SECURITY")

    op.drop_index(op.f("ix_model_evaluations_model_registry_id"), table_name="model_evaluations")
    op.drop_table("model_evaluations")

    op.drop_index(op.f("ix_model_registry_status"), table_name="model_registry")
    op.drop_index(op.f("ix_model_registry_model_type"), table_name="model_registry")
    op.drop_index(op.f("ix_model_registry_model_name"), table_name="model_registry")
    op.drop_index(op.f("ix_model_registry_is_active"), table_name="model_registry")
    op.drop_table("model_registry")

    with op.batch_alter_table("verification_evidence") as batch_op:
        batch_op.drop_index(op.f("ix_verification_evidence_severity"))
        batch_op.drop_index(op.f("ix_verification_evidence_check_id"))
        batch_op.drop_column("recommended_action")
        batch_op.drop_column("severity")
        batch_op.drop_column("check_id")

    with op.batch_alter_table("verification_results") as batch_op:
        batch_op.drop_constraint(op.f("fk_verification_results_reviewed_by_user_id_users"), type_="foreignkey")
        batch_op.drop_constraint(op.f("fk_verification_results_rule_version_id_verification_rule_versions"), type_="foreignkey")
        batch_op.drop_index(op.f("ix_verification_results_rule_version_id"))
        batch_op.drop_index(op.f("ix_verification_results_manual_review_status"))
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("reviewed_by_user_id")
        batch_op.drop_column("manual_review_notes")
        batch_op.drop_column("manual_review_status")
        batch_op.drop_column("confidence")
        batch_op.drop_column("rule_version_id")

    op.drop_index(op.f("ix_document_fingerprints_sha256_hash"), table_name="document_fingerprints")
    op.drop_index(op.f("ix_document_fingerprints_report_id"), table_name="document_fingerprints")
    op.drop_index(op.f("ix_document_fingerprints_perceptual_hash"), table_name="document_fingerprints")
    op.drop_index(op.f("ix_document_fingerprints_patient_id"), table_name="document_fingerprints")
    op.drop_table("document_fingerprints")

    op.drop_index(op.f("ix_verification_rule_versions_version_tag"), table_name="verification_rule_versions")
    op.drop_index(op.f("ix_verification_rule_versions_is_active"), table_name="verification_rule_versions")
    op.drop_table("verification_rule_versions")
