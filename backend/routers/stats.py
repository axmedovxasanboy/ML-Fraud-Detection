"""GET /api/stats — overall counts + fraud breakdown."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, Card, Merchant, Transaction
from ..schemas import StatsOut, StatsScenario, StatsChannel

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("", response_model=StatsOut)
def overview(db: Session = Depends(get_db)):
    users          = db.execute(select(func.count()).select_from(User)).scalar_one()
    cards          = db.execute(select(func.count()).select_from(Card)).scalar_one()
    merchants      = db.execute(select(func.count()).select_from(Merchant)).scalar_one()
    transactions   = db.execute(select(func.count()).select_from(Transaction)).scalar_one()
    fraud_count    = db.execute(
        select(func.count()).select_from(Transaction).where(Transaction.is_fraud.is_(True))
    ).scalar_one()

    scenario_rows = db.execute(
        select(Transaction.fraud_scenario, func.count())
        .where(Transaction.fraud_scenario.is_not(None))
        .group_by(Transaction.fraud_scenario)
        .order_by(func.count().desc())
    ).all()

    channel_rows = db.execute(
        select(Transaction.channel, func.count())
        .group_by(Transaction.channel)
        .order_by(func.count().desc())
    ).all()

    fraud_rate = (fraud_count / transactions * 100.0) if transactions else 0.0

    return StatsOut(
        users=users,
        cards=cards,
        merchants=merchants,
        transactions=transactions,
        fraud_transactions=fraud_count,
        legitimate_transactions=transactions - fraud_count,
        fraud_rate_pct=round(fraud_rate, 4),
        by_scenario=[StatsScenario(fraud_scenario=k, count=v) for k, v in scenario_rows],
        by_channel=[StatsChannel(channel=k, count=v) for k, v in channel_rows],
    )
