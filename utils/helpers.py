"""
utils/helpers.py
----------------
Stateless utility functions shared across all generators.
"""

from __future__ import annotations
import hashlib
import math
import random
import uuid
from datetime import datetime, timedelta
from typing import Optional

import numpy as np


# ─── Identifiers ─────────────────────────────────────────────────────────────

def new_uuid() -> str:
    """Generate a random UUID4 string."""
    return str(uuid.uuid4())


def make_device_id(seed: Optional[str] = None) -> str:
    """
    Return a deterministic SHA-256 device fingerprint if seed is given,
    otherwise generate a random one.  Mirrors real mobile device hashes.
    """
    if seed:
        return hashlib.sha256(seed.encode()).hexdigest()[:32]
    return hashlib.sha256(uuid.uuid4().bytes).hexdigest()[:32]


def make_card_number(prefix: str, rng: random.Random) -> str:
    """
    Build a 16-digit card number starting with the given prefix (e.g. '8600').
    The remaining 12 digits are random.
    """
    suffix = "".join(str(rng.randint(0, 9)) for _ in range(12))
    return prefix + suffix


# ─── Geo ─────────────────────────────────────────────────────────────────────

def jitter_coords(lat: float, lon: float,
                  radius_km: float = 15.0,
                  rng: Optional[random.Random] = None) -> tuple[float, float]:
    """
    Add Gaussian noise to coordinates (simulates GPS inaccuracy / movement
    within the same city).  radius_km ≈ 1-sigma spread.
    """
    r = rng or random
    delta_lat = r.gauss(0, radius_km / 111.0)
    delta_lon = r.gauss(0, radius_km / (111.0 * math.cos(math.radians(lat))))
    return round(lat + delta_lat, 6), round(lon + delta_lon, 6)


def coords_to_str(lat: float, lon: float) -> str:
    return f"{lat},{lon}"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two points in kilometres."""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# ─── Time helpers ─────────────────────────────────────────────────────────────

def poisson_hour(mean_hour: float, rng: random.Random) -> int:
    """
    Sample hour-of-day from a wrapped Poisson-like distribution
    centred on mean_hour.  Returns integer 0-23.
    """
    raw = int(rng.gauss(mean_hour, 1.5)) % 24
    return max(0, min(23, raw))


def random_time_in_range(base_dt: datetime,
                          hour_start: int, hour_end: int,
                          rng: random.Random) -> datetime:
    """Return a datetime with hour uniformly in [hour_start, hour_end)."""
    h = rng.randint(hour_start, hour_end - 1)
    m = rng.randint(0, 59)
    s = rng.randint(0, 59)
    return base_dt.replace(hour=h, minute=m, second=s, microsecond=0)


def add_seconds(dt: datetime, seconds: int) -> datetime:
    return dt + timedelta(seconds=seconds)


def add_minutes(dt: datetime, minutes: int) -> datetime:
    return dt + timedelta(minutes=minutes)


def add_hours(dt: datetime, hours: float) -> datetime:
    return dt + timedelta(hours=hours)


# ─── Statistics ───────────────────────────────────────────────────────────────

def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def sample_income(rng: random.Random, buckets: list[tuple]) -> float:
    """
    Pick a monthly income from weighted buckets.
    Each bucket: (min_uzs, max_uzs, weight)
    """
    weights = [b[2] for b in buckets]
    chosen = rng.choices(buckets, weights=weights, k=1)[0]
    return rng.uniform(chosen[0], chosen[1])


def trunc_normal(mu: float, sigma: float, lo: float, hi: float,
                 rng: random.Random) -> float:
    """Truncated normal sample."""
    while True:
        v = rng.gauss(mu, sigma)
        if lo <= v <= hi:
            return v
