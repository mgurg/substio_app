from datetime import UTC, date, datetime, time
from uuid import UUID, uuid4

from fastapi import HTTPException
from loguru import logger
from sqlalchemy import Sequence
from starlette.status import HTTP_400_BAD_REQUEST

from app.common.text_utils import is_offer_management_token, mailbox
from app.core.exceptions import NotFoundError
from app.database.models.enums import OfferStatus, SourceType
from app.database.models.models import Offer
from app.repositories.city_repo import CityRepo
from app.repositories.filters.offer_filters import OfferFilters
from app.repositories.legal_role_repo import LegalRoleRepo
from app.repositories.offer_repo import OfferRepo
from app.repositories.place_repo import PlaceRepo
from app.schemas.domain.offer import OfferAdd, OfferUpdate
from app.services.email_validation_service import EmailValidationService
from app.services.offers.offer_date_handler import OfferDateHandler
from app.services.offers.offer_location_mapper import OfferLocationMapper
from app.services.offers.offer_notification_service import OfferNotificationService
from app.services.offers.offer_role_mapper import OfferRoleMapper

# Resend free plan: 100 e-mails a day, shared with LB, which takes at most 80.
OFFER_EMAILS_PER_RECIPIENT_PER_DAY = 3
OFFER_EMAILS_PER_DAY = 20


