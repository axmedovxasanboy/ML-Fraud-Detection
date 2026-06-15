"""
fraud/scenarios.py
------------------
Concrete implementations of all 10 fraud scenarios specified in the brief.

Each class extends BaseFraudScenario and implements generate(n, sim_start, sim_end).
The orchestrator (main.py) calls each scenario's generate() method and collects
the resulting Transaction lists.

Scenario index:
  1.  SocialEngineeringScenario   – Fake bank security call
  2.  SmurfingScenario            – 30M limit stealth splitting
  3.  RemoteAccessScenario        – Malicious APK / RAT
  4.  MicroLoanCashoutScenario    – Stolen ID micro-loan drain
  5.  HolidayShellScenario        – March 8 fake POS burst
  6.  PensionerTrapScenario       – Elderly Humo card Web attack
  7.  RapidFunnelingScenario      – Multi-hop chain laundering
  8.  SalamiAttackScenario        – Limit probing (failed → success)
  9.  AccountTakeoverScenario     – Uzum/Payme ATO
  10. TelegramScamScenario        – Fake "Qarz" Telegram scam
"""

from __future__ import annotations
import random
from datetime import datetime, date, timedelta
from typing import Optional

import config
from models.schema import Card, Merchant, Transaction, User
from utils.helpers import (
    new_uuid, make_device_id, jitter_coords, coords_to_str,
    add_seconds, add_minutes, add_hours,
)
from fraud.base import BaseFraudScenario


# ─── 1. Social Engineering: Fake Bank Security ────────────────────────────────

class SocialEngineeringScenario(BaseFraudScenario):
    """
    Attacker calls victim pretending to be bank security.
    Victim surrenders OTP → attacker logs in on new device
    and drains 80-90% of balance within 60 seconds.
    """
    SCENARIO_NAME = "social_engineering"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        for _ in range(n):
            victim = self._random_victim(min_balance=1_000_000)
            if not victim:
                continue

            base_dt = self._random_dt(sim_start, sim_end)
            attacker_device = make_device_id()    # brand-new device

            # Step 1: Login event (0-amount probe — card verification)
            login_ts = base_dt
            txns.append(self._fraud_tx(
                sender_card=victim,
                amount_uzs=100,                   # card ping
                timestamp=login_ts,
                channel="Web",
                device_id=attacker_device,
                is_new_device=True,
                session_duration=self.rng.randint(1, 10),
                description="Login probe",
                lat_long=self._coords_for(
                    self._different_region(self._user_region(victim))[0]
                ),
            ))

            # Step 2: Main drain within < 60 seconds
            drain_pct = self.rng.uniform(
                *config.SOCIAL_ENG_DRAIN_RATIO_RANGE
            )
            drain_amt = victim.balance * drain_pct
            drain_ts  = add_seconds(login_ts,
                                    self.rng.randint(15, config.SOCIAL_ENG_MAX_SECONDS))

            # Cross-network: Uzcard victim → Humo receiver
            receiver = self.rng.choice(self._humo_cards) if self._humo_cards else None

            txns.append(self._fraud_tx(
                sender_card=victim,
                amount_uzs=drain_amt,
                timestamp=drain_ts,
                channel="P2P",
                device_id=attacker_device,
                is_new_device=False,               # already "logged in"
                session_duration=self.rng.randint(2, 8),
                description="Ko'chirish",
                lat_long=self._coords_for(
                    self._different_region(self._user_region(victim))[0]
                ),
                receiver_card=receiver,
            ))

            victim.balance = max(0.0, victim.balance - drain_amt)

        return txns


# ─── 2. Smurfing: The 30M Stealth ─────────────────────────────────────────────

