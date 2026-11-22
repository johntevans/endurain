"""Run GAP: computing, storing and reading it.

``homelab.activity_gaps`` is a cache that other workspaces read with SQL, so it
must not depend on anyone opening a run: ``sync.fill_missing_gaps`` keeps it
complete. The owner's read also computes a row that is missing or stale, which
shows a new import's GAP at once.
"""

from collections.abc import Sequence
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import core.logger as core_logger
import modules.activities.activity.crud as activities_crud
import modules.activities.activity.models as activities_models
import modules.activities.activity_streams.constants as streams_constants
import modules.activities.activity_streams.models as streams_models
import modules.followers.integration_service as followers_integration
import modules.server_settings.integration_service as server_settings_integration
from homelab.activity_gap import calculate
from homelab.activity_gap import schema as gap_schema
from homelab.activity_gap.calculate import GapStatus
from homelab.activity_gap.models import ActivityGap

logger = core_logger.get_logger(__name__)

Activity = activities_models.Activity
Streams = streams_models.ActivityStreams

# Runs per transaction: their streams are held in memory together.
_BATCH = 25


def _internal_server_error(err: Exception, context: str) -> HTTPException:
    logger.error(f"Error in {context}: {err}", exc_info=err)
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Internal Server Error",
    )


def _streams(activity_ids: Sequence[int], db: Session) -> dict[int, dict[int, list[dict]]]:
    rows = db.execute(
        select(Streams.activity_id, Streams.stream_type, Streams.stream_waypoints).where(
            Streams.activity_id.in_(activity_ids),
            Streams.stream_type.in_((streams_constants.STREAM_TYPE_SPEED, streams_constants.STREAM_TYPE_ELEVATION)),
        )
    ).all()
    result: dict[int, dict[int, list[dict]]] = {}
    for activity_id, stream_type, waypoints in rows:
        result.setdefault(activity_id, {})[stream_type] = waypoints or []
    return result


def _with_track(activity_ids: Sequence[int], db: Session) -> set[int]:
    return set(
        db.scalars(
            select(Streams.activity_id).where(
                Streams.activity_id.in_(activity_ids),
                Streams.stream_type == streams_constants.STREAM_TYPE_MAP,
            )
        ).all()
    )


def _compute_pace(activity: Activity, streams: dict[int, list[dict]]) -> float | None:
    try:
        return calculate.gap_pace(
            float(activity.pace or 0),
            float(activity.distance or 0),
            streams.get(streams_constants.STREAM_TYPE_SPEED, ()),
            streams.get(streams_constants.STREAM_TYPE_ELEVATION, ()),
        )
    except (TypeError, ValueError) as err:
        # A malformed stream must not keep the rest of its batch from a GAP.
        logger.warning(f"No GAP for activity {activity.id}: unusable streams ({err})")
        return None


def _compute(activities: Sequence[Activity], db: Session) -> dict[int, ActivityGap]:
    """Compute and stage (not commit) the rows of some runs, by activity id."""
    ids = [activity.id for activity in activities]
    existing = {
        row.activity_id: row for row in db.scalars(select(ActivityGap).where(ActivityGap.activity_id.in_(ids))).all()
    }
    indoor = {
        activity.id
        for activity in activities
        if calculate.is_indoor(activity.activity_type, activity.tracker_manufacturer)
    }
    # A run without a GPS track may be indoors too, whatever its type says.
    streams = _streams(sorted(_with_track(ids, db) - indoor), db)
    now = datetime.now(UTC)
    rows: dict[int, ActivityGap] = {}
    for activity in activities:
        pace = _compute_pace(activity, streams.get(activity.id, {}))
        row = existing.get(activity.id)
        if row is None:
            row = ActivityGap(activity_id=activity.id)
            db.add(row)
        row.gap_pace = pace
        if activity.id in indoor:
            row.status = GapStatus.INDOOR.value
        else:
            row.status = (GapStatus.NO_DATA if pace is None else GapStatus.OK).value
        row.activity_type = activity.activity_type
        row.computed_at = now
        rows[activity.id] = row
    return rows


def fill_missing(db: Session) -> int:
    """Compute every run's missing or stale row, newest first, and drop rows of non-runs.

    Args:
        db: Database session; committed batch by batch.

    Returns:
        How many rows were computed.
    """
    db.execute(
        delete(ActivityGap).where(
            ActivityGap.activity_id.in_(select(Activity.id).where(Activity.activity_type.not_in(calculate.RUN_TYPES)))
        )
    )
    db.commit()
    todo = (
        select(Activity)
        .outerjoin(ActivityGap, ActivityGap.activity_id == Activity.id)
        .where(
            Activity.activity_type.in_(calculate.RUN_TYPES),
            or_(ActivityGap.activity_id.is_(None), ActivityGap.activity_type != Activity.activity_type),
        )
        .order_by(Activity.start_time.desc(), Activity.id.desc())
        .limit(_BATCH)
    )
    computed = 0
    while batch := db.scalars(todo).all():
        _compute(batch, db)
        db.commit()
        computed += len(batch)
    return computed


def _stored_pace(activity: Activity, db: Session) -> float | None:
    row = db.get(ActivityGap, activity.id)
    return row.gap_pace if row is not None and row.activity_type == activity.activity_type else None


def _owner_pace(activity: Activity, db: Session) -> float | None:
    activity_id = activity.id
    row = db.get(ActivityGap, activity_id)
    if row is not None and row.activity_type == activity.activity_type:
        return row.gap_pace
    try:
        pace = _compute([activity], db)[activity_id].gap_pace
        db.commit()
        return pace
    except SQLAlchemyError as err:
        # Most likely the sync job stored the row in between.
        db.rollback()
        logger.warning(f"Could not store the GAP of activity {activity_id}: {err}")
        row = db.get(ActivityGap, activity_id)
        return row.gap_pace if row is not None else None


def get_activity_gap(activity_id: int, requester_user_id: int | None, db: Session) -> gap_schema.ActivityGapRead:
    """Get the GAP of an activity the requester may see.

    Args:
        activity_id: The activity.
        requester_user_id: The authenticated user, or ``None`` for a public
            shareable link.
        db: Database session; the owner's read commits a row it computes.

    Returns:
        Its GAP. ``None`` when it has none, and for anyone but the owner when
        pace, speed or elevation is hidden, since GAP is derived from them.

    Raises:
        HTTPException: 404 when the activity does not exist or is not visible
            to the requester, 500 on database error.
    """
    try:
        activity = None
        if requester_user_id is not None:
            visible = or_(
                Activity.user_id == requester_user_id,
                activities_crud._visible_to_requester_condition(
                    followers_integration.list_accepted_followee_ids(requester_user_id, db)
                ),
            )
            activity = db.scalar(select(Activity).where(Activity.id == activity_id, visible))
        elif server_settings_integration.public_shareable_links_enabled(db):
            visible = activities_crud._visible_to_requester_condition(None)
            activity = db.scalar(select(Activity).where(Activity.id == activity_id, visible))
        if activity is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")

        pace = None
        if activity.activity_type in calculate.RUN_TYPES:
            if activity.user_id == requester_user_id:
                pace = _owner_pace(activity, db)
            elif not (activity.hide_pace or activity.hide_speed or activity.hide_elevation):
                pace = _stored_pace(activity, db)
        return gap_schema.ActivityGapRead(activity_id=activity_id, gap_pace=pace)
    except SQLAlchemyError as err:
        raise _internal_server_error(err, "get_activity_gap") from err
