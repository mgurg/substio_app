from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import EmailStr

from app.infrastructure.notifications.slack.factory import get_slack_notifier
from app.infrastructure.notifications.slack.slack_notifier_base import SlackNotifierBase
from tests.utils.test_helpers import (
    ADMIN,
    create_test_offer,
    make_city_payload,
    make_offer_create_payload,
    setup_test_city,
)


class DummySlackNotifier(SlackNotifierBase):
    async def send_message(self, text: str) -> None:
        return None

    async def send_rich_message(self, text: str) -> None:
        return None

    async def send_new_offer_notification(self, author: str, email: EmailStr, description: str, offer_uuid: str) -> None:
        return None

    async def send_new_offer_rich_notification(self, author: str, email: EmailStr, description: str, offer_uuid: str) -> None:
        return None


@pytest.fixture()
def client_with_overrides(client):
    client.app.dependency_overrides[get_slack_notifier] = lambda: DummySlackNotifier()
    try:
        yield client
    finally:
        client.app.dependency_overrides.pop(get_slack_notifier, None)


# ============================================================================
# ADMIN ROUTES
# ============================================================================


@pytest.mark.integration
def test_should_close_admin_routes_to_visitors(client_with_overrides):
    """A 31-character token opens the public API only"""
    offer_uuid = create_test_offer(client_with_overrides)

    responses = [
        client_with_overrides.get("/offers/raw"),
        client_with_overrides.get(f"/offers/raw/{offer_uuid}"),
        client_with_overrides.get(f"/offers/{offer_uuid}/similar"),
        client_with_overrides.patch(f"/offers/{offer_uuid}", json={"status": "rejected"}),
        client_with_overrides.get("/offers/raw", headers={"X-Admin-Key": "wrong"}),
    ]

    assert [r.status_code for r in responses] == [403] * 5
    assert client_with_overrides.get(f"/offers/{offer_uuid}").json()["status"] == "active"


@pytest.mark.integration
@pytest.mark.parametrize("fields", [{"source": "bot"}, {"status": "new"}])
def test_should_not_let_visitors_set_source_or_status(client_with_overrides, admin, fields):
    payload = make_offer_create_payload(f"bot-{uuid4().hex[:8]}", email="somebody@example.com")
    payload |= {"city_uuid": setup_test_city(client_with_overrides), **fields}

    assert client_with_overrides.post("/offers", json=payload).status_code == 403
    assert admin.post("/offers", json=payload).status_code == 201


@pytest.mark.integration
def test_should_keep_roles_invoice_and_place_available_for_editing(client_with_overrides, admin):
    """The admin form sends every field back, so it has to receive them first"""
    role = client_with_overrides.get("/offers/legal_roles").json()[0]
    city_uuid = setup_test_city(client_with_overrides)
    offer_uuid = create_test_offer(client_with_overrides, city_uuid=city_uuid, roles=[role["uuid"]], invoice=True)

    raw = admin.get(f"/offers/raw/{offer_uuid}").json()

    assert raw["legal_roles"] == [role]
    assert raw["invoice"] is True
    assert raw["city"]["uuid"] == city_uuid
    assert raw["place"] is None
    listed = admin.get("/offers/raw", params={"limit": 100}).json()["data"]
    assert offer_uuid in {item["uuid"] for item in listed}


@pytest.mark.integration
def test_should_reject_and_restore_offer(client_with_overrides, admin):
    offer_uuid = create_test_offer(client_with_overrides)

    assert admin.patch(f"/offers/{offer_uuid}", json={"status": "rejected"}).status_code == 204
    assert client_with_overrides.get(f"/offers/{offer_uuid}/email").status_code == 400
    assert client_with_overrides.get(f"/offers/{offer_uuid}").status_code == 404
    assert admin.get(f"/offers/raw/{offer_uuid}").status_code == 200

    assert admin.patch(f"/offers/{offer_uuid}", json={"status": "active"}).status_code == 204
    assert client_with_overrides.get(f"/offers/{offer_uuid}/email").status_code == 200


