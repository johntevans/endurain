"""Pydantic schemas for training plans and their progress.

A plan is uploaded whole, as one document (``TrainingPlanDocument``), and
stored as JSON: nothing queries inside it, and the format can grow without a
migration. Targets are weekly, in seconds and metres like the rest of
Endurain; the page converts to the viewer's units. Progress is never stored:
it is computed from the activities on every request, so uploads, edits, tag
and lap-intensity changes show up on the next read.
"""

import datetime as dt
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{0,99}$"

MAX_WEEKS = 52
MAX_SESSIONS_PER_WEEK = 20
MAX_RACES = 20

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


class SessionKind(StrEnum):
    """What a planned session is, matched to an activity by its tag.

    ``short``, ``medium`` and ``long`` are the Norwegian Singles Method's
    sub-threshold sessions (tags ``nsm_short``, ``nsm_medium``, ``nsm_long``);
    ``race`` matches the ``race`` tag; ``other`` is any other workout. A
    session activity no kind claims fills any planned session left over.
    """

    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"
    RACE = "race"
    OTHER = "other"


class WeekStatus(StrEnum):
    """Where a plan week sits relative to today."""

    PAST = "past"
    CURRENT = "current"
    FUTURE = "future"


class PlanRace(BaseModel):
    """A race in the plan: the goal race or one on the way."""

    name: ShortText
    date: dt.date
    start_time: ShortText | None = Field(default=None, description="Local start time as written, e.g. 7:30 am")
    role: ShortText | None = Field(default=None, description="e.g. A race, B race")
    goal: LongText | None = None

    model_config = ConfigDict(extra="forbid")


class PlanTargets(BaseModel):
    """A week's running targets.

    ``total_s`` is all running time: quality, easy, the long run, and the
    warm-ups, cool-downs and rest of sessions. ``quality_s`` is rep and race
    time only. ``easy_s`` is everything else but the long run, sessions'
    warm-ups, rest and cool-downs included, so quality, easy and the long run
    add up to the total. It is always derived as ``total_s - quality_s -
    long_run_s``: a plan may send its own figure (often its easy runs alone),
    and that is replaced. ``long_run_s`` is 0 in a week without a long run.
    """

    total_s: int = Field(..., ge=0, le=7 * 86400)
    quality_s: int = Field(default=0, ge=0, le=7 * 86400)
    easy_s: int = Field(default=0, ge=0, le=7 * 86400)
    long_run_s: int = Field(default=0, ge=0, le=86400)
    elevation_m: float | None = Field(default=None, ge=0, le=100000)
    strength: int = Field(default=0, ge=0, le=14)
    prehab: int = Field(default=0, ge=0, le=14)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _derive_easy(self) -> Self:
        self.easy_s = max(0, self.total_s - self.quality_s - self.long_run_s)
        return self


class PlanSession(BaseModel):
    """One planned session (a workout or race), on no particular day."""

    kind: SessionKind
    label: ShortText = Field(..., description="The session as the plan writes it, e.g. 10 x 3 min")
    duration_s: int = Field(..., gt=0, le=86400, description="Whole session: warm-up, reps, rest and cool-down")
    quality_s: int = Field(default=0, ge=0, le=86400, description="Rep or race time")
    excluded_from_totals: bool = Field(
        default=False,
        description="The week's targets leave this session out (a race the plan totals exclude)",
    )

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _quality_within_duration(self) -> Self:
        if self.quality_s > self.duration_s:
            raise ValueError("quality_s must not exceed duration_s")
        return self


class PlanWeek(BaseModel):
    """One Monday-to-Sunday week of the plan."""

    number: int = Field(..., ge=1, le=MAX_WEEKS)
    phase: ShortText | None = None
    focus: ShortText | None = None
    targets: PlanTargets
    sessions: list[PlanSession] = Field(default_factory=list, max_length=MAX_SESSIONS_PER_WEEK)
    strides: ShortText | None = None
    notes: LongText | None = None

    model_config = ConfigDict(extra="forbid")


