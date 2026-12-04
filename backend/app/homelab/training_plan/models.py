"""ORM model for ``homelab.training_plans``.

Created by ``homelab/alembic/versions/hl0011_training_plans.py``, which also
adds the foreign key to ``users.id`` (ON DELETE CASCADE), not declared here
for the reason given in ``homelab.database``.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from homelab.database import HomelabBase


class TrainingPlan(HomelabBase):
    """One uploaded training plan.

    The plan itself is ``document``, a validated ``TrainingPlanDocument``; the
    dates are copied out so the current plan can be picked without reading
    it. An upload with the same slug replaces the row.

    Attributes:
        id: Surrogate key.
        user_id: Upstream ``users.id``; the plan's owner.
        slug: The owner's name for the plan in URLs, e.g. ``napa-2027``.
        name: Display name.
        start_date: Monday of week 1.
        end_date: Sunday of the last week.
        race_date: The goal race's date.
        document: The whole plan as uploaded.
        uploaded_at: When it was last uploaded.
    """

    __tablename__ = "training_plans"
    __table_args__ = (
        UniqueConstraint("user_id", "slug", name="training_plans_user_id_slug_key"),
        CheckConstraint("start_date <= race_date AND race_date <= end_date", name="training_plans_dates_check"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    race_date: Mapped[date] = mapped_column(Date, nullable=False)
    document: Mapped[dict[str, Any]] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
