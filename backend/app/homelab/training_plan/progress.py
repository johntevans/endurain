"""Progress against a training plan, computed from the activities.

Pure functions over the plan and the training log's activities (which carry
local dates, tags and quality time), so nothing here touches the database and
nothing is stored: a new activity, an edit, a tag or a lap-intensity change
is reflected on the next read.

How a week is measured, matching the plan's own definitions:

- **Runs** are the running types (``ACTIVITY_TYPES_BY_SPORT["run"]``); every
  figure but the strength and prehab counts is runs only.
- **Total** is the runs' timer time, warm-up and cool-down activities included.
- **Sessions** are runs tagged race, workout or a method tag. Each fills a
  planned session of its kind first (``nsm_short`` a ``short`` session, and so
  on); one no kind claims fills any planned session left, in plan order, and
  any beyond that are extras.
- **Quality** is the sessions' quality time (their active and interval laps;
  see ``homelab.training_log``).
- **Long run** is the longest run that is not a session. In a finished week
  it always counts; in the current week only once it reaches 90% of the
  target, so the longest run so far is not mistaken for the long run.
- **Easy** is the total less quality and the long run: the easy runs and
  the sessions' warm-ups, rest and cool-downs. Quality, easy and the long
  run add up to the total, as the targets do (``PlanTargets``).
- **Race-day runs**, untagged runs on the day of a race (its warm-up and
  cool-down, often recorded separately), belong to the race: they count in
  the total and as easy, as a session's warm-up does, but never as the long
  run.
- A session the plan excludes from its totals (a race whose week totals
  leave it out) is left out of every figure except distance, with its
  race-day runs.
"""

from collections.abc import Sequence
from datetime import date, timedelta

import modules.activities.activity.constants as activity_constants
from homelab.activity_tags.schema import ActivityTagKey
from homelab.lap_intensity import schema as intensity_schema
from homelab.training_log.schema import TrainingLogActivity
from homelab.training_plan import schema as plan_schema

RUN_TYPES: frozenset[int] = frozenset(activity_constants.ACTIVITY_TYPES_BY_SPORT["run"])
STRENGTH_TYPES: frozenset[int] = frozenset({19, 20})  # Strength training, CrossFit
PREHAB_TYPES: frozenset[int] = frozenset({1001})  # Physical therapy (fork-only)

SESSION_TAGS: frozenset[str] = intensity_schema.QUALITY_TAGS

KIND_BY_TAG: dict[str, plan_schema.SessionKind] = {
    ActivityTagKey.NSM_SHORT: plan_schema.SessionKind.SHORT,
    ActivityTagKey.NSM_MEDIUM: plan_schema.SessionKind.MEDIUM,
    ActivityTagKey.NSM_LONG: plan_schema.SessionKind.LONG,
    ActivityTagKey.RACE: plan_schema.SessionKind.RACE,
}

# Mid-week, the longest easy run counts as the long run from this share of the target.
LONG_RUN_DONE_FRACTION = 0.9


def week_dates(start_date: date, number: int) -> tuple[date, date]:
    """Monday and Sunday of plan week ``number`` (1-based)."""
    monday = start_date + timedelta(days=7 * (number - 1))
    return monday, monday + timedelta(days=6)


def current_week_number(document: plan_schema.TrainingPlanDocument, today: date) -> int | None:
    """The plan week containing ``today``, or ``None`` outside the plan."""
    if not document.start_date <= today <= document.end_date:
        return None
    return (today - document.start_date).days // 7 + 1


def _ref(activity: TrainingLogActivity) -> plan_schema.PlanActivity:
    return plan_schema.PlanActivity(
        id=activity.id,
        name=activity.name,
        local_date=activity.local_date,
        timer_s=activity.total_timer_time,
        quality_s=activity.quality_time,
    )


def _match_sessions(
    planned: Sequence[plan_schema.PlanSession],
    session_runs: Sequence[TrainingLogActivity],
) -> tuple[list[TrainingLogActivity | None], list[TrainingLogActivity]]:
    """Pair session activities with planned sessions.

    Returns:
        The activity for each planned session (or ``None``), and the session
        activities left over.
    """
    matched: list[TrainingLogActivity | None] = [None] * len(planned)

    def first_open(accepts) -> int | None:
        return next((i for i, s in enumerate(planned) if matched[i] is None and accepts(s)), None)

    unclaimed: list[TrainingLogActivity] = []
    for activity in session_runs:
        kinds = {KIND_BY_TAG[tag] for tag in activity.tags if tag in KIND_BY_TAG}
        index = first_open(lambda s, kinds=kinds: s.kind in kinds)
        if index is None:
            unclaimed.append(activity)
        else:
            matched[index] = activity

    extras: list[TrainingLogActivity] = []
    for activity in unclaimed:
        index = first_open(lambda _s: True)
        if index is None:
            extras.append(activity)
        else:
            matched[index] = activity
    return matched, extras


