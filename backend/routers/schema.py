"""
GET /api/schema         — table structure: columns, primary keys, foreign keys.
GET /api/schema/counts  — exact row counts per table (lazy second call).

The structure response is cheap (information_schema). Counts are split into
their own endpoint so the schema page can render the diagram immediately and
fill in row counts as the COUNT(*) queries return.
"""

from __future__ import annotations
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..database import get_db

router = APIRouter(prefix="/api/schema", tags=["schema"])

# Tables we expose. Anything else in the DB (alembic_version, etc.) is hidden.
EXPOSED_TABLES = ["users", "cards", "merchants", "transactions", "configurations"]


class ColumnOut(BaseModel):
    name: str
    type: str
    nullable: bool
    is_pk: bool
    fk_table: Optional[str] = None
    fk_column: Optional[str] = None


class TableOut(BaseModel):
    name: str
    columns: list[ColumnOut]


class SchemaOut(BaseModel):
    tables: list[TableOut]


class CountsOut(BaseModel):
    counts: dict[str, int]


@router.get("", response_model=SchemaOut)
def get_schema(db: Session = Depends(get_db)):
    cols_rows = db.execute(
        text(
            """
            SELECT table_name, column_name, data_type, is_nullable, ordinal_position
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = ANY(:names)
            ORDER BY table_name, ordinal_position
            """
        ),
        {"names": EXPOSED_TABLES},
    ).all()

    pk_rows = db.execute(
        text(
            """
            SELECT tc.table_name, kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema    = kcu.table_schema
            WHERE tc.constraint_type = 'PRIMARY KEY'
              AND tc.table_schema = 'public'
              AND tc.table_name = ANY(:names)
            """
        ),
        {"names": EXPOSED_TABLES},
    ).all()
    pk_set = {(t, c) for t, c in pk_rows}

    fk_rows = db.execute(
        text(
            """
            SELECT
              tc.table_name      AS src_table,
              kcu.column_name    AS src_col,
              ccu.table_name     AS dst_table,
              ccu.column_name    AS dst_col
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema    = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
              ON tc.constraint_name = ccu.constraint_name
             AND tc.table_schema    = ccu.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = 'public'
              AND tc.table_name = ANY(:names)
            """
        ),
        {"names": EXPOSED_TABLES},
    ).all()
    fk_map = {(t, c): (dt, dc) for t, c, dt, dc in fk_rows}

    by_table: dict[str, list[ColumnOut]] = {n: [] for n in EXPOSED_TABLES}
    for table_name, column_name, data_type, is_nullable, _ in cols_rows:
        fk = fk_map.get((table_name, column_name))
        by_table.setdefault(table_name, []).append(
            ColumnOut(
                name=column_name,
                type=data_type,
                nullable=(is_nullable == "YES"),
                is_pk=(table_name, column_name) in pk_set,
                fk_table=fk[0] if fk else None,
                fk_column=fk[1] if fk else None,
            )
        )

    tables = [TableOut(name=n, columns=by_table.get(n, [])) for n in EXPOSED_TABLES if by_table.get(n)]
    return SchemaOut(tables=tables)


@router.get("/counts", response_model=CountsOut)
def get_counts(db: Session = Depends(get_db)):
    """
    Exact row counts. On a fully-populated transactions table this can take
    a few seconds — that's why it's a separate endpoint from /api/schema.
    """
    counts: dict[str, int] = {}
    for name in EXPOSED_TABLES:
        try:
            counts[name] = db.execute(
                text(f"SELECT COUNT(*) FROM {name}")
            ).scalar_one()
        except Exception:
            counts[name] = 0
    return CountsOut(counts=counts)
