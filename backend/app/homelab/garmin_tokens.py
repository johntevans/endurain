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
re-linked in the meantime is left alone.

That fix did not hold: the link made on 2026-12-14 died 25 h later, at its first
refresh, and no refresh was ever saved. garminconnect logs a refused refresh only
at DEBUG, so Garmin's answer was lost. So every refresh is now logged with what
Garmin answered (status and error body on a refusal; token lifetimes on success,
never a token), and ``report_refused_token`` keeps the link when Garmin refuses
the stored token, where upstream deletes it: one 401 is not proof the token is
dead, and deleting it forces an MFA re-link and destroys the evidence.
"""

import base64
import json
from collections.abc import Callable
from datetime import UTC, datetime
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
            logger.warning("Stored Garmin Connect token has no refresh token: refreshed tokens will not be saved")
            return
        stored_refresh = stored_token["di_refresh_token"]
        state = {"stored_refresh": stored_refresh}
        is_cn = bool(stored_token.get("is_cn", False))

        def refresh_and_save() -> None:
            _refresh_logged(client, refresh)  # a failure propagates to garminconnect, which handles it as before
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


def report_refused_token(user_id: int, where: str, err: Exception) -> None:
    """Log that Garmin refused the stored token, and keep the link (upstream deletes it).

    The next hourly run tries again, so a passing fault on Garmin's side recovers by
    itself; a dead token keeps failing, and the ``endurain-garmin`` check pages.

    Args:
        user_id: The user whose token was refused.
        where: Which sync saw it, for the log.
        err: The garminconnect authentication error.
    """
    logger.error(
        f"Garmin Connect refused the stored token for user {user_id} ({where}). Keeping the link "
        f"(homelab fork); unlink and re-link in Settings if this repeats: {err}",
        exc_info=err,
    )


def _refresh_logged(client: Any, refresh: Callable[[], None]) -> None:
    """Run garminconnect's refresh, logging what Garmin answered but never a token."""
    answers: list[Any] = []
    override = vars(client).get("_http_post")  # set on the instance by tests, else None
    post = override or client._http_post

    def recording_post(url: str, **kwargs: Any) -> Any:
        response = post(url, **kwargs)
        answers.append(response)
        return response

    client._http_post = recording_post
    old_refresh = client.di_refresh_token
    try:
        refresh()
    except Exception as err:
        response = answers[-1] if answers else None
        if response is not None and not getattr(response, "ok", True):
            body = str(getattr(response, "text", ""))[:300]
            if old_refresh:
                body = body.replace(old_refresh, "<refresh token>")
            logger.warning(f"Garmin Connect token refresh refused: HTTP {response.status_code}: {body!r}")
        else:
            logger.warning(f"Garmin Connect token refresh failed: {err}")
        raise
    finally:
        if override is None:
            vars(client).pop("_http_post", None)
        else:
            client._http_post = override
    logger.info(f"Garmin Connect tokens refreshed: {_lifetimes(client, answers, old_refresh)}")


def _lifetimes(client: Any, answers: list[Any], old_refresh: str | None) -> str:
    """Describe a successful refresh: token times and lifetimes only."""
    parts = []
    try:
        payload = client.di_token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        for claim in ("iat", "exp"):
            if isinstance(claims.get(claim), int | float):
                parts.append(f"access {claim} {datetime.fromtimestamp(claims[claim], UTC):%Y-%m-%d %H:%M:%S}Z")
    except Exception:
        parts.append("access token times unreadable")
    try:
        data = answers[-1].json() if answers else {}
        for key in ("expires_in", "refresh_token_expires_in"):
            if key in data:
                parts.append(f"{key} {data[key]}")
    except Exception:
        parts.append("response lifetimes unreadable")
    parts.append("refresh token rotated" if client.di_refresh_token != old_refresh else "refresh token unchanged")
    return ", ".join(parts)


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
