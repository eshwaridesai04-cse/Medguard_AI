"""Phase 10 health assistant conversations and encrypted message tables with RLS

Revision ID: 0008_phase10_health_assistant
Revises: 0007_phase9_privacy_consent
Create Date: 2026-12-18

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_phase10_health_assistant"
down_revision: Union[str, Sequence[str], None] = "0007_phase9_privacy_consent"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CURRENT_USER_UUID = "NULLIF(current_setting('app.current_user_id', true), '')::uuid"
_OWNED_PATIENT_SUBQUERY = f"SELECT id FROM patient_profiles WHERE user_id = {_CURRENT_USER_UUID}"


def upgrade() -> None:
    op.create_table(
        "health_conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("topic_label", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient_profiles.id"],
            name=op.f("fk_health_conversations_patient_id_patient_profiles"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_health_conversations")),
    )
    op.create_index(op.f("ix_health_conversations_patient_id"), "health_conversations", ["patient_id"], unique=False)

    op.create_table(
        "health_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("sender_role", sa.String(length=16), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("intent", sa.String(length=64), nullable=False),
        sa.Column("detected_topic", sa.String(length=64), nullable=True),
        sa.Column("is_emergency", sa.Boolean(), nullable=False),
        sa.Column("used_personal_context", sa.Boolean(), nullable=False),
        sa.Column("safety_check_passed", sa.Boolean(), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("encryption_nonce", sa.String(length=64), nullable=False),
        sa.Column("encryption_tag", sa.String(length=64), nullable=False),
        sa.Column("content_checksum", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["health_conversations.id"],
            name=op.f("fk_health_messages_conversation_id_health_conversations"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient_profiles.id"],
            name=op.f("fk_health_messages_patient_id_patient_profiles"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_health_messages")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_health_messages_storage_key")),
    )
    op.create_index("ix_health_messages_conv_created", "health_messages", ["conversation_id", "created_at"], unique=False)
    op.create_index(op.f("ix_health_messages_conversation_id"), "health_messages", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_health_messages_patient_id"), "health_messages", ["patient_id"], unique=False)

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ("health_conversations", "health_messages"):
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"""
                CREATE POLICY {tbl}_owner_policy ON {tbl}
                FOR ALL
                USING (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
                WITH CHECK (patient_id IN ({_OWNED_PATIENT_SUBQUERY}))
                """
            )

        # Extend audit_logs_select_resource_owner to include health_conversations
        op.execute("DROP POLICY IF EXISTS audit_logs_select_resource_owner ON audit_logs")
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
                OR (
                    resource_type = 'health_conversations'
                    AND resource_id IN (
                        SELECT id FROM health_conversations WHERE patient_id IN ({_OWNED_PATIENT_SUBQUERY})
                    )
                )
            )
            """
        )

        op.execute(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'medguard_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE health_conversations TO medguard_app;
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE health_messages TO medguard_app;
                END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ("health_messages", "health_conversations"):
            op.execute(f"DROP POLICY IF EXISTS {tbl}_owner_policy ON {tbl}")
            op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    op.drop_index(op.f("ix_health_messages_patient_id"), table_name="health_messages")
    op.drop_index(op.f("ix_health_messages_conversation_id"), table_name="health_messages")
    op.drop_index("ix_health_messages_conv_created", table_name="health_messages")
    op.drop_table("health_messages")

    op.drop_index(op.f("ix_health_conversations_patient_id"), table_name="health_conversations")
    op.drop_table("health_conversations")
