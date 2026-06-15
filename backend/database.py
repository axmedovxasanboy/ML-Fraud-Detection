"""
backend/database.py
-------------------
SQLAlchemy 2.0 engine + session factory. Reads connection params from the
project-level config.POSTGRES dict so a single source of truth governs both
the data-generation exporter and the API layer.
"""

from __future__ import annotations
import os
import sys
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session

# Make the project root importable so we can read the global `config.py`.
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import config as project_config  # noqa: E402


def _build_dsn() -> str:
    pg = project_config.POSTGRES
    return (
        f"postgresql+psycopg2://{pg['user']}:{pg['password']}"
        f"@{pg['host']}:{pg['port']}/{pg['dbname']}"
    )


DATABASE_URL = _build_dsn()

engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Session:
    """FastAPI dependency: yields a request-scoped session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
