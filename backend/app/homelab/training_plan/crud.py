"""Storage of training plans and the progress query.

Every query is scoped to one user: a plan is only ever its owner's.
"""

from datetime import UTC, date, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import core.logger as core_logger
from homelab.training_log import crud as training_log_crud
from homelab.training_plan import progress as plan_progress
from homelab.training_plan import schema as plan_schema
from homelab.training_plan.models import TrainingPlan

logger = core_logger.get_logger(__name__)


def _internal_server_error(err: Exception, context: str) -> HTTPException:
    logger.error(f"Error in {context}: {err}", exc_info=err)
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Internal Server Error",
    )


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training plan not found")


def _summary(plan: TrainingPlan) -> plan_schema.TrainingPlanSummary:
    return plan_schema.TrainingPlanSummary(
        slug=plan.slug,
        name=plan.name,
        start_date=plan.start_date,
        end_date=plan.end_date,
        race_name=plan.document["race"]["name"],
        race_date=plan.race_date,
        source_revision=plan.document.get("source_revision"),
        uploaded_at=plan.uploaded_at,
    )


def pick_current(plans: list[TrainingPlan], today: date) -> TrainingPlan | None:
    """The plan to show by default.

    The one running today (the latest-starting, if they overlap), else the
    next to start, else the one that ended last.
    """
    running = [p for p in plans if p.start_date <= today <= p.end_date]
    if running:
        return max(running, key=lambda p: p.start_date)
    upcoming = [p for p in plans if p.start_date > today]
    if upcoming:
        return min(upcoming, key=lambda p: p.start_date)
    return max(plans, key=lambda p: p.end_date, default=None)


def list_plans(user_id: int, db: Session) -> list[plan_schema.TrainingPlanSummary]:
    """The user's plans, latest first.

    Raises:
        HTTPException: 500 on database error.
    """
    try:
        plans = db.execute(
            select(TrainingPlan).where(TrainingPlan.user_id == user_id).order_by(TrainingPlan.start_date.desc())
        ).scalars()
        return [_summary(plan) for plan in plans]
    except SQLAlchemyError as err:
        raise _internal_server_error(err, "list_plans") from err


def upsert_plan(
    user_id: int,
    slug: str,
    document: plan_schema.TrainingPlanDocument,
    db: Session,
) -> plan_schema.TrainingPlanSummary:
    """Store a plan under ``slug``, replacing any plan the user has there.

    Raises:
        HTTPException: 500 on database error.
    """
    try:
        plan = db.execute(
            select(TrainingPlan).where(TrainingPlan.user_id == user_id, TrainingPlan.slug == slug)
        ).scalar_one_or_none()
        if plan is None:
            plan = TrainingPlan(user_id=user_id, slug=slug)
            db.add(plan)
        plan.name = document.name
        plan.start_date = document.start_date
        plan.end_date = document.end_date
        plan.race_date = document.race.date
        plan.document = document.model_dump(mode="json")
        plan.uploaded_at = datetime.now(UTC)
        db.commit()
        db.refresh(plan)
        logger.info(f"Training plan {slug!r} uploaded for user {user_id} ({len(document.weeks)} weeks)")
        return _summary(plan)
    except SQLAlchemyError as err:
        db.rollback()
        raise _internal_server_error(err, "upsert_plan") from err


def delete_plan(user_id: int, slug: str, db: Session) -> None:
    """Delete one of the user's plans.

    Raises:
        HTTPException: 404 if the user has no such plan, 500 on database error.
    """
    try:
        plan = db.execute(
            select(TrainingPlan).where(TrainingPlan.user_id == user_id, TrainingPlan.slug == slug)
        ).scalar_one_or_none()
        if plan is None:
            raise _not_found()
        db.delete(plan)
        db.commit()
    except SQLAlchemyError as err:
        db.rollback()
        raise _internal_server_error(err, "delete_plan") from err


def get_progress(
    user_id: int,
    slug: str | None,
    today: date,
    db: Session,
) -> plan_schema.TrainingPlanProgress:
    """A plan, with every week's progress as of ``today``.

    Args:
        user_id: Owner (and requester).
        slug: The plan; ``None`` for the current one (see ``pick_current``).
        today: The owner's local date.
        db: Database session.

    Raises:
        HTTPException: 404 if there is no such plan (or no plan at all), 500
            on database error.
    """
    try:
        query = select(TrainingPlan).where(TrainingPlan.user_id == user_id)
        if slug is not None:
            query = query.where(TrainingPlan.slug == slug)
        plan = pick_current(list(db.execute(query).scalars()), today)
    except SQLAlchemyError as err:
        raise _internal_server_error(err, "get_progress") from err
    if plan is None:
        raise _not_found()

    document = plan_schema.TrainingPlanDocument.model_validate(plan.document)
    activities = (
        training_log_crud.get_training_log_activities(
            user_id, document.start_date, min(document.end_date, today), db, include_loads=False
        )
        if today >= document.start_date
        else []
    )
    return plan_schema.TrainingPlanProgress(
        slug=plan.slug,
        name=document.name,
        goal=document.goal,
        source_revision=document.source_revision,
        uploaded_at=plan.uploaded_at,
        today=today,
        start_date=document.start_date,
        end_date=document.end_date,
        race=document.race,
        races=document.races,
        current_week=plan_progress.current_week_number(document, today),
        weeks=plan_progress.plan_weeks_progress(document, activities, today),
    )
