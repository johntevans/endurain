"""Set training-load thresholds and backfill activity loads.

In the backend container, from ``/app/backend``::

    python -m homelab.training_load.cli settings --user-id 1 \\
        --resting-hr 43 --threshold-hr 159 --max-hr 175 --threshold-pace 7:00/mi
    python -m homelab.training_load.cli paces --user-id 1 --csv - < threshold_paces.csv
    python -m homelab.training_load.cli backfill            # dry run: counts and a sample
    python -m homelab.training_load.cli backfill --apply [--user-id N] [--activity-id N] [--since 2021-08-01]

``paces`` replaces the user's dated threshold paces with a CSV's rows: the
columns ``effective_from`` (YYYY-MM-DD) and ``threshold_pace_s_per_km``, plus
optional ``source`` and ``source_activity_id``; other columns are ignored, and
each row lasts until the next one starts.

The backfill reads the streams already in the database (FIT, GPX, TCX and
Strava imports alike) and only writes ``homelab.activity_loads``; undo is
``DELETE FROM homelab.activity_loads``. Changing the settings makes every
load stale: run the backfill again (readers would otherwise recompute them a
few at a time).
"""

import argparse
import csv
import pathlib
import re
import sys
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from importlib import import_module

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

import modules.activities.activity.models as activities_models
from homelab.training_load import crud as load_crud
from homelab.training_load.models import ActivityLoad, ThresholdPace, TrainingLoadSettings

Activity = activities_models.Activity

# Activities per batch: their streams are held in memory together.
_BATCH = 25

_METRES_PER_MILE = 1609.344


def parse_pace(value: str) -> float:
    """
    Parse a pace like ``7:00/mi`` or ``4:21/km`` into seconds per kilometre.

    Raises:
        argparse.ArgumentTypeError: For anything else.
    """
    match = re.fullmatch(r"(\d+):([0-5]\d)\s*/\s*(mi|km)", value.strip())
    if not match:
        raise argparse.ArgumentTypeError(f"expected a pace like 7:00/mi or 4:21/km, got {value!r}")
    seconds = int(match[1]) * 60 + int(match[2])
    if seconds <= 0:
        raise argparse.ArgumentTypeError("pace must be positive")
    return seconds * 1000 / _METRES_PER_MILE if match[3] == "mi" else float(seconds)


def set_settings(
    db: Session,
    user_id: int,
    resting_hr: int,
    threshold_hr: int,
    max_hr: int,
    threshold_pace: float,
) -> TrainingLoadSettings:
    """Create or replace a user's thresholds (committed). Every existing load becomes stale."""
    row = db.get(TrainingLoadSettings, user_id)
    if row is None:
        row = TrainingLoadSettings(user_id=user_id)
        db.add(row)
    row.resting_hr = resting_hr
    row.threshold_hr = threshold_hr
    row.max_hr = max_hr
    row.threshold_pace = threshold_pace
    row.updated_at = datetime.now(UTC)
    db.commit()
    return row


def read_paces(lines: Iterable[str]) -> list[ThresholdPace]:
    """
    Parse a threshold-pace CSV into (unowned) rows, oldest first.

    Raises:
        ValueError: For a missing column, a bad date or pace, or a repeated date.
    """
    reader = csv.DictReader(lines)
    missing = {"effective_from", "threshold_pace_s_per_km"} - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"missing column(s): {', '.join(sorted(missing))}")
    rows: dict[date, ThresholdPace] = {}
    for line, record in enumerate(reader, start=2):
        try:
            start = date.fromisoformat(record["effective_from"].strip())
            pace = float(record["threshold_pace_s_per_km"])
            source_id = (record.get("source_activity_id") or "").strip()
            source_activity_id = int(source_id) if source_id else None
        except (ValueError, AttributeError) as err:
            raise ValueError(f"line {line}: {err}") from err
        if not 0 < pace < 1200:
            raise ValueError(f"line {line}: threshold pace {pace} s/km is out of range")
        if start in rows:
            raise ValueError(f"line {line}: {start} is repeated")
        rows[start] = ThresholdPace(
            effective_from=start,
            threshold_pace=pace,
            source=(record.get("source") or "").strip() or None,
            source_activity_id=source_activity_id,
        )
    if not rows:
        raise ValueError("no rows")
    return [rows[start] for start in sorted(rows)]


def set_paces(db: Session, user_id: int, rows: list[ThresholdPace]) -> int:
    """
    Replace a user's dated threshold paces (committed); every existing load becomes stale.

    Returns:
        How many rows were stored.
    """
    db.execute(delete(ThresholdPace).where(ThresholdPace.user_id == user_id))
    for row in rows:
        row.user_id = user_id
        db.add(row)
    settings = db.get(TrainingLoadSettings, user_id)
    if settings is not None:
        settings.updated_at = datetime.now(UTC)
    db.commit()
    return len(rows)


