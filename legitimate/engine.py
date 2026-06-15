"""
legitimate/engine.py
---------------------
Orchestrates the agent-based simulation for all legitimate users.

Assigns agents to cards (with correct region lookup from User),
runs each agent over the simulation window, and collects all resulting
transactions into a single list.
"""

from __future__ import annotations
import random
from datetime import date
from typing import Callable, Optional

from tqdm import tqdm

from models.schema import User, Card, Merchant, Transaction
from legitimate.agent import UserAgent


def run_legitimate_simulation(
    users:     list[User],
    cards:     list[Card],
    merchants: list[Merchant],
    sim_start: date,
    sim_end:   date,
    rng:       random.Random,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> list[Transaction]:
    """
    Run the full legitimate simulation.

    For every *active* card we create a UserAgent and let it produce
    transactions over [sim_start, sim_end).  The user's region is
    injected into the agent's FinancialProfile so geo-coordinates
    reflect actual home locations.

    Args:
        progress_callback: optional ``(current, total)`` callable invoked
            after each card. When provided, the tqdm progress bar is
            suppressed (the caller is expected to render its own UI).
            This is what the API worker uses to surface live progress.

    Returns a flat list of Transaction objects (is_fraud=False).
    """

    # Build a fast user_id → region lookup
    user_region: dict[str, str] = {u.user_id: u.region for u in users}

    all_txns: list[Transaction] = []

    # Filter to active cards only
    active_cards = [c for c in cards if c.account_status == "Active"]
    total = len(active_cards)

    print(f"\n[Legitimate Engine] Simulating {total:,} card agents "
          f"over {(sim_end - sim_start).days} days …")

    iterator = active_cards if progress_callback else tqdm(
        active_cards, unit="agent", ncols=80,
    )

    for idx, card in enumerate(iterator):
        # Override the card's region via the user lookup
        region = user_region.get(card.user_id, "Tashkent")
        # Monkey-patch region into a synthetic attribute the agent reads
        card._region_override = region  # type: ignore[attr-defined]

        agent = UserAgent(card=card, merchants=merchants, rng=rng)
        # Override the agent's home region now that it is set up
        agent.profile.home_region = region
        region_coords = {
            "Tashkent":       (41.2995, 69.2401),
            "Samarkand":      (39.6547, 66.9597),
            "Fergana":        (40.3842, 71.7843),
            "Namangan":       (41.0011, 71.6722),
            "Andijan":        (40.7821, 72.3442),
            "Bukhara":        (39.7681, 64.4556),
            "Kashkadarya":    (38.8600, 65.7900),
            "Surkhandarya":   (37.9400, 67.5600),
            "Khorezm":        (41.5222, 60.6166),
            "Navoi":          (40.0840, 65.3792),
            "Syrdarya":       (40.8397, 68.6663),
            "Jizzakh":        (40.1158, 67.8422),
            "Karakalpakstan": (43.7662, 59.6773),
        }
        coords = region_coords.get(region, (41.2995, 69.2401))
        agent.profile.home_lat = coords[0]
        agent.profile.home_lon = coords[1]

        txns = agent.run(sim_start, sim_end)
        all_txns.extend(txns)

        if progress_callback is not None:
            progress_callback(idx + 1, total)

    print(f"[Legitimate Engine] Generated {len(all_txns):,} legitimate transactions.")
    return all_txns
