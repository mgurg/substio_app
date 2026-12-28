from datetime import UTC, date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.services.offers.offer_date_handler import OfferDateHandler


def test_should_successfully_parse_valid_date():
    # When
    result = OfferDateHandler.parse_date("2024-03-14")

    # Then
    assert result == date(2024, 3, 14)


def test_should_fail_to_parse_invalid_date_format():
    # When & Then
    with pytest.raises(HTTPException) as excinfo:
        OfferDateHandler.parse_date("14-03-2024")
    assert excinfo.value.status_code == 400
    assert "Invalid date format" in excinfo.value.detail


def test_should_successfully_parse_valid_hour():
    # When
    result = OfferDateHandler.parse_hour("15:30")

    # Then
    assert result == time(15, 30)


def test_should_fail_to_parse_invalid_hour_format():
    # When & Then
    with pytest.raises(HTTPException) as excinfo:
        OfferDateHandler.parse_hour("3:30 PM")
    assert excinfo.value.status_code == 400
    assert "Invalid hour format" in excinfo.value.detail


def test_should_compute_valid_to_with_date_and_hour():
    # Given
    date_obj = date(2024, 3, 14)
    hour_obj = time(15, 30)

    # Warsaw is UTC+1 in March 14th (before DST change which is usually last Sunday of March)
    # 15:30 Warsaw should be 14:30 UTC
    expected_utc = datetime(2024, 3, 14, 14, 30, tzinfo=UTC)

    # When
    result = OfferDateHandler.compute_valid_to(date_obj, hour_obj)

    # Then
    assert result == expected_utc


def test_should_compute_valid_to_with_date_and_hour_in_dst():
    # Given
    # July is DST in Warsaw (UTC+2)
    date_obj = date(2024, 7, 14)
    hour_obj = time(15, 30)

    # 15:30 Warsaw should be 13:30 UTC
    expected_utc = datetime(2024, 7, 14, 13, 30, tzinfo=UTC)

    # When
    result = OfferDateHandler.compute_valid_to(date_obj, hour_obj)

    # Then
    assert result == expected_utc


def test_should_be_valid_until_end_of_day_without_hour():
    result = OfferDateHandler.compute_valid_to(date(2027, 3, 1), None)

    assert result == datetime(2027, 3, 1, 22, 59, tzinfo=UTC)


def test_should_return_default_when_computing_valid_to_with_none():
    # When
    result = OfferDateHandler.compute_valid_to(None, None)

    # Then
    # Default is approx now + 7 days
    now = datetime.now(UTC)
    expected_min = now + timedelta(days=6, hours=23)
    expected_max = now + timedelta(days=7, hours=1)

    assert expected_min < result < expected_max
    assert result.tzinfo == UTC


def test_should_parse_date_and_hour_when_both_provided():
    # When
    d, h = OfferDateHandler.parse_date_hour("2024-03-14", "15:30")

    # Then
    assert d == date(2024, 3, 14)
    assert h == time(15, 30)


def test_should_return_none_when_parsing_null_date_and_hour():
    # When
    d, h = OfferDateHandler.parse_date_hour(None, None)

    # Then
    assert d is None
    assert h is None
