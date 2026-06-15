"""
legitimate/agent.py
-------------------
Agent-Based Model (ABM) for legitimate user behaviour.

Each UserAgent wraps a Card and a FinancialProfile, then drives a
Stochastic State Machine across the simulation window.  The machine
visits realistic Uzbek daily-life states and emits Transaction objects
only for legitimate activities.

Key references from the spec:
  * Temporal Seasonality     – Poisson diurnal rhythm
  * Budgetary Constraints    – Expenses ≤ Income (mostly)
  * "Silent Period" Trigger  – Rural cash-out pattern
  * Routine Engine           – Breakfast / Lunch / Family Burst
"""

from __future__ import annotations
import random
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from typing import Optional

import config
from models.schema import Card, Merchant, Transaction
from utils.helpers import (
    new_uuid, make_device_id,
    jitter_coords, coords_to_str,
    add_seconds, add_minutes, add_hours,
    clamp, sample_income, trunc_normal,
)


# ─── Financial Profile ────────────────────────────────────────────────────────

@dataclass
class FinancialProfile:
    monthly_income:    float    # UZS
    daily_budget:      float    # UZS (≈ income / 22 working days)
    savings_rate:      float    # 0–0.40
    home_lat:          float
    home_lon:          float
    home_region:       str
    preferred_channel: str      # primary channel for routine txns
    card_type:         str      # 'Uzcard' | 'Humo'


# ─── Agent State ──────────────────────────────────────────────────────────────

class AgentState:
    WORKING      = "working"
    SOCIALIZING  = "socializing"
    TRAVELING    = "traveling"
    BLACKOUT     = "blackout"      # post-rural-cashout silence


# ─── UserAgent ────────────────────────────────────────────────────────────────

