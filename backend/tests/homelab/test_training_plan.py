"""Homelab fork: training plans (document rules, progress, storage, routes).

The plan here is made up: three weeks in March 2026. Progress is computed on
every read, so the storage tests also check that tag, lap-intensity, type and
delete changes to activities show up on the next read with nothing rebuilt.
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

import modules.activities.activity.models as activities_models
import modules.activities.activity_laps.models as laps_models
from homelab.activity_tags.models import ActivityTag
from homelab.database import HomelabBase
from homelab.lap_intensity.models import LapIntensityOverride
from homelab.training_log.schema import TrainingLogActivity
from homelab.training_plan import crud as plan_crud
from homelab.training_plan import progress as plan_progress
from homelab.training_plan.models import TrainingPlan
from homelab.training_plan.schema import (
    PlanTargets,
    SessionKind,
    TrainingPlanDocument,
    TrainingPlanSummary,
    WeekStatus,
)
from tests._helpers.db import create_sqlite_session
from tests.homelab.test_training_log import OTHER, OWNER, _activity

MIN = 60
START = date(2026, 3, 2)  # a Monday
WEDNESDAY_WEEK_2 = date(2026, 3, 11)


def _plan(**overrides) -> dict:
    plan = {
        "name": "Test Marathon 2026",
        "start_date": START.isoformat(),
        "goal": "Under 3:30",
        "race": {"name": "Test Marathon", "date": "2026-03-22", "start_time": "7:00 am", "role": "A"},
        "races": [{"name": "Tune-up 10K", "date": "2026-03-08", "role": "B"}],
        "weeks": [
            {
                "number": 1,
                "phase": "Base",
                "targets": {
                    "total_s": 300 * MIN,
                    "quality_s": 60 * MIN,
                    "easy_s": 90 * MIN,
                    "long_run_s": 90 * MIN,
                    "elevation_m": 300,
                    "strength": 2,
                    "prehab": 1,
                },
                "sessions": [
                    {"kind": "short", "label": "10 x 3 min", "duration_s": 60 * MIN, "quality_s": 30 * MIN},
                    {"kind": "long", "label": "3 x 10 min", "duration_s": 60 * MIN, "quality_s": 30 * MIN},
                ],
            },
            {
                "number": 2,
                "phase": "Base",
                "focus": "Longer long run",
                "targets": {
                    "total_s": 360 * MIN,
                    "quality_s": 60 * MIN,
                    "easy_s": 140 * MIN,
                    "long_run_s": 100 * MIN,
                },
                "sessions": [
                    {"kind": "short", "label": "10 x 3 min", "duration_s": 60 * MIN, "quality_s": 30 * MIN},
                    {"kind": "medium", "label": "5 x 6 min", "duration_s": 60 * MIN, "quality_s": 30 * MIN},
                ],
                "strides": "4 x 15 s",
                "notes": "Keep it easy.",
            },
            {
                "number": 3,
                "phase": "Taper",
                "targets": {"total_s": 120 * MIN},
                "sessions": [
                    {
                        "kind": "race",
                        "label": "Test Marathon",
                        "duration_s": 200 * MIN,
                        "quality_s": 190 * MIN,
                        "excluded_from_totals": True,
                    }
                ],
            },
        ],
        "source_revision": "abc1234",
    }
    plan.update(overrides)
    return plan


def _document(**overrides) -> TrainingPlanDocument:
    return TrainingPlanDocument.model_validate(_plan(**overrides))


def _act(
    activity_id: int,
    day: date,
    minutes: float,
    *,
    activity_type: int = 1,
    tags: tuple[str, ...] = (),
    quality_min: float = 0,
    km: float = 10,
    elevation_m: int | None = 50,
) -> TrainingLogActivity:
    return TrainingLogActivity(
        id=activity_id,
        name=f"Activity {activity_id}",
        activity_type=activity_type,
        local_date=day,
        start_time=f"{day.isoformat()}T07:00:00",
        distance=int(km * 1000),
        total_timer_time=minutes * MIN,
        total_elapsed_time=minutes * MIN,
        elevation_gain=elevation_m,
        tags=list(tags),
        quality_time=quality_min * MIN,
    )


def _day(week: int, weekday: int) -> date:
    return START + timedelta(days=7 * (week - 1) + weekday)


WEEK_1 = [
    _act(1, _day(1, 0), 60, tags=("workout", "nsm_short"), quality_min=30),
    _act(2, _day(1, 1), 50),
    _act(3, _day(1, 2), 60, tags=("workout", "nsm_long"), quality_min=30),
    _act(4, _day(1, 3), 30, activity_type=19, km=0, elevation_m=None),
    _act(5, _day(1, 4), 15, activity_type=1001, km=0, elevation_m=None),
    _act(6, _day(1, 5), 40),
    # 80 min is under 90% of the 90 min target, but the week is over: it is the long run.
    _act(7, _day(1, 6), 80, elevation_m=100),
]


class TestDocument:
    def test_valid_plan(self):
        document = _document()
        assert document.end_date == date(2026, 3, 22)
        assert document.weeks[2].sessions[0].kind is SessionKind.RACE
        assert document.weeks[2].targets == PlanTargets(total_s=120 * MIN)

    def test_easy_target_is_derived_from_total_quality_and_long_run(self):
        """The plan's own easy figure (its easy runs alone) is replaced, so the parts add up."""
        document = _document()
        # Uploaded as 90 and 140: the easy runs without the sessions' warm-ups and cool-downs.
        assert document.weeks[0].targets.easy_s == (300 - 60 - 90) * MIN
        assert document.weeks[1].targets.easy_s == (360 - 60 - 100) * MIN
        assert document.weeks[2].targets.easy_s == 120 * MIN
        assert PlanTargets(total_s=60 * MIN, quality_s=40 * MIN, long_run_s=40 * MIN).easy_s == 0

    @pytest.mark.parametrize(
        ("overrides", "message"),
        [
            ({"start_date": "2026-03-03"}, "Monday"),
            ({"race": {"name": "Too late", "date": "2026-03-23"}}, "within the plan"),
            ({"race": {"name": "Too early", "date": "2026-03-01"}}, "within the plan"),
            ({"weeks": []}, "at least 1"),
            ({"unknown": 1}, "Extra inputs"),
        ],
    )
    def test_rejects(self, overrides, message):
        with pytest.raises(ValidationError, match=message):
            _document(**overrides)

    def test_rejects_weeks_out_of_order(self):
        plan = _plan()
        plan["weeks"][1]["number"] = 3
        plan["weeks"][2]["number"] = 2
        with pytest.raises(ValidationError, match="numbered"):
            TrainingPlanDocument.model_validate(plan)

    def test_rejects_quality_longer_than_the_session(self):
        plan = _plan()
        plan["weeks"][0]["sessions"][0]["quality_s"] = 61 * MIN
        with pytest.raises(ValidationError, match="quality_s"):
            TrainingPlanDocument.model_validate(plan)