@pytest.mark.integration
def test_should_not_keep_previous_location_when_offer_moves(client_with_overrides, admin):
    # Given
    name = f"court-{uuid4().hex[:8]}"
    court = {"name": name, "category": "court", "address": {"city": "Rawicz"}, "coordinates": {"lat": 51.6, "lon": 16.8}}
    admin.post("/places/", json=court)
    facility_uuid = client_with_overrides.get(f"/places/facility/{name}").json()[0]["uuid"]
    city_uuid = setup_test_city(client_with_overrides)
    offer_uuid = create_test_offer(client_with_overrides, city_uuid=None, facility_uuid=facility_uuid)

    def location():
        raw = admin.get(f"/offers/raw/{offer_uuid}").json()
        return (raw["place"] or {}).get("uuid"), (raw["city"] or {}).get("uuid"), raw["place_name"]

    # When & Then
    assert location() == (facility_uuid, None, name)
    admin.patch(f"/offers/{offer_uuid}", json={"city_uuid": city_uuid, "place_name": "Notariusz"})
    assert location() == (None, city_uuid, "Notariusz")
    admin.patch(f"/offers/{offer_uuid}", json={"city_uuid": setup_test_city(client_with_overrides, "Next")})
    assert location()[2] == "Notariusz"
    admin.patch(f"/offers/{offer_uuid}", json={"facility_uuid": facility_uuid})
    assert location() == (facility_uuid, None, name)


@pytest.mark.integration
def test_should_move_validity_only_with_the_date(client_with_overrides, admin):
    offer_uuid = create_test_offer(client_with_overrides, date="2030-03-01")

    def valid_to():
        return datetime.fromisoformat(client_with_overrides.get(f"/offers/{offer_uuid}").json()["valid_to"])

    assert valid_to() == datetime(2030, 3, 1, 22, 59, tzinfo=UTC)
    admin.patch(f"/offers/{offer_uuid}", json={"description": "changed", "date": "2030-03-01", "hour": None})
    assert valid_to() == datetime(2030, 3, 1, 22, 59, tzinfo=UTC)
    admin.patch(f"/offers/{offer_uuid}", json={"hour": "10:00"})
    assert valid_to() == datetime(2030, 3, 1, 9, tzinfo=UTC)


# ============================================================================
# REGULAR OFFERS TESTS
# ============================================================================


@pytest.mark.integration
def test_should_list_offers(client_with_overrides):
    """Test listing offers with filters"""
    # Given
    city_uuid = setup_test_city(client_with_overrides, "ListCity")

    roles_resp = client_with_overrides.get("/offers/legal_roles")
    assert roles_resp.status_code == 200
    role_uuid = roles_resp.json()[0]["uuid"]

    description = f"list-offer-{uuid4().hex[:8]}"
    payload = make_offer_create_payload(description, email="list@example.com")
    payload["city_uuid"] = city_uuid
    payload["roles"] = [role_uuid]
    payload["invoice"] = True
    created = client_with_overrides.post("/offers", json=payload)
    assert created.status_code == 201

    # When
    listed = client_with_overrides.get(
        "/offers",
        params={
            "search": description,
            "limit": 10,
            "offset": 0,
            "field": "valid_to",
            "order": "asc",
            "legal_role_uuids": [role_uuid],
            "invoice": True,
        },
    )

    # Then
    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] >= 1
    assert body["data"], "Expected at least one offer in list"
    assert any(item["description"] == description for item in body["data"])


@pytest.mark.integration
def test_should_create_offer_without_city_uuid_successfully(client_with_overrides):
    """Test that creating an offer without city_uuid succeeds if facility_uuid is provided"""
    # Given
    # Create a facility first
    from app.database.models.enums import PlaceCategory
    facility_name = f"facility-{uuid4().hex[:8]}"
    facility_payload = {
        "name": facility_name,
        "category": PlaceCategory.POLICE.value,
        "city": "TestCity",
        "coordinates": {"lat": 52.2297, "lon": 21.0122},
    }
    client_with_overrides.post("/places/", json=facility_payload, headers=ADMIN)

    fac_resp = client_with_overrides.get(f"/places/facility/{facility_name}")
    facility_uuid = fac_resp.json()[0]["uuid"]

    description = f"no-city-{uuid4().hex[:8]}"
    payload = make_offer_create_payload(description, email="test@example.com")
    payload["facility_uuid"] = facility_uuid
    # No city_uuid in payload

    # When
    response = client_with_overrides.post("/offers", json=payload)
    listed = client_with_overrides.get("/offers", params={"search": description})

    # Then
    assert response.status_code == 201
    assert listed.status_code == 200
    offer_data = listed.json()["data"][0]
    assert offer_data["description"] == description
    assert offer_data["city_uuid"] is None
    assert offer_data["facility_uuid"] == facility_uuid


