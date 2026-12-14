"""Keep the Garmin Connect tokens that each refresh rotates (homelab fork).

garminconnect refreshes its DI access token in memory when it is about to expire
(about daily), and Garmin answers every refresh with a NEW refresh token, valid
for 30 days (``refresh_token_expires_in: 2591999``, measured 2026-12-14).
Upstream stores the tokens only when the account is linked, so every sync
reloaded the link-day refresh token and threw the new ones away. That worked
until the link-day token expired: production's link of 2026-10-13 died on
2026-12-14 with a 401, and Endurain unlinked the account.

``keep_refreshed_tokens`` saves the client's tokens after every successful
refresh. Saving the fresh access token as well means the next sync starts with
it, so Garmin sees one refresh a day instead of one per run.

The row is found by the encrypted refresh token the client was loaded with, and
is updated only while it still holds that token, so an account unlinked or
re-linked in the meantime is left alone. A rotated refresh token keeps working
(also measured 2026-12-14), so when two jobs refresh from the same token at
once, whichever saves second just replaces one working token with another.
"""

from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

import core.logger as core_logger
import modules.users.users_integrations.models as user_integrations_models
from core.database import SessionLocal

logger = core_logger.get_logger(__name__)


def keep_refreshed_tokens(
    garmin: Any,
    stored_token: dict | None,
    session_factory: Callable[[], Session] | None = None,
) -> None:
    """Make ``garmin`` save its tokens to the database after each refresh.

    Never raises: a failure here must not stop the sync that is using the client.

    Args:
        garmin: A ``garminconnect.Garmin`` restored from ``stored_token``.
        stored_token: The ``users_integrations.garminconnect_token`` it was loaded from.
        session_factory: Opens a database session; ``SessionLocal`` by default.
    """
    try:
        client = garmin.client
        refresh = getattr(client, "_refresh_di_token", None)
        if refresh is None:
            # garminconnect renamed its refresh method: the link will die after 30 days again.
            logger.warning("garminconnect has no _refresh_di_token: refreshed Garmin tokens will not be saved")
            return
        if not isinstance(stored_token, dict) or not stored_token.get("di_refresh_token"):
            return
        stored_refresh = stored_token["di_refresh_token"]
        state = {"stored_refresh": stored_refresh}
        is_cn = bool(stored_token.get("is_cn", False))

        def refresh_and_save() -> None:
            refresh()  # a failure propagates to garminconnect, which handles it as before
            try:
                saved = _save(client, state["stored_refresh"], is_cn, session_factory or SessionLocal)
            except Exception as err:
                logger.error(f"Garmin Connect tokens refreshed but could not be saved: {err}", exc_info=err)
                return
            if saved is not None:
                state["stored_refresh"] = saved

        client._refresh_di_token = refresh_and_save
    except Exception as err:
        logger.error(f"Could not arrange for refreshed Garmin Connect tokens to be saved: {err}", exc_info=err)


def _save(client: Any, stored_refresh: str, is_cn: bool, session_factory: Callable[[], Session]) -> str | None:
    """Replace the stored token that still holds ``stored_refresh``; return the new encrypted refresh token."""
    # Imported here: modules.garmin.utils imports this module.
    import modules.garmin.utils as garmin_utils

    token = garmin_utils.serialize_garmin_token(client, is_cn)
    model = user_integrations_models.UsersIntegrations
    with session_factory() as db:
        rows = db.execute(select(model).where(model.garminconnect_token.is_not(None)).with_for_update()).scalars()
        row = next(
            (
                r
                for r in rows
                if isinstance(r.garminconnect_token, dict)
                and r.garminconnect_token.get("di_refresh_token") == stored_refresh
            ),
            None,
        )
        if row is None:
            db.rollback()
            logger.info("Garmin Connect tokens refreshed but not saved: the stored link changed meanwhile")
            return None
        row.garminconnect_token = token
        db.commit()
        logger.info(f"User {row.user_id}: Garmin Connect tokens refreshed and saved")
    return token["di_refresh_token"]
