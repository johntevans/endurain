"""Scheduled fill of ``homelab.activity_gaps``.

Runs at startup, where the first one computes all history (a few seconds), and
every few minutes after, so a new import has a row without anyone opening it.
"""

import core.logger as core_logger
import core.scheduler as core_scheduler
from core.database import SessionLocal
from homelab.activity_gap import crud as gap_crud

logger = core_logger.get_logger(__name__)

INTERVAL_MINUTES = 5


def fill_missing_gaps() -> None:
    """Compute the GAP of every run that has no current row. Never raises."""
    try:
        with SessionLocal() as db:
            computed = gap_crud.fill_missing(db)
    except Exception as err:
        logger.error(f"GAP fill failed: {type(err).__name__}", exc_info=err)
        return
    if computed:
        logger.info(f"Computed GAP for {computed} runs")


def register_jobs() -> None:
    """Add the jobs to upstream's scheduler."""
    core_scheduler.add_scheduler_job(
        fill_missing_gaps, "interval", INTERVAL_MINUTES, [], "compute grade-adjusted pace for new runs"
    )
    core_scheduler.scheduler.add_job(
        fill_missing_gaps,
        "date",
        id="homelab_activity_gap_startup",
        replace_existing=True,
        misfire_grace_time=None,
    )