class TestProgress:
    def test_current_week_number(self):
        document = _document()
        assert plan_progress.current_week_number(document, date(2026, 3, 1)) is None
        assert plan_progress.current_week_number(document, START) == 1
        assert plan_progress.current_week_number(document, date(2026, 3, 8)) == 1
        assert plan_progress.current_week_number(document, WEDNESDAY_WEEK_2) == 2
        assert plan_progress.current_week_number(document, date(2026, 3, 22)) == 3
        assert plan_progress.current_week_number(document, date(2026, 3, 23)) is None

    def test_finished_week(self):
        week = plan_progress.plan_weeks_progress(_document(), WEEK_1, WEDNESDAY_WEEK_2)[0]

        assert week.status is WeekStatus.PAST
        assert (week.start_date, week.end_date) == (date(2026, 3, 2), date(2026, 3, 8))
        assert week.remaining is None
        actual = week.actual
        assert actual.total_s == (60 + 50 + 60 + 40 + 80) * MIN
        assert actual.quality_s == 60 * MIN
        assert actual.long_run is not None and actual.long_run.id == 7
        # The easy runs and the sessions' 60 min of warm-up, rest and cool-down.
        assert actual.easy_s == (50 + 40 + 60) * MIN
        assert actual.distance_m == 50_000
        assert actual.elevation_m == 50 * 4 + 100
        assert (actual.runs, actual.strength, actual.prehab) == (5, 1, 1)
        assert [s.activity.id for s in week.sessions] == [1, 3]
        assert week.extra_sessions == []

    def test_current_week_before_the_long_run(self):
        activities = [
            _act(11, _day(2, 0), 60, tags=("workout", "nsm_short"), quality_min=30),
            # 85 min is under 90% of the 100 min long run: still easy running.
            _act(12, _day(2, 1), 85),
            _act(13, _day(2, 2), 30),
        ]
        week = plan_progress.plan_weeks_progress(_document(), activities, WEDNESDAY_WEEK_2)[1]

        assert week.status is WeekStatus.CURRENT
        assert week.actual.long_run is None
        assert week.actual.easy_s == (175 - 30) * MIN
        assert [s.activity.id if s.activity else None for s in week.sessions] == [11, None]
        remaining = week.remaining
        assert remaining is not None
        assert remaining.total_s == (360 - 175) * MIN
        assert remaining.long_run_s == 100 * MIN
        assert remaining.sessions == 1
        # 185 left, less the 60 min medium session and the 100 min long run.
        assert remaining.easy_s == 25 * MIN
        assert remaining.days_left == 5  # Wednesday to Sunday

    def test_current_week_long_run_done_at_90_percent(self):
        activities = [_act(12, _day(2, 1), 30), _act(13, _day(2, 2), 90)]
        week = plan_progress.plan_weeks_progress(_document(), activities, WEDNESDAY_WEEK_2)[1]

        assert week.actual.long_run.id == 13
        assert week.actual.easy_s == 30 * MIN
        assert week.remaining.long_run_s == 0
        assert week.remaining.easy_s == (360 - 120 - 120) * MIN

    def test_remaining_easy_time_never_goes_negative(self):
        activities = [_act(12, _day(2, 0), 250)]
        week = plan_progress.plan_weeks_progress(_document(), activities, WEDNESDAY_WEEK_2)[1]
        assert week.remaining.total_s == 110 * MIN
        assert week.remaining.easy_s == 0

    def test_unclaimed_sessions_fill_open_slots_then_become_extras(self):
        activities = [
            # A workout with no method tag fills the first open slot, the medium one,
            # even though it ran before the short session that claims its own slot.
            _act(21, _day(2, 0), 70, tags=("workout",), quality_min=40),
            _act(22, _day(2, 1), 60, tags=("nsm_short",), quality_min=30),
            _act(23, _day(2, 2), 60, tags=("nsm_short", "workout"), quality_min=30),
        ]
        week = plan_progress.plan_weeks_progress(_document(), activities, WEDNESDAY_WEEK_2)[1]

        assert [(s.kind, s.activity.id) for s in week.sessions] == [(SessionKind.SHORT, 22), (SessionKind.MEDIUM, 21)]
        assert [a.id for a in week.extra_sessions] == [23]
        assert week.actual.quality_s == 100 * MIN
        assert week.actual.easy_s == (190 - 100) * MIN
        assert week.remaining.sessions == 0

    def test_a_session_excluded_from_totals_counts_only_in_distance(self):
        activities = [
            _act(31, _day(3, 4), 30),
            _act(32, _day(3, 6), 195, tags=("race",), quality_min=190, km=42.2, elevation_m=200),
        ]
        weeks = plan_progress.plan_weeks_progress(_document(), activities, date(2026, 3, 23))
        week = weeks[2]

        assert week.status is WeekStatus.PAST
        assert week.sessions[0].activity.id == 32
        assert week.actual.total_s == 30 * MIN
        assert week.actual.quality_s == 0
        assert week.actual.elevation_m == 50
        assert week.actual.distance_m == 52_200
        assert week.actual.runs == 2

    def test_race_day_runs_count_in_the_total_and_as_easy_but_not_as_long_run(self):
        activities = [
            _act(51, _day(1, 3), 30),  # warm-up, recorded separately
            _act(52, _day(1, 3), 19, tags=("race",), quality_min=19),
            _act(53, _day(1, 3), 10),  # cool-down
            _act(54, _day(1, 6), 45),
        ]
        week = plan_progress.plan_weeks_progress(_document(), activities, WEDNESDAY_WEEK_2)[0]

        assert week.actual.total_s == (30 + 19 + 10 + 45) * MIN
        assert week.actual.quality_s == 19 * MIN
        # The 30 min warm-up is not the long run; the 45 min run is.
        assert week.actual.long_run.id == 54
        assert week.actual.easy_s == (30 + 10) * MIN
        # Week 1 plans no race, so it fills the first open session.
        assert week.sessions[0].activity.id == 52

    def test_an_excluded_race_takes_its_race_day_runs_with_it(self):
        activities = [
            _act(61, _day(3, 6), 15),  # warm-up
            _act(62, _day(3, 6), 195, tags=("race",), quality_min=190, km=42.2),
            _act(63, _day(3, 5), 25),
        ]
        week = plan_progress.plan_weeks_progress(_document(), activities, date(2026, 3, 23))[2]
        assert week.actual.total_s == 25 * MIN
        assert week.actual.easy_s == 25 * MIN

    def test_open_excluded_session_counts_but_takes_no_time(self):
        week = plan_progress.plan_weeks_progress(_document(), [], date(2026, 3, 16))[2]
        assert week.remaining.sessions == 1
        assert week.remaining.easy_s == 120 * MIN

    def test_future_weeks_are_empty(self):
        assert [w.status for w in plan_progress.plan_weeks_progress(_document(), [], date(2026, 3, 1))] == [
            WeekStatus.FUTURE
        ] * 3
        week = plan_progress.plan_weeks_progress(_document(), WEEK_1, WEDNESDAY_WEEK_2)[2]
        assert week.status is WeekStatus.FUTURE
        assert week.remaining is None
        assert week.actual.total_s == 0
        assert week.sessions[0].activity is None

    def test_non_runs_count_only_as_strength_or_prehab(self):
        activities = [
            _act(41, _day(1, 0), 60, activity_type=4),  # ride
            _act(42, _day(1, 0), 30, activity_type=20),  # CrossFit counts as strength
        ]
        week = plan_progress.plan_weeks_progress(_document(), activities, WEDNESDAY_WEEK_2)[0]
        assert week.actual.total_s == 0
        assert week.actual.runs == 0
        assert week.actual.strength == 1