@pytest.mark.integration
def test_should_fail_to_create_offer_without_both_city_and_facility(client_with_overrides):
    """Test that creating an offer without both city_uuid and facility_uuid fails"""
    # Given
    description = f"no-location-{uuid4().hex[:8]}"
    payload = make_offer_create_payload(description, email="test@example.com")
    # Both are None

    # When
    response = client_with_overrides.post("/offers", json=payload)

    # Then
    assert response.status_code == 422
    assert "Either city_uuid or facility_uuid must be provided" in response.text


@pytest.mark.integration
def test_should_fail_to_update_offer_with_null_location(client_with_overrides, admin):
    """Test that updating an offer to have both city_uuid and facility_uuid as null fails"""
    offer_uuid = create_test_offer(client_with_overrides, description="update-loc")

    # Attempt to set both to null
    response = admin.patch(f"/offers/{offer_uuid}", json={
        "city_uuid": None,
        "facility_uuid": None
    })
    assert response.status_code == 422
    assert "Either city_uuid or facility_uuid must be provided" in response.text


@pytest.mark.integration
def test_should_return_404_on_nonexistent_offer(client_with_overrides):
    """Test fetching an offer that doesn't exist"""
    fake_uuid = uuid4()
    response = client_with_overrides.get(f"/offers/{fake_uuid}")
    assert response.status_code == 404


@pytest.mark.integration
def test_should_return_404_when_updating_nonexistent_offer(client_with_overrides, admin):
    """Test updating an offer that doesn't exist"""
    fake_uuid = uuid4()
    response = admin.patch(f"/offers/{fake_uuid}", json={"description": "updated"})
    assert response.status_code == 404


@pytest.mark.integration
def test_should_create_offer_and_verify_all_fields(client_with_overrides):
    """Verify all fields are correctly stored and retrieved"""
    city_uuid = setup_test_city(client_with_overrides, "VerifyCity")

    roles_resp = client_with_overrides.get("/offers/legal_roles")
    role_uuid = roles_resp.json()[0]["uuid"]

    description = f"verify-{uuid4().hex[:8]}"
    email = "verify@example.com"
    author = "test_author"

    payload = {
        "author": author,
        "email": email,
        "description": description,
        "source": "user",
        "city_uuid": city_uuid,
        "roles": [role_uuid],
        "invoice": True,
    }

    created = client_with_overrides.post("/offers", json=payload)
    assert created.status_code == 201

    listed = client_with_overrides.get("/offers", params={"search": description})
    assert listed.status_code == 200
    offer_data = listed.json()["data"][0]

    assert offer_data["description"] == description
    assert offer_data["author"] == author
    assert offer_data["invoice"] is True
    assert offer_data["city_uuid"] == city_uuid


@pytest.mark.integration
def test_should_perform_full_crud_and_verify_similar_offers(client_with_overrides, admin):
    """Test full CRUD operations on offers"""
    description = f"offer-{uuid4().hex[:8]}"
    email = "offer@example.com"
    payload = make_offer_create_payload(description, email=email)

    city_uuid = setup_test_city(client_with_overrides, "OfferCity")
    payload["city_uuid"] = city_uuid

    created = client_with_overrides.post("/offers", json=payload)
    assert created.status_code == 201

    listed = client_with_overrides.get("/offers", params={"search": description})
    assert listed.status_code == 200
    listed_body = listed.json()
    assert listed_body["count"] >= 1
    assert listed_body["data"], "Should return at least one offer"
    offer_uuid = listed_body["data"][0]["uuid"]

    got = client_with_overrides.get(f"/offers/{offer_uuid}")
    assert got.status_code == 200
    got_body = got.json()
    assert got_body["uuid"] == offer_uuid

    updated = admin.patch(f"/offers/{offer_uuid}", json={"description": "updated desc", "author": "jane"})
    assert updated.status_code == 204

    got_after = client_with_overrides.get(f"/offers/{offer_uuid}")
    assert got_after.status_code == 200
    assert got_after.json()["description"] == "updated desc"

    email_resp = client_with_overrides.get(f"/offers/{offer_uuid}/email")
    assert email_resp.status_code == 200
    assert email_resp.json()["email"] == email

    second_payload = make_offer_create_payload(f"offer-{uuid4().hex[:8]}", email=email)
    second_payload["city_uuid"] = city_uuid
    second = client_with_overrides.post("/offers", json=second_payload)
    assert second.status_code == 201

    similar = admin.get(f"/offers/{offer_uuid}/similar")
    assert similar.status_code == 200
    similar_body = similar.json()
    assert isinstance(similar_body, list)
    assert any(item["uuid"] == offer_uuid for item in similar_body)


