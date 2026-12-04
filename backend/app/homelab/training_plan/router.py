"""Authenticated training-plan routes (homelab fork).

Mounted at ``/api/v1/homelab/training_plans`` by ``homelab.routes``. Plans
are always the requester's own: there is no user id in the path. Plans are
uploaded from outside Endurain (the owner's planning workspace), whole, with
``PUT``; there is no editing in place.
"""

from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Path, Query, Security, status
from sqlalchemy.orm import Session

import core.config as core_config
import core.database as core_database
import modules.auth.dependencies as auth_dependencies
from homelab.training_plan import crud as plan_crud
from homelab.training_plan import schema as plan_schema

router = APIRouter()

Slug = Annotated[str, Path(pattern=plan_schema.SLUG_PATTERN, description="The plan's slug, e.g. napa-2027")]


def _server_today() -> date:
    return datetime.now(ZoneInfo(core_config.settings.TZ)).date()


@router.get("", response_model=list[plan_schema.TrainingPlanSummary])
async def read_training_plans(
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> list[plan_schema.TrainingPlanSummary]:
    """The requester's plans, latest first."""
    return plan_crud.list_plans(token_user_id, db)


@router.get("/progress", response_model=plan_schema.TrainingPlanProgress)
async def read_training_plan_progress(
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
    slug: Annotated[
        str | None,
        Query(pattern=plan_schema.SLUG_PATTERN, description="The plan; omit for the current one"),
    ] = None,
    today: Annotated[
        date | None,
        Query(description="The requester's local date; defaults to the server's"),
    ] = None,
) -> plan_schema.TrainingPlanProgress:
    """A plan's weeks with what was done, computed from the activities on every call."""
    return plan_crud.get_progress(token_user_id, slug, today or _server_today(), db)


@router.put("/{slug}", response_model=plan_schema.TrainingPlanSummary)
async def put_training_plan(
    slug: Slug,
    document: plan_schema.TrainingPlanDocument,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> plan_schema.TrainingPlanSummary:
    """Upload a plan, replacing the requester's plan with this slug if there is one."""
    return plan_crud.upsert_plan(token_user_id, slug, document, db)


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_training_plan(
    slug: Slug,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:write"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> None:
    """Delete one of the requester's plans."""
    plan_crud.delete_plan(token_user_id, slug, db)
