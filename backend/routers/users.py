"""GET /api/users — paginated list. GET /api/users/{user_id}."""

from __future__ import annotations
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import UserOut, Page

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=Page)
def list_users(
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    region: Optional[str] = None,
    gender: Optional[str] = Query(None, pattern="^[MF]$"),
    search: Optional[str] = None,
):
    stmt = select(User)
    count_stmt = select(func.count()).select_from(User)
    filters = []
    if region:
        filters.append(User.region == region)
    if gender:
        filters.append(User.gender == gender)
    if search:
        filters.append(User.full_name.ilike(f"%{search}%"))
    for f in filters:
        stmt = stmt.where(f)
        count_stmt = count_stmt.where(f)

    stmt = stmt.order_by(User.registration_date.desc()).limit(limit).offset(offset)
    total = db.execute(count_stmt).scalar_one()
    items = db.execute(stmt).scalars().all()
    return Page(
        total=total, limit=limit, offset=offset,
        items=[UserOut.model_validate(u).model_dump(mode="json") for u in items],
    )


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: str, db: Session = Depends(get_db)):
    obj = db.get(User, user_id)
    if not obj:
        raise HTTPException(status_code=404, detail="User not found")
    return obj
