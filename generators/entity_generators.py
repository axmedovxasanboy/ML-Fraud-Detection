"""
generators/entity_generators.py
--------------------------------
Factories for User, Card, and Merchant objects.
Uses Faker for realistic Uzbek-flavoured synthetic names and data.
"""

from __future__ import annotations
import random
from datetime import datetime, date, timedelta
from typing import Optional

from faker import Faker

import config
from models.schema import User, Card, Merchant
from utils.helpers import (
    new_uuid, make_card_number, make_device_id, sample_income,
)

# Faker locale – 'ru_RU' gives Cyrillic names which are common in Uzbekistan;
# we supplement with a Latin-Uzbek name list for diversity.
_FAKER_RU = Faker("ru_RU")
_FAKER_EN = Faker("en_US")

_UZ_FIRST_M = [
    "Bobur", "Jasur", "Nodir", "Sardor", "Ulugbek", "Sherzod", "Dilshod",
    "Firdavs", "Mirzo", "Akbar", "Behruz", "Doniyor", "Eldor", "Farruх",
    "Husan", "Ibrohim", "Jamshid", "Kamol", "Lochinbek", "Mansur",
]
_UZ_FIRST_F = [
    "Malika", "Nargiza", "Ozoda", "Parizod", "Rohila", "Sarvinoz",
    "Umida", "Vasila", "Xilola", "Yulduz", "Zulfiya", "Aziza",
    "Barno", "Dilorom", "Feruza", "Gavhar", "Hulkar", "Iroda",
    "Kamola", "Lola",
]
_UZ_LAST = [
    "Karimov", "Rahimov", "Xasanov", "Toshmatov", "Yusupov",
    "Mirzayev", "Qodirov", "Ergashev", "Nazarov", "Sultonov",
    "Holmatov", "Ismoilov", "Jalolov", "Abdullayev", "Botirov",
]


def _uz_name(gender: str, rng: random.Random) -> str:
    first = rng.choice(_UZ_FIRST_M if gender == "M" else _UZ_FIRST_F)
    last  = rng.choice(_UZ_LAST)
    # feminine last names end with 'a'
    if gender == "F" and not last.endswith("a"):
        last = last + "a"
    return f"{last} {first}"


# ─── User Generator ───────────────────────────────────────────────────────────

def generate_users(n: int, rng: random.Random,
                   sim_start: date, sim_end: date) -> list[User]:
    """
    Generate `n` synthetic users.

    * gender split ≈ 55 % M / 45 % F (approximate adult banking population).
    * birth_date: ages 18–75, with slight senior weighting for Humo scenarios.
    * registration_date: within 2 years before sim_start.
    """
    users: list[User] = []
    reg_earliest = datetime(sim_start.year - 2, 1, 1)
    reg_latest   = datetime(sim_start.year, sim_start.month, sim_start.day)

    for _ in range(n):
        gender = rng.choices(["M", "F"], weights=[55, 45])[0]
        full_name = _uz_name(gender, rng)

        # Age distribution: 18-75, weighted toward working age (25-55)
        age_weights = []
        for age in range(18, 76):
            if 25 <= age <= 55:
                age_weights.append(3)
            elif 18 <= age < 25:
                age_weights.append(1.5)
            else:
                age_weights.append(1)
        age = rng.choices(range(18, 76), weights=age_weights)[0]
        bday = date(sim_start.year - age,
                    rng.randint(1, 12),
                    rng.randint(1, 28))

        region = rng.choice(config.REGIONS)

        # Registration date: random within the 2-year window
        reg_delta = int((reg_latest - reg_earliest).total_seconds())
        reg_dt = reg_earliest + timedelta(seconds=rng.randint(0, reg_delta))

        users.append(User(
            user_id=new_uuid(),
            full_name=full_name,
            gender=gender,
            birth_date=bday,
            region=region,
            registration_date=reg_dt,
        ))
    return users


# ─── Card Generator ───────────────────────────────────────────────────────────

