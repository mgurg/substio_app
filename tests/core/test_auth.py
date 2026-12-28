from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.auth import check_token, is_admin, require_admin


class Creds:
    def __init__(self, token):
        self.credentials = token


def test_should_fail_when_check_token_missing():
    # When & Then
    with pytest.raises(HTTPException) as ei:
        check_token(Creds(None))
    assert ei.value.status_code == 401
    assert "Missing auth token" in ei.value.detail


def test_should_fail_when_check_token_incorrect_length():
    # When & Then
    with pytest.raises(HTTPException) as ei:
        check_token(Creds("short"))
    assert ei.value.status_code == 401
    assert "Incorrect auth token" in ei.value.detail


def test_should_pass_when_check_token_ok():
    # Given
    token = "x" * 31

    # Then
    assert check_token(Creds(token)) is True


@pytest.mark.parametrize(
    "configured, given, expected",
    [("key", "key", True), ("key", "other", False), ("key", None, False), (None, "key", False), ("", "", False)],
)
def test_should_recognise_admin_only_by_configured_key(monkeypatch, configured, given, expected):
    monkeypatch.setattr("app.core.auth.get_settings", lambda: SimpleNamespace(APP_ADMIN_KEY=configured))
    assert is_admin(given) is expected


def test_should_refuse_visitors_on_admin_routes():
    with pytest.raises(HTTPException) as ei:
        require_admin(False)
    assert ei.value.status_code == 403
