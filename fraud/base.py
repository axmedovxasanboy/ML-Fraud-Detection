"""
fraud/base.py
-------------
Abstract base class for all fraud scenarios.

Every concrete scenario must implement generate() and return a list of
Transaction objects with is_fraud=True and fraud_scenario set.

Shared helper methods live here to avoid code duplication.
"""

from __future__ import annotations
import random
from abc import ABC, abstractmethod
from datetime import datetime, date, timedelta
from typing import Optional

import config
from models.schema import Card, Merchant, Transaction, User
from utils.helpers import (
    new_uuid, make_device_id, jitter_coords, coords_to_str,
    add_seconds, add_minutes, add_hours, clamp,
)


class BaseFraudScenario(ABC):
    """
    Base class providing shared helpers for all fraud scenarios.
    """

    SCENARIO_NAME: str = "unknown"

    def __init__(
        self,
        users:     list[User],
        cards:     list[Card],
        merchants: list[Merchant],
        rng:       random.Random,
    ) -> None:
        self.users     = users
        self.cards     = cards
        self.merchants = merchants
        self.rng       = rng

        # Pre-index for fast lookups
        self._user_map:     dict[str, User]       = {u.user_id: u for u in users}
        self._card_map:     dict[str, Card]       = {c.card_id: c for c in cards}
        self._cards_by_user: dict[str, list[Card]] = {}
        for c in cards:
            self._cards_by_user.setdefault(c.user_id, []).append(c)

        self._active_cards  = [c for c in cards if c.account_status == "Active"]
        self._virtual_cards = [c for c in cards if c.is_virtual and
                               c.account_status == "Active"]
        self._humo_cards    = [c for c in cards if c.card_type == "Humo" and
                               c.account_status == "Active"]
        self._uzcard_cards  = [c for c in cards if c.card_type == "Uzcard" and
                               c.account_status == "Active"]

    # ── Abstract interface ────────────────────────────────────────────────────

    @abstractmethod
    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        """Generate `n` fraud incidents. Return a flat list of Transactions."""

    # ── Shared builders ───────────────────────────────────────────────────────

    def _fraud_tx(
        self,
        *,
        sender_card:     Card,
        amount_uzs:      float,
        timestamp:       datetime,
        channel:         str,
        device_id:       Optional[str] = None,
        is_new_device:   bool = False,
        session_duration: Optional[int] = None,
        description:     Optional[str] = None,
        lat_long:        Optional[str] = None,
        receiver_card:   Optional[Card] = None,
        merchant:        Optional[Merchant] = None,
        status:          str = "Success",
    ) -> Transaction:
        """
        Convenience factory.  All fraud transactions go through here so
        is_fraud=True and fraud_scenario are always set correctly.
        """
        return Transaction(
            tx_id=new_uuid(),
            sender_card_id=sender_card.card_id,
            receiver_card_id=receiver_card.card_id if receiver_card else None,
            merchant_id=merchant.merchant_id if merchant else None,
            amount_uzs=round(amount_uzs, 2),
            timestamp=timestamp,
            channel=channel,
            device_id=device_id or make_device_id(),
            is_new_device=is_new_device,
            session_duration=session_duration,
            description=description,
            lat_long=lat_long,
            is_fraud=True,
            fraud_scenario=self.SCENARIO_NAME,
            status=status,
        )

    # ── Lookup helpers ────────────────────────────────────────────────────────

    def _random_victim(
        self,
        predicate=None,
        min_balance: float = 500_000,
    ) -> Optional[Card]:
        """Pick a random active card that satisfies an optional predicate."""
        pool = [c for c in self._active_cards
                if c.balance >= min_balance and
                (predicate is None or predicate(c))]
        return self.rng.choice(pool) if pool else None

    def _user_region(self, card: Card) -> str:
        user = self._user_map.get(card.user_id)
        return user.region if user else "Tashkent"

    def _user_region_coords(self, card: Card) -> tuple[float, float]:
        region = self._user_region(card)
        return config.UZBEKISTAN_REGIONS.get(region, (41.2995, 69.2401))

    def _different_region(self, home_region: str) -> tuple[str, tuple[float, float]]:
        """Pick a region different from home_region."""
        others = [r for r in config.REGIONS if r != home_region]
        region = self.rng.choice(others)
        return region, config.UZBEKISTAN_REGIONS[region]

    def _pick_merchant_by_mcc(self, mcc: int) -> Optional[Merchant]:
        pool = [m for m in self.merchants if m.mcc_code == mcc]
        return self.rng.choice(pool) if pool else None

    def _random_dt(self, sim_start: date, sim_end: date) -> datetime:
        """Random datetime uniformly over the simulation window."""
        delta = (sim_end - sim_start).days
        day_offset = self.rng.randint(0, delta - 1)
        d = sim_start + timedelta(days=day_offset)
        return datetime(d.year, d.month, d.day,
                        self.rng.randint(8, 22),
                        self.rng.randint(0, 59),
                        self.rng.randint(0, 59))

    def _coords_for(self, region: str, jitter_km: float = 10.0) -> str:
        base = config.UZBEKISTAN_REGIONS.get(region, (41.2995, 69.2401))
        lat, lon = jitter_coords(*base, radius_km=jitter_km, rng=self.rng)
        return coords_to_str(lat, lon)
