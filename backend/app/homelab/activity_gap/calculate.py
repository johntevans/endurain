"""Grade-adjusted pace of a whole run.

GAP is the run's recorded average pace divided by its grade-adjusted to actual
distance ratio (Strava's model, ``activities.activity_laps.gap``). Starting from
the recorded pace puts both on the same clock, timer time, so the difference
between the two is the hills and nothing else. Training load's GAP speed runs on
moving time instead (``training_load.calculate.gap_speed``), so the two differ on
a run with stops.

Indoor runs get none: a treadmill records no elevation, and Zwift's is the
virtual course's.
"""

from collections.abc import Sequence
from enum import StrEnum

from modules.activities.activity_laps import gap

# Run, trail run and track run.
OUTDOOR_RUN_TYPES: frozenset[int] = frozenset({1, 2, 34})

# Virtual run and treadmill.
INDOOR_RUN_TYPES: frozenset[int] = frozenset({3, 40})

RUN_TYPES: frozenset[int] = OUTDOOR_RUN_TYPES | INDOOR_RUN_TYPES

# Zwift runs are stored as ordinary runs; only the tracker tells them apart.
_VIRTUAL_TRACKERS: frozenset[str] = frozenset({"zwift"})

# The speed stream must cover at least this share of the recorded distance for
# its ratio to stand for the run.
_MIN_STREAM_COVERAGE = 0.9


class GapStatus(StrEnum):
    """Why a run has a GAP, or has none."""

    OK = "ok"
    INDOOR = "indoor"
    NO_DATA = "no_data"


def is_indoor(activity_type: int, tracker_manufacturer: str | None) -> bool:
    """Whether a run is known to be indoors.

    Args:
        activity_type: Endurain activity type id.
        tracker_manufacturer: The recording device's maker.

    Returns:
        True for an indoor type or a virtual tracker.
    """
    return activity_type in INDOOR_RUN_TYPES or (tracker_manufacturer or "").strip().lower() in _VIRTUAL_TRACKERS


def gap_pace(
    pace: float,
    distance_m: float,
    velocity_waypoints: Sequence[dict],
    elevation_waypoints: Sequence[dict],
) -> float | None:
    """Grade-adjusted average pace, in the unit of ``pace``.

    Args:
        pace: Recorded average pace (timer time over distance).
        distance_m: Recorded distance.
        velocity_waypoints: Speed stream waypoints (``time``, ``vel`` m/s).
        elevation_waypoints: Elevation stream waypoints (``time``, ``ele`` m).

    Returns:
        The pace, or ``None`` without a usable pace, or without streams that
        cover the run.
    """
    if pace <= 0 or distance_m <= 0:
        return None
    # Without elevation the model's ratio is 1, which says nothing: no GAP.
    if sum(1 for waypoint in elevation_waypoints if waypoint.get("ele") is not None) < 2:
        return None
    series = gap.gap_steps(velocity_waypoints, elevation_waypoints)
    if series is None:
        return None
    _times, _velocities, steps, factors = series
    stream_distance = float(steps.sum())
    if stream_distance < distance_m * _MIN_STREAM_COVERAGE:
        return None
    return pace * stream_distance / float((steps * factors).sum())
