"""Homelab fork: whole-run grade-adjusted pace (calculator, cache, fill job, routes).

The calculator tests use synthetic streams whose GAP can be worked out by hand.
The cache runs against in-memory SQLite with the ``homelab`` schema attached, as
in ``test_activity_tags.py``.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import modules.activities.activity.models as activities_models
import modules.activities.activity_streams.models as streams_models
import modules.followers.models as followers_models
from homelab.activity_gap import calculate, sync
from homelab.activity_gap import crud as gap_crud
from homelab.activity_gap.models import ActivityGap
from homelab.activity_gap.schema import ActivityGapRead
from homelab.database import HomelabBase
from tests._helpers.db import create_sqlite_session
from tests.homelab.test_training_log import OTHER, OWNER, _activity

START = datetime(2026, 11, 22, 15, tzinfo=UTC)
SPEED, ELEVATION, TRACK = 5, 4, 7

# 10 minutes at 3 m/s.
SECONDS = 601
DISTANCE = 1800
PACE = 1 / 3


def _cost(grade: float) -> float:
    return 1 + 0.02869556 * grade + 0.001520768 * grade * grade


def _vel(speed: float = 3.0, seconds: int = SECONDS) -> list[dict]:
    return [{"time": i, "vel": speed} for i in range(seconds)]


def _ele(grade_pct: float = 0.0, speed: float = 3.0, seconds: int = SECONDS) -> list[dict]:
    return [{"time": i, "ele": 100 + i * speed * grade_pct / 100} for i in range(seconds)]


class TestGapPace:
    def test_flat_run_is_its_own_pace(self):
        assert calculate.gap_pace(PACE, DISTANCE, _vel(), _ele()) == pytest.approx(PACE)

    @pytest.mark.parametrize("grade", [5, -5])
    def test_hills_scale_the_recorded_pace(self, grade):
        assert calculate.gap_pace(PACE, DISTANCE, _vel(), _ele(grade)) == pytest.approx(PACE / _cost(grade), rel=0.01)

    def test_stops_count_as_they_do_in_the_recorded_pace(self):
        # The same streams with 5 minutes standing: pace and GAP slow together.
        slower = (SECONDS - 1 + 300) / DISTANCE
        moving = calculate.gap_pace(PACE, DISTANCE, _vel(), _ele(5))
        stopped = calculate.gap_pace(slower, DISTANCE, _vel(), _ele(5))
        assert stopped / moving == pytest.approx(slower / PACE)

    @pytest.mark.parametrize(
        ("pace", "distance", "velocity", "elevation"),
        [
            (0, DISTANCE, _vel(), _ele()),
            (PACE, 0, _vel(), _ele()),
            (PACE, DISTANCE, [], _ele()),
            (PACE, DISTANCE, _vel(), []),
            (PACE, DISTANCE, _vel(), [{"time": i, "ele": None} for i in range(SECONDS)]),
            (PACE, DISTANCE, _vel(0.0), _ele()),
        ],
        ids=["no pace", "no distance", "no speed", "no elevation", "empty elevation", "never moved"],
    )
    def test_none_without_usable_input(self, pace, distance, velocity, elevation):
        assert calculate.gap_pace(pace, distance, velocity, elevation) is None

    @pytest.mark.parametrize(("distance", "has_gap"), [(1990, True), (2010, False)])
    def test_the_stream_must_cover_the_run(self, distance, has_gap):
        # The stream covers 1800 m; 90% of it is the least accepted.
        assert (calculate.gap_pace(PACE, distance, _vel(), _ele()) is not None) is has_gap


class TestIsIndoor:
    @pytest.mark.parametrize(
        ("activity_type", "tracker", "expected"),
        [
            (1, "garmin", False),
            (2, None, False),
            (34, "garmin", False),
            (40, "garmin", True),
            (3, None, True),
            (1, "zwift", True),
            (1, " Zwift ", True),
        ],
    )
    def test_is_indoor(self, activity_type, tracker, expected):
        assert calculate.is_indoor(activity_type, tracker) is expected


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


def _stream(activity_id: int, stream_type: int, waypoints: list[dict]) -> streams_models.ActivityStreams:
    return streams_models.ActivityStreams(
        activity_id=activity_id, stream_type=stream_type, stream_waypoints=waypoints, strava_activity_stream_id=None
    )


def _run(activity_id: int, grade: float = 5, *, track: bool = True, **overrides) -> list:
    """An outdoor run up a constant grade, with its streams."""
    fields = {"distance": DISTANCE, "pace": Decimal(str(PACE)), "tracker_manufacturer": "garmin", **overrides}
    rows = [
        _activity(activity_id, START + timedelta(days=activity_id), **fields),
        _stream(activity_id, SPEED, _vel()),
        _stream(activity_id, ELEVATION, _ele(grade)),
    ]
    if track:
        rows.append(_stream(activity_id, TRACK, [{"lat": 37.3, "lon": -121.9, "time": 0}]))
    return rows


def _rows(db: Session) -> dict[int, tuple[str, int]]:
    return {row.activity_id: (row.status, row.activity_type) for row in db.scalars(select(ActivityGap)).all()}


class TestFillMissing:
    def test_stores_one_row_per_run(self, db):
        db.add_all(
            [
                *_run(1),
                *_run(2, activity_type=40),
                *_run(3, tracker_manufacturer="zwift"),
                *_run(4, track=False),
                _activity(5, START, pace=Decimal(str(PACE)), distance=DISTANCE),
                _stream(5, TRACK, []),
                *_run(6, activity_type=4),
                *_run(7, activity_type=11),
            ]
        )
        db.commit()

        assert gap_crud.fill_missing(db) == 5
        assert _rows(db) == {
            1: ("ok", 1),
            2: ("indoor", 40),
            3: ("indoor", 1),
            4: ("no_data", 1),
            5: ("no_data", 1),
        }
        assert db.get(ActivityGap, 1).gap_pace == pytest.approx(PACE / _cost(5), rel=0.01)
        assert db.get(ActivityGap, 2).gap_pace is None

    def test_works_through_every_batch_and_then_has_nothing_to_do(self, db):
        for activity_id in range(1, 6):
            db.add_all(_run(activity_id))
        db.commit()
        with patch.object(gap_crud, "_BATCH", 2):
            assert gap_crud.fill_missing(db) == 5
            assert gap_crud.fill_missing(db) == 0

    def test_follows_a_type_change(self, db):
        db.add_all(_run(1))
        db.commit()
        gap_crud.fill_missing(db)
        activity = db.get(activities_models.Activity, 1)

        activity.activity_type = 40
        db.commit()
        assert gap_crud.fill_missing(db) == 1
        assert _rows(db) == {1: ("indoor", 40)}

        activity.activity_type = 4
        db.commit()
        assert gap_crud.fill_missing(db) == 0
        assert _rows(db) == {}

    def test_a_malformed_stream_does_not_stop_the_rest(self, db):
        db.add_all([*_run(1), *_run(2)])
        db.commit()
        bad = db.scalar(
            select(streams_models.ActivityStreams).where(
                streams_models.ActivityStreams.activity_id == 2,
                streams_models.ActivityStreams.stream_type == ELEVATION,
            )
        )
        bad.stream_waypoints = [{"time": 0, "ele": "high"}, {"time": 1, "ele": "higher"}]
        db.commit()

        gap_crud.fill_missing(db)
        assert _rows(db) == {1: ("ok", 1), 2: ("no_data", 1)}


class TestGetActivityGap:
    def test_owner_gets_it_computed_and_stored_on_first_read(self, db):
        db.add_all(_run(1))
        db.commit()

        gap = gap_crud.get_activity_gap(1, OWNER, db)

        assert gap.gap_pace == pytest.approx(PACE / _cost(5), rel=0.01)
        assert db.get(ActivityGap, 1).gap_pace == gap.gap_pace
        computed_at = db.get(ActivityGap, 1).computed_at
        gap_crud.get_activity_gap(1, OWNER, db)
        assert db.get(ActivityGap, 1).computed_at == computed_at

    def test_owner_read_follows_a_type_change(self, db):
        db.add_all(_run(1))
        db.commit()
        gap_crud.get_activity_gap(1, OWNER, db)
        db.get(activities_models.Activity, 1).activity_type = 40
        db.commit()
        assert gap_crud.get_activity_gap(1, OWNER, db).gap_pace is None

    def test_none_for_anything_but_a_run(self, db):
        db.add_all(_run(1, activity_type=4))
        db.commit()
        assert gap_crud.get_activity_gap(1, OWNER, db) == ActivityGapRead(activity_id=1)
        assert _rows(db) == {}

    def test_others_see_a_stored_gap_but_never_compute_one(self, db):
        db.add_all(_run(1))
        db.commit()
        assert gap_crud.get_activity_gap(1, OTHER, db).gap_pace is None
        assert _rows(db) == {}
        gap_crud.fill_missing(db)
        assert gap_crud.get_activity_gap(1, OTHER, db).gap_pace is not None
        # Retyped since: the stored value is stale.
        db.get(activities_models.Activity, 1).activity_type = 40
        db.commit()
        assert gap_crud.get_activity_gap(1, OTHER, db).gap_pace is None

    @pytest.mark.parametrize("flag", ["hide_pace", "hide_speed", "hide_elevation"])
    def test_hidden_from_others_with_what_it_is_derived_from(self, db, flag):
        db.add_all(_run(1, **{flag: True}))
        db.commit()
        gap_crud.fill_missing(db)
        assert gap_crud.get_activity_gap(1, OTHER, db).gap_pace is None
        assert gap_crud.get_activity_gap(1, OWNER, db).gap_pace is not None

    @pytest.mark.parametrize("overrides", [{"visibility": 2}, {"visibility": 1}, {"is_hidden": True}])
    def test_404_for_an_activity_the_requester_may_not_see(self, db, overrides):
        db.add_all(_run(1, **overrides))
        db.commit()
        with pytest.raises(HTTPException) as err:
            gap_crud.get_activity_gap(1, OTHER, db)
        assert err.value.status_code == 404

    def test_404_for_a_missing_activity(self, db):
        with pytest.raises(HTTPException) as err:
            gap_crud.get_activity_gap(99, OWNER, db)
        assert err.value.status_code == 404

    def test_followers_see_a_followers_only_run(self, db):
        db.add_all(_run(1, visibility=1))
        db.add(followers_models.Follower(follower_id=OTHER, followee_id=OWNER, status="accepted"))
        db.commit()
        gap_crud.fill_missing(db)
        assert gap_crud.get_activity_gap(1, OTHER, db).gap_pace is not None

    @pytest.mark.parametrize(
        ("enabled", "visibility", "visible"), [(True, 0, True), (True, 1, False), (False, 0, False)]
    )
    def test_public_links(self, db, enabled, visibility, visible):
        db.add_all(_run(1, visibility=visibility))
        db.commit()
        gap_crud.fill_missing(db)
        with patch(
            "homelab.activity_gap.crud.server_settings_integration.public_shareable_links_enabled",
            return_value=enabled,
        ):
            if visible:
                assert gap_crud.get_activity_gap(1, None, db).gap_pace is not None
            else:
                with pytest.raises(HTTPException) as err:
                    gap_crud.get_activity_gap(1, None, db)
                assert err.value.status_code == 404

    def test_losing_the_race_to_the_job_returns_its_row(self, db):
        db.add_all(_run(1))
        db.commit()
        real_commit = db.commit

        def stored_first():
            db.rollback()
            db.add(
                ActivityGap(activity_id=1, gap_pace=0.3, status="ok", activity_type=1, computed_at=datetime.now(UTC))
            )
            real_commit()
            raise SQLAlchemyError("duplicate key")

        with patch.object(db, "commit", side_effect=stored_first):
            assert gap_crud.get_activity_gap(1, OWNER, db).gap_pace == pytest.approx(0.3)

    def test_db_errors_are_500(self):
        session = MagicMock(spec=Session)
        session.scalar.side_effect = SQLAlchemyError("boom")
        with (
            patch(
                "homelab.activity_gap.crud.server_settings_integration.public_shareable_links_enabled",
                return_value=True,
            ),
            pytest.raises(HTTPException) as err,
        ):
            gap_crud.get_activity_gap(1, None, session)
        assert err.value.status_code == 500


class TestSync:
    def test_fills_with_its_own_session(self, db):
        db.add_all(_run(1))
        db.commit()
        with patch.object(sync, "SessionLocal") as session_local:
            session_local.return_value.__enter__.return_value = db
            sync.fill_missing_gaps()
        assert _rows(db) == {1: ("ok", 1)}

    def test_never_raises(self):
        with patch.object(sync, "SessionLocal", side_effect=RuntimeError("no database")):
            sync.fill_missing_gaps()

    def test_registers_the_interval_and_a_startup_run(self):
        with (
            patch.object(sync.core_scheduler, "add_scheduler_job") as interval,
            patch.object(sync.core_scheduler, "scheduler") as scheduler,
        ):
            sync.register_jobs()
        assert interval.call_args.args[:3] == (sync.fill_missing_gaps, "interval", sync.INTERVAL_MINUTES)
        assert scheduler.add_job.call_args.args[:2] == (sync.fill_missing_gaps, "date")


class TestRoutes:
    def _client(self, mock_db) -> TestClient:
        import core.database as core_db
        import modules.auth.dependencies as auth_deps
        from homelab.activity_gap import public_router, router

        app = FastAPI()
        app.include_router(router.router, prefix="/homelab/activity_gap")
        app.include_router(public_router.router, prefix="/public/homelab/activity_gap")
        app.dependency_overrides[auth_deps.check_scopes] = lambda: None
        app.dependency_overrides[auth_deps.get_sub_from_access_token] = lambda: 7
        app.dependency_overrides[core_db.get_db] = lambda: mock_db
        return TestClient(app)

    @pytest.mark.parametrize(("prefix", "requester"), [("", 7), ("/public", None)])
    @patch("homelab.activity_gap.crud.get_activity_gap")
    def test_passes_the_activity_and_requester(self, mock_get, prefix, requester):
        mock_db = MagicMock(spec=Session)
        mock_get.return_value = ActivityGapRead(activity_id=3, gap_pace=0.36)
        resp = self._client(mock_db).get(f"{prefix}/homelab/activity_gap?activity_id=3")
        assert resp.status_code == 200
        assert resp.json() == {"activity_id": 3, "gap_pace": 0.36}
        mock_get.assert_called_once_with(3, requester, mock_db)

    @pytest.mark.parametrize("query", ["", "?activity_id=0", "?activity_id=x"])
    @pytest.mark.parametrize("prefix", ["", "/public"])
    def test_validates_the_activity_id(self, prefix, query):
        client = self._client(MagicMock(spec=Session))
        assert client.get(f"{prefix}/homelab/activity_gap{query}").status_code == 422

    def test_routes_are_registered_in_the_api_router(self):
        from api import router as api_router

        app = FastAPI()
        app.include_router(api_router)
        paths = app.openapi()["paths"]
        assert set(paths["/api/v1/homelab/activity_gap"]) == {"get"}
        assert set(paths["/api/v1/public/homelab/activity_gap"]) == {"get"}
