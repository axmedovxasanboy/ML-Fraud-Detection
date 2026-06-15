"""
Fraud trail — explains *why* a specific transaction was labeled as fraud by
exposing the surrounding activity from the database.

All "history" endpoints are user-scoped (across every card the user owns), not
card-scoped, so the trail reflects what the *person* was doing, not just one
card. Each section is its own endpoint so the frontend can lazy-load only what
the analyst expands.

Endpoints:
  GET /api/fraud/{tx_id}/summary
  GET /api/fraud/{tx_id}/account
  GET /api/fraud/{tx_id}/history          subject=sender|receiver, direction=before|after
  GET /api/fraud/{tx_id}/receiver-profile
  GET /api/fraud/{tx_id}/counterparties   distinct senders that paid into any
                                          of the sender-user's cards
"""

from __future__ import annotations
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Card, Transaction, User
from ..schemas import CardOut, Page, TransactionOut, UserOut

router = APIRouter(prefix="/api/fraud", tags=["fraud-trail"])


# ─── Schemas ──────────────────────────────────────────────────────────────────

class Signal(BaseModel):
    label: str
    value: str
    severity: str  # "high" | "medium" | "info"


class FraudSummaryOut(BaseModel):
    transaction: TransactionOut
    signals: list[Signal]
    scenario_explanation: Optional[str] = None


class AccountContextOut(BaseModel):
    sender_card: CardOut
    sender_user: UserOut
    receiver_card: Optional[CardOut] = None
    receiver_user: Optional[UserOut] = None
    account_age_days: int
    sender_card_count: int
    receiver_card_count: Optional[int] = None


class ReceiverProfileOut(BaseModel):
    user: UserOut
    cards: list[CardOut]
    primary_card_id: str  # the card actually used in the flagged tx


class CounterpartyOut(BaseModel):
    card: CardOut
    user: UserOut
    inbound_count: int
    inbound_sum_uzs: float


class CounterpartiesOut(BaseModel):
    items: list[CounterpartyOut]
    window_minutes: int


# ─── Per-scenario explanation copy ────────────────────────────────────────────