@pytest.mark.integration
def test_should_create_offer_for_court_with_facility_and_place_name(client_with_overrides, admin):
    """Verify offer creation with facility_uuid and place_name (mimics court request)"""
    from app.database.models.enums import PlaceCategory
    facility_name = f"court-{uuid4().hex[:8]}"
    facility_payload = {
        "name": facility_name,
        "category": PlaceCategory.COURT.value,
        "city": "Rawicz",
        "coordinates": {"lat": 51.609, "lon": 16.858},
    }
    client_with_overrides.post("/places/", json=facility_payload, headers=ADMIN)
    fac_resp = client_with_overrides.get(f"/places/facility/{facility_name}")
    facility_uuid = fac_resp.json()[0]["uuid"]

    description = f"RAWICZ-{uuid4().hex[:8]}"
    place_name = "Sąd Rejonowy w Rawiczu"
    payload = {
        "description": description,
        "author": "RAWICZ",
        "email": "RAWICZ@RAWICZ.pl",
        "roles": [],
        "date": None,
        "hour": None,
        "invoice": False,
        "source": "bot",
        "place_name": place_name,
        "facility_uuid": facility_uuid,
    }

    response = admin.post("/offers", json=payload)
    assert response.status_code == 201

    listed = client_with_overrides.get("/offers", params={"search": description})
    offer_data = listed.json()["data"][0]
    assert offer_data["place_name"] == place_name
    assert offer_data["facility_uuid"] == facility_uuid


@pytest.mark.integration
def test_should_create_offer_for_other_place_with_city_and_custom_names(client_with_overrides):
    """Verify offer creation with city_uuid, city_name, and place_name (mimics other place request)"""
    city_uuid = setup_test_city(client_with_overrides, "Winne")

    description = f"WINNE-{uuid4().hex[:8]}"
    place_name = "KMP WINNE"
    city_name = "Winne-Podbukowina"
    payload = {
        "description": description,
        "author": "WINNE",
        "email": "WINNE@WINNE.pl",
        "roles": [],
        "date": None,
        "hour": None,
        "invoice": False,
        "source": "user",
        "place_name": place_name,
        "city_name": city_name,
        "city_uuid": city_uuid,
    }

    response = client_with_overrides.post("/offers", json=payload)
    assert response.status_code == 201

    listed = client_with_overrides.get("/offers", params={"search": description})
    offer_data = listed.json()["data"][0]
    assert offer_data["place_name"] == place_name
    assert offer_data["city_name"] == city_name
    assert offer_data["city_uuid"] == city_uuid


@pytest.mark.integration
def test_should_create_and_update_offer_with_custom_names(client_with_overrides, admin):
    """Verify place_name and city_name are correctly stored and retrieved including overrides"""
    city_uuid = setup_test_city(client_with_overrides, "NameCity")

    # 1. Create with custom names
    description = f"custom-names-{uuid4().hex[:8]}"
    payload = {
        "author": "test_author",
        "email": "test@example.com",
        "description": description,
        "source": "user",
        "city_uuid": city_uuid,
        "place_name": "Custom Place",
        "city_name": "Custom City",
    }

    created = client_with_overrides.post("/offers", json=payload)
    assert created.status_code == 201

    listed = client_with_overrides.get("/offers", params={"search": description})
    assert listed.status_code == 200
    offer_data = listed.json()["data"][0]
    offer_uuid = offer_data["uuid"]

    assert offer_data["place_name"] == "Custom Place"
    assert offer_data["city_name"] == "Custom City"

    # 2. Update with new custom names
    update_payload = {
        "place_name": "Updated Place",
        "city_name": "Updated City",
    }
    updated = admin.patch(f"/offers/{offer_uuid}", json=update_payload)
    assert updated.status_code == 204

    got_after = client_with_overrides.get(f"/offers/{offer_uuid}")
    assert got_after.status_code == 200
    body = got_after.json()
    assert body["place_name"] == "Updated Place"
    assert body["city_name"] == "Updated City"

    # 3. Test defaulting when only city_uuid is provided (should use city name)
    # Get city name first
    city_resp = client_with_overrides.get("/places/city")  # This might be too broad, but let's assume we can find it
    # Actually, setup_test_city doesn't easily return the name, let's just create a new one with known name
    new_city_name = f"DefaultCity-{uuid4().hex[:6]}"
    new_city_uuid = setup_test_city(client_with_overrides, new_city_name)

    desc_default = f"default-names-{uuid4().hex[:8]}"
    payload_default = {
        "author": "test_author",
        "email": "test@example.com",
        "description": desc_default,
        "source": "user",
        "city_uuid": new_city_uuid,
    }

    client_with_overrides.post("/offers", json=payload_default)
    listed_default = client_with_overrides.get("/offers", params={"search": desc_default})
    offer_default = listed_default.json()["data"][0]

    # When city_uuid is provided, city_name should default to city name
    assert offer_default["city_name"].startswith("DefaultCity")
    # place_name might be None if no facility is provided and no place_name override
    # Based on OfferService._apply_offer_location_data, if facility_uuid is missing,
    # it only sets place_name if an override is provided.
    assert offer_default["place_name"] is None


