"""ORM model for ``homelab.activity_gaps``.

Created by ``homelab/alembic/versions/hl0009_activity_gaps.py``, which also adds
the foreign key to ``activities.id`` (ON DELETE CASCADE), not declared here for
the reason given in ``homelab.database``.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from homelab.database import HomelabBase


class ActivityGap(HomelabBase):
    """One run's grade-adjusted pace: a cache, rebuilt at will.

    Every run has a row once computed, with or without a GAP, so a run that
    has none is not looked at again.

    Attributes:
        activity_id: Upstream ``activities.id``.
        gap_pace: Grade-adjusted average pace, seconds per metre like
            ``activities.pace``; ``None`` when the run has none.
        status: ``ok``, or why ``gap_pace`` is empty: ``indoor`` (treadmill,
            virtual) or ``no_data`` (no GPS track, or streams that do not cover
            the run).
        activity_type: The activity's type when computed; a change of type
            makes the row stale.
        computed_at: When it was computed.
    """

    __tablename__ = "activity_gaps"
    __table_args__ = (
        CheckConstraint("status IN ('ok', 'indoor', 'no_data')", name="activity_gaps_status_check"),
        CheckConstraint("(status = 'ok') = (gap_pace IS NOT NULL)", name="activity_gaps_pace_check"),
    )

    activity_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gap_pace: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    activity_type: Mapped[int] = mapped_column(Integer, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