SCENARIO_EXPLANATION = {
    "social_engineering":
        "Attacker phones the victim, captures the OTP, then logs in on a brand-new "
        "device and drains 80-90% of the balance within ~60 seconds.",
    "smurfing":
        "20-30 senders each push 500K-2M UZS to the same card inside a 6-hour window. "
        "Total stays just under the 30M reporting threshold.",
    "remote_access":
        "Malicious APK gives the attacker session control during 02:00-04:00. "
        "Sessions are under 5 seconds and geo doesn't match the device's usual location.",
    "microloan_cashout":
        "A loan inbound is forwarded out within 30 seconds — same amount, virtual-card "
        "receiver, near-zero session duration.",
    "holiday_shell":
        "March 8 burst at MCC 5947: 100+ tx/hour from senders outside the merchant's region.",
    "pensioner_trap":
        "Elderly Humo cardholder makes a first-ever Web channel transaction at high value.",
    "rapid_funneling":
        "A → B within 5 min, B → C within 5 min, C → ATM within 10 min. Funds chain "
        "through multiple accounts to obscure origin.",
    "salami_attack":
        "Multiple Failed probe transactions at large amounts (10M, 5M, 3M) followed by "
        "a smaller Successful tx that slips under the limit.",
    "account_takeover":
        "New device + 10-15 zero/100 UZS probe transactions, then a max-limit P2P drain.",
    "telegram_scam":
        "Description 'Qarz', receiver is a virtual card or registered <48h ago, no "
        "prior history between sender and receiver.",
}


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _get_tx(db: Session, tx_id: str) -> Transaction:
    obj = db.get(Transaction, tx_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return obj


def _user_card_ids(db: Session, user_id: str) -> list[str]:
    return [
        cid for (cid,) in db.execute(
            select(Card.card_id).where(Card.user_id == user_id)
        ).all()
    ]


def _resolve_subject_user_id(db: Session, tx: Transaction, subject: str) -> Optional[str]:
    """Returns the user_id of the chosen subject (sender or receiver), or None
    if the receiver was requested but the tx has no receiver."""
    if subject == "sender":
        card = db.get(Card, tx.sender_card_id)
        if not card:
            raise HTTPException(404, "Sender card not found")
        return card.user_id
    # receiver
    if not tx.receiver_card_id:
        return None
    card = db.get(Card, tx.receiver_card_id)
    if not card:
        raise HTTPException(404, "Receiver card not found")
    return card.user_id


def _build_signals(tx: Transaction, sender_card: Card) -> list[Signal]:
    out: list[Signal] = []
    if tx.is_new_device:
        out.append(Signal(label="New device", value="yes", severity="high"))
    if tx.session_duration is not None and tx.session_duration < 5:
        out.append(Signal(
            label="Session duration",
            value=f"{tx.session_duration}s (suspiciously short)",
            severity="high",
        ))
    if tx.status == "Failed":
        out.append(Signal(label="Status", value="Failed", severity="medium"))
    if tx.channel:
        out.append(Signal(label="Channel", value=tx.channel, severity="info"))
    if tx.timestamp.hour < 5:
        out.append(Signal(
            label="Timestamp",
            value=f"{tx.timestamp.strftime('%H:%M')} (off-hours)",
            severity="medium",
        ))
    if tx.description:
        out.append(Signal(label="Description", value=tx.description, severity="info"))

    age_days = (tx.timestamp - sender_card.created_at).total_seconds() / 86400.0
    if age_days < 2:
        out.append(Signal(
            label="Account age at tx",
            value=f"{age_days:.1f} days (very new)",
            severity="high",
        ))

    out.append(Signal(
        label="Amount",
        value=f"{tx.amount_uzs:,.0f} UZS",
        severity="info",
    ))
    return out


# ─── Endpoints ────────────────────────────────────────────────────────────────

@router.get("/{tx_id}/summary", response_model=FraudSummaryOut)
def fraud_summary(tx_id: str, db: Session = Depends(get_db)):
    tx = _get_tx(db, tx_id)
    sender_card = db.get(Card, tx.sender_card_id)
    if not sender_card:
        raise HTTPException(status_code=404, detail="Sender card not found")

    return FraudSummaryOut(
        transaction=TransactionOut.model_validate(tx),
        signals=_build_signals(tx, sender_card),
        scenario_explanation=SCENARIO_EXPLANATION.get(tx.fraud_scenario or ""),
    )


@router.get("/{tx_id}/account", response_model=AccountContextOut)
def fraud_account(tx_id: str, db: Session = Depends(get_db)):
    tx = _get_tx(db, tx_id)
    sender_card = db.get(Card, tx.sender_card_id)
    if not sender_card:
        raise HTTPException(status_code=404, detail="Sender card not found")
    sender_user = db.get(User, sender_card.user_id)
    if not sender_user:
        raise HTTPException(status_code=404, detail="Sender user not found")

    sender_card_count = db.execute(
        select(func.count()).select_from(Card).where(Card.user_id == sender_user.user_id)
    ).scalar_one()

    receiver_card = None
    receiver_user = None
    receiver_card_count: Optional[int] = None
    if tx.receiver_card_id:
        receiver_card = db.get(Card, tx.receiver_card_id)
        if receiver_card:
            receiver_user = db.get(User, receiver_card.user_id)
            receiver_card_count = db.execute(
                select(func.count()).select_from(Card).where(Card.user_id == receiver_card.user_id)
            ).scalar_one()

    age_days = max(0, (tx.timestamp - sender_card.created_at).days)

    return AccountContextOut(
        sender_card=CardOut.model_validate(sender_card),
        sender_user=UserOut.model_validate(sender_user),
        receiver_card=CardOut.model_validate(receiver_card) if receiver_card else None,
        receiver_user=UserOut.model_validate(receiver_user) if receiver_user else None,
        account_age_days=age_days,
        sender_card_count=sender_card_count,
        receiver_card_count=receiver_card_count,
    )


@router.get("/{tx_id}/history", response_model=Page)
def fraud_history(
    tx_id: str,
    subject: str = Query("sender", pattern="^(sender|receiver)$"),
    direction: str = Query("before", pattern="^(before|after|all)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    min_amount: Optional[float] = Query(None, ge=0),
    max_amount: Optional[float] = Query(None, ge=0),
    fraud_only: Optional[bool] = None,
    status: Optional[str] = None,
    channel: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """
    Paginated transactions for the chosen subject user (across all their cards),
    relative to the flagged tx's timestamp.

    Includes both directions (txs where the user is sender OR receiver) so the
    UI shows the user's full activity, not just one direction.
    """
    tx = _get_tx(db, tx_id)
    user_id = _resolve_subject_user_id(db, tx, subject)
    if user_id is None:
        return Page(total=0, limit=limit, offset=offset, items=[])

    card_ids = _user_card_ids(db, user_id)
    if not card_ids:
        return Page(total=0, limit=limit, offset=offset, items=[])

    base = and_(
        or_(
            Transaction.sender_card_id.in_(card_ids),
            Transaction.receiver_card_id.in_(card_ids),
        ),
        Transaction.tx_id != tx.tx_id,
    )

    if direction == "before":
        base = and_(base, Transaction.timestamp < tx.timestamp)
    elif direction == "after":
        base = and_(base, Transaction.timestamp > tx.timestamp)

    if min_amount is not None:
        base = and_(base, Transaction.amount_uzs >= min_amount)
    if max_amount is not None:
        base = and_(base, Transaction.amount_uzs <= max_amount)
    if fraud_only:
        base = and_(base, Transaction.is_fraud.is_(True))
    if status:
        base = and_(base, Transaction.status == status)
    if channel:
        base = and_(base, Transaction.channel == channel)

    total = db.execute(
        select(func.count()).select_from(Transaction).where(base)
    ).scalar_one()

    # "before" lists most-recent-first (closest to the flagged tx); "after"
    # lists chronologically forward so the cash-out leg reads naturally.
    order_clause = (
        Transaction.timestamp.desc() if direction == "before"
        else Transaction.timestamp.asc()
    )

    rows = db.execute(
        select(Transaction).where(base)
        .order_by(order_clause)
        .limit(limit).offset(offset)
    ).scalars().all()

    return Page(
        total=total, limit=limit, offset=offset,
        items=[TransactionOut.model_validate(r).model_dump(mode="json") for r in rows],
    )


@router.get("/{tx_id}/receiver-profile", response_model=ReceiverProfileOut)
def fraud_receiver_profile(tx_id: str, db: Session = Depends(get_db)):
    tx = _get_tx(db, tx_id)
    if not tx.receiver_card_id:
        raise HTTPException(status_code=404, detail="Transaction has no receiver")
    primary = db.get(Card, tx.receiver_card_id)
    if not primary:
        raise HTTPException(status_code=404, detail="Receiver card not found")
    user = db.get(User, primary.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Receiver user not found")

    cards = db.execute(
        select(Card).where(Card.user_id == primary.user_id).order_by(Card.created_at)
    ).scalars().all()

    return ReceiverProfileOut(
        user=UserOut.model_validate(user),
        cards=[CardOut.model_validate(c) for c in cards],
        primary_card_id=primary.card_id,
    )


@router.get("/{tx_id}/counterparties", response_model=CounterpartiesOut)
def fraud_counterparties(
    tx_id: str,
    window_minutes: int = Query(360, ge=1, le=10_080),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """
    Distinct senders that paid into ANY of the sender-user's cards during the
    window before the flagged tx. User-scoped (not card-scoped) so smurfing /
    funneling patterns spread across multiple cards still surface.
    """
    tx = _get_tx(db, tx_id)
    sender_card = db.get(Card, tx.sender_card_id)
    if not sender_card:
        raise HTTPException(status_code=404, detail="Sender card not found")

    user_card_ids = _user_card_ids(db, sender_card.user_id)
    cutoff = tx.timestamp - timedelta(minutes=window_minutes)

    inbound = db.execute(
        select(Transaction).where(
            and_(
                Transaction.receiver_card_id.in_(user_card_ids),
                Transaction.timestamp < tx.timestamp,
                Transaction.timestamp >= cutoff,
                Transaction.sender_card_id.is_not(None),
                Transaction.tx_id != tx.tx_id,
            )
        )
    ).scalars().all()

    agg: dict[str, dict] = {}
    for r in inbound:
        a = agg.setdefault(r.sender_card_id, {"count": 0, "sum": 0.0})
        a["count"] += 1
        a["sum"] += float(r.amount_uzs)

    sorted_ids = sorted(agg.items(), key=lambda kv: kv[1]["count"], reverse=True)[:limit]

    items: list[CounterpartyOut] = []
    for card_id, stats in sorted_ids:
        card = db.get(Card, card_id)
        if not card:
            continue
        user = db.get(User, card.user_id)
        if not user:
            continue
        items.append(CounterpartyOut(
            card=CardOut.model_validate(card),
            user=UserOut.model_validate(user),
            inbound_count=stats["count"],
            inbound_sum_uzs=stats["sum"],
        ))

    return CounterpartiesOut(items=items, window_minutes=window_minutes)
