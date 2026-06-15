"""
GET /api/transactions  — paginated list with filters.
GET /api/transactions/{tx_id}
GET /api/transactions/scenarios — distinct fraud_scenario values.
GET /api/transactions/channels  — distinct channels.
"""

from __future__ import annotations
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Transaction
from ..schemas import TransactionOut, Page

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


@router.get("", response_model=Page)
def list_transactions(
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1),
    offset: int = Query(0, ge=0),
    is_fraud: Optional[bool] = None,
    channel: Optional[str] = None,
    fraud_scenario: Optional[str] = None,
    sender_card_id: Optional[str] = None,
    receiver_card_id: Optional[str] = None,
    status: Optional[str] = None,
    search: Optional[str] = Query(None, description="ILIKE match on description"),
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    min_amount: Optional[float] = Query(None, ge=0),
    max_amount: Optional[float] = Query(None, ge=0),
    sort: str = Query("timestamp", pattern="^(timestamp|amount_uzs|fraud_scenario)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
):
    stmt = select(Transaction)
    count_stmt = select(func.count()).select_from(Transaction)

    filters = []
    if is_fraud is not None:
        filters.append(Transaction.is_fraud == is_fraud)
    if channel:
        filters.append(Transaction.channel == channel)
    if fraud_scenario:
        filters.append(Transaction.fraud_scenario == fraud_scenario)
    if sender_card_id:
        filters.append(Transaction.sender_card_id == sender_card_id)
    if receiver_card_id:
        filters.append(Transaction.receiver_card_id == receiver_card_id)
    if status:
        filters.append(Transaction.status == status)
    if search:
        filters.append(Transaction.description.ilike(f"%{search}%"))
    if date_from:
        filters.append(Transaction.timestamp >= date_from)
    if date_to:
        filters.append(Transaction.timestamp <= date_to)
    if min_amount is not None:
        filters.append(Transaction.amount_uzs >= min_amount)
    if max_amount is not None:
        filters.append(Transaction.amount_uzs <= max_amount)

    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    sort_col = getattr(Transaction, sort)
    stmt = stmt.order_by(sort_col.desc() if order == "desc" else sort_col.asc())
    stmt = stmt.limit(limit).offset(offset)

    total = db.execute(count_stmt).scalar_one()
    items = db.execute(stmt).scalars().all()
    return Page(
        total=total, limit=limit, offset=offset,
        items=[TransactionOut.model_validate(t).model_dump() for t in items],
    )


@router.get("/scenarios", response_model=list[str])
def list_scenarios(db: Session = Depends(get_db)):
    rows = db.execute(
        select(Transaction.fraud_scenario)
        .where(Transaction.fraud_scenario.is_not(None))
        .distinct()
        .order_by(Transaction.fraud_scenario)
    ).all()
    return [r[0] for r in rows]


@router.get("/channels", response_model=list[str])
def list_channels(db: Session = Depends(get_db)):
    rows = db.execute(
        select(Transaction.channel)
        .where(Transaction.channel.is_not(None))
        .distinct()
        .order_by(Transaction.channel)
    ).all()
    return [r[0] for r in rows]


@router.get("/{tx_id}", response_model=TransactionOut)
def get_transaction(tx_id: str, db: Session = Depends(get_db)):
    obj = db.get(Transaction, tx_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return obj
