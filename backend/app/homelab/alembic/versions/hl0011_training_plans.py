"""Create homelab.training_plans

Homelab fork revision: only ever touches the `homelab` schema.

Training plans the owner uploads (weekly targets, sessions, races), one row
per plan, the plan itself as JSON. Progress against a plan is computed from
the activities on every read and never stored. Dropping the table removes
the plans and nothing else.

Revision ID: hl0011
Revises: hl0010
Create Date: 2026-12-04 00:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "hl0011"
down_revision: str | None = "hl0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_plans",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=250), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("race_date", sa.Date(), nullable=False),
        sa.Column("document", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        # Unqualified on purpose, as in hl0001: resolves through search_path to
        # upstream's tables.
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="training_plans_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="training_plans_pkey"),
        sa.UniqueConstraint("user_id", "slug", name="training_plans_user_id_slug_key"),
        sa.CheckConstraint("start_date <= race_date AND race_date <= end_date", name="training_plans_dates_check"),
        schema="homelab",
    )


def downgrade() -> None:
    op.drop_table("training_plans", schema="homelab")