class OfferService:
    def __init__(
        self,
        offer_repo: OfferRepo,
        place_repo: PlaceRepo,
        city_repo: CityRepo,
        legal_role_repo: LegalRoleRepo,
        email_validator: EmailValidationService,
        notification_service: OfferNotificationService,
    ) -> None:
        self.offer_repo = offer_repo
        self.place_repo = place_repo
        self.city_repo = city_repo
        self.legal_role_repo = legal_role_repo
        self.email_validator = email_validator
        self.notification_service = notification_service

    async def create_offer(self, offer_add: OfferAdd) -> bool:
        """Create an offer. Returns whether the management link was e-mailed to its author."""
        offer_uuid = str(uuid4())
        offer_data = offer_add.model_dump(exclude_unset=True)
        relations = self._extract_offer_relations(offer_data)

        offer_data.update(self._system_offer_fields(offer_data, offer_uuid))

        date_obj, hour_obj = OfferDateHandler.parse_date_hour(relations["date_str"], relations["hour_str"])
        self._apply_datetime_data(offer_data, date_obj, hour_obj)
        await self._apply_offer_location_data(
            offer_data, relations["facility_uuid"], relations["city_uuid"], relations["place_name"], relations["city_name"]
        )
        await OfferRoleMapper.apply_offer_roles(offer_data, self.legal_role_repo, relations["roles_uuids"], require_all=True)

        await self.offer_repo.create(**offer_data)

        # Notify via Slack
        await self.notification_service.notify_new_offer_slack(offer_add, offer_uuid)

        # Notify via Email if conditions met
        new_offer = await self.offer_repo.get_by_uuid(UUID(offer_uuid))
        if not self.email_validator.should_send_user_offer_creation_email(new_offer):
            return False
        if not await self._within_email_limits(new_offer):
            logger.warning(f"Skipping email sending for offer {offer_uuid}: daily limit reached")
            return False
        # Counted before sending, which takes a while: other requests must already see it
        await self.offer_repo.set_mailed(new_offer.id, True)
        sent = await self.notification_service.send_user_offer_created_email(new_offer)
        if not sent:
            await self.offer_repo.set_mailed(new_offer.id, False)
        return sent

    async def _within_email_limits(self, offer: Offer) -> bool:
        """The address is not confirmed, so do not let anybody flood somebody else's mailbox."""
        recipients = [mailbox(email) for email in await self.offer_repo.recipients_last_day() if email]
        return (
            len(recipients) < OFFER_EMAILS_PER_DAY
            and recipients.count(mailbox(offer.email or "")) < OFFER_EMAILS_PER_RECIPIENT_PER_DAY
        )

    async def update_offers(self, offer_uuid: UUID, offer_update: OfferUpdate) -> None:
        db_offer = await self.offer_repo.get_by_uuid(offer_uuid, ["legal_roles", "place", "city"])

        update_data = offer_update.model_dump(exclude_unset=True)
        # Ensure status is not set to None if it's passed as null in JSON
        if "status" in update_data and update_data["status"] is None:
            update_data.pop("status")

        # Extract special fields
        relations = self._extract_offer_relations(update_data)
        reactivated = update_data.get("status") == OfferStatus.ACTIVE and db_offer.status != OfferStatus.ACTIVE

        # Apply basic updates
        for field, value in update_data.items():
            setattr(db_offer, field, value)

        # Handle complex updates through helper methods
        self._update_datetime_fields(db_offer, relations, offer_update.model_fields_set, reactivated)
        await OfferRoleMapper.update_legal_roles(db_offer, self.legal_role_repo, relations["roles_uuids"])
        self._clear_previous_location(db_offer, relations)
        await self._update_facility(db_offer, relations["facility_uuid"], relations["place_name"])
        await self._update_city(db_offer, relations["city_uuid"], relations["city_name"])

        await self.offer_repo.update(db_offer.id, **update_data)

        return None

    def _update_datetime_fields(self, db_offer: Offer, relations: dict, given: set[str], reactivated: bool) -> None:
        """Set the given date and hour; valid_to moves only when they change, not with every edit."""
        date_obj, hour_obj = OfferDateHandler.parse_date_hour(relations["date_str"], relations["hour_str"])
        before = (db_offer.date, db_offer.hour)
        if "date" in given:
            db_offer.date = date_obj
        if "hour" in given:
            db_offer.hour = hour_obj

        changed = (db_offer.date, db_offer.hour) != before
        if changed or db_offer.valid_to is None or (reactivated and db_offer.date is None):
            db_offer.valid_to = OfferDateHandler.compute_valid_to(db_offer.date, db_offer.hour)

    def _clear_previous_location(self, db_offer: Offer, relations: dict) -> None:
        """An offer moved from a court to another place (or back) must not keep the previous one."""
        if relations["city_uuid"] is not None and relations["facility_uuid"] is None:
            if db_offer.place is not None:  # otherwise the name is of the other place, e.g. a notary's office
                db_offer.place_name = None
            db_offer.place = None
        elif relations["facility_uuid"] is not None and relations["city_uuid"] is None:
            db_offer.city = None
            db_offer.city_name = None

    async def _update_facility(self, db_offer: Offer, facility_uuid: UUID | None, place_name: str | None) -> None:
        """Update facility/place if provided"""
        if facility_uuid is not None:
            place = await self.place_repo.get_by_uuid(facility_uuid)
            OfferLocationMapper.assign_place_to_offer(db_offer, place, place_name)
        elif place_name is not None:
            db_offer.place_name = place_name

    async def _update_city(self, db_offer: Offer, city_uuid: UUID | None, city_name: str | None) -> None:
        """Update city if provided"""
        if city_uuid is not None:
            city = await self.city_repo.get_by_uuid(city_uuid)
            OfferLocationMapper.assign_city_to_offer(db_offer, city, city_name)
        elif city_name is not None:
            db_offer.city_name = city_name

    async def list_map_offers(self, offset: int, limit: int, sort_column: str, sort_order: str, filters: OfferFilters):
        return await self._get_paginated_offers(offset, limit, sort_column, sort_order, filters, ["place", "city"])

    async def list_raw_offers(
        self, offset: int, limit: int, sort_column: str, sort_order: str, filters: OfferFilters
    ) -> tuple[Sequence[Offer], int]:
        filters.load_relations = ["legal_roles", "place", "city"]
        filters.search_fields = ["offer_uid", "raw_data", "author"]
        if sort_column == "name":
            sort_column = "author"

        return await self._get_paginated_offers(offset, limit, sort_column, sort_order, filters, ["legal_roles", "place", "city"])

    async def list_offers(
        self, offset: int, limit: int, sort_column: str, sort_order: str, filters: OfferFilters
    ) -> tuple[Sequence[Offer], int]:
        filters.load_relations = ["legal_roles", "place", "city"]
        return await self._get_paginated_offers(offset, limit, sort_column, sort_order, filters, ["legal_roles", "place", "city"])

    async def _get_paginated_offers(
        self, offset: int, limit: int, sort_column: str, sort_order: str, filters: OfferFilters, load_relations: list[str]
    ) -> tuple[Sequence[Offer], int]:
        return await self.offer_repo.get_offers(
            offset, limit, sort_column, sort_order, filters, load_relations
        )

    async def get_similar_offers(self, offer_uuid: UUID) -> Sequence[Offer]:
        db_offer = await self.offer_repo.get_by_uuid(offer_uuid, ["legal_roles", "place", "city"])
        if not db_offer.email:
            return []

        db_offers = await self.offer_repo.get_by_email(db_offer.email)

        return db_offers

    async def get_offer_email(self, offer_uuid: UUID) -> str:
        db_offer = await self.offer_repo.get_by_uuid(offer_uuid)
        if not db_offer.email or db_offer.status != OfferStatus.ACTIVE:
            logger.warning(f"No email found for offer with UUID: {offer_uuid}")
            raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail="No email found")
        return db_offer.email

    async def get_public_offer(self, offer_uuid: UUID) -> Offer:
        """An offer for visitors: a withdrawn or rejected one looks like a missing one."""
        db_offer = await self.get_offer_by_id(offer_uuid)
        if db_offer.status != OfferStatus.ACTIVE:
            raise NotFoundError("Offer", str(offer_uuid))
        return db_offer

    async def get_offer_by_id(self, offer_uuid: UUID) -> Offer:
        return await self.offer_repo.get_by_uuid(offer_uuid, ["legal_roles", "place", "city"])

    async def get_managed_offer(self, offer_uuid: UUID, token: str) -> Offer:
        """The offer for its author, who has the token from the e-mail. A wrong token looks like a missing offer."""
        db_offer = await self.offer_repo.get_by_uuid(offer_uuid, ["legal_roles", "place", "city"])
        if db_offer.created_at is None or not is_offer_management_token(token, str(db_offer.uuid), db_offer.created_at):
            raise NotFoundError("Offer", str(offer_uuid))
        return db_offer

    async def cancel_managed_offer(self, offer_uuid: UUID, token: str) -> None:
        db_offer = await self.get_managed_offer(offer_uuid, token)
        if db_offer.status not in {OfferStatus.REJECTED, OfferStatus.SPAM}:
            await self.offer_repo.update(db_offer.id, status=OfferStatus.REJECTED)

    async def get_legal_roles(self):
        return await self.legal_role_repo.get_all()

    async def offers_count(self):
        return await self.offer_repo.get_offers_count()

    def _extract_offer_relations(self, offer_data: dict) -> dict:
        return {
            "facility_uuid": offer_data.pop("facility_uuid", None),
            "city_uuid": offer_data.pop("city_uuid", None),
            "place_name": offer_data.pop("place_name", None),
            "city_name": offer_data.pop("city_name", None),
            "roles_uuids": offer_data.pop("roles", None),
            "date_str": offer_data.pop("date", None),
            "hour_str": offer_data.pop("hour", None),
        }

    def _system_offer_fields(self, offer_data: dict, offer_uuid: str) -> dict:
        return {
            "uuid": offer_uuid,
            "offer_uid": str(uuid4()),
            "author_uid": None,
            "raw_data": None,
            "added_at": datetime.now(UTC),
            "status": offer_data.get("status") if offer_data.get("status") is not None else OfferStatus.ACTIVE,
            "source": offer_data.get("source") if offer_data.get("source") is not None else SourceType.USER,
        }

    def _apply_datetime_data(self, offer_data: dict, date_obj: date | None, hour_obj: time | None) -> None:
        if date_obj:
            offer_data["date"] = date_obj
        if hour_obj:
            offer_data["hour"] = hour_obj
        offer_data["valid_to"] = OfferDateHandler.compute_valid_to(date_obj, hour_obj)

    async def _apply_offer_location_data(
        self, offer_data: dict, facility_uuid: UUID | None, city_uuid: UUID | None, place_name: str | None, city_name: str | None
    ) -> None:
        if facility_uuid:
            place = await self.place_repo.get_by_uuid(facility_uuid)
            OfferLocationMapper.assign_place_to_data(offer_data, place, place_name)
        elif place_name:
            offer_data["place_name"] = place_name

        if city_uuid:
            city = await self.city_repo.get_by_uuid(city_uuid)
            OfferLocationMapper.assign_city_to_data(offer_data, city, city_name)
        elif city_name:
            offer_data["city_name"] = city_name
