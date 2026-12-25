"""Scope repository records to their Buildlog owner."""

import sqlalchemy as sa
from alembic import op

revision = "0002_repository_owner"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    existing_count = connection.execute(
        sa.text("SELECT COUNT(*) FROM repositories")
    ).scalar_one()
    if existing_count:
        raise RuntimeError(
            "Cannot assign existing repositories automatically. "
            "Backfill repositories.user_id manually before applying this migration."
        )

    op.add_column(
        "repositories",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    op.create_index("ix_repositories_user_id", "repositories", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_repositories_user_id", table_name="repositories")
    op.drop_column("repositories", "user_id")
