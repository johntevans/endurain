"""Public (unauthenticated) GAP routes (homelab fork).

Mounted at ``/api/v1/public/homelab/activity_gap`` by ``homelab.routes``. Serves
activities reachable through a public shareable link.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

import core.database as core_database
from homelab.activity_gap import crud as gap_crud
from homelab.activity_gap import schema as gap_schema
from homelab.activity_gap.router import ActivityIdQuery

router = APIRouter()


@router.get(
    "",
    response_model=gap_schema.ActivityGapRead,
)
async def read_public_activity_gap(
    activity_id: ActivityIdQuery,
    db: Annotated[Session, Depends(core_database.get_db)],
) -> gap_schema.ActivityGapRead:
    """Grade-adjusted pace of a public, shareable activity."""
    return gap_crud.get_activity_gap(activity_id, None, db)