def backfill(
    db: Session,
    apply: bool,
    since: datetime,
    user_id: int | None = None,
    activity_id: int | None = None,
) -> tuple[Counter, list[tuple[Activity, ActivityLoad]]]:
    """
    Compute the load of every activity from ``since`` on, for users with settings.

    Args:
        db: Database session.
        apply: Commit the rows; otherwise roll them back (dry run).
        since: Earliest start time (not before ``crud.LOAD_START``).
        user_id: Only this user's activities.
        activity_id: Only this activity.

    Returns:
        Counts by load source (and ``no_settings``), and every activity with
        its computed row, oldest first.
    """
    outcomes: Counter = Counter()
    computed: list[tuple[Activity, ActivityLoad]] = []
    stmt = select(Activity).where(Activity.start_time >= since).order_by(Activity.start_time, Activity.id)
    if user_id is not None:
        stmt = stmt.where(Activity.user_id == user_id)
    if activity_id is not None:
        stmt = stmt.where(Activity.id == activity_id)
    activities = list(db.scalars(stmt).all())

    by_user: dict[int, list[Activity]] = {}
    for activity in activities:
        by_user.setdefault(activity.user_id, []).append(activity)

    for owner_id, owned in by_user.items():
        settings = load_crud.get_settings(owner_id, db)
        if settings is None:
            outcomes["no_settings"] += len(owned)
            continue
        gender = load_crud.user_gender(owner_id, db)
        for start in range(0, len(owned), _BATCH):
            batch = owned[start : start + _BATCH]
            existing = {
                row.activity_id: row
                for row in db.scalars(
                    select(ActivityLoad).where(ActivityLoad.activity_id.in_([a.id for a in batch]))
                ).all()
            }
            rows = load_crud.compute_loads(batch, settings, gender, existing, db)
            for activity in batch:
                row = rows[activity.id]
                outcomes[row.source] += 1
                computed.append((activity, row))
            if apply:
                db.commit()
            else:
                db.flush()
    if not apply:
        db.rollback()
    return outcomes, computed


def _import_all_models() -> None:
    # Relationships name their targets as strings, so a real query needs every
    # model imported (as alembic/env.py does).
    app_dir = pathlib.Path(__file__).resolve().parents[2]
    for path in sorted(app_dir.glob("**/models.py")):
        import_module(".".join(path.relative_to(app_dir).with_suffix("").parts))


def _print_sample(computed: list[tuple[Activity, ActivityLoad]], count: int) -> None:
    for activity, row in computed[len(computed) - max(count, 0) :]:
        hr = f"{row.hr_load:.1f}" if row.hr_load is not None else "-"
        pace = f"{row.pace_load:.1f}" if row.pace_load is not None else "-"
        print(  # noqa: T201 - CLI output
            f"  {activity.id:>6}  {activity.start_time:%Y-%m-%d}  load {row.load:>4} ({row.source:<4})"
            f"  pace {pace:>6}  hr {hr:>6}  {activity.name or ''}"
        )


def _import_paces(db: Session, user_id: int, path: str) -> int:
    try:
        if path == "-":
            rows = read_paces(sys.stdin)
        else:
            with open(path, newline="", encoding="utf-8-sig") as handle:
                rows = read_paces(handle)
    except (OSError, ValueError) as err:
        print(f"paces: {err}", file=sys.stderr)  # noqa: T201 - CLI output
        return 2
    for row in rows:
        per_mile = round(row.threshold_pace * _METRES_PER_MILE / 1000)
        print(  # noqa: T201 - CLI output
            f"  from {row.effective_from}  {row.threshold_pace:6.1f} s/km"
            f" ({per_mile // 60}:{per_mile % 60:02d}/mi)  {row.source or ''}"
        )
    count = set_paces(db, user_id, rows)
    print(f"user {user_id}: {count} threshold paces stored. Run `backfill --apply` to recompute.")  # noqa: T201
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    settings = sub.add_parser("settings", help="set a user's thresholds")
    settings.add_argument("--user-id", type=int, required=True)
    settings.add_argument("--resting-hr", type=int, required=True)
    settings.add_argument("--threshold-hr", type=int, required=True)
    settings.add_argument("--max-hr", type=int, required=True)
    settings.add_argument("--threshold-pace", type=parse_pace, required=True, help="e.g. 7:00/mi or 4:21/km")

    paces = sub.add_parser("paces", help="replace a user's dated threshold paces from a CSV")
    paces.add_argument("--user-id", type=int, required=True)
    paces.add_argument("--csv", required=True, help="path to the CSV, or - for stdin")

    fill = sub.add_parser("backfill", help="compute activity loads (dry run unless --apply)")
    fill.add_argument("--apply", action="store_true", help="write the loads (default: dry run)")
    fill.add_argument(
        "--since",
        type=date.fromisoformat,
        default=load_crud.LOAD_START.date(),
        help=f"first date, UTC (default and earliest: {load_crud.LOAD_START.date()})",
    )
    fill.add_argument("--user-id", type=int, help="only this user")
    fill.add_argument("--activity-id", type=int, help="only this activity")
    fill.add_argument("--sample", type=int, default=15, help="print the last N activities (default 15)")

    args = parser.parse_args(argv)
    since = datetime.combine(args.since, time.min, tzinfo=UTC) if args.command == "backfill" else None
    if since is not None and since < load_crud.LOAD_START:
        print(  # noqa: T201 - CLI output
            f"--since may not be before {load_crud.LOAD_START.date()}: readers ignore older loads. "
            "Move crud.LOAD_START first.",
            file=sys.stderr,
        )
        return 2

    from core.database import SessionLocal

    _import_all_models()
    with SessionLocal() as db:
        if args.command == "settings":
            row = set_settings(db, args.user_id, args.resting_hr, args.threshold_hr, args.max_hr, args.threshold_pace)
            print(  # noqa: T201 - CLI output
                f"user {row.user_id}: resting {row.resting_hr}, threshold {row.threshold_hr}, max {row.max_hr} bpm; "
                f"threshold pace {row.threshold_pace:.1f} s/km. Run `backfill --apply` to recompute."
            )
            return 0
        if args.command == "paces":
            return _import_paces(db, args.user_id, args.csv)
        outcomes, computed = backfill(db, args.apply, since, args.user_id, args.activity_id)
        _print_sample(computed, args.sample)
    mode = "applied" if args.apply else "dry run"
    summary = ", ".join(f"{key} {count}" for key, count in sorted(outcomes.items())) or "nothing to do"
    print(f"{mode}: {summary}")  # noqa: T201 - CLI output
    return 0


if __name__ == "__main__":
    sys.exit(main())
