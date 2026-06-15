"""GET /api/merchants — paginated list. GET /api/merchants/{merchant_id}."""

from __future__ import annotations
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Merchant
from ..schemas import MerchantOut, Page

router = APIRouter(prefix="/api/merchants", tags=["merchants"])


@router.get("", response_model=Page)
def list_merchants(
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    region: Optional[str] = None,
    mcc_code: Optional[int] = None,
    is_online: Optional[bool] = None,
    search: Optional[str] = None,
):
    stmt = select(Merchant)
    count_stmt = select(func.count()).select_from(Merchant)
    filters = []
    if region:
        filters.append(Merchant.region == region)
    if mcc_code is not None:
        filters.append(Merchant.mcc_code == mcc_code)
    if is_online is not None:
        filters.append(Merchant.is_online == is_online)
    if search:
        filters.append(Merchant.merchant_name.ilike(f"%{search}%"))
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    stmt = stmt.order_by(Merchant.merchant_name).limit(limit).offset(offset)
    total = db.execute(count_stmt).scalar_one()
    items = db.execute(stmt).scalars().all()
    return Page(
        total=total, limit=limit, offset=offset,
        items=[MerchantOut.model_validate(m).model_dump(mode="json") for m in items],
    )


@router.get("/{merchant_id}", response_model=MerchantOut)
def get_merchant(merchant_id: str, db: Session = Depends(get_db)):
    obj = db.get(Merchant, merchant_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Merchant not found")
    return obj