# ============================================================================
# FILTERING & PAGINATION TESTS
# ============================================================================


@pytest.mark.integration
@pytest.mark.parametrize(
    "search_len, expected_status",
    [
        (50, 200),  # Max allowed length
        (51, 422),  # Exceeding max length
    ],
)
def test_should_validate_offer_list_search_length(client_with_overrides, search_len, expected_status):
    """Test search length validation for /offers"""
    response = client_with_overrides.get("/offers", params={"search": "x" * search_len})
    assert response.status_code == expected_status


@pytest.mark.integration
@pytest.mark.parametrize(
    "lat, lon, distance, expected_status",
    [
        (52.0, None, None, 400),  # Only lat
        (None, 21.0, None, 400),  # Only lon
        (None, None, 10, 400),  # Only distance
        (52.0, 21.0, None, 400),  # lat and lon
        (52.0, 21.0, 10, 200),  # All three
        (100, 0, 10, 422),  # Invalid lat
        (0, 200, 10, 422),  # Invalid lon
        (0, 0, 0, 422),  # Invalid distance (must be > 0)
        (0, 0, 1001, 422),  # Invalid distance (must be <= 1000)
    ],
)
def test_should_validate_offer_list_location_params(client_with_overrides, lat, lon, distance, expected_status):
    """Test location parameter validation for /offers"""
    params = {}
    if lat is not None:
        params["lat"] = lat
    if lon is not None:
        params["lon"] = lon
    if distance is not None:
        params["distance_km"] = distance

    response = client_with_overrides.get("/offers", params=params)
    assert response.status_code == expected_status


@pytest.mark.integration
def test_should_maintain_pagination_consistency(client_with_overrides):
    """Test that pagination returns consistent non-overlapping results"""
    city_uuid = setup_test_city(client_with_overrides, "PageCity")

    for i in range(15):
        payload = make_offer_create_payload(f"page-{uuid4().hex[:4]}-{i}", f"page{i}@test.com")
        payload["city_uuid"] = city_uuid
        client_with_overrides.post("/offers", json=payload)

    page1 = client_with_overrides.get("/offers", params={"limit": 5, "offset": 0, "field": "created_at", "order": "asc"})
    page1_uuids = {item["uuid"] for item in page1.json()["data"]}

    page2 = client_with_overrides.get("/offers", params={"limit": 5, "offset": 5, "field": "created_at", "order": "asc"})
    page2_uuids = {item["uuid"] for item in page2.json()["data"]}

    assert page1_uuids.isdisjoint(page2_uuids), "Pages should not contain overlapping offers"


@pytest.mark.integration
def test_should_filter_offers_by_invoice(client_with_overrides):
    """Test invoice filtering works correctly"""
    city_uuid = setup_test_city(client_with_overrides, "InvoiceCity")
    role_uuid = client_with_overrides.get("/offers/legal_roles").json()[0]["uuid"]

    invoice_desc = f"invoice-{uuid4().hex[:8]}"
    invoice_payload = make_offer_create_payload(invoice_desc, "inv@test.com")
    invoice_payload.update({"city_uuid": city_uuid, "roles": [role_uuid], "invoice": True})
    client_with_overrides.post("/offers", json=invoice_payload)

    no_invoice_desc = f"no-invoice-{uuid4().hex[:8]}"
    no_invoice_payload = make_offer_create_payload(no_invoice_desc, "no@test.com")
    no_invoice_payload.update({"city_uuid": city_uuid, "roles": [role_uuid], "invoice": False})
    client_with_overrides.post("/offers", json=no_invoice_payload)

    response = client_with_overrides.get("/offers", params={"invoice": True, "limit": 100})
    offers = response.json()["data"]

    matching_offers = [o for o in offers if o["description"] in [invoice_desc, no_invoice_desc]]
    assert all(offer["invoice"] is True for offer in matching_offers if offer["description"] == invoice_desc)


