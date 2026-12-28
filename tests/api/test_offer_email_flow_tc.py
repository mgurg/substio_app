from unittest.mock import AsyncMock
from uuid import uuid4

import psycopg
import pytest

from app.core.config import get_settings
from app.core.dependencies import get_email_notifier
from app.infrastructure.notifications.email.email_notifier_base import EmailNotifierBase
from tests.utils.test_helpers import make_offer_create_payload, setup_test_city


@pytest.fixture
def mock_email_notifier(client):
    mock = AsyncMock(spec=EmailNotifierBase)
    # Mock send methods to return True (success)
    mock.send_user_offer_created_email.return_value = True

    client.app.dependency_overrides[get_email_notifier] = lambda: mock
    try:
        yield mock
    finally:
        client.app.dependency_overrides.pop(get_email_notifier, None)


@pytest.fixture
def prod_env(client, monkeypatch):
    settings = get_settings()
    # We monkeypatch the settings instance which is a singleton and used by services
    monkeypatch.setattr(settings, "APP_ENV", "PROD")
    # Offers of the other tests count towards the limit of the whole service
    monkeypatch.setattr("app.services.offer_service.OFFER_EMAILS_PER_DAY", 10_000)

    # We also need to ensure that the EmailValidationService uses the patched settings.
    # Since our get_email_validator dependency now calls get_settings(), it should
    # pick up the patched singleton.

    yield settings


@pytest.mark.integration
def test_should_trigger_email_on_user_offer_creation_in_prod(client, mock_email_notifier, prod_env):
    """
    Test that creating an offer with source=USER triggers an email notification when in PROD.
    """
    # Given
    city_uuid = setup_test_city(client, "EmailProdCity")
    description = f"test-email-flow-{uuid4().hex[:8]}"
    email = "user@example.com"
    payload = make_offer_create_payload(description, email=email)
    payload["city_uuid"] = city_uuid
    payload["source"] = "user"
    payload.update({"date_str": "2026-12-01", "hour_str": "12:00", "roles_uuids": []})

    # When
    response = client.post("/offers", json=payload)

    # Then
    assert response.status_code == 201
    assert mock_email_notifier.send_user_offer_created_email.called
    args, kwargs = mock_email_notifier.send_user_offer_created_email.call_args
    assert kwargs["recipient_email"] == email
    assert kwargs["offer_text"] == description
    assert "token" in kwargs
    assert len(kwargs["token"]) > 0


@pytest.mark.integration
def test_should_not_trigger_email_on_user_offer_creation_in_dev(client, mock_email_notifier):
    """
    Test that creating an offer with source=USER does NOT trigger an email notification when in DEV.
    """
    # Given
    # By default APP_ENV is DEV in tests (set in conftest.py)
    settings = get_settings()
    assert settings.APP_ENV == "DEV"

    city_uuid = setup_test_city(client, "EmailDevCity")
    description = f"test-no-email-dev-{uuid4().hex[:8]}"
    email = "user@example.com"
    payload = make_offer_create_payload(description, email=email)
    payload["city_uuid"] = city_uuid
    payload["source"] = "user"
    payload.update({"date_str": "2026-12-01", "hour_str": "12:00", "roles_uuids": []})

    # When
    response = client.post("/offers", json=payload)

    # Then
    assert response.status_code == 201
    assert not mock_email_notifier.send_user_offer_created_email.called


@pytest.mark.integration
def test_should_never_send_email_for_offer_added_by_admin(client, admin, mock_email_notifier, prod_env):
    """
    An offer added in the admin panel on somebody's behalf sends no e-mail: not when added, edited or restored.
    """
    # Given
    description = f"on-behalf-{uuid4().hex[:8]}"
    payload = make_offer_create_payload(description, email="somebody@example.com")
    payload |= {"city_uuid": setup_test_city(client, "BehalfCity"), "source": "bot"}

    # When
    created = admin.post("/offers", json=payload)
    offer_uuid = client.get("/offers", params={"search": description}).json()["data"][0]["uuid"]
    for change in ({"description": "edited"}, {"status": "rejected"}, {"status": "active", "submit_email": True}):
        assert admin.patch(f"/offers/{offer_uuid}", json=change).status_code == 204

    # Then
    assert created.json() == {"email_sent": False}
    assert mock_email_notifier.mock_calls == []


@pytest.mark.integration
def test_should_manage_offer_only_with_token_from_email(client, mock_email_notifier, prod_env):
    # Given
    payload = make_offer_create_payload(f"manage-{uuid4().hex[:8]}", email=f"{uuid4().hex}@example.com")
    payload["city_uuid"] = setup_test_city(client, "ManageCity")
    assert client.post("/offers", json=payload).json() == {"email_sent": True}
    sent = mock_email_notifier.send_user_offer_created_email.call_args.kwargs
    url, token = f"/offers/{sent['offer_uuid']}", {"X-Offer-Token": sent["token"]}

    # When & Then
    assert client.get(f"{url}/manage").status_code == 422
    assert client.get(f"{url}/manage", headers={"X-Offer-Token": "0" * 64}).status_code == 404
    assert client.post(f"{url}/cancel", headers={"X-Offer-Token": "0" * 64}).status_code == 404
    assert client.get(f"{url}/manage", headers=token).json()["status"] == "active"

    assert client.post(f"{url}/cancel", headers=token).status_code == 204
    assert client.post(f"{url}/cancel", headers=token).status_code == 204
    assert client.get(f"{url}/manage", headers=token).json()["status"] == "rejected"
    assert client.get("/offers", params={"search": payload["description"]}).json()["count"] == 0


def _sent_so_far() -> int:
    s = get_settings()
    with psycopg.connect(host=s.DB_HOST, port=s.DB_PORT, user=s.DB_USERNAME, password=s.DB_PASSWORD, dbname=s.DB_DATABASE) as conn:
        return conn.execute("select count(*) from offers where mailed_at is not null").fetchone()[0]


def _add_offers(client, emails):
    city_uuid = setup_test_city(client, "LimitCity")
    responses = [client.post("/offers", json=make_offer_create_payload("limit", email) | {"city_uuid": city_uuid}) for email in emails]
    assert {r.status_code for r in responses} == {201}
    return [r.json()["email_sent"] for r in responses]


@pytest.mark.integration
def test_should_limit_emails_to_one_mailbox_but_keep_offers(client, mock_email_notifier, prod_env):
    name = uuid4().hex

    sent = _add_offers(client, [f"{name}@example.com", f"{name}+1@example.com", f"{name.upper()}@example.com", f"{name}+2@example.com"])

    assert sent == [True, True, True, False]


@pytest.mark.integration
def test_should_limit_emails_of_the_whole_service_by_sent_ones(client, mock_email_notifier, prod_env, monkeypatch):
    # Given
    assert _add_offers(client, [f"{uuid4().hex}@example.com"]) == [True]
    recipients = _sent_so_far()

    # When: offers without an address and messages that failed are not counted
    mock_email_notifier.send_user_offer_created_email.return_value = False
    assert _add_offers(client, [None, None, f"{uuid4().hex}@example.com"]) == [False] * 3

    # Then
    assert _sent_so_far() == recipients
    monkeypatch.setattr("app.services.offer_service.OFFER_EMAILS_PER_DAY", recipients)
    mock_email_notifier.send_user_offer_created_email.return_value = True
    assert _add_offers(client, [f"{uuid4().hex}@example.com"]) == [False]
