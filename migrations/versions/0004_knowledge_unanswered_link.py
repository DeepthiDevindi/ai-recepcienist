"""Link reviewed knowledge drafts back to their unanswered source question."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "knowledge_entries",
        sa.Column(
            "source_unanswered_id",
            sa.String(36),
            sa.ForeignKey("unanswered_questions.id"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_knowledge_source_unanswered",
        "knowledge_entries",
        ["source_unanswered_id"],
    )


def downgrade():
    op.drop_index("ix_knowledge_source_unanswered", table_name="knowledge_entries")
    op.drop_column("knowledge_entries", "source_unanswered_id")
