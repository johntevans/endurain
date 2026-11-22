"""Authenticated GAP routes (homelab fork).

Mounted at ``/api/v1/homelab/activity_gap`` by ``homelab.routes``.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Security
from sqlalchemy.orm import Session

import core.database as core_database
import modules.auth.dependencies as auth_dependencies
from homelab.activity_gap import crud as gap_crud
from homelab.activity_gap import schema as gap_schema

ActivityIdQuery = Annotated[int, Query(ge=1, description="Activity ID")]

router = APIRouter()


@router.get(
    "",
    response_model=gap_schema.ActivityGapRead,
)
async def read_activity_gap(
    activity_id: ActivityIdQuery,
    _check_scopes: Annotated[Callable, Security(auth_dependencies.check_scopes, scopes=["activities:read"])],
    token_user_id: Annotated[int, Depends(auth_dependencies.get_sub_from_access_token)],
    db: Annotated[Session, Depends(core_database.get_db)],
) -> gap_schema.ActivityGapRead:
    """Grade-adjusted pace of an activity, visibility-checked."""
    return gap_crud.get_activity_gap(activity_id, token_user_id, db)
