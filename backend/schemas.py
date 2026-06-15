"""
backend/schemas.py
------------------
Pydantic v2 response/request models.
"""

from __future__ import annotations
from datetime import datetime, date
from typing import Optional, Any

from pydantic import BaseModel, ConfigDict


class _ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserOut(_ORMModel):
    user_id: str
    full_name: str
    gender: Optional[str] = None
    birth_date: date
    region: str
    registration_date: datetime


class CardOut(_ORMModel):
    card_id: str
    user_id: str
    card_number: str
    card_type: Optional[str] = None
    is_virtual: bool
    bank_mfo: str
    monthly_income_sum: float
    account_status: Optional[str] = None
    created_at: datetime


class MerchantOut(_ORMModel):
    merchant_id: str
    merchant_name: str
    mcc_code: int
    region: str
    is_online: bool


class TransactionOut(_ORMModel):
    tx_id: str
    sender_card_id: str
    receiver_card_id: Optional[str] = None
    merchant_id: Optional[str] = None
    amount_uzs: float
    timestamp: datetime
    channel: Optional[str] = None
    device_id: str
    is_new_device: bool
    session_duration: Optional[int] = None
    description: Optional[str] = None
    lat_long: Optional[str] = None
    is_fraud: bool
    fraud_scenario: Optional[str] = None
    status: Optional[str] = None


class Page(BaseModel):
    """Generic paginated envelope."""
    total: int
    limit: int
    offset: int
    items: list[Any]


class StatsScenario(BaseModel):
    fraud_scenario: str
    count: int


class StatsChannel(BaseModel):
    channel: Optional[str]
    count: int


class StatsOut(BaseModel):
    users: int
    cards: int
    merchants: int
    transactions: int
    fraud_transactions: int
    legitimate_transactions: int
    fraud_rate_pct: float
    by_scenario: list[StatsScenario]
    by_channel: list[StatsChannel]


class ConfigItemOut(BaseModel):
    key: str
    value: Any
    description: Optional[str] = None
    updated_at: Optional[datetime] = None


class ConfigUpdateIn(BaseModel):
    value: Any
    description: Optional[str] = None