class UserAgent:
    """
    Wraps a single Card and drives its transaction lifecycle over the
    simulation window [sim_start, sim_end).

    Usage:
        agent = UserAgent(card, merchants, rng)
        transactions = agent.run(sim_start, sim_end)
    """

    def __init__(
        self,
        card:      Card,
        merchants: list[Merchant],
        rng:       random.Random,
    ) -> None:
        self.card      = card
        self.merchants = merchants
        self.rng       = rng

        # Build financial profile
        monthly_income = sample_income(rng, config.INCOME_BUCKETS)
        region_coords  = config.UZBEKISTAN_REGIONS[card_region := _region_from_card(card)]
        self.profile = FinancialProfile(
            monthly_income=monthly_income,
            daily_budget=monthly_income / 22.0,
            savings_rate=rng.uniform(0.05, 0.40),
            home_lat=region_coords[0],
            home_lon=region_coords[1],
            home_region=card_region,
            preferred_channel=rng.choices(
                ["POS", "P2P", "Web"],
                weights=[55, 35, 10],
            )[0],
            card_type=card.card_type,
        )

        self.state: str  = AgentState.WORKING
        self.balance:float = card.balance
        self.blackout_until: Optional[datetime] = None

        # Family Burst anchor: a random day in the month (1-28) that triggers
        # the family dinner event.
        self.family_burst_day: int = rng.randint(1, 28)

        # Device management
        self._primary_device = card.known_devices[0] if card.known_devices else make_device_id()
        self._devices = list(card.known_devices)

        # Merchant pools (by MCC)
        self._grocery  = [m for m in merchants if m.mcc_code == 5411]
        self._dining   = [m for m in merchants if m.mcc_code == 5812]
        self._gift     = [m for m in merchants if m.mcc_code == 5947]
        self._pharma   = [m for m in merchants if m.mcc_code == 5912]
        self._transit  = [m for m in merchants if m.mcc_code == 4111]
        self._misc     = [m for m in merchants if m.mcc_code == 5999]
        self._atm      = [m for m in merchants if m.mcc_code == 6011]

        # Spending ledger — to enforce budgetary constraints
        self._daily_spent: float  = 0.0
        self._current_day: Optional[date] = None
        self._monthly_income_accumulated: float = 0.0

    # ── Public API ────────────────────────────────────────────────────────────

    def run(self, sim_start: date, sim_end: date) -> list[Transaction]:
        """
        Simulate the agent's full behaviour over the simulation window.
        Returns a list of Transaction objects (all non-fraudulent).
        """
        transactions: list[Transaction] = []
        current = sim_start

        while current < sim_end:
            dt_base = datetime(current.year, current.month, current.day)

            # ── Month boundary: reset monthly income counter ──
            if current.day == 1:
                self._monthly_income_accumulated = 0.0

            # ── Day boundary: reset daily spend ──
            if self._current_day != current:
                self._daily_spent  = 0.0
                self._current_day  = current

            # ── State machine ──────────────────────────────────────────────
            if self.state == AgentState.BLACKOUT:
                if self.blackout_until and dt_base >= self.blackout_until:
                    self.state = AgentState.WORKING
                    self.blackout_until = None
                else:
                    current += timedelta(days=1)
                    continue

            txns = self._simulate_day(dt_base, current)
            transactions.extend(txns)

            # ── Rural Outlier check (end of day) ──────────────────────────
            if (
                self.state != AgentState.BLACKOUT
                and self.balance > config.RURAL_BALANCE_TRIGGER
                and self.rng.random() < config.RURAL_TRIGGER_PROB
            ):
                atm_txn, blackout_end = self._rural_cashout(dt_base)
                if atm_txn:
                    transactions.append(atm_txn)
                    self.state = AgentState.BLACKOUT
                    self.blackout_until = blackout_end

            current += timedelta(days=1)

        return transactions

    # ── Day Simulation ────────────────────────────────────────────────────────

    def _simulate_day(self, dt_base: datetime, today: date) -> list[Transaction]:
        txns: list[Transaction] = []
        is_weekend = today.weekday() >= 4  # Fri, Sat, Sun busier

        # ── Salary inflow (on the 10th of every month) ────────────────────
        if today.day == 10:
            self.balance += self.profile.monthly_income

        # ── Routine Engine ─────────────────────────────────────────────────
        # Breakfast (30% probability)
        if self.rng.random() < config.BREAKFAST_PROB:
            amt = trunc_normal(
                config.BREAKFAST_MEAN_UZS, config.BREAKFAST_STD_UZS,
                30_000, 100_000, self.rng,
            )
            txn = self._make_pos_txn(dt_base, amt, hour_mu=8, pool=self._dining)
            if txn:
                txns.append(txn)

        # Lunch (95% probability)
        if self.rng.random() < config.LUNCH_PROB:
            amt = self.rng.uniform(config.LUNCH_MIN_UZS, config.LUNCH_MAX_UZS)
            txn = self._make_pos_txn(dt_base, amt, hour_mu=13, pool=self._dining)
            if txn:
                txns.append(txn)

        # Grocery (60% probability, weighted toward evenings)
        if self.rng.random() < 0.60:
            amt = self.rng.uniform(80_000, 500_000)
            txn = self._make_pos_txn(dt_base, amt, hour_mu=18, pool=self._grocery)
            if txn:
                txns.append(txn)

        # Transport (40% probability on weekdays)
        if not is_weekend and self.rng.random() < 0.40:
            amt = self.rng.uniform(5_000, 30_000)
            txn = self._make_pos_txn(dt_base, amt, hour_mu=8, pool=self._transit)
            if txn:
                txns.append(txn)

        # Pharmacy (15% probability)
        if self.rng.random() < 0.15:
            amt = self.rng.uniform(20_000, 200_000)
            txn = self._make_pos_txn(dt_base, amt, hour_mu=17, pool=self._pharma)
            if txn:
                txns.append(txn)

        # P2P transfer to friend/family (25% probability)
        if self.rng.random() < 0.25:
            amt = self.rng.uniform(50_000, 500_000)
            txn = self._make_p2p_txn(dt_base, amt, description=self.rng.choice(
                ["Qarz", "Osh uchun", "Yordam", None]
            ))
            if txn:
                txns.append(txn)

        # Family Burst (once per 30-day cycle, on the anchor day)
        if today.day == self.family_burst_day:
            txn = self._make_pos_txn(
                dt_base, config.FAMILY_BURST_AMOUNT,
                hour_mu=19, pool=self._dining,
                description="Oilaviy kechki ovqat",
            )
            if txn:
                txns.append(txn)

        # Weekend social spending
        if is_weekend and self.rng.random() < 0.30:
            amt = self.rng.uniform(200_000, 1_000_000)
            txn = self._make_pos_txn(dt_base, amt, hour_mu=14, pool=self._misc)
            if txn:
                txns.append(txn)

        return txns

    # ── Rural Cash-Out Outlier ─────────────────────────────────────────────────

    def _rural_cashout(
        self, dt_base: datetime
    ) -> tuple[Optional[Transaction], Optional[datetime]]:
        """
        High-value ATM withdrawal followed by a blackout period.
        This is a LEGITIMATE pattern (rural cash economy) but looks suspicious.
        """
        amt = self.rng.uniform(config.RURAL_ATM_MIN, config.RURAL_ATM_MAX)
        if self.balance < amt:
            return None, None

        hour = self.rng.randint(9, 18)
        ts   = dt_base.replace(hour=hour, minute=self.rng.randint(0, 59))

        lat, lon = jitter_coords(*self._home_coords(), rng=self.rng)
        device   = self._get_device()

        txn = Transaction(
            tx_id=new_uuid(),
            sender_card_id=self.card.card_id,
            receiver_card_id=None,
            merchant_id=self._pick_merchant(self._atm, None),
            amount_uzs=amt,
            timestamp=ts,
            channel="ATM",
            device_id=device,
            is_new_device=False,
            session_duration=None,
            description="Naqd pul",
            lat_long=coords_to_str(lat, lon),
            is_fraud=False,
        )
        self.balance -= amt
        self._update_monthly_income(amt)

        blackout_hours = self.rng.uniform(
            config.RURAL_BLACKOUT_MIN_H,
            config.RURAL_BLACKOUT_MAX_H,
        )
        blackout_end = add_hours(ts, blackout_hours)
        return txn, blackout_end

    # ── Transaction Builders ──────────────────────────────────────────────────

    def _make_pos_txn(
        self,
        dt_base: datetime,
        amount: float,
        hour_mu: float,
        pool: list[Merchant],
        description: Optional[str] = None,
    ) -> Optional[Transaction]:
        if not self._can_spend(amount):
            return None

        hour = int(clamp(self.rng.gauss(hour_mu, 1.0), 0, 23))
        minute = self.rng.randint(0, 59)
        second = self.rng.randint(0, 59)
        ts = dt_base.replace(hour=hour, minute=minute, second=second)

        merchant = self._pick_merchant(pool, dt_base.date())
        if not merchant:
            return None

        # Use merchant's region for lat_long (with jitter)
        m_coords = config.UZBEKISTAN_REGIONS.get(merchant.region,
                   list(config.UZBEKISTAN_REGIONS.values())[0])
        lat, lon = jitter_coords(*m_coords, rng=self.rng)

        device = self._get_device()

        txn = Transaction(
            tx_id=new_uuid(),
            sender_card_id=self.card.card_id,
            receiver_card_id=None,
            merchant_id=merchant.merchant_id,
            amount_uzs=round(amount, 2),
            timestamp=ts,
            channel="POS",
            device_id=device,
            is_new_device=self._check_new_device(device),
            session_duration=self.rng.randint(30, 300),
            description=description,
            lat_long=coords_to_str(lat, lon),
            is_fraud=False,
        )
        self._debit(amount)
        self._update_monthly_income(amount)
        return txn

    def _make_p2p_txn(
        self,
        dt_base: datetime,
        amount: float,
        description: Optional[str] = None,
    ) -> Optional[Transaction]:
        if not self._can_spend(amount):
            return None

        hour = int(clamp(self.rng.gauss(17, 2.5), 0, 23))
        ts = dt_base.replace(
            hour=hour,
            minute=self.rng.randint(0, 59),
            second=self.rng.randint(0, 59),
        )
        lat, lon = jitter_coords(*self._home_coords(), rng=self.rng)
        device = self._get_device()

        txn = Transaction(
            tx_id=new_uuid(),
            sender_card_id=self.card.card_id,
            receiver_card_id=None,   # filled by orchestrator if needed
            merchant_id=None,
            amount_uzs=round(amount, 2),
            timestamp=ts,
            channel="P2P",
            device_id=device,
            is_new_device=self._check_new_device(device),
            session_duration=self.rng.randint(10, 120),
            description=description,
            lat_long=coords_to_str(lat, lon),
            is_fraud=False,
        )
        self._debit(amount)
        self._update_monthly_income(amount)
        return txn

    # ── Internal Helpers ──────────────────────────────────────────────────────

    def _home_coords(self) -> tuple[float, float]:
        return config.UZBEKISTAN_REGIONS.get(
            self.profile.home_region,
            (41.2995, 69.2401),
        )

    def _get_device(self) -> str:
        """Return primary device 85% of the time, a known secondary otherwise."""
        if self.rng.random() < 0.85 or len(self._devices) == 1:
            return self._primary_device
        return self.rng.choice(self._devices)

    def _check_new_device(self, device_id: str) -> bool:
        if device_id not in self._devices:
            self._devices.append(device_id)
            return True
        return False

    def _pick_merchant(
        self, pool: list[Merchant], today: Optional[date]
    ) -> Optional[Merchant]:
        """Prefer merchants in the same region; fall back to any."""
        local = [m for m in pool if m.region == self.profile.home_region]
        if local:
            return self.rng.choice(local)
        if pool:
            return self.rng.choice(pool)
        return None

    def _can_spend(self, amount: float) -> bool:
        """
        Budgetary gate: enforce rough daily budget (with 20% overspend
        allowance to mimic real behaviour).
        """
        budget_ceiling = self.profile.daily_budget * 1.20
        return (
            self._daily_spent + amount <= budget_ceiling
            and self.balance >= amount
        )

    def _debit(self, amount: float) -> None:
        self.balance       = max(0.0, self.balance - amount)
        self._daily_spent += amount

    def _update_monthly_income(self, amount: float) -> None:
        """Track cumulative monthly incoming on the card object."""
        self._monthly_income_accumulated += amount
        self.card.monthly_income_sum = self._monthly_income_accumulated


def _region_from_card(card: Card) -> str:
    """
    We don't store region on Card directly (it's on User).
    Fallback: pick a random region deterministically from card_id hash.
    The orchestrator should set this properly via card.user_id lookup.
    """
    idx = int(card.card_id.replace("-", "")[:4], 16) % len(config.REGIONS)
    return config.REGIONS[idx]
