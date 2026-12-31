"""Enable vector on the application database."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade():
    # The extension can predate the migration and may have dependents.
    pass