@pytest.fixture
def db() -> Iterator[Session]:
    """SQLite session with upstream tables plus the attached ``homelab`` schema."""
    session = create_sqlite_session()
    session.execute(text("ATTACH DATABASE ':memory:' AS homelab"))
    HomelabBase.metadata.create_all(session.connection())
    session.commit()
    try:
        yield session
    finally:
        session.close()
        session.bind.dispose()


def _at(day: date, hour: int = 15) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


def _lap(lap_id: int, activity_id: int, day: date, intensity: str, minutes: float) -> laps_models.ActivityLaps:
    return laps_models.ActivityLaps(
        id=lap_id,
        activity_id=activity_id,
        start_time=_at(day) + timedelta(minutes=lap_id),
        intensity=intensity,
        total_timer_time=Decimal(str(minutes * MIN)),
        total_elapsed_time=Decimal(str(minutes * MIN)),
        total_distance=Decimal(str(minutes * 200)),
    )


def _week_2(db: Session):
    return plan_crud.get_progress(OWNER, None, WEDNESDAY_WEEK_2, db).weeks[1]


class TestStorage:
    def test_upsert_list_and_replace(self, db):
        summary = plan_crud.upsert_plan(OWNER, "test-2026", _document(), db)
        assert summary.slug == "test-2026"
        assert summary.race_name == "Test Marathon"
        assert (summary.start_date, summary.end_date, summary.race_date) == (
            date(2026, 3, 2),
            date(2026, 3, 22),
            date(2026, 3, 22),
        )
        assert summary.source_revision == "abc1234"

        plan_crud.upsert_plan(OWNER, "test-2026", _document(name="Renamed", source_revision="def5678"), db)
        plans = plan_crud.list_plans(OWNER, db)
        assert [(p.slug, p.name, p.source_revision) for p in plans] == [("test-2026", "Renamed", "def5678")]
        assert db.execute(select(TrainingPlan)).scalars().all()[0].document["name"] == "Renamed"

    def test_plans_are_per_user(self, db):
        plan_crud.upsert_plan(OTHER, "test-2026", _document(), db)
        assert plan_crud.list_plans(OWNER, db) == []
        with pytest.raises(HTTPException) as err:
            plan_crud.get_progress(OWNER, None, WEDNESDAY_WEEK_2, db)
        assert err.value.status_code == 404
        with pytest.raises(HTTPException) as err:
            plan_crud.delete_plan(OWNER, "test-2026", db)
        assert err.value.status_code == 404

    def test_delete(self, db):
        plan_crud.upsert_plan(OWNER, "test-2026", _document(), db)
        plan_crud.delete_plan(OWNER, "test-2026", db)
        assert plan_crud.list_plans(OWNER, db) == []

    def test_progress_by_slug(self, db):
        plan_crud.upsert_plan(OWNER, "test-2026", _document(), db)
        plan_crud.upsert_plan(
            OWNER, "later", _document(start_date="2026-04-06", race={"name": "R", "date": "2026-04-26"}), db
        )
        assert plan_crud.get_progress(OWNER, "later", WEDNESDAY_WEEK_2, db).slug == "later"
        assert plan_crud.get_progress(OWNER, None, WEDNESDAY_WEEK_2, db).slug == "test-2026"
        with pytest.raises(HTTPException) as err:
            plan_crud.get_progress(OWNER, "missing", WEDNESDAY_WEEK_2, db)
        assert err.value.status_code == 404

    def test_progress_fields(self, db):
        plan_crud.upsert_plan(OWNER, "test-2026", _document(), db)
        progress = plan_crud.get_progress(OWNER, None, WEDNESDAY_WEEK_2, db)
        assert progress.current_week == 2
        assert progress.today == WEDNESDAY_WEEK_2
        assert progress.race.name == "Test Marathon"
        assert [r.name for r in progress.races] == ["Tune-up 10K"]
        assert [w.status for w in progress.weeks] == [WeekStatus.PAST, WeekStatus.CURRENT, WeekStatus.FUTURE]

    def test_before_the_plan_starts_reads_no_activities(self, db):
        plan_crud.upsert_plan(OWNER, "test-2026", _document(), db)
        with patch("homelab.training_plan.crud.training_log_crud.get_training_log_activities") as log:
            progress = plan_crud.get_progress(OWNER, None, date(2026, 2, 1), db)
        log.assert_not_called()
        assert progress.current_week is None

    def test_reads_the_log_without_training_loads(self, db):
        plan_crud.upsert_plan(OWNER, "test-2026", _document(), db)
        with patch("homelab.training_plan.crud.training_log_crud.get_training_log_activities", return_value=[]) as log:
            plan_crud.get_progress(OWNER, None, WEDNESDAY_WEEK_2, db)
        log.assert_called_once_with(OWNER, START, WEDNESDAY_WEEK_2, db, include_loads=False)