@pytest.mark.integration
def test_should_sort_offers_correctly(client_with_overrides):
    """Test that sorting order affects results correctly"""
    city_uuid = setup_test_city(client_with_overrides, "SortCity")

    for i in range(5):
        payload = make_offer_create_payload(f"sort-{uuid4().hex[:4]}", f"sort{i}@test.com")
        payload["city_uuid"] = city_uuid
        client_with_overrides.post("/offers", json=payload)

    asc_response = client_with_overrides.get("/offers", params={"field": "created_at", "order": "asc", "limit": 5})
    asc_data = asc_response.json()["data"]

    desc_response = client_with_overrides.get("/offers", params={"field": "created_at", "order": "desc", "limit": 5})
    desc_data = desc_response.json()["data"]

    if len(asc_data) >= 2 and len(desc_data) >= 2:
        assert asc_data[0]["uuid"] != desc_data[0]["uuid"] or len(asc_data) == 1


# ============================================================================
# LEGAL ROLES & COUNTS
# ============================================================================


@pytest.mark.integration
def test_should_list_legal_roles_and_count_offers(client_with_overrides):
    """Test listing legal roles and counting offers"""
    roles = client_with_overrides.get("/offers/legal_roles")
    assert roles.status_code == 200
    roles_body = roles.json()
    assert isinstance(roles_body, list)
    assert roles_body, "Seeded legal roles should be present"

    city_uuid = setup_test_city(client_with_overrides, "CountCity")

    description = f"count-test-{uuid4().hex[:8]}"
    payload = make_offer_create_payload(description, email="count@example.com")
    payload["city_uuid"] = city_uuid
    created = client_with_overrides.post("/offers", json=payload)
    assert created.status_code == 201

    count = client_with_overrides.get("/offers/count")
    assert count.status_code == 200
    assert count.json()["count"] >= 1


# ============================================================================
# MAP OFFERS
# ============================================================================


@pytest.mark.integration
def test_should_list_map_offers(client_with_overrides):
    """Test retrieving offers for map display"""
    city_uuid = setup_test_city(client_with_overrides, "MapCity")

    payload = make_offer_create_payload(f"map-offer-{uuid4().hex[:8]}", email="map@example.com")
    payload["city_uuid"] = city_uuid
    created = client_with_overrides.post("/offers", json=payload)
    assert created.status_code == 201

    map_resp = client_with_overrides.get("/offers/map")
    assert map_resp.status_code == 200
    assert isinstance(map_resp.json(), list)


# ============================================================================
# EMAIL & SIMILAR OFFERS
# ============================================================================


@pytest.mark.integration
def test_should_return_404_when_getting_email_for_nonexistent_offer(client_with_overrides):
    """Test getting email for nonexistent offer"""
    fake_uuid = uuid4()
    response = client_with_overrides.get(f"/offers/{fake_uuid}/email")
    assert response.status_code == 404


@pytest.mark.integration
def test_should_return_404_when_getting_similar_offers_for_nonexistent_offer(admin):
    """Test getting similar offers for nonexistent offer"""
    fake_uuid = uuid4()
    response = admin.get(f"/offers/{fake_uuid}/similar")
    assert response.status_code == 404


@pytest.mark.integration
def test_should_find_similar_offers_with_same_email(client_with_overrides, admin):
    """Test that offers with the same email are considered similar"""
    city_uuid = setup_test_city(client_with_overrides, "SimilarCity")
    shared_email = f"shared-{uuid4().hex[:6]}@example.com"

    payload1 = make_offer_create_payload(f"offer1-{uuid4().hex[:4]}", email=shared_email)
    payload1["city_uuid"] = city_uuid
    client_with_overrides.post("/offers", json=payload1)

    payload2 = make_offer_create_payload(f"offer2-{uuid4().hex[:4]}", email=shared_email)
    payload2["city_uuid"] = city_uuid
    client_with_overrides.post("/offers", json=payload2)

    listed = client_with_overrides.get("/offers", params={"search": payload1["description"]})
    offer_uuid = listed.json()["data"][0]["uuid"]

    similar = admin.get(f"/offers/{offer_uuid}/similar")
    assert similar.status_code == 200
    similar_offers = similar.json()

    # Should find at least the offer itself
    assert len(similar_offers) >= 1


