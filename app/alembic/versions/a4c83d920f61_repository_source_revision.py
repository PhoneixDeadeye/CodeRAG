"""Store the immutable source revision used for each repository index."""

from alembic import op
import sqlalchemy as sa


revision = "a4c83d920f61"
down_revision = "32fe139aa254"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "repositories",
        sa.Column("source_revision", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_repositories_source_revision", "repositories", ["source_revision"]
    )


def downgrade():
    op.drop_index("ix_repositories_source_revision", table_name="repositories")
    op.drop_column("repositories", "source_revision")
