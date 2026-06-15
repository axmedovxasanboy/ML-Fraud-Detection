"""
GET    /api/settings           — list all configuration entries.
GET    /api/settings/{key}     — fetch a single entry.
PUT    /api/settings/{key}     — update an entry's value (and optional description).
POST   /api/settings/reseed    — re-insert any default keys missing from the table.
"""

from __future__ import annotations
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..init_data import seed_default_configurations
from ..models import Configuration
from ..schemas import ConfigItemOut, ConfigUpdateIn

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _to_out(c: Configuration) -> ConfigItemOut:
    return ConfigItemOut(
        key=c.key, value=c.value, description=c.description, updated_at=c.updated_at,
    )


@router.get("", response_model=list[ConfigItemOut])
def list_settings(db: Session = Depends(get_db)):
    rows = db.execute(select(Configuration).order_by(Configuration.key)).scalars().all()
    return [_to_out(c) for c in rows]


@router.get("/{key}", response_model=ConfigItemOut)
def get_setting(key: str, db: Session = Depends(get_db)):
    obj = db.get(Configuration, key)
    if not obj:
        raise HTTPException(status_code=404, detail="Configuration key not found")
    return _to_out(obj)


@router.put("/{key}", response_model=ConfigItemOut)
def update_setting(key: str, payload: ConfigUpdateIn, db: Session = Depends(get_db)):
    obj = db.get(Configuration, key)
    if not obj:
        raise HTTPException(status_code=404, detail="Configuration key not found")
    obj.value = payload.value
    if payload.description is not None:
        obj.description = payload.description
    obj.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(obj)
    return _to_out(obj)


@router.post("/reseed")
def reseed(db: Session = Depends(get_db)):
    inserted = seed_default_configurations(db)
    return {"inserted": inserted}