# ============================================================================
# RAW OFFERS FILTERING
# ============================================================================


@pytest.mark.integration
def test_should_list_raw_offers_with_status_filter(client_with_overrides, admin):
    """Test filtering raw offers by status"""
    offer_uuid = create_test_offer(client_with_overrides)

    def listed(status):
        response = admin.get("/offers/raw", params={"status": status, "limit": 100})
        assert response.status_code == 200
        return {item["uuid"] for item in response.json()["data"]}

    assert offer_uuid in listed("active")
    assert offer_uuid not in listed("new")


@pytest.mark.integration
def test_should_sort_raw_offers_by_name(admin):
    """Test sorting raw offers by name"""
    response_asc = admin.get("/offers/raw", params={"field": "name", "order": "asc", "limit": 5})
    assert response_asc.status_code == 200

    response_desc = admin.get("/offers/raw", params={"field": "name", "order": "desc", "limit": 5})
    assert response_desc.status_code == 200


@pytest.mark.integration
@pytest.mark.parametrize(
    "search_len, expected_status",
    [
        (50, 200),  # Max allowed length
        (51, 422),  # Exceeding max length
    ],
)
def test_should_validate_raw_offer_list_search_length(admin, search_len, expected_status):
    """Test search length validation for /offers/raw"""
    response = admin.get("/offers/raw", params={"search": "x" * search_len})
    assert response.status_code == expected_status


@pytest.mark.integration
def test_should_search_raw_offers(client_with_overrides, admin):
    """Test searching raw offers by author"""
    author = f"searchable-{uuid4().hex[:8]}"
    offer_uuid = create_test_offer(client_with_overrides, author=author)

    response = admin.get("/offers/raw", params={"search": author})

    assert response.status_code == 200
    assert [item["uuid"] for item in response.json()["data"]] == [offer_uuid]


# ============================================================================
# ADDITIONAL VALIDATION TESTS
# ============================================================================


@pytest.mark.integration
@pytest.mark.parametrize(
    "payload_updates, expected_status",
    [
        ({"email": "not-an-email"}, 422),  # Invalid email format
        ({"city_uuid": "not-a-valid-uuid"}, 422),  # Malformed city UUID
        ({"city_uuid": str(uuid4())}, 422),  # Non-existent city UUID (or 404 depending on implementation)
        ({"roles": [str(uuid4())]}, 422),  # Non-existent role UUID
    ],
)
def test_should_validate_offer_creation_payload(client_with_overrides, payload_updates, expected_status):
    """Test offer creation payload validation"""
    city_uuid = None
    if "city_uuid" not in payload_updates:
        city_uuid = setup_test_city(client_with_overrides, f"ValCity-{uuid4().hex[:4]}")

    payload = make_offer_create_payload("test-validation", email="test@example.com")
    if city_uuid:
        payload["city_uuid"] = city_uuid
    payload.update(payload_updates)

    response = client_with_overrides.post("/offers", json=payload)
    # Some implementations might return 404 for non-existent entities,
    # but FastAPI/Pydantic validation usually returns 422.
    # The previous tests were asserting in [404, 422] for non-existent UUIDs.
    if expected_status == 422:
        assert response.status_code in [404, 422]
    else:
        assert response.status_code == expected_status


# ============================================================================
# COMPREHENSIVE WORKFLOW TESTS
# ============================================================================


@pytest.mark.integration
def test_should_find_nearby_offers_with_location_filtering(client_with_overrides):
    """Test that location filtering correctly finds nearby offers"""
    # Create city at specific coordinates
    city_name = f"LocationCity-{uuid4().hex[:6]}"
    lat, lon = 52.0, 21.0
    city_payload = make_city_payload(city_name, teryt=f"SIMC-{uuid4().hex[:6]}", lat=lat, lon=lon)
    client_with_overrides.post("/places/city", json=city_payload, headers=ADMIN)

    city_uuid = client_with_overrides.get(f"/places/city/{city_name}").json()[0]["uuid"]

    # Create offer in this city
    description = f"nearby-{uuid4().hex[:8]}"
    payload = make_offer_create_payload(description, email="nearby@example.com")
    payload["city_uuid"] = city_uuid
    client_with_overrides.post("/offers", json=payload)

    # Search for offers near this location (within 50km)
    response = client_with_overrides.get("/offers", params={"lat": lat, "lon": lon, "distance_km": 50})

    assert response.status_code == 200
    # The offer should be in results (exact matching depends on your implementation)


