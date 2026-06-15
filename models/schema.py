"""
models/schema.py
----------------
Pure-Python dataclasses that mirror the database schema exactly.
No ORM dependency — these are plain data containers.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, date
from typing import Optional


@dataclass
class User:
    user_id: str
    full_name: str
    gender: str                  # 'M' | 'F'
    birth_date: date
    region: str
    registration_date: datetime


@dataclass
class Card:
    card_id: str
    user_id: str
    card_number: str             # 16-digit, starts with 8600 or 9860
    card_type: str               # 'Uzcard' | 'Humo'
    is_virtual: bool
    bank_mfo: str
    monthly_income_sum: float    # running total this calendar month
    account_status: str          # 'Active' | 'Blocked'
    created_at: datetime

    # ── Runtime-only fields (not persisted to CSV directly) ──
    balance: float = field(default=0.0, repr=False)
    known_devices: list = field(default_factory=list, repr=False)


@dataclass
class Merchant:
    merchant_id: str
    merchant_name: str
    mcc_code: int
    region: str
    is_online: bool


@dataclass
class Transaction:
    tx_id: str
    sender_card_id: str
    receiver_card_id: Optional[str]   # NULL for POS/ATM/Web
    merchant_id: Optional[str]         # NULL for P2P
    amount_uzs: float
    timestamp: datetime
    channel: str                       # P2P | POS | ATM | Web
    device_id: str
    is_new_device: bool
    session_duration: Optional[int]    # seconds; NULL for ATM/POS
    description: Optional[str]
    lat_long: Optional[str]            # stored as "lat,lon" string
    # ── ML Labels ──
    is_fraud: bool = False
    fraud_scenario: Optional[str] = None
    status: str = "Success"            # Success | Failed


    # ── Convenience class-method constructors ──

    @classmethod
    def as_dict(cls, tx: "Transaction") -> dict:
        return {
            "tx_id":             tx.tx_id,
            "sender_card_id":    tx.sender_card_id,
            "receiver_card_id":  tx.receiver_card_id,
            "merchant_id":       tx.merchant_id,
            "amount_uzs":        round(tx.amount_uzs, 2),
            "timestamp":         tx.timestamp.isoformat(sep=" "),
            "channel":           tx.channel,
            "device_id":         tx.device_id,
            "is_new_device":     int(tx.is_new_device),
            "session_duration":  tx.session_duration,
            "description":       tx.description,
            "lat_long":          tx.lat_long,
            "is_fraud":          int(tx.is_fraud),
            "fraud_scenario":    tx.fraud_scenario,
            "status":            tx.status,
        }
