from datetime import date as dt_date, datetime as dt_datetime, time as dt_time
from decimal import Decimal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, EmailStr, Field, model_validator

from app.database.models.enums import OfferStatus, SourceType
from app.schemas.domain.common import BaseResponse, Coordinates
from app.schemas.domain.place import CityIndexResponse, LegalRoleIndexResponse, PlaceIndexResponse


class OfferAdd(BaseModel):
    author: str
    facility_uuid: UUID | None = None
    city_uuid: UUID | None = None
    place_name: str | None = None
    city_name: str | None = None
    roles: list[UUID] | None = None
    date: str | None = None
    hour: str | None = None
    price: float | None = None
    description: str | None = None
    invoice: bool | None = False
    status: OfferStatus | None = None
    source: SourceType | None = None
    email: EmailStr | None = None

    @model_validator(mode="after")
    def check_location(self) -> "OfferAdd":
        if not self.facility_uuid and not self.city_uuid:
            raise ValueError("Either city_uuid or facility_uuid must be provided")
        return self


class OfferCreated(BaseModel):
    email_sent: bool  # whether the management link was e-mailed to the author


class OfferUpdate(BaseModel):
    author: str | None = None
    facility_uuid: UUID | None = None
    city_uuid: UUID | None = None
    place_name: str | None = None
    city_name: str | None = None
    roles: list[UUID] | None = None
    date: str | None = None
    hour: str | None = None
    price: float | None = None
    description: str | None = None
    invoice: bool | None = None
    status: OfferStatus | None = None
    email: EmailStr | None = None
    place_name: str | None = None
    lat: float | None = None
    lon: float | None = None

    @model_validator(mode="after")
    def check_location(self) -> "OfferUpdate":
        if "facility_uuid" in self.model_fields_set or "city_uuid" in self.model_fields_set:
            if not self.facility_uuid and not self.city_uuid:
                raise ValueError("Either city_uuid or facility_uuid must be provided")
        return self


class OfferIndexResponse(BaseResponse):
    uuid: UUID
    author: str
    place_name: str | None = None
    city_name: str | None = None
    city_uuid: UUID | int | None = Field(None, validation_alias=AliasChoices("city_uuid", "city_id"))
    facility_uuid: UUID | int | None = Field(None, validation_alias=AliasChoices("facility_uuid", "place_id"))
    date: dt_date | None = None
    hour: dt_time | None = None
    price: Decimal | None = None
    description: str | None = None
    invoice: bool | None = None
    status: OfferStatus
    added_at: dt_datetime | None = None
    valid_to: dt_datetime | None = None
    legal_roles: list[LegalRoleIndexResponse] = []

    @model_validator(mode="before")
    @classmethod
    def map_relations(cls, data):
        if hasattr(data, "city") and data.city:
            data.city_uuid = data.city.uuid
        if hasattr(data, "place") and data.place:
            data.facility_uuid = data.place.uuid
        return data


class OfferMapResponse(BaseResponse):
    uuid: UUID
    coordinates: Coordinates | None = None
    place_name: str | None = None
    description: str | None = None
    date: dt_date | None = None

    @model_validator(mode="before")
    @classmethod
    def map_fields(cls, data):
        # Handle lat/lon conversion to string, preferring direct fields if available
        lat = getattr(data, "lat", None)
        lon = getattr(data, "lon", None)
        place_name = getattr(data, "place_name", None)

        # If direct fields are missing, try to get them from place or city relations
        if lat is None:
            if hasattr(data, "place") and data.place and data.place.lat is not None:
                lat = data.place.lat
            elif hasattr(data, "city") and data.city and data.city.lat is not None:
                lat = data.city.lat

        if lon is None:
            if hasattr(data, "place") and data.place and data.place.lon is not None:
                lon = data.place.lon
            elif hasattr(data, "city") and data.city and data.city.lon is not None:
                lon = data.city.lon

        if place_name is None:
            if hasattr(data, "place") and data.place and data.place.name is not None:
                place_name = data.place.name
            elif hasattr(data, "city") and data.city and data.city.name is not None:
                place_name = data.city.name

        if lat is not None and lon is not None:
            data.coordinates = Coordinates(lat=lat, lon=lon)
        if place_name is not None:
            data.place_name = place_name

        return data


class OfferEmail(BaseResponse):
    email: EmailStr


class OffersCount(BaseResponse):
    count: int


class OffersPaginated(BaseResponse):
    data: list[OfferIndexResponse]
    count: int
    offset: int
    limit: int


class RawOfferIndexResponse(BaseResponse):
    uuid: UUID
    author: str
    author_uid: str | None = None
    email: str | None = None
    raw_data: str | None = None
    offer_uid: str | None = None
    added_at: dt_datetime | None = None
    status: OfferStatus
    source: SourceType | None = None
    visible: bool | None = None
    url: str | None = None
    description: str | None = None
    price: Decimal | None = None
    hour: dt_time | None = None
    date: dt_date | None = None
    city_name: str | None = None
    place_name: str | None = None
    invoice: bool | None = None
    city: CityIndexResponse | None = None
    place: PlaceIndexResponse | None = None
    legal_roles: list[LegalRoleIndexResponse] = []


class RawOffersPaginated(BaseResponse):
    data: list[RawOfferIndexResponse]
    count: int
    offset: int
    limit: int


class SimilarOfferIndexResponse(BaseResponse):
    uuid: UUID
    author: str
