"""Create homelab.activity_gaps

Homelab fork revision: only ever touches the `homelab` schema.

Each run's grade-adjusted pace, computed from upstream's streams; dropping it
loses nothing else.

Revision ID: hl0009
Revises: hl0008
Create Date: 2026-11-22 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "hl0009"
down_revision: str | None = "hl0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "activity_gaps",
        sa.Column("activity_id", sa.Integer(), nullable=False),
        sa.Column("gap_pace", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("activity_type", sa.Integer(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        # Unqualified on purpose, as in hl0001: resolves through search_path to
        # upstream's tables.
        sa.ForeignKeyConstraint(
            ["activity_id"],
            ["activities.id"],
            name="activity_gaps_activity_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("activity_id", name="activity_gaps_pkey"),
        sa.CheckConstraint("status IN ('ok', 'indoor', 'no_data')", name="activity_gaps_status_check"),
        sa.CheckConstraint("(status = 'ok') = (gap_pace IS NOT NULL)", name="activity_gaps_pace_check"),
        schema="homelab",
    )


def downgrade() -> None:
    op.drop_table("activity_gaps", schema="homelab")