class TestPickCurrent:
    @staticmethod
    def _p(slug: str, start: date, end: date) -> TrainingPlan:
        return TrainingPlan(slug=slug, start_date=start, end_date=end)

    def test_running_then_upcoming_then_latest_ended(self):
        old = self._p("old", date(2025, 1, 6), date(2025, 4, 20))
        now = self._p("now", date(2026, 3, 2), date(2026, 3, 22))
        nxt = self._p("next", date(2026, 9, 7), date(2026, 12, 6))
        later = self._p("later", date(2027, 1, 4), date(2027, 3, 7))
        assert plan_crud.pick_current([old, now, nxt, later], date(2026, 3, 10)).slug == "now"
        assert plan_crud.pick_current([old, nxt, later], date(2026, 3, 10)).slug == "next"
        assert plan_crud.pick_current([old, now], date(2026, 6, 1)).slug == "now"
        assert plan_crud.pick_current([], date(2026, 6, 1)) is None

    def test_overlapping_plans_prefer_the_latest_start(self):
        a = self._p("a", date(2026, 3, 2), date(2026, 5, 3))
        b = self._p("b", date(2026, 4, 6), date(2026, 6, 7))
        assert plan_crud.pick_current([a, b], date(2026, 4, 10)).slug == "b"


class TestProgressFollowsActivityChanges:
    """Nothing is cached: each change shows on the next read."""

    def _seed_week_2(self, db: Session) -> None:
        plan_crud.upsert_plan(OWNER, "test-2026", _document(), db)
        db.add_all(
            [
                _activity(
                    101, _at(_day(2, 0)), total_timer_time=Decimal(60 * MIN), total_elapsed_time=Decimal(60 * MIN)
                ),
                _activity(
                    102, _at(_day(2, 1)), total_timer_time=Decimal(40 * MIN), total_elapsed_time=Decimal(40 * MIN)
                ),
                _activity(
                    103,
                    _at(_day(2, 2), 18),
                    activity_type=19,
                    total_timer_time=Decimal(30 * MIN),
                    total_elapsed_time=Decimal(30 * MIN),
                ),
            ]
        )
        db.commit()

    def test_a_new_activity_counts(self, db):
        self._seed_week_2(db)
        assert _week_2(db).actual.total_s == 100 * MIN

        db.add(
            _activity(104, _at(_day(2, 2), 7), total_timer_time=Decimal(30 * MIN), total_elapsed_time=Decimal(30 * MIN))
        )
        db.commit()
        assert _week_2(db).actual.total_s == 130 * MIN

    def test_tagging_a_run_workout_moves_it_to_quality(self, db):
        self._seed_week_2(db)
        before = _week_2(db)
        assert before.actual.quality_s == 0
        assert before.actual.easy_s == 100 * MIN
        assert all(s.activity is None for s in before.sessions)

        db.add(ActivityTag(activity_id=101, tag="workout"))
        db.commit()
        after = _week_2(db)
        # No laps, so the whole session is quality.
        assert after.actual.quality_s == 60 * MIN
        assert after.actual.easy_s == 40 * MIN
        assert after.sessions[0].activity.id == 101
        assert after.remaining.sessions == 1

        db.add(ActivityTag(activity_id=101, tag="nsm_medium"))
        db.commit()
        assert [s.activity.id if s.activity else None for s in _week_2(db).sessions] == [None, 101]

    def test_a_lap_intensity_override_changes_quality(self, db):
        self._seed_week_2(db)
        db.add_all(
            [
                _lap(1, 101, _day(2, 0), "warmup", 15),
                _lap(2, 101, _day(2, 0), "active", 30),
                _lap(3, 101, _day(2, 0), "cooldown", 15),
                ActivityTag(activity_id=101, tag="workout"),
            ]
        )
        db.commit()
        assert _week_2(db).actual.quality_s == 30 * MIN

        db.add(LapIntensityOverride(lap_id=2, intensity="rest"))
        db.commit()
        assert _week_2(db).actual.quality_s == 0

    def test_a_type_change_moves_it_between_counts(self, db):
        self._seed_week_2(db)
        assert (_week_2(db).actual.strength, _week_2(db).actual.prehab) == (1, 0)

        db.get(activities_models.Activity, 103).activity_type = 1001
        db.commit()
        assert (_week_2(db).actual.strength, _week_2(db).actual.prehab) == (0, 1)

    def test_deleting_or_hiding_an_activity_drops_it(self, db):
        self._seed_week_2(db)
        db.delete(db.get(activities_models.Activity, 102))
        db.commit()
        assert _week_2(db).actual.total_s == 60 * MIN

        db.get(activities_models.Activity, 101).is_hidden = True
        db.commit()
        assert _week_2(db).actual.total_s == 0