class TrainingPlanDocument(BaseModel):
    """A whole plan, as uploaded. Week ``n`` runs from ``start_date + 7(n-1)`` days."""

    name: ShortText
    start_date: date = Field(..., description="Monday of week 1")
    goal: LongText | None = None
    race: PlanRace = Field(..., description="The goal race, in the last week")
    races: list[PlanRace] = Field(default_factory=list, max_length=MAX_RACES, description="Other races")
    weeks: list[PlanWeek] = Field(..., min_length=1, max_length=MAX_WEEKS)
    source_revision: ShortText | None = Field(default=None, description="Where the plan came from, e.g. a git commit")

    model_config = ConfigDict(extra="forbid")

    @property
    def end_date(self) -> date:
        """Sunday of the last week."""
        return self.start_date + timedelta(days=7 * len(self.weeks) - 1)

    @model_validator(mode="after")
    def _check_calendar(self) -> Self:
        if self.start_date.weekday() != 0:
            raise ValueError("start_date must be a Monday")
        if [week.number for week in self.weeks] != list(range(1, len(self.weeks) + 1)):
            raise ValueError("weeks must be numbered 1, 2, 3, ... in order")
        if not self.start_date <= self.race.date <= self.end_date:
            raise ValueError("race.date must fall within the plan's weeks")
        return self


class TrainingPlanSummary(BaseModel):
    """A stored plan, without its weeks."""

    slug: str
    name: str
    start_date: date
    end_date: date
    race_name: str
    race_date: date
    source_revision: str | None = None
    uploaded_at: datetime

    model_config = ConfigDict(extra="forbid")


class PlanActivity(BaseModel):
    """An activity counted in a week, trimmed to what the page links and shows."""

    id: int
    name: str
    local_date: date
    timer_s: float = Field(..., ge=0)
    quality_s: float = Field(default=0, ge=0)

    model_config = ConfigDict(extra="forbid")


class PlanSessionProgress(PlanSession):
    """A planned session and the activity that did it, if any."""

    activity: PlanActivity | None = None


class WeekActuals(BaseModel):
    """What was run in a week, measured the way the targets are.

    Runs only, except the strength and prehab counts. A session the plan
    excludes from its totals is left out of every figure except distance.
    ``easy_s`` is the total less quality and the long run, so sessions'
    warm-ups, rest and cool-downs count as easy.
    """

    total_s: float = 0
    quality_s: float = 0
    easy_s: float = 0
    long_run: PlanActivity | None = Field(
        default=None,
        description="The longest run that is not a session; mid-week, only once it reaches 90% of the target",
    )
    distance_m: float = 0
    elevation_m: float = 0
    runs: int = 0
    strength: int = 0
    prehab: int = 0

    model_config = ConfigDict(extra="forbid")


class WeekRemaining(BaseModel):
    """What is left of the current week's targets.

    ``easy_s`` is the total left after the sessions and long run still to
    come (whole sessions, warm-ups and cool-downs included): the easy runs
    that would hit the total. ``days_left`` counts
    today; nothing assumes how many of them are run.
    """

    total_s: float = 0
    easy_s: float = 0
    long_run_s: int = 0
    sessions: int = 0
    days_left: int = Field(..., ge=1, le=7)

    model_config = ConfigDict(extra="forbid")


class PlanWeekProgress(BaseModel):
    """One plan week with its targets and what was done."""

    number: int
    start_date: date
    end_date: date
    status: WeekStatus
    phase: str | None = None
    focus: str | None = None
    strides: str | None = None
    notes: str | None = None
    targets: PlanTargets
    sessions: list[PlanSessionProgress]
    extra_sessions: list[PlanActivity] = Field(
        default_factory=list, description="Session activities beyond the planned sessions"
    )
    actual: WeekActuals
    remaining: WeekRemaining | None = Field(default=None, description="The current week only")

    model_config = ConfigDict(extra="forbid")


class TrainingPlanProgress(BaseModel):
    """A plan with every week's progress as of ``today``."""

    slug: str
    name: str
    goal: str | None = None
    source_revision: str | None = None
    uploaded_at: datetime
    today: date
    start_date: date
    end_date: date
    race: PlanRace
    races: list[PlanRace]
    current_week: int | None = Field(default=None, description="Null before the plan starts or after it ends")
    weeks: list[PlanWeekProgress]

    model_config = ConfigDict(extra="forbid")
