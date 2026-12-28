from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from starlette.status import HTTP_201_CREATED, HTTP_204_NO_CONTENT, HTTP_403_FORBIDDEN

from app.core.auth import is_admin, require_admin
from app.core.dependencies import get_offer_service
from app.database.models.enums import OfferStatus, SourceType
from app.repositories.filters.offer_filters import OfferFilters
from app.schemas.domain.common import Coordinates
from app.schemas.domain.offer import (
    OfferAdd,
    OfferCreated,
    OfferEmail,
    OfferIndexResponse,
    OfferMapResponse,
    OffersCount,
    OffersPaginated,
    OfferUpdate,
    RawOfferIndexResponse,
    RawOffersPaginated,
    SimilarOfferIndexResponse,
)
from app.schemas.domain.place import LegalRoleIndexResponse
from app.services.offer_service import OfferService

offer_router = APIRouter()

offerServiceDependency = Annotated[OfferService, Depends(get_offer_service)]


@offer_router.get("/legal_roles")
async def get_legal_roles(offer_service: offerServiceDependency) -> list[LegalRoleIndexResponse]:
    return await offer_service.get_legal_roles()


@offer_router.get("/count")
async def offers_count(offer_service: offerServiceDependency) -> OffersCount:
    count = await offer_service.offers_count()
    return OffersCount(count=count)


@offer_router.post("", status_code=HTTP_201_CREATED)
async def create_offer(
    offer_service: offerServiceDependency, offer_add: OfferAdd, admin: Annotated[bool, Depends(is_admin)]
) -> OfferCreated:
    # An offer added by the admin on somebody's behalf has the source `bot`; it never sends an e-mail.
    if not admin and (offer_add.source == SourceType.BOT or offer_add.status not in {None, OfferStatus.ACTIVE}):
        raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail="Admin key required")

    return OfferCreated(email_sent=await offer_service.create_offer(offer_add))


@offer_router.patch("/{offer_uuid}", status_code=HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
async def update_offer(offer_service: offerServiceDependency, offer_uuid: UUID, offer_update: OfferUpdate) -> None:
    return await offer_service.update_offers(offer_uuid, offer_update)


@offer_router.get("")
async def list_offers(
    offer_service: offerServiceDependency,
    search: Annotated[str | None, Query(max_length=50)] = None,
    limit: int = 10,
    offset: int = 0,
    field: Literal["valid_to", "created_at"] = "valid_to",
    order: Literal["asc", "desc"] = "asc",
    lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    lon: Annotated[float | None, Query(ge=-180, le=180)] = None,
    distance_km: Annotated[float | None, Query(gt=0, le=1000)] = None,
    legal_role_uuids: Annotated[list[UUID] | None, Query()] = None,
    invoice: Annotated[bool | None, Query()] = None,
) -> OffersPaginated:
    if (lat is not None or lon is not None or distance_km is not None) and not (
        lat is not None and lon is not None and distance_km is not None
    ):
        raise HTTPException(
            status_code=400, detail="lat, lon, and distance_km must all be provided together for location filtering"
        )

    coordinates = Coordinates(lat=lat, lon=lon) if lat is not None and lon is not None else None

    filters = OfferFilters(
        search=search,
        limit=limit,
        offset=offset,
        sort_column=field,
        sort_order=order,
        coordinates=coordinates,
        distance_km=distance_km,
        legal_role_uuids=legal_role_uuids,
        invoice=invoice,
        status=OfferStatus.ACTIVE,
        valid_to=datetime.now(UTC) - timedelta(hours=12),
    )

    db_offers, count = await offer_service.list_offers(offset, limit, field, order, filters)

    return OffersPaginated(data=db_offers, count=count, offset=offset, limit=limit)


@offer_router.get("/raw", dependencies=[Depends(require_admin)])
async def list_raw_offers(
    offer_service: offerServiceDependency,
    search: Annotated[str | None, Query(max_length=50)] = None,
    limit: int = 10,
    offset: int = 0,
    status: Annotated[OfferStatus | None, Query()] = None,
    field: Literal["name", "created_at"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
) -> RawOffersPaginated:
    filters = OfferFilters(
        search=search, limit=limit, offset=offset, sort_column=field, sort_order=order, status=status
    )

    db_offers, count = await offer_service.list_raw_offers(offset, limit, field, order, filters)

    return RawOffersPaginated(data=db_offers, count=count, offset=offset, limit=limit)


@offer_router.get("/map")
async def list_map_offers(offer_service: offerServiceDependency) -> list[OfferMapResponse]:
    filters = OfferFilters(limit=100, offset=0, status=OfferStatus.ACTIVE, valid_to=datetime.now(UTC) - timedelta(hours=12))

    db_offers, count = await offer_service.list_map_offers(0, 100, "created_at", "desc", filters)

    return db_offers


@offer_router.get("/{offer_uuid}")
async def get_offer_by_id(offer_service: offerServiceDependency, offer_uuid: UUID) -> OfferIndexResponse:
    return await offer_service.get_public_offer(offer_uuid)


@offer_router.get("/{offer_uuid}/email")
async def get_offer_email(offer_service: offerServiceDependency, offer_uuid: UUID) -> OfferEmail:
    email = await offer_service.get_offer_email(offer_uuid)

    return OfferEmail(email=email)


@offer_router.get("/{offer_uuid}/similar", dependencies=[Depends(require_admin)])
async def get_similar_offers_by_user(offer_service: offerServiceDependency, offer_uuid: UUID) -> list[SimilarOfferIndexResponse]:
    return await offer_service.get_similar_offers(offer_uuid)


@offer_router.get("/raw/{offer_uuid}", dependencies=[Depends(require_admin)])
async def get_raw_offer(offer_service: offerServiceDependency, offer_uuid: UUID) -> RawOfferIndexResponse:
    return await offer_service.get_offer_by_id(offer_uuid)


@offer_router.get("/{offer_uuid}/manage")
async def get_managed_offer(
    offer_service: offerServiceDependency, offer_uuid: UUID, x_offer_token: Annotated[str, Header()]
) -> OfferIndexResponse:
    return await offer_service.get_managed_offer(offer_uuid, x_offer_token)


@offer_router.post("/{offer_uuid}/cancel", status_code=HTTP_204_NO_CONTENT)
async def cancel_managed_offer(
    offer_service: offerServiceDependency, offer_uuid: UUID, x_offer_token: Annotated[str, Header()]
) -> None:
    return await offer_service.cancel_managed_offer(offer_uuid, x_offer_token)