def _build_app(mock_db, user_id: int = OWNER) -> FastAPI:
    import core.database as core_db
    import modules.auth.dependencies as auth_deps
    from homelab.training_plan import router

    app = FastAPI()
    app.include_router(router.router, prefix="/homelab/training_plans")
    app.dependency_overrides[auth_deps.check_scopes] = lambda: None
    app.dependency_overrides[auth_deps.get_sub_from_access_token] = lambda: user_id
    app.dependency_overrides[core_db.get_db] = lambda: mock_db
    return app


@pytest.fixture
def mock_db():
    return MagicMock(spec=Session)


SUMMARY = TrainingPlanSummary(
    slug="test-2026",
    name="Test Marathon 2026",
    start_date=date(2026, 3, 2),
    end_date=date(2026, 3, 22),
    race_name="Test Marathon",
    race_date=date(2026, 3, 22),
    uploaded_at=datetime(2026, 3, 1, tzinfo=UTC),
)


class TestRoutes:
    @patch("homelab.training_plan.crud.upsert_plan", return_value=SUMMARY)
    def test_put_validates_and_passes_the_token_user(self, mock_upsert, mock_db):
        resp = TestClient(_build_app(mock_db, user_id=7)).put("/homelab/training_plans/test-2026", json=_plan())
        assert resp.status_code == 200
        assert resp.json()["slug"] == "test-2026"
        user_id, slug, document, db = mock_upsert.call_args.args
        assert (user_id, slug, db) == (7, "test-2026", mock_db)
        assert document == _document()

    @pytest.mark.parametrize("slug", ["Upper", "-dash", "has_underscore", "x" * 101])
    def test_put_rejects_bad_slugs(self, mock_db, slug):
        assert TestClient(_build_app(mock_db)).put(f"/homelab/training_plans/{slug}", json=_plan()).status_code == 422

    def test_put_rejects_a_bad_plan(self, mock_db):
        resp = TestClient(_build_app(mock_db)).put(
            "/homelab/training_plans/test-2026", json=_plan(start_date="2026-03-03")
        )
        assert resp.status_code == 422

    @patch("homelab.training_plan.crud.list_plans", return_value=[SUMMARY])
    def test_list(self, mock_list, mock_db):
        resp = TestClient(_build_app(mock_db, user_id=7)).get("/homelab/training_plans")
        assert resp.status_code == 200
        assert [p["slug"] for p in resp.json()] == ["test-2026"]
        mock_list.assert_called_once_with(7, mock_db)

    @patch("homelab.training_plan.crud.get_progress")
    def test_progress_passes_slug_and_today(self, mock_progress, mock_db):
        mock_progress.side_effect = HTTPException(status_code=404, detail="Training plan not found")
        resp = TestClient(_build_app(mock_db, user_id=7)).get(
            "/homelab/training_plans/progress?slug=test-2026&today=2026-03-11"
        )
        assert resp.status_code == 404
        mock_progress.assert_called_once_with(7, "test-2026", date(2026, 3, 11), mock_db)

    @patch("homelab.training_plan.crud.get_progress")
    @patch("homelab.training_plan.router._server_today", return_value=date(2026, 3, 9))
    def test_progress_defaults_to_the_current_plan_and_server_date(self, _today, mock_progress, mock_db):
        mock_progress.side_effect = HTTPException(status_code=404, detail="Training plan not found")
        TestClient(_build_app(mock_db)).get("/homelab/training_plans/progress")
        mock_progress.assert_called_once_with(OWNER, None, date(2026, 3, 9), mock_db)

    @patch("homelab.training_plan.crud.delete_plan", return_value=None)
    def test_delete(self, mock_delete, mock_db):
        resp = TestClient(_build_app(mock_db, user_id=7)).delete("/homelab/training_plans/test-2026")
        assert resp.status_code == 204
        mock_delete.assert_called_once_with(7, "test-2026", mock_db)

    def test_routes_are_registered_in_the_api_router(self):
        from api import router as api_router

        app = FastAPI()
        app.include_router(api_router)
        paths = app.openapi()["paths"]
        assert set(paths["/api/v1/homelab/training_plans"]) == {"get"}
        assert set(paths["/api/v1/homelab/training_plans/progress"]) == {"get"}
        assert set(paths["/api/v1/homelab/training_plans/{slug}"]) == {"put", "delete"}
