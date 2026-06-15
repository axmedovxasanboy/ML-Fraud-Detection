"""
backend/main.py
---------------
FastAPI entry point.

On startup:
  • Ensures all ORM tables exist (idempotent against the DDL the dataset
    exporter creates).
  • Seeds the `configurations` table from project `config.py` defaults
    *only if* it is currently empty / missing those keys.

Pure JSON API. No HTML rendering — frontend lives in /frontend and is
served separately (different port).

Run:
    uvicorn backend.main:app --reload --port 8000
"""

from __future__ import annotations
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import Base, engine, SessionLocal
from .init_data import seed_default_configurations
from .routers import (
    transactions as transactions_router,
    users as users_router,
    cards as cards_router,
    merchants as merchants_router,
    stats as stats_router,
    settings as settings_router,
    generate as generate_router,
    schema as schema_router,
    fraud_trail as fraud_trail_router,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1) ensure schema exists (no-op if exporter already created tables)
    Base.metadata.create_all(bind=engine)

    # 2) seed default configurations (idempotent)
    db = SessionLocal()
    try:
        inserted = seed_default_configurations(db)
        if inserted:
            print(f"[startup] seeded {inserted} default configuration entries")
        else:
            print("[startup] configurations table already populated — skipping seed")
    finally:
        db.close()
    yield


app = FastAPI(
    title="ML Fraud Detection — Synthetic Banking Dataset API",
    version="1.0.0",
    description=(
        "Read-only browsing API over the synthetic Uzbekistan payment-network "
        "dataset (Uzcard / Humo) plus a key/value configuration store seeded "
        "from the project's `config.py` on first launch."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:3000", "http://127.0.0.1:3000",
        "http://localhost:8080", "http://127.0.0.1:8080",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}


app.include_router(stats_router.router)
app.include_router(transactions_router.router)
app.include_router(users_router.router)
app.include_router(cards_router.router)
app.include_router(merchants_router.router)
app.include_router(settings_router.router)
app.include_router(generate_router.router)
app.include_router(schema_router.router)
app.include_router(fraud_trail_router.router)
