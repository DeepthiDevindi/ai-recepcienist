"""Track the sample count needed for exact rolling conversation latency."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "conversations",
        sa.Column("response_count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_column("conversations", "response_count")
