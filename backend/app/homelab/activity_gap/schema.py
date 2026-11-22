"""Pydantic schemas for a run's grade-adjusted pace."""

from pydantic import BaseModel, ConfigDict, Field


class ActivityGapRead(BaseModel):
    """One activity's grade-adjusted pace."""

    activity_id: int = Field(..., description="Activity ID")
    gap_pace: float | None = Field(
        default=None,
        description="Grade-adjusted average pace in s/m; null for anything but an outdoor run with usable streams",
    )

    model_config = ConfigDict(extra="forbid")