def generate_cards(
    users: list[User],
    rng: random.Random,
    sim_start: date,
    cards_per_user_range: tuple[int, int] = (1, 3),
) -> list[Card]:
    """
    For each user, generate 1-3 cards.

    Design decisions:
    * If user has ≥2 cards: one Uzcard + one Humo (mirrors real Uzbek pattern).
    * Seniors (born before 1960): always get a Humo card (pension card).
    * ~8 % of cards are virtual (higher fraud risk).
    * Balance is set proportional to income so scenarios can drain it realistically.
    """
    cards: list[Card] = []
    senior_cutoff = date(1960, 1, 1)

    for user in users:
        n_cards = rng.randint(*cards_per_user_range)

        is_senior = user.birth_date < senior_cutoff
        if is_senior:
            # Seniors: 1 Humo card (pension), maybe 1 Uzcard
            types_to_create = ["Humo"]
            if n_cards > 1:
                types_to_create.append("Uzcard")
        else:
            # Working-age: balanced mix
            if n_cards == 1:
                types_to_create = [rng.choice(["Uzcard", "Humo"])]
            else:
                types_to_create = ["Uzcard", "Humo"] + \
                                   [rng.choice(["Uzcard", "Humo"])] * (n_cards - 2)

        for card_type in types_to_create[:n_cards]:
            prefix = config.CARD_PREFIXES[card_type]
            card_number = make_card_number(prefix, rng)
            is_virtual  = rng.random() < 0.08
            bank_mfo    = rng.choice(config.BANK_MFOS)

            # Card created at a random time during simulation or just before
            days_before = rng.randint(0, 365)
            created_at  = datetime(sim_start.year, sim_start.month, sim_start.day) \
                          - timedelta(days=days_before)

            # Synthetic balance (not in DB schema but needed for runtime logic)
            monthly_income = sample_income(rng, config.INCOME_BUCKETS)
            # Balance = 1–3 months of income as savings
            balance = monthly_income * rng.uniform(1.0, 3.0)

            # Assign 1-3 known devices per card
            n_devices = rng.randint(1, 3)
            known_devices = [make_device_id(f"{user.user_id}_{i}") for i in range(n_devices)]

            cards.append(Card(
                card_id=new_uuid(),
                user_id=user.user_id,
                card_number=card_number,
                card_type=card_type,
                is_virtual=is_virtual,
                bank_mfo=bank_mfo,
                monthly_income_sum=0.0,     # starts at 0; updated during simulation
                account_status="Active",
                created_at=created_at,
                balance=balance,
                known_devices=known_devices,
            ))

    return cards


# ─── Merchant Generator ───────────────────────────────────────────────────────

def generate_merchants(n: int, rng: random.Random) -> list[Merchant]:
    """
    Generate `n` merchants spread across regions and MCC codes.

    Weight distribution mirrors real-world merchant density in Uzbekistan:
    * Grocery (5411): 30%
    * Dining (5812): 25%
    * Pharma (5912): 10%
    * Transport (4111): 10%
    * Gifts (5947): 5%
    * Other: 20%
    """
    mcc_weights = {
        5411: 30, 5812: 25, 5912: 10, 4111: 10,
        5947: 5,  5999: 8,  7011: 4,  5045: 4,
        5734: 2,  5651: 2,
    }
    mccs = list(mcc_weights.keys())
    wts  = list(mcc_weights.values())

    merchants: list[Merchant] = []
    for _ in range(n):
        mcc    = rng.choices(mccs, weights=wts)[0]
        region = rng.choice(config.REGIONS)

        name_pool = config.MERCHANT_NAMES_BY_MCC.get(mcc, ["Generic Store"])
        base_name = rng.choice(name_pool)
        # Add region suffix 30% of the time for realism
        if rng.random() < 0.30:
            merchant_name = f"{base_name} ({region})"
        else:
            merchant_name = base_name

        # Online merchants are concentrated in Tashkent / no fixed region
        is_online = mcc in (5045, 5734, 5999) and rng.random() < 0.60

        merchants.append(Merchant(
            merchant_id=new_uuid(),
            merchant_name=merchant_name,
            mcc_code=mcc,
            region=region,
            is_online=is_online,
        ))
    return merchants