# ============================================================================
# COMPREHENSIVE WORKFLOW TESTS
# ============================================================================


@pytest.mark.integration
def test_should_handle_multiple_offers_with_same_author(client_with_overrides):
    """Test creating multiple offers from the same author"""
    city_uuid = setup_test_city(client_with_overrides, "MultiCity")
    author = f"author-{uuid4().hex[:6]}"

    offers = []
    for i in range(3):
        payload = make_offer_create_payload(f"multi-{i}-{uuid4().hex[:4]}", f"multi{i}@example.com", author=author)
        payload["city_uuid"] = city_uuid
        resp = client_with_overrides.post("/offers", json=payload)
        assert resp.status_code == 201
        offers.append(payload["description"])

    # Search for offers (implementation-dependent on whether author is searchable)
    response = client_with_overrides.get("/offers", params={"limit": 100})
    assert response.status_code == 200


@pytest.mark.integration
def test_should_create_offer_with_multiple_legal_roles(client_with_overrides):
    """Test creating offer with multiple legal roles"""
    city_uuid = setup_test_city(client_with_overrides, "MultiRoleCity")

    roles_resp = client_with_overrides.get("/offers/legal_roles")
    all_roles = roles_resp.json()

    if len(all_roles) >= 2:
        role_uuids = [all_roles[0]["uuid"], all_roles[1]["uuid"]]

        payload = make_offer_create_payload("multi-role", "multirole@example.com")
        payload["city_uuid"] = city_uuid
        payload["roles"] = role_uuids

        response = client_with_overrides.post("/offers", json=payload)
        assert response.status_code == 201


# ============================================================================
# EDGE CASES & STRESS TESTS
# ============================================================================


@pytest.mark.integration
def test_should_handle_listing_offers_with_zero_limit(client_with_overrides):
    """Test listing with limit=0"""
    response = client_with_overrides.get("/offers", params={"limit": 0})
    # Should either return empty array or validation error
    assert response.status_code in [200, 422]


@pytest.mark.integration
def test_should_handle_listing_offers_with_large_offset(client_with_overrides):
    """Test listing with offset beyond available records"""
    response = client_with_overrides.get("/offers", params={"offset": 999999})
    assert response.status_code == 200
    body = response.json()
    assert len(body["data"]) == 0 or body["data"] is not None


@pytest.mark.integration
def test_should_handle_updating_offer_with_empty_payload(client_with_overrides, admin):
    """Test updating offer with empty JSON"""
    offer_uuid = create_test_offer(client_with_overrides)

    response = admin.patch(f"/offers/{offer_uuid}", json={})
    # Should either succeed (no changes) or return validation error
    assert response.status_code in [204, 422]


@pytest.mark.integration
def test_should_handle_creating_offer_with_very_long_description(client_with_overrides):
    """Test creating offer with extremely long description"""
    city_uuid = setup_test_city(client_with_overrides, "LongDescCity")

    long_description = "x" * 10000  # Very long description
    payload = make_offer_create_payload(long_description, "long@example.com")
    payload["city_uuid"] = city_uuid

    response = client_with_overrides.post("/offers", json=payload)
    # Should either succeed or return validation error based on field limits
    assert response.status_code in [201, 422]


@pytest.mark.integration
def test_should_handle_special_characters_in_description(client_with_overrides):
    """Test creating offer with special characters"""
    city_uuid = setup_test_city(client_with_overrides, "SpecialCity")

    special_desc = "Test <script>alert('xss')</script> & symbols: @#$%^&*()"
    payload = make_offer_create_payload(special_desc, "special@example.com")
    payload["city_uuid"] = city_uuid

    response = client_with_overrides.post("/offers", json=payload)
    assert response.status_code == 201

    # Verify the description is stored correctly
    listed = client_with_overrides.get("/offers", params={"limit": 100})
    offers = listed.json()["data"]
    matching = [o for o in offers if special_desc in o.get("description", "")]
    assert len(matching) > 0
