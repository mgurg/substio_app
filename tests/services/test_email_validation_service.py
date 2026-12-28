from unittest.mock import MagicMock

import pytest

from app.database.models.enums import OfferStatus, SourceType
from app.database.models.models import Offer


@pytest.fixture
def email_validator(monkeypatch):
    from app.services.email_validation_service import EmailValidationService
    return EmailValidationService()


@pytest.fixture
def prod_settings(email_validator, monkeypatch):
    monkeypatch.setattr(
        email_validator,
        "settings",
        MagicMock(APP_ENV="PROD"),
        raising=True,
    )


@pytest.mark.parametrize("email, status, source, expected", [
    ("test@example.com", OfferStatus.ACTIVE, SourceType.USER, True),
    ("test@example.com", OfferStatus.ACTIVE, SourceType.BOT, False),
    ("test@example.com", OfferStatus.NEW, SourceType.USER, False),
])
def test_should_send_user_offer_creation_email_parametrized(email_validator, prod_settings, email, status, source, expected):
    # Given
    offer = MagicMock(spec=Offer, email=email, status=status, source=source, uuid="test-uuid")

    # When
    result = email_validator.should_send_user_offer_creation_email(
        offer=offer
    )

    # Then
    assert result is expected


def test_should_send_user_offer_creation_email_requires_prod(email_validator, monkeypatch):
    # Given
    monkeypatch.setattr(
        email_validator,
        "settings",
        MagicMock(APP_ENV="DEV"),
        raising=True,
    )
    offer = MagicMock(spec=Offer, email="test@example.com", status=OfferStatus.ACTIVE, source=SourceType.USER, uuid="test-uuid")

    # When
    result = email_validator.should_send_user_offer_creation_email(
        offer=offer
    )

    # Then
    assert result is False
