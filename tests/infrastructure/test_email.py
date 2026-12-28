import json

import httpx
import pytest

from app.infrastructure.notifications.email.factory import get_email_notifier
from app.infrastructure.notifications.email.resend_notifier import RESEND_URL, ResendNotifier


class DummySettings:
    API_KEY_RESEND = "re_key"
    APP_ADMIN_MAIL = "admin@example.com"
    APP_DOMAIN = "example.com"
    APP_URL = "http://app.example"


@pytest.fixture
def requests():
    return []


@pytest.fixture
def make_notifier(monkeypatch, requests):
    """Build a notifier whose requests are kept in `requests` and answered with `status`."""
    monkeypatch.setattr(ResendNotifier, "settings", DummySettings)

    def make(status=200, draw=2):
        def handle(request):
            requests.append(request)
            if status is None:
                raise httpx.ConnectError("no route for user@example.com")
            return httpx.Response(status, json={"message": "about user@example.com"})

        monkeypatch.setattr(ResendNotifier, "randint", staticmethod(lambda *args: draw))
        return ResendNotifier(transport=httpx.MockTransport(handle))

    return make


@pytest.mark.asyncio
async def test_should_send_management_link_when_offer_created(make_notifier, requests):
    # Given
    notifier = make_notifier()

    # When
    ok = await notifier.send_user_offer_created_email(
        "user@example.com", "User", offer_uuid="uuid-123", offer_text="text", token="a&b"
    )

    # Then
    [request] = requests
    email = json.loads(request.content)
    assert ok is True
    assert str(request.url) == RESEND_URL
    assert request.headers["authorization"] == "Bearer re_key"
    assert email["from"] == "example.com <admin@example.com>"
    assert email["to"] == ["user@example.com"]
    assert email["subject"] == "Twoje ogłoszenie zostało dodane"
    assert "http://app.example/substytucje-procesowe/manage-uuid-123?token=a&b" in email["text"]
    assert 'href="http://app.example/substytucje-procesowe/manage-uuid-123?token=a&amp;b"' in email["html"]
    assert "bcc" not in email


@pytest.mark.asyncio
async def test_should_send_review_link_when_offer_imported(make_notifier, requests):
    # Given
    notifier = make_notifier()

    # When
    ok = await notifier.send_offer_imported_email("user@example.com", "User", offer_uuid="uuid-123")

    # Then
    email = json.loads(requests[0].content)
    assert ok is True
    assert email["subject"].startswith("Substytucja")
    assert "http://app.example/substytucje-procesowe/review-uuid-123" in email["text"]


@pytest.mark.asyncio
async def test_should_add_admin_bcc_when_drawn(make_notifier, requests):
    # Given
    notifier = make_notifier(draw=1)

    # When
    await notifier.send_offer_imported_email("user@example.com", "User", offer_uuid="uuid-123")

    # Then
    assert json.loads(requests[0].content)["bcc"] == ["admin@example.com"]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [None, 401, 429, 500])
async def test_should_return_false_without_logging_recipient_when_sending_fails(make_notifier, status):
    # Given
    from loguru import logger
    messages = []
    sink = logger.add(messages.append)
    notifier = make_notifier(status=status)

    # When
    ok = await notifier.send_offer_imported_email("user@example.com", "User", offer_uuid="uuid-123")
    logger.remove(sink)

    # Then
    assert ok is False
    assert any("Failed to send email" in m for m in messages)
    assert not any("user@example.com" in m for m in messages)


def test_should_return_cached_instance_from_email_factory():
    # When
    n1 = get_email_notifier()
    n2 = get_email_notifier()

    # Then
    assert n1 is n2
