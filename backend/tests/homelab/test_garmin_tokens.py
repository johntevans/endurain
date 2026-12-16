"""Homelab fork: the Garmin tokens each refresh rotates are saved (homelab/garmin_tokens.py).

These drive the real garminconnect client through its own ``_refresh_session``,
so a library upgrade that stops calling ``_refresh_di_token`` fails here rather
than unlinking production's account 30 days later.
"""

import base64
import json
import time
from collections.abc import Iterator
from datetime import datetime
from unittest.mock import MagicMock

import garminconnect

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

import core.cryptography as core_cryptography
import homelab.garmin_tokens as garmin_tokens
import modules.garmin.activity_utils as garmin_activity_utils
import modules.garmin.utils as garmin_utils
import modules.users.users_integrations.models as integrations_models
from tests._helpers.db import create_sqlite_session


@pytest.fixture(autouse=True)
def fernet_key(monkeypatch):
    monkeypatch.setenv("FERNET_KEY", Fernet.generate_key().decode())


@pytest.fixture
def db() -> Iterator[Session]:
    session = create_sqlite_session()
    try:
        yield session
    finally:
        session.close()
        session.bind.dispose()


def _jwt(exp: float) -> str:
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256', 'typ': 'JWT'})}.{part({'exp': int(exp), 'client_id': 'cid'})}.sig"


def _stored(refresh: str = "refresh-0") -> dict:
    """A token as the link stores it: encrypted, with an access token that has expired."""
    return {
        "di_token": core_cryptography.encrypt_token_fernet(_jwt(time.time() - 3600)),
        "di_refresh_token": core_cryptography.encrypt_token_fernet(refresh),
        "di_client_id": "cid",
        "is_cn": False,
    }


def _link(db: Session, token: dict | None, user_id: int = 1) -> None:
    db.add(integrations_models.UsersIntegrations(user_id=user_id, garminconnect_token=token))
    db.commit()


def _row(db: Session, user_id: int = 1) -> integrations_models.UsersIntegrations:
    model = integrations_models.UsersIntegrations
    db.expire_all()
    return db.execute(select(model).where(model.user_id == user_id)).scalar_one()


def _row_token(db: Session, user_id: int = 1) -> dict | None:
    return _row(db, user_id).garminconnect_token


def _decrypted(token: dict) -> tuple[str, str]:
    return (
        core_cryptography.decrypt_token_fernet(token["di_token"]),
        core_cryptography.decrypt_token_fernet(token["di_refresh_token"]),
    )


class _Garmin:
    """Answers DI refreshes the way Garmin does: a new access and refresh token each time."""

    def __init__(self, ok: bool = True, body: str = ""):
        self.ok = ok
        self.body = body
        self.calls = 0

    def post(self, url, **kwargs):
        self.calls += 1
        response = MagicMock(ok=self.ok, status_code=200 if self.ok else 400, text=self.body)
        response.json.return_value = {
            "access_token": _jwt(time.time() + 86400 + self.calls),
            "refresh_token": f"refresh-{self.calls}",
            "refresh_token_expires_in": 2591999,
        }
        return response


def _client(db: Session, stored: dict, garmin_api: _Garmin, monkeypatch):
    """A client restored from ``stored`` the way production does it, saving through ``db``."""
    monkeypatch.setattr(garmin_tokens, "SessionLocal", lambda: Session(bind=db.bind))
    garmin = garmin_utils.login_garminconnect_using_tokens(stored)
    garmin.client._http_post = garmin_api.post
    return garmin


class TestKeepRefreshedTokens:
    def test_a_refresh_saves_the_new_tokens(self, db, monkeypatch):
        stored = _stored()
        _link(db, stored)
        garmin = _client(db, stored, _Garmin(), monkeypatch)

        garmin.client._refresh_session()

        access, refresh = _decrypted(_row_token(db))
        assert refresh == "refresh-1"
        assert access == garmin.client.di_token
        assert _row_token(db)["di_client_id"] == "cid"
        assert _row_token(db)["is_cn"] is False

    def test_an_expired_access_token_is_refreshed_and_saved_before_a_request(self, db, monkeypatch):
        stored = _stored()
        _link(db, stored)
        garmin = _client(db, stored, _Garmin(), monkeypatch)
        session = MagicMock()
        session.request.return_value = MagicMock(status_code=200, json=lambda: [])
        garmin.client._api_session = session

        garmin.client.connectapi("/activitylist-service/activities/search/activities")

        assert _decrypted(_row_token(db))[1] == "refresh-1"

    def test_each_later_refresh_in_the_same_run_is_saved_too(self, db, monkeypatch):
        stored = _stored()
        _link(db, stored)
        garmin = _client(db, stored, _Garmin(), monkeypatch)

        garmin.client._refresh_session()
        garmin.client._refresh_session()

        assert _decrypted(_row_token(db))[1] == "refresh-2"

    def test_an_unlinked_account_stays_unlinked(self, db, monkeypatch):
        stored = _stored()
        _link(db, stored)
        garmin = _client(db, stored, _Garmin(), monkeypatch)
        row = _row(db)
        row.garminconnect_token = None
        db.commit()

        garmin.client._refresh_session()

        assert _row_token(db) is None
        assert garmin.client.di_refresh_token == "refresh-1"  # the run itself carries on

    def test_a_relink_meanwhile_is_not_overwritten(self, db, monkeypatch):
        stored = _stored()
        _link(db, stored)
        garmin = _client(db, stored, _Garmin(), monkeypatch)
        relinked = _stored("relinked")
        row = _row(db)
        row.garminconnect_token = relinked
        db.commit()

        garmin.client._refresh_session()

        assert _decrypted(_row_token(db))[1] == "relinked"

    def test_only_the_user_whose_token_it_was_is_updated(self, db, monkeypatch):
        stored = _stored()
        other = _stored("someone-else")
        _link(db, other, user_id=2)
        _link(db, stored, user_id=1)
        garmin = _client(db, stored, _Garmin(), monkeypatch)

        garmin.client._refresh_session()

        assert _decrypted(_row_token(db, 1))[1] == "refresh-1"
        assert _decrypted(_row_token(db, 2))[1] == "someone-else"

    def test_a_refused_refresh_saves_nothing(self, db, monkeypatch):
        stored = _stored()
        _link(db, stored)
        garmin = _client(db, stored, _Garmin(ok=False), monkeypatch)

        garmin.client._refresh_session()  # garminconnect swallows the failure, as before

        assert _decrypted(_row_token(db))[1] == "refresh-0"

    def test_a_failed_save_does_not_stop_the_refresh(self, db, monkeypatch):
        stored = _stored()
        _link(db, stored)
        garmin = _client(db, stored, _Garmin(), monkeypatch)

        def broken_session():
            raise RuntimeError("database down")

        monkeypatch.setattr(garmin_tokens, "_save", lambda *a: broken_session())

        garmin.client._refresh_session()

        assert garmin.client.di_refresh_token == "refresh-1"
        assert _decrypted(_row_token(db))[1] == "refresh-0"

    def test_without_the_library_hook_it_warns_and_leaves_the_client_alone(self, caplog):
        client = MagicMock(spec=[])
        garmin = MagicMock(client=client)

        garmin_tokens.keep_refreshed_tokens(garmin, _stored())

        assert not hasattr(client, "_refresh_di_token")


