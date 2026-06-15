"""GET /api/cards — paginated list. GET /api/cards/{card_id}."""

from __future__ import annotations
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Card
from ..schemas import CardOut, Page

router = APIRouter(prefix="/api/cards", tags=["cards"])


@router.get("", response_model=Page)
def list_cards(
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user_id: Optional[str] = None,
    card_type: Optional[str] = Query(None, pattern="^(Uzcard|Humo)$"),
    is_virtual: Optional[bool] = None,
    account_status: Optional[str] = Query(None, pattern="^(Active|Blocked)$"),
):
    stmt = select(Card)
    count_stmt = select(func.count()).select_from(Card)
    filters = []
    if user_id:
        filters.append(Card.user_id == user_id)
    if card_type:
        filters.append(Card.card_type == card_type)
    if is_virtual is not None:
        filters.append(Card.is_virtual == is_virtual)
    if account_status:
        filters.append(Card.account_status == account_status)
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    stmt = stmt.order_by(Card.created_at.desc()).limit(limit).offset(offset)
    total = db.execute(count_stmt).scalar_one()
    items = db.execute(stmt).scalars().all()
    return Page(
        total=total, limit=limit, offset=offset,
        items=[CardOut.model_validate(c).model_dump(mode="json") for c in items],
    )


@router.get("/{card_id}", response_model=CardOut)
def get_card(card_id: str, db: Session = Depends(get_db)):
    obj = db.get(Card, card_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Card not found")
    return obj
