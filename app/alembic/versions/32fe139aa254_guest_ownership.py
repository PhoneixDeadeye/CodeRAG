"""Separate guest and account repository ownership."""

from datetime import datetime, timezone
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "32fe139aa254"
down_revision = "c7e4d1b2a930"
branch_labels = None
depends_on = None


def upgrade():
    guests = op.create_table(
        "guest_identities",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_guest_identities_expires_at", guests.name, ["expires_at"])
    op.add_column("repositories", sa.Column("guest_id", sa.String(), nullable=True))
    op.create_foreign_key(
        "fk_repositories_guest_id_guest_identities",
        "repositories",
        guests.name,
        ["guest_id"],
        ["id"],
    )
    op.create_index("ix_repositories_guest_id", "repositories", ["guest_id"])
    # Historical unowned rows have no proof of ownership. Preserve their data
    # under an expired principal for which no credential has ever been issued.
    bind = op.get_bind()
    repos = sa.table(
        "repositories",
        sa.column("user_id"),
        sa.column("guest_id"),
        sa.column("local_path"),
    )
    normalized_path = sa.func.replace(repos.c.local_path, sa.func.chr(92), "/")
    suspect = sa.or_(
        repos.c.user_id.is_(None),
        normalized_path.regexp_match(r"(^|/)guests/[^/]+/repos/[^/]+/source/?$"),
    )
    if bind.scalar(sa.select(sa.exists().where(suspect))):
        quarantine = str(uuid4())
        bind.execute(
            guests.insert().values(
                id=quarantine, generation=0, expires_at=datetime.now(timezone.utc)
            )
        )
        bind.execute(
            repos.update().where(suspect).values(guest_id=quarantine, user_id=None)
        )
    # Older chat handlers committed before checking the supplied repository.
    # Preserve ambiguous rows without exposing the repository or conversation.
    bind.execute(
        sa.text("""
        UPDATE chat_sessions AS s SET user_id=NULL, organization_id=NULL, repo_id=NULL
        FROM repositories AS r
        WHERE s.repo_id=r.id AND s.user_id IS DISTINCT FROM r.user_id
    """)
    )
    op.create_check_constraint(
        "exactly_one_owner", "repositories", "(user_id IS NULL) <> (guest_id IS NULL)"
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM repositories WHERE guest_id IS NOT NULL")
    ):
        raise RuntimeError(
            "Guest-owned repositories exist. Restore a pre-upgrade backup or archive the guest data before downgrade."
        )
    op.drop_constraint(
        op.f("ck_repositories_exactly_one_owner"), "repositories", type_="check"
    )
    op.drop_index("ix_repositories_guest_id", table_name="repositories")
    op.drop_column("repositories", "guest_id")
    op.drop_table("guest_identities")