@pytest.fixture
def log(monkeypatch) -> MagicMock:
    logger = MagicMock()
    monkeypatch.setattr(garmin_tokens, "logger", logger)
    return logger


def _messages(logger: MagicMock, level: str) -> list[str]:
    return [c.args[0] for c in getattr(logger, level).call_args_list]


class TestRefreshIsLogged:
    """garminconnect logs a refused refresh only at DEBUG; the fork logs Garmin's answer."""

    def test_a_refused_refresh_logs_the_status_and_body_without_the_token(self, db, monkeypatch, log):
        stored = _stored()
        _link(db, stored)
        body = '{"error":"invalid_grant","error_description":"Invalid refresh token: refresh-0"}'
        garmin = _client(db, stored, _Garmin(ok=False, body=body), monkeypatch)

        garmin.client._refresh_session()

        (warning,) = _messages(log, "warning")
        assert "HTTP 400" in warning
        assert "invalid_grant" in warning
        assert "refresh-0" not in warning
        assert "<refresh token>" in warning

    def test_a_successful_refresh_logs_lifetimes_but_no_token(self, db, monkeypatch, log):
        stored = _stored()
        _link(db, stored)
        garmin = _client(db, stored, _Garmin(), monkeypatch)

        garmin.client._refresh_session()

        refreshed = next(m for m in _messages(log, "info") if m.startswith("Garmin Connect tokens refreshed:"))
        assert "access exp " in refreshed
        assert "refresh_token_expires_in 2591999" in refreshed
        assert "refresh token rotated" in refreshed
        assert "refresh-1" not in refreshed
        assert garmin.client.di_token not in refreshed

    def test_the_post_is_restored_after_a_refresh(self, db, monkeypatch, log):
        stored = _stored()
        _link(db, stored)
        api = _Garmin()
        garmin = _client(db, stored, api, monkeypatch)

        garmin.client._refresh_session()

        assert garmin.client._http_post == api.post

    def test_the_library_post_is_used_when_there_is_no_override(self, db, monkeypatch, log):
        stored = _stored()
        _link(db, stored)
        api = _Garmin()
        monkeypatch.setattr(garmin_tokens, "SessionLocal", lambda: Session(bind=db.bind))
        garmin = garmin_utils.login_garminconnect_using_tokens(stored)
        monkeypatch.setattr(type(garmin.client), "_http_post", lambda self, url, **kw: api.post(url, **kw))

        garmin.client._refresh_session()

        assert "_http_post" not in vars(garmin.client)
        assert _decrypted(_row_token(db))[1] == "refresh-1"

    def test_a_token_without_a_refresh_token_warns(self, log):
        garmin = MagicMock()

        garmin_tokens.keep_refreshed_tokens(garmin, {"di_token": "x"})

        assert any("no refresh token" in m for m in _messages(log, "warning"))


class TestARefusedTokenKeepsTheLink:
    def test_the_activity_sync_logs_and_keeps_the_token(self, db, monkeypatch, log):
        stored = _stored()
        _link(db, stored)
        client = MagicMock()
        client.get_activities_by_date.side_effect = garminconnect.GarminConnectAuthenticationError(
            "Authentication failed: API Error 401"
        )
        unlink = MagicMock()
        monkeypatch.setattr(garmin_activity_utils, "_unlink_expired_account", unlink)

        result = garmin_activity_utils.fetch_and_process_activities_by_dates(
            client, datetime(2026, 12, 15), datetime(2026, 12, 16), 1
        )

        assert result is None
        unlink.assert_not_called()
        assert _row_token(db) == stored
        (error,) = _messages(log, "error")
        assert "refused the stored token for user 1" in error
        assert "Keeping the link" in error