class SmurfingScenario(BaseFraudScenario):
    """
    20-30 mule accounts each send small amounts to one target card
    within a 6-hour window, keeping monthly_income_sum just below 30M.
    """
    SCENARIO_NAME = "smurfing"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        for _ in range(n):
            # Target: card with low monthly income sum (room to receive)
            target_pool = [c for c in self._active_cards
                           if c.monthly_income_sum < 20_000_000]
            if len(target_pool) < 2:
                continue
            target = self.rng.choice(target_pool)

            num_mules = self.rng.randint(*config.SMURFING_MULE_COUNT_RANGE)
            mule_pool = [c for c in self._active_cards
                         if c.card_id != target.card_id]
            if len(mule_pool) < num_mules:
                mule_pool = mule_pool * (num_mules // len(mule_pool) + 1)
            mules = self.rng.sample(mule_pool, num_mules)

            # Start time: random hour within sim window (business hours)
            base_dt = self._random_dt(sim_start, sim_end)
            base_dt = base_dt.replace(hour=self.rng.randint(9, 15))

            # Distribute amounts so total ≤ SMURFING_TARGET_INCOME
            remaining = config.SMURFING_TARGET_INCOME - target.monthly_income_sum
            if remaining <= 0:
                continue

            for i, mule in enumerate(mules):
                # Spread evenly within 6-hour window
                offset_secs = int(
                    i * (config.SMURFING_WINDOW_HOURS * 3600 / num_mules)
                    + self.rng.uniform(0, 300)
                )
                ts = add_seconds(base_dt, offset_secs)

                max_single = min(
                    config.SMURFING_AMOUNT_RANGE[1],
                    remaining / max(num_mules - i, 1),
                )
                amt = min(
                    self.rng.uniform(*config.SMURFING_AMOUNT_RANGE),
                    max_single,
                )
                amt = max(amt, 100_000)
                remaining -= amt

                mule_device = self.rng.choice(mule.known_devices) \
                              if mule.known_devices else make_device_id()

                txns.append(self._fraud_tx(
                    sender_card=mule,
                    amount_uzs=amt,
                    timestamp=ts,
                    channel="P2P",
                    device_id=mule_device,
                    is_new_device=self.rng.random() < 0.30,
                    session_duration=self.rng.randint(5, 30),
                    description=self.rng.choice(["Ko'chirish", "Qarz", None]),
                    lat_long=self._coords_for(self._user_region(mule)),
                    receiver_card=target,
                ))

                target.monthly_income_sum += amt
                if remaining <= 0:
                    break

        return txns


# ─── 3. Remote Access: Malicious APK ─────────────────────────────────────────

class RemoteAccessScenario(BaseFraudScenario):
    """
    Victim installs a fake app giving attacker remote control.
    Transaction at 02:00-04:00, session < 5 seconds, wrong geo.
    """
    SCENARIO_NAME = "remote_access"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        for _ in range(n):
            victim = self._random_victim(min_balance=500_000)
            if not victim:
                continue

            # Date in simulation window
            delta_days = (sim_end - sim_start).days
            d = sim_start + timedelta(days=self.rng.randint(0, delta_days - 1))

            hour = self.rng.randint(
                config.REMOTE_ACCESS_HOUR_RANGE[0],
                config.REMOTE_ACCESS_HOUR_RANGE[1],
            )
            ts = datetime(d.year, d.month, d.day,
                          hour, self.rng.randint(0, 59), self.rng.randint(0, 59))

            # Geo: different region from victim's home
            home = self._user_region(victim)
            atk_region, atk_coords = self._different_region(home)
            lat, lon = jitter_coords(*atk_coords, rng=self.rng)

            # Use victim's OWN device (malicious APK hijacks it)
            victim_device = (victim.known_devices[0]
                             if victim.known_devices else make_device_id())
            amt = self.rng.uniform(500_000, min(victim.balance * 0.95, 5_000_000))

            receiver = self.rng.choice(self._virtual_cards) \
                       if self._virtual_cards else None

            txns.append(self._fraud_tx(
                sender_card=victim,
                amount_uzs=amt,
                timestamp=ts,
                channel="P2P",
                device_id=victim_device,
                is_new_device=False,       # same device, hence "silent" attack
                session_duration=self.rng.randint(1, config.REMOTE_ACCESS_SESSION_MAX),
                description=None,
                lat_long=coords_to_str(lat, lon),
                receiver_card=receiver,
            ))

            victim.balance = max(0.0, victim.balance - amt)

        return txns


# ─── 4. Micro-Loan Cash-Out ────────────────────────────────────────────────────

class MicroLoanCashoutScenario(BaseFraudScenario):
    """
    Loan hits victim card from a bank MFO → within 30 seconds the
    exact same amount is P2P-ed out to a virtual mule card.
    """
    SCENARIO_NAME = "microloan_cashout"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        for _ in range(n):
            victim = self._random_victim(min_balance=0)
            if not victim:
                continue

            loan_amt = self.rng.choice(config.MICROLOAN_AMOUNTS)
            base_dt  = self._random_dt(sim_start, sim_end)
            base_dt  = base_dt.replace(hour=self.rng.randint(9, 20))

            # Step 1: Incoming loan (represented as a P2P from bank MFO)
            # We model the bank as a special "sender" card; in practice
            # the MFO account is the source — we mark receiver as victim.
            # We add this as an inbound marker transaction.
            loan_device = make_device_id(
                self.rng.choice(config.LOAN_MFO_CODES)
            )
            inbound_ts = base_dt

            # Dummy mule card for the "bank" side (or we re-use a card)
            mule_card = self.rng.choice(self._active_cards)
            mule_card.bank_mfo = self.rng.choice(config.LOAN_MFO_CODES)

            # Mark inbound as fraud too (part of the same incident)
            txns.append(self._fraud_tx(
                sender_card=mule_card,
                amount_uzs=loan_amt,
                timestamp=inbound_ts,
                channel="P2P",
                device_id=loan_device,
                is_new_device=True,
                session_duration=None,
                description="Kredit o'tkazma",
                lat_long=self._coords_for(self._user_region(victim)),
                receiver_card=victim,
            ))

            victim.balance += loan_amt

            # Step 2: Immediate drain (< 30 seconds)
            drain_ts = add_seconds(inbound_ts,
                                   self.rng.randint(5, config.MICROLOAN_CASHOUT_SECONDS))
            attacker_device = make_device_id()

            virtual = self.rng.choice(self._virtual_cards) \
                      if self._virtual_cards else None

            txns.append(self._fraud_tx(
                sender_card=victim,
                amount_uzs=loan_amt,
                timestamp=drain_ts,
                channel="P2P",
                device_id=attacker_device,
                is_new_device=True,
                session_duration=self.rng.randint(1, 5),
                description="Ko'chirish",
                lat_long=self._coords_for(
                    self._different_region(self._user_region(victim))[0]
                ),
                receiver_card=virtual,
            ))

            victim.balance = max(0.0, victim.balance - loan_amt)

        return txns


# ─── 5. Holiday Shell Merchant ────────────────────────────────────────────────

class HolidayShellScenario(BaseFraudScenario):
    """
    Fake POS merchant (MCC 5947 – Gifts) processes 100 transactions
    in 1 hour on March 8.  All sender cards are from different regions
    than the merchant (key anomaly signal).
    """
    SCENARIO_NAME = "holiday_shell"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        # Construct the shell merchant (Tashkent-based flower shop)
        shell_merchant = Merchant(
            merchant_id=new_uuid(),
            merchant_name="Humo Flowers Premium",
            mcc_code=5947,
            region="Tashkent",
            is_online=False,
        )
        self.merchants.append(shell_merchant)

        # March 8 of the configured year
        march8 = datetime(config.MARCH_8_YEAR, 3, 8, 10, 0, 0)
        if not (sim_start <= march8.date() < sim_end):
            # Fallback to any date in window if March 8 is out of range
            march8 = self._random_dt(sim_start, sim_end).replace(hour=10, minute=0)

        # POS terminal device (shared by shell merchant)
        terminal_device = make_device_id(f"shell_{shell_merchant.merchant_id}")

        burst_count = config.HOLIDAY_SHELL_BURST_COUNT
        window_secs = config.HOLIDAY_SHELL_BURST_HOURS * 3600

        # Pick cards from NON-Tashkent regions
        remote_cards = [c for c in self._active_cards
                        if self._user_region(c) != "Tashkent"]
        if not remote_cards:
            remote_cards = self._active_cards

        for i in range(burst_count):
            offset = int(i * window_secs / burst_count
                         + self.rng.uniform(0, window_secs / burst_count / 2))
            ts = add_seconds(march8, offset)

            card = self.rng.choice(remote_cards)
            amt  = self.rng.uniform(50_000, 500_000)

            lat, lon = jitter_coords(
                *config.UZBEKISTAN_REGIONS["Tashkent"], rng=self.rng
            )

            txns.append(self._fraud_tx(
                sender_card=card,
                amount_uzs=amt,
                timestamp=ts,
                channel="POS",
                device_id=terminal_device,
                is_new_device=False,
                session_duration=None,
                description="8-mart sovg'a",
                lat_long=coords_to_str(lat, lon),
                merchant=shell_merchant,
            ))

        return txns


# ─── 6. Pensioner Trap ────────────────────────────────────────────────────────

class PensionerTrapScenario(BaseFraudScenario):
    """
    Target: Humo cards belonging to users born before 1960.
    Victim's history: only ATM + grocery POS.
    Attack: sudden Web transaction to a foreign/crypto site.
    """
    SCENARIO_NAME = "pensioner_trap"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []
        senior_cutoff = date(1960, 1, 1)

        # Find senior Humo cards
        senior_pool = [
            c for c in self._humo_cards
            if (u := self._user_map.get(c.user_id)) and
               u.birth_date < senior_cutoff and
               c.balance > 500_000
        ]
        if not senior_pool:
            senior_pool = self._humo_cards

        for _ in range(n):
            if not senior_pool:
                break
            victim = self.rng.choice(senior_pool)
            base_dt = self._random_dt(sim_start, sim_end)

            # Attack from a completely different region
            home = self._user_region(victim)
            atk_region, atk_coords = self._different_region(home)
            lat, lon = jitter_coords(*atk_coords, rng=self.rng)

            attacker_device = make_device_id()
            amt = self.rng.uniform(500_000, min(victim.balance * 0.90, 3_000_000))

            # Web purchase (foreign or crypto site)
            online_merchant = self.rng.choice(
                [m for m in self.merchants if m.is_online] or self.merchants
            )

            txns.append(self._fraud_tx(
                sender_card=victim,
                amount_uzs=amt,
                timestamp=base_dt,
                channel="Web",
                device_id=attacker_device,
                is_new_device=True,
                session_duration=self.rng.randint(3, 15),
                description="Online xarid",
                lat_long=coords_to_str(lat, lon),
                merchant=online_merchant,
            ))

            victim.balance = max(0.0, victim.balance - amt)

        return txns


# ─── 7. Rapid Funneling (The Chain) ──────────────────────────────────────────

class RapidFunnelingScenario(BaseFraudScenario):
    """
    3-hop money laundering chain:
      Card A (victim) → Card B (Mule 1) within 5 min
      Card B → Card C (Mule 2) within 5 min
      Card C → ATM cash-out within 10 min
    """
    SCENARIO_NAME = "rapid_funneling"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        for _ in range(n):
            amt = self.rng.uniform(2_000_000, 7_000_000)
            card_a = self._random_victim(min_balance=amt)
            if not card_a:
                continue

            # Pick two distinct mule cards
            mule_pool = [c for c in self._active_cards
                         if c.card_id != card_a.card_id]
            if len(mule_pool) < 2:
                continue
            card_b, card_c = self.rng.sample(mule_pool, 2)

            base_dt = self._random_dt(sim_start, sim_end)
            dev_a   = self.rng.choice(card_a.known_devices) \
                      if card_a.known_devices else make_device_id()
            dev_b   = make_device_id()
            dev_c   = make_device_id()

            ts_ab = base_dt
            ts_bc = add_minutes(ts_ab, self.rng.randint(1, config.CHAIN_A_TO_B_MINUTES))
            ts_c_atm = add_minutes(ts_bc, self.rng.randint(3, config.CHAIN_B_TO_C_MINUTES))

            # Hop 1: A → B
            txns.append(self._fraud_tx(
                sender_card=card_a,
                amount_uzs=amt,
                timestamp=ts_ab,
                channel="P2P",
                device_id=dev_a,
                is_new_device=False,
                session_duration=self.rng.randint(2, 15),
                description="Ko'chirish",
                lat_long=self._coords_for(self._user_region(card_a)),
                receiver_card=card_b,
            ))
            card_a.balance = max(0.0, card_a.balance - amt)
            card_b.balance += amt

            # Hop 2: B → C
            txns.append(self._fraud_tx(
                sender_card=card_b,
                amount_uzs=amt,
                timestamp=ts_bc,
                channel="P2P",
                device_id=dev_b,
                is_new_device=True,
                session_duration=self.rng.randint(1, 8),
                description=None,
                lat_long=self._coords_for(
                    self._different_region(self._user_region(card_b))[0]
                ),
                receiver_card=card_c,
            ))
            card_b.balance = max(0.0, card_b.balance - amt)
            card_c.balance += amt

            # Hop 3: C → ATM cash-out
            atm_pool = [m for m in self.merchants if m.mcc_code == 6011]
            atm_merchant = self.rng.choice(atm_pool) if atm_pool else None

            txns.append(self._fraud_tx(
                sender_card=card_c,
                amount_uzs=amt,
                timestamp=ts_c_atm,
                channel="ATM",
                device_id=dev_c,
                is_new_device=True,
                session_duration=None,
                description="Naqd pul",
                lat_long=self._coords_for(
                    self._different_region(self._user_region(card_c))[0]
                ),
                merchant=atm_merchant,
            ))
            card_c.balance = max(0.0, card_c.balance - amt)

        return txns


# ─── 8. Salami Attack (Limit Testing) ────────────────────────────────────────

class SalamiAttackScenario(BaseFraudScenario):
    """
    Attacker probes limits with 3-5 failed transactions of decreasing
    amounts, then succeeds with a smaller amount.
    """
    SCENARIO_NAME = "salami_attack"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        for _ in range(n):
            victim = self._random_victim(min_balance=1_000_000)
            if not victim:
                continue

            base_dt = self._random_dt(sim_start, sim_end)
            attacker_device = make_device_id()
            lat_long = self._coords_for(
                self._different_region(self._user_region(victim))[0]
            )

            # Failed probe attempts
            fail_amounts = config.SALAMI_FAIL_AMOUNTS.copy()
            self.rng.shuffle(fail_amounts)
            n_probes = self.rng.randint(3, 5)

            for i, fail_amt in enumerate(fail_amounts[:n_probes]):
                probe_ts = add_seconds(base_dt, i * self.rng.randint(10, 40))
                txns.append(self._fraud_tx(
                    sender_card=victim,
                    amount_uzs=fail_amt,
                    timestamp=probe_ts,
                    channel=self.rng.choice(["Web", "P2P"]),
                    device_id=attacker_device,
                    is_new_device=(i == 0),
                    session_duration=self.rng.randint(1, 5),
                    description=None,
                    lat_long=lat_long,
                    status="Failed",
                ))

            # Successful transaction
            success_amt = self.rng.uniform(*config.SALAMI_SUCCESS_RANGE)
            success_ts  = add_seconds(base_dt, n_probes * 35 + self.rng.randint(5, 20))

            receiver = self.rng.choice(self._virtual_cards) \
                       if self._virtual_cards else None

            txns.append(self._fraud_tx(
                sender_card=victim,
                amount_uzs=success_amt,
                timestamp=success_ts,
                channel=self.rng.choice(["Web", "P2P"]),
                device_id=attacker_device,
                is_new_device=False,
                session_duration=self.rng.randint(2, 10),
                description=None,
                lat_long=lat_long,
                receiver_card=receiver,
                status="Success",
            ))

            victim.balance = max(0.0, victim.balance - success_amt)

        return txns


# ─── 9. Account Takeover (ATO) ───────────────────────────────────────────────

class AccountTakeoverScenario(BaseFraudScenario):
    """
    Attacker brute-forces or uses leaked credentials to link a card to
    a new device, probes with 0/100 UZS balance checks, then drains.
    """
    SCENARIO_NAME = "account_takeover"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        for _ in range(n):
            victim = self._random_victim(min_balance=500_000)
            if not victim:
                continue

            base_dt         = self._random_dt(sim_start, sim_end)
            attacker_device = make_device_id()
            lat_long        = self._coords_for(
                self._different_region(self._user_region(victim))[0]
            )

            n_probes = self.rng.randint(*config.ATO_PROBE_COUNT_RANGE)

            # Phase 1: Balance / card verification probes
            for i in range(n_probes):
                probe_amt = self.rng.choice(config.ATO_PROBE_AMOUNTS)
                probe_ts  = add_seconds(base_dt, i * self.rng.randint(5, 30))

                txns.append(self._fraud_tx(
                    sender_card=victim,
                    amount_uzs=probe_amt,
                    timestamp=probe_ts,
                    channel="Web",
                    device_id=attacker_device,
                    is_new_device=(i == 0),
                    session_duration=self.rng.randint(1, 4),
                    description="Balance check",
                    lat_long=lat_long,
                    status="Success",
                ))

            # Phase 2: Max-limit P2P transfer
            drain_amt = victim.balance * self.rng.uniform(0.85, 0.99)
            drain_ts  = add_seconds(base_dt, n_probes * 20 + self.rng.randint(10, 60))

            receiver = self.rng.choice(self._virtual_cards) \
                       if self._virtual_cards else None

            txns.append(self._fraud_tx(
                sender_card=victim,
                amount_uzs=drain_amt,
                timestamp=drain_ts,
                channel="P2P",
                device_id=attacker_device,
                is_new_device=False,
                session_duration=self.rng.randint(2, 8),
                description=None,
                lat_long=lat_long,
                receiver_card=receiver,
            ))

            victim.balance = max(0.0, victim.balance - drain_amt)

        return txns


# ─── 10. Telegram Scam ("Family Help") ───────────────────────────────────────

class TelegramScamScenario(BaseFraudScenario):
    """
    Hacker uses a compromised Telegram account to request money from
    relatives.  Receiver is a Virtual Card or brand-new card (< 48 h old).
    Sender has no previous history with this receiver.
    """
    SCENARIO_NAME = "telegram_scam"

    def generate(self, n: int, sim_start: date, sim_end: date) -> list[Transaction]:
        txns: list[Transaction] = []

        sim_start_dt = datetime(sim_start.year, sim_start.month, sim_start.day)

        # Build pool of "fresh" receiver cards (< 48 h old or virtual)
        fresh_cards = [
            c for c in self._active_cards
            if c.is_virtual or
               (sim_start_dt - c.created_at).total_seconds() < 48 * 3600
        ]
        if not fresh_cards:
            fresh_cards = self._virtual_cards or self._active_cards

        for _ in range(n):
            sender = self._random_victim(min_balance=200_000)
            if not sender:
                continue

            receiver = self.rng.choice(fresh_cards)
            if receiver.card_id == sender.card_id:
                continue

            base_dt = self._random_dt(sim_start, sim_end)
            device  = self.rng.choice(sender.known_devices) \
                      if sender.known_devices else make_device_id()

            amt = self.rng.uniform(200_000, min(sender.balance * 0.50, 2_000_000))
            desc = self.rng.choice(config.TELEGRAM_SCAM_DESCRIPTIONS)

            txns.append(self._fraud_tx(
                sender_card=sender,
                amount_uzs=amt,
                timestamp=base_dt,
                channel="P2P",
                device_id=device,
                is_new_device=False,       # uses victim's known device
                session_duration=self.rng.randint(20, 90),
                description=desc,
                lat_long=self._coords_for(self._user_region(sender)),
                receiver_card=receiver,
            ))

            sender.balance = max(0.0, sender.balance - amt)

        return txns


# ─── Registry ─────────────────────────────────────────────────────────────────

ALL_SCENARIOS: list[type[BaseFraudScenario]] = [
    SocialEngineeringScenario,
    SmurfingScenario,
    RemoteAccessScenario,
    MicroLoanCashoutScenario,
    HolidayShellScenario,
    PensionerTrapScenario,
    RapidFunnelingScenario,
    SalamiAttackScenario,
    AccountTakeoverScenario,
    TelegramScamScenario,
]

SCENARIO_MAP: dict[str, type[BaseFraudScenario]] = {
    cls.SCENARIO_NAME: cls for cls in ALL_SCENARIOS
}
