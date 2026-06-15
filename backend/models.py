"""
backend/models.py
-----------------
SQLAlchemy ORM models mirroring the PostgreSQL DDL written by
utils/exporter.py:export_postgres. Calling Base.metadata.create_all is
idempotent against tables already created by the exporter.

Adds one new table: `configurations` (key/value JSONB) used to persist
generation defaults from project `config.py` on first boot.
"""

from __future__ import annotations
from datetime import datetime, date
from typing import Optional

from sqlalchemy import (
    Boolean, Date, DateTime, ForeignKey, Integer, Numeric, Text, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class User(Base):
    __tablename__ = "users"

    user_id:           Mapped[str] = mapped_column(Text, primary_key=True)
    full_name:         Mapped[str] = mapped_column(Text, nullable=False)
    gender:            Mapped[str] = mapped_column(Text)
    birth_date:        Mapped[date] = mapped_column(Date, nullable=False)
    region:            Mapped[str] = mapped_column(Text, nullable=False)
    registration_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    cards: Mapped[list["Card"]] = relationship(back_populates="user")


class Card(Base):
    __tablename__ = "cards"

    card_id:            Mapped[str] = mapped_column(Text, primary_key=True)
    user_id:            Mapped[str] = mapped_column(
        Text, ForeignKey("users.user_id"), nullable=False
    )
    card_number:        Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    card_type:          Mapped[str] = mapped_column(Text)
    is_virtual:         Mapped[bool] = mapped_column(Boolean, default=False)
    bank_mfo:           Mapped[str] = mapped_column(Text, nullable=False)
    monthly_income_sum: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    account_status:     Mapped[str] = mapped_column(Text)
    created_at:         Mapped[datetime] = mapped_column(DateTime, nullable=False)

    user: Mapped[User] = relationship(back_populates="cards")


class Merchant(Base):
    __tablename__ = "merchants"

    merchant_id:   Mapped[str] = mapped_column(Text, primary_key=True)
    merchant_name: Mapped[str] = mapped_column(Text, nullable=False)
    mcc_code:      Mapped[int] = mapped_column(Integer, nullable=False)
    region:        Mapped[str] = mapped_column(Text, nullable=False)
    is_online:     Mapped[bool] = mapped_column(Boolean, default=False)


class Transaction(Base):
    __tablename__ = "transactions"

    tx_id:            Mapped[str] = mapped_column(Text, primary_key=True)
    sender_card_id:   Mapped[str] = mapped_column(
        Text, ForeignKey("cards.card_id"), nullable=False, index=True
    )
    receiver_card_id: Mapped[Optional[str]] = mapped_column(
        Text, ForeignKey("cards.card_id")
    )
    merchant_id:      Mapped[Optional[str]] = mapped_column(
        Text, ForeignKey("merchants.merchant_id")
    )
    amount_uzs:       Mapped[float] = mapped_column(Numeric(16, 2), nullable=False)
    timestamp:        Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    channel:          Mapped[str] = mapped_column(Text)
    device_id:        Mapped[str] = mapped_column(Text, nullable=False)
    is_new_device:    Mapped[bool] = mapped_column(Boolean, default=False)
    session_duration: Mapped[Optional[int]] = mapped_column(Integer)
    description:      Mapped[Optional[str]] = mapped_column(Text)
    lat_long:         Mapped[Optional[str]] = mapped_column(Text)
    is_fraud:         Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    fraud_scenario:   Mapped[Optional[str]] = mapped_column(Text)
    status:           Mapped[str] = mapped_column(Text, default="Success")


class Configuration(Base):
    """
    Persisted generation parameters. Seeded once on first startup from
    the values inside the project-level `config.py`. Stored as JSONB so
    it can hold scalars, lists, and nested dicts uniformly.
    """
    __tablename__ = "configurations"

    key:         Mapped[str] = mapped_column(Text, primary_key=True)
    value:       Mapped[dict] = mapped_column(JSONB, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    updated_at:  Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=func.now(), onupdate=func.now()
    )
