"""Create homelab.threshold_paces

Homelab fork revision: only ever touches the `homelab` schema.

The owner's threshold pace over time (from races and time trials), so each
run's training load uses the pace in effect on its date. Dropping it puts
every run back on the single pace in training_load_settings.

Revision ID: hl0010
Revises: hl0009
Create Date: 2026-11-28 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "hl0010"
down_revision: str | None = "hl0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "threshold_paces",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("threshold_pace", sa.Float(), nullable=False),
        sa.Column("source", sa.String(length=200), nullable=True),
        sa.Column("source_activity_id", sa.Integer(), nullable=True),
        # Unqualified on purpose, as in hl0001: resolves through search_path to
        # upstream's tables.
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="threshold_paces_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "effective_from", name="threshold_paces_pkey"),
        sa.CheckConstraint("threshold_pace > 0", name="threshold_paces_pace_check"),
        schema="homelab",
    )


def downgrade() -> None:
    op.drop_table("threshold_paces", schema="homelab")
