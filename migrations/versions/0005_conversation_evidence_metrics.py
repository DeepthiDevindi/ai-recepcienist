"""Persist evidence references and measured voice latency events."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "conversations",
        "deepgram_audio_seconds",
        existing_type=sa.Integer(),
        type_=sa.Numeric(12, 3),
        postgresql_using="deepgram_audio_seconds::numeric(12,3)",
    )
    op.add_column(
        "conversation_turns",
        sa.Column("evidence_ids", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.create_table(
        "conversation_metrics",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "conversation_id",
            sa.String(36),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("value_ms", sa.Numeric(12, 3), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("value_ms >= 0", name="ck_conversation_metrics_nonnegative"),
    )
    op.create_index(
        "ix_conversation_metrics_lookup",
        "conversation_metrics",
        ["conversation_id", "kind"],
    )


def downgrade():
    op.drop_index("ix_conversation_metrics_lookup", table_name="conversation_metrics")
    op.drop_table("conversation_metrics")
    op.drop_column("conversation_turns", "evidence_ids")
    op.alter_column(
        "conversations",
        "deepgram_audio_seconds",
        existing_type=sa.Numeric(12, 3),
        type_=sa.Integer(),
        postgresql_using="round(deepgram_audio_seconds)::integer",
    )
