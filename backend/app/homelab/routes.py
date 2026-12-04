"""All homelab fork API routes, registered with one line in ``api.py``."""

from fastapi import APIRouter, Depends

import core.config as core_config
import modules.auth.dependencies as auth_dependencies
from homelab.activity_gap import public_router as activity_gap_public_router
from homelab.activity_gap import router as activity_gap_router
from homelab.activity_tags import public_router as activity_tags_public_router
from homelab.activity_tags import router as activity_tags_router
from homelab.eight_sleep import router as sleep_metrics_router
from homelab.gear_mileage import router as gear_mileage_router
from homelab.lap_intensity import router as lap_intensity_router
from homelab.training_load import router as training_load_router
from homelab.training_log import router as training_log_router
from homelab.training_plan import router as training_plan_router
from homelab.withings import public_router as withings_public_router

router = APIRouter()

router.include_router(
    activity_tags_router.router,
    prefix=core_config.ROOT_PATH + "/homelab/activity_tags",
    tags=["homelab_activity_tags"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
router.include_router(
    activity_tags_public_router.router,
    prefix=core_config.ROOT_PATH + "/public/homelab/activity_tags",
    tags=["homelab_public_activity_tags"],
)
router.include_router(
    activity_gap_router.router,
    prefix=core_config.ROOT_PATH + "/homelab/activity_gap",
    tags=["homelab_activity_gap"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
router.include_router(
    activity_gap_public_router.router,
    prefix=core_config.ROOT_PATH + "/public/homelab/activity_gap",
    tags=["homelab_public_activity_gap"],
)
router.include_router(
    lap_intensity_router.router,
    prefix=core_config.ROOT_PATH + "/homelab/lap_intensity",
    tags=["homelab_lap_intensity"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
router.include_router(
    training_log_router.router,
    prefix=core_config.ROOT_PATH + "/homelab/training_log",
    tags=["homelab_training_log"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
router.include_router(
    training_plan_router.router,
    prefix=core_config.ROOT_PATH + "/homelab/training_plans",
    tags=["homelab_training_plans"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
router.include_router(
    training_load_router.router,
    prefix=core_config.ROOT_PATH + "/homelab/training_load",
    tags=["homelab_training_load"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
router.include_router(
    gear_mileage_router.router,
    prefix=core_config.ROOT_PATH + "/homelab/gear_mileage",
    tags=["homelab_gear_mileage"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
router.include_router(
    sleep_metrics_router.hrv_router,
    prefix=core_config.ROOT_PATH + "/homelab/sleep_hrv",
    tags=["homelab_sleep_hrv"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
router.include_router(
    sleep_metrics_router.heart_rate_router,
    prefix=core_config.ROOT_PATH + "/homelab/sleep_heart_rate",
    tags=["homelab_sleep_heart_rate"],
    dependencies=[Depends(auth_dependencies.validate_access_token)],
)
# Unauthenticated: the browser lands here from Withings; the signed state is the
# authorisation (homelab/withings/link.py).
router.include_router(
    withings_public_router.router,
    prefix=core_config.ROOT_PATH + "/public/homelab/withings",
    tags=["homelab_public_withings"],
)
