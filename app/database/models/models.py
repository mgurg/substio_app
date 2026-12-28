from datetime import date as py_date, datetime, time as py_time

import sqlalchemy as sa
from sqlalchemy import Boolean, Column, Date, DateTime, Enum, ForeignKey, Numeric, String, Table, Text, Time, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.database.models.enums import OfferStatus, PlaceCategory, SourceType


class BaseModel(Base):
    __abstract__ = True
    """
    Base model for all tables

    Attributes:
        id (int): Primary key for all tables
        created_at (datetime): Date and time of creation
        updated_at (datetime): Date and time of last update
    """

    id: Mapped[int] = mapped_column(sa.INTEGER(), sa.Identity(), primary_key=True, autoincrement=True, nullable=False)


class LegalRole(BaseModel):
    __tablename__ = "legal_roles"

    uuid: Mapped[UUID] = mapped_column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(Text(), nullable=False)
    symbol: Mapped[str] = mapped_column(String(16), nullable=False)

    offers: Mapped[list["Offer"]] = relationship(
        back_populates="legal_roles",
        secondary="offers_legal_roles_link"
    )


offers_legal_roles_link = Table(
    "offers_legal_roles_link",
    Base.metadata,
    Column("offer_id", ForeignKey("offers.id"), primary_key=True),
    Column("legal_role_id", ForeignKey("legal_roles.id"), primary_key=True)
)


class Place(BaseModel):
    __tablename__ = "places"
    uuid: Mapped[UUID] = mapped_column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    name: Mapped[str | None] = mapped_column(Text())
    name_ascii: Mapped[str | None] = mapped_column(Text())
    department: Mapped[str | None] = mapped_column(Text())
    category: Mapped[PlaceCategory] = mapped_column(Enum(PlaceCategory))
    type: Mapped[str | None] = mapped_column(Text())
    street_name: Mapped[str | None] = mapped_column(Text())
    street_number: Mapped[str | None] = mapped_column(Text())
    city: Mapped[str] = mapped_column(Text())
    state_province: Mapped[str | None] = mapped_column(Text())
    postal_code: Mapped[str | None] = mapped_column(Text())

    lat: Mapped[float | None] = mapped_column(Numeric(10, 7))
    lon: Mapped[float | None] = mapped_column(Numeric(10, 7))
    website: Mapped[str | None] = mapped_column(Text())
    email: Mapped[str | None] = mapped_column(Text())
    country_code: Mapped[str | None] = mapped_column(Text())
    national_number: Mapped[str | None] = mapped_column(Text())
    epuap: Mapped[str | None] = mapped_column(Text())

    offers: Mapped[list["Offer"]] = relationship(back_populates="place")


class City(BaseModel):
    __tablename__ = "cities"
    uuid: Mapped[UUID] = mapped_column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    name: Mapped[str]
    name_ascii: Mapped[str]
    lat: Mapped[float | None] = mapped_column(Numeric(10, 7))
    lon: Mapped[float | None] = mapped_column(Numeric(10, 7))
    lat_min: Mapped[float | None] = mapped_column(Numeric(10, 7))
    lon_min: Mapped[float | None] = mapped_column(Numeric(10, 7))
    lat_max: Mapped[float | None] = mapped_column(Numeric(10, 7))
    lon_max: Mapped[float | None] = mapped_column(Numeric(10, 7))
    population: Mapped[int | None]
    importance: Mapped[float | None]
    category: Mapped[str] = mapped_column(String(16))
    voivodeship_name: Mapped[str | None] = mapped_column(String(64))
    voivodeship_iso: Mapped[str | None] = mapped_column(String(64))
    teryt_simc: Mapped[str | None] = mapped_column(String(64))

    offers: Mapped[list["Offer"]] = relationship(back_populates="city")


class Offer(BaseModel):
    __tablename__ = "offers"
    uuid: Mapped[UUID] = mapped_column(UUID(as_uuid=True), nullable=False, unique=True, index=True)
    raw_data: Mapped[str | None] = mapped_column(String(1024))
    offer_uid: Mapped[str | None] = mapped_column(String(1024), index=True)
    author: Mapped[str] = mapped_column(String(96))
    author_uid: Mapped[str | None] = mapped_column(String(1024))
    source: Mapped[SourceType] = mapped_column(Enum(SourceType))
    status: Mapped[OfferStatus] = mapped_column(Enum(OfferStatus), default=OfferStatus.NEW, index=True)

    place_name: Mapped[str | None] = mapped_column(String(1024))
    city_name: Mapped[str | None] = mapped_column(String(1024))
    lat: Mapped[float | None] = mapped_column(Numeric(10, 7))
    lon: Mapped[float | None] = mapped_column(Numeric(10, 7))

    place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id", ondelete="SET NULL"), nullable=True)
    city_id: Mapped[int | None] = mapped_column(ForeignKey("cities.id", ondelete="SET NULL"), nullable=True)

    place: Mapped[Place | None] = relationship(back_populates="offers")
    city: Mapped[City | None] = relationship(back_populates="offers")

    email: Mapped[str | None] = mapped_column(Text(), index=True)
    url: Mapped[str | None] = mapped_column(Text())
    date: Mapped[py_date | None] = mapped_column(Date())
    hour: Mapped[py_time | None] = mapped_column(Time())
    price: Mapped[float | None] = mapped_column(Numeric(10, 2))
    description: Mapped[str | None] = mapped_column(Text())
    invoice: Mapped[bool | None] = mapped_column(Boolean())

    visible: Mapped[bool | None] = mapped_column(Boolean())
    added_at: Mapped[datetime | None] = mapped_column(DateTime())
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(), index=True)
    # When the management link was e-mailed to the author; the daily limits count these
    mailed_at: Mapped[datetime | None] = mapped_column(DateTime(), index=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(), default=func.now(), onupdate=func.now())
    created_at: Mapped[datetime | None] = mapped_column(DateTime(), default=func.now(), index=True)

    legal_roles: Mapped[list[LegalRole]] = relationship(
        back_populates="offers",
        secondary=offers_legal_roles_link
    )