def _week_progress(
    week: plan_schema.PlanWeek,
    start: date,
    end: date,
    activities: Sequence[TrainingLogActivity],
    today: date,
) -> plan_schema.PlanWeekProgress:
    if today > end:
        status = plan_schema.WeekStatus.PAST
    elif today < start:
        status = plan_schema.WeekStatus.FUTURE
    else:
        status = plan_schema.WeekStatus.CURRENT

    in_week = [a for a in activities if start <= a.local_date <= end]
    runs = [a for a in in_week if a.activity_type in RUN_TYPES]
    session_runs = [a for a in runs if SESSION_TAGS.intersection(a.tags)]
    session_ids = {a.id for a in session_runs}
    race_days = {a.local_date for a in session_runs if ActivityTagKey.RACE in a.tags}
    race_day_runs = [a for a in runs if a.id not in session_ids and a.local_date in race_days]
    race_day_ids = {a.id for a in race_day_runs}
    other_runs = [a for a in runs if a.id not in session_ids and a.id not in race_day_ids]

    matched, extras = _match_sessions(week.sessions, session_runs)
    excluded = [
        activity
        for session, activity in zip(week.sessions, matched, strict=True)
        if activity is not None and session.excluded_from_totals
    ]
    excluded_days = {a.local_date for a in excluded}
    excluded_ids = {a.id for a in excluded} | {a.id for a in race_day_runs if a.local_date in excluded_days}
    counted = [a for a in runs if a.id not in excluded_ids]

    long_run: TrainingLogActivity | None = None
    target_long = week.targets.long_run_s
    if target_long > 0 and other_runs:
        longest = max(other_runs, key=lambda a: (a.total_timer_time, a.local_date, a.id))
        if status is plan_schema.WeekStatus.PAST or longest.total_timer_time >= LONG_RUN_DONE_FRACTION * target_long:
            long_run = longest

    total_s = sum(a.total_timer_time for a in counted)
    quality_s = sum(a.quality_time for a in counted if a.id in session_ids)
    actual = plan_schema.WeekActuals(
        total_s=total_s,
        quality_s=quality_s,
        easy_s=max(0.0, total_s - quality_s - (long_run.total_timer_time if long_run else 0)),
        long_run=_ref(long_run) if long_run else None,
        distance_m=float(sum(a.distance for a in runs)),
        elevation_m=float(sum(a.elevation_gain or 0 for a in counted)),
        runs=len(runs),
        strength=sum(1 for a in in_week if a.activity_type in STRENGTH_TYPES),
        prehab=sum(1 for a in in_week if a.activity_type in PREHAB_TYPES),
    )

    remaining = None
    if status is plan_schema.WeekStatus.CURRENT:
        open_sessions = [s for s, a in zip(week.sessions, matched, strict=True) if a is None]
        long_left = target_long if target_long > 0 and long_run is None else 0
        total_left = max(0.0, week.targets.total_s - actual.total_s)
        sessions_left_s = sum(s.duration_s for s in open_sessions if not s.excluded_from_totals)
        remaining = plan_schema.WeekRemaining(
            total_s=total_left,
            easy_s=max(0.0, total_left - sessions_left_s - long_left),
            long_run_s=long_left,
            sessions=len(open_sessions),
            days_left=(end - today).days + 1,
        )

    return plan_schema.PlanWeekProgress(
        number=week.number,
        start_date=start,
        end_date=end,
        status=status,
        phase=week.phase,
        focus=week.focus,
        strides=week.strides,
        notes=week.notes,
        targets=week.targets,
        sessions=[
            plan_schema.PlanSessionProgress(**session.model_dump(), activity=_ref(activity) if activity else None)
            for session, activity in zip(week.sessions, matched, strict=True)
        ],
        extra_sessions=[_ref(a) for a in extras],
        actual=actual,
        remaining=remaining,
    )


def plan_weeks_progress(
    document: plan_schema.TrainingPlanDocument,
    activities: Sequence[TrainingLogActivity],
    today: date,
) -> list[plan_schema.PlanWeekProgress]:
    """Every plan week's targets, what was done and, for the current week, what is left.

    Args:
        document: The plan.
        activities: The owner's activities over the plan's dates, from the
            training log (local dates, tags, quality time).
        today: The owner's local date.

    Returns:
        One entry per plan week, in order.
    """
    return [
        _week_progress(week, *week_dates(document.start_date, week.number), activities, today)
        for week in document.weeks
    ]
