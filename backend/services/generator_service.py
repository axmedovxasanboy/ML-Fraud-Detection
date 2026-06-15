"""
backend/services/generator_service.py
-------------------------------------
Runs the existing synthetic-data pipeline against the live PostgreSQL
database, using configuration values pulled from the `configurations`
table at job-start time.

Why a separate process (not a thread)
-------------------------------------
The legitimate-simulation stage is a tight pure-Python loop over millions
of dataclass allocations. Running it in a daemon ``threading.Thread``
inside uvicorn means it spends most of its time fighting the API event
loop and the polling queries for the GIL — empirically a 5-10× slowdown
versus running standalone. Spawning a real child process gives that
loop its own interpreter and its own GIL, so generation completes in
its advertised window and the API stays snappy.

The child reports its progress via ``multiprocessing.Manager().dict()``
which the API copies on every request.
"""

from __future__ import annotations
import multiprocessing as mp
import os
import sys
import threading
import time
import traceback
import uuid
from datetime import date, datetime
from typing import Any, Optional

# Make the project root importable so we can use the generation pipeline.
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


# ─── Config coercion (also used by the worker subprocess) ──────────────

_DATE_KEYS = {"sim_start_date", "sim_end_date"}
_TUPLE_KEYS = {
    "cards_per_user",
    "smurfing_mule_count_range", "smurfing_amount_range",
    "remote_access_hour_range",
    "social_eng_drain_ratio_range",
    "salami_success_range",
    "ato_probe_count_range",
}


def _coerce(key: str, value: Any) -> Any:
    if value is None:
        return None
    if key in _DATE_KEYS and isinstance(value, str):
        return date.fromisoformat(value)
    if key in _TUPLE_KEYS and isinstance(value, list):
        return tuple(value)
    if key == "income_buckets" and isinstance(value, list):
        return [tuple(b) for b in value]
    if key == "uzbekistan_regions" and isinstance(value, dict):
        return {k: tuple(v) for k, v in value.items()}
    return value


def load_db_config(db) -> dict[str, Any]:
    """Read the configurations table → dict keyed by `key`, coerced for use."""
    from ..models import Configuration
    rows = db.query(Configuration).all()
    out: dict[str, Any] = {}
    for row in rows:
        out[row.key] = _coerce(row.key, row.value)
    return out


def apply_overrides(cfg: dict[str, Any]) -> None:
    """Mutate the `project_config` module so downstream generators see the values."""
    import config as project_config
    for key, value in cfg.items():
        attr = key.upper()
        if hasattr(project_config, attr):
            setattr(project_config, attr, value)


# ─── Job registry (parent-process state) ───────────────────────────────

_LOCK = threading.RLock()
_STATIC: dict[str, dict[str, Any]] = {}        # immutable per-job metadata
_STATES: dict[str, Any] = {}                   # Manager().dict() proxies
_PROCS:  dict[str, mp.Process] = {}            # subprocess handles
_ORDER:  list[str] = []
_MAX_HISTORY = 50

# Shared across the whole FastAPI process — built lazily because a Manager
# spawns its own helper process and we don't want that overhead unless the
# user actually clicks Generate.
#
# Start method = "fork": on Linux this avoids re-importing all of
# backend/* in the child (which spawn would do), and crucially side-steps
# the GIL contention that made running this pipeline in a thread inside
# uvicorn ~10× slower than running it standalone. The classic "fork from
# a multi-threaded parent leaves locks orphaned" hazard does not apply
# here — start_generation is only ever called from a request handler, at
# which moment uvicorn's worker thread isn't holding any user-visible
# locks.
_MP_CTX = mp.get_context("fork")
_manager: Optional[Any] = None
_manager_lock = threading.Lock()


def _get_manager():
    global _manager
    if _manager is not None:
        return _manager
    with _manager_lock:
        if _manager is None:
            _manager = _MP_CTX.Manager()
        return _manager


def _composite(job_id: str) -> Optional[dict[str, Any]]:
    """
    Combine the static metadata with whatever the worker has written to
    its shared state. Detects dead workers and surfaces that as `failed`.
    """
    with _LOCK:
        static = _STATIC.get(job_id)
        if static is None:
            return None
        out = dict(static)

        state = _STATES.get(job_id)
        if state is not None:
            try:
                out.update(dict(state))
            except (BrokenPipeError, EOFError, ConnectionError, OSError):
                # Manager already shut down — keep last-known fields.
                pass

        proc = _PROCS.get(job_id)
        if proc is not None and not proc.is_alive():
            if out.get("status") in ("running", "pending", None):
                out["status"] = "failed"
                out["error"] = (
                    out.get("error")
                    or f"Worker exited unexpectedly (code {proc.exitcode})"
                )
                out["finished_at"] = (
                    out.get("finished_at")
                    or datetime.utcnow().isoformat() + "Z"
                )
        return out


def get_job(job_id: str) -> Optional[dict[str, Any]]:
    return _composite(job_id)


def list_jobs() -> list[dict[str, Any]]:
    with _LOCK:
        ids = list(reversed(_ORDER))
    return [j for j in (_composite(jid) for jid in ids) if j]


def is_busy() -> bool:
    """True iff any worker process is still alive."""
    with _LOCK:
        for proc in _PROCS.values():
            if proc.is_alive():
                return True
    return False


def _record(job_id: str, static: dict, state: Any, proc: mp.Process) -> None:
    with _LOCK:
        _STATIC[job_id] = static
        _STATES[job_id] = state
        _PROCS[job_id]  = proc
        _ORDER.append(job_id)
        # Trim the oldest entries (but never an in-flight one).
        while len(_ORDER) > _MAX_HISTORY:
            for victim in list(_ORDER):
                old_proc = _PROCS.get(victim)
                if old_proc is None or not old_proc.is_alive():
                    _ORDER.remove(victim)
                    _STATIC.pop(victim, None)
                    _STATES.pop(victim, None)
                    _PROCS.pop(victim, None)
                    break
            else:
                break


# ─── Public entry point ────────────────────────────────────────────────

def start_generation(seed_override: Optional[int] = None) -> dict[str, Any]:
    """Spawn a worker subprocess and return the initial job snapshot."""
    if is_busy():
        raise RuntimeError("A generation job is already running")

    job_id = str(uuid.uuid4())
    state = _get_manager().dict()
    state["status"] = "pending"
    state["stage"]  = None
    state["progress"] = None

    static = {
        "job_id":    job_id,
        "queued_at": datetime.utcnow().isoformat() + "Z",
    }

    proc = _MP_CTX.Process(
        target=_worker_entrypoint,
        args=(state, seed_override),
        daemon=True,
        name=f"gen-{job_id[:8]}",
    )
    proc.start()
    _record(job_id, static, state, proc)
    return _composite(job_id)


# ─── Worker (runs in a child process) ──────────────────────────────────

def _worker_entrypoint(state, seed_override):
    """
    Top-level child-process function. Must be importable so the spawn
    method can pickle it.
    """
    try:
        _run_pipeline(state, seed_override)
    except Exception as exc:                                          # noqa: BLE001
        try:
            state["status"] = "failed"
            state["error"]  = f"{type(exc).__name__}: {exc}"
            state["traceback"] = traceback.format_exc()
            state["finished_at"] = datetime.utcnow().isoformat() + "Z"
        except (BrokenPipeError, EOFError, ConnectionError, OSError):
            pass


def _run_pipeline(state, seed_override):
    # All heavy imports happen here so the parent process keeps a small
    # footprint until the user actually clicks Generate.
    import random
    import config as project_config
    from generators import generate_users, generate_cards, generate_merchants
    from legitimate.engine import run_legitimate_simulation
    from fraud import ALL_SCENARIOS
    from utils.exporter import export_postgres
    from backend.database import SessionLocal

    state["status"]     = "running"
    state["started_at"] = datetime.utcnow().isoformat() + "Z"
    state["stage"]      = "init"

    # Pull the saved configuration from the DB.
    db = SessionLocal()
    try:
        cfg = load_db_config(db)
    finally:
        db.close()

    state["config_snapshot"] = {
        "num_users":      cfg.get("num_users"),
        "num_merchants":  cfg.get("num_merchants"),
        "cards_per_user": list(cfg.get("cards_per_user", []) or []),
        "sim_start_date": cfg["sim_start_date"].isoformat() if cfg.get("sim_start_date") else None,
        "sim_end_date":   cfg["sim_end_date"].isoformat()   if cfg.get("sim_end_date")   else None,
        "fraud_counts":   cfg.get("fraud_counts"),
    }

    apply_overrides(cfg)

    # Seed: caller's override → entropy. Repeating a seed produces colliding
    # UUIDs which ON CONFLICT DO NOTHING silently swallows.
    seed = int(seed_override) if seed_override is not None else int.from_bytes(os.urandom(4), "big")
    state["seed"] = seed
    rng = random.Random(seed)

    sim_start      = cfg.get("sim_start_date") or project_config.SIM_START_DATE
    sim_end        = cfg.get("sim_end_date")   or project_config.SIM_END_DATE
    num_users      = int(cfg.get("num_users", project_config.NUM_USERS))
    num_merchants  = int(cfg.get("num_merchants", project_config.NUM_MERCHANTS))
    cards_per_user = cfg.get("cards_per_user", project_config.CARDS_PER_USER)
    fraud_counts   = cfg.get("fraud_counts",   project_config.FRAUD_COUNTS)

    # ── Stage 1 ── entities ────────────────────────────────────────────
    state["stage"] = "entities"
    users = generate_users(n=num_users, rng=rng, sim_start=sim_start, sim_end=sim_end)
    cards = generate_cards(
        users=users, rng=rng, sim_start=sim_start,
        cards_per_user_range=tuple(cards_per_user),
    )
    merchants = generate_merchants(n=num_merchants, rng=rng)

    # ── Stage 2 ── legitimate (the long one) ───────────────────────────
    state["stage"] = "legitimate"
    last_emit = [0.0]
    active_cards_estimate = sum(1 for c in cards if c.account_status == "Active")
    state["progress"] = {"current": 0, "total": active_cards_estimate}

    def on_card_done(current: int, total: int) -> None:
        # Throttle to once every ~400ms so we don't saturate the manager pipe.
        now = time.time()
        if now - last_emit[0] < 0.4 and current != total:
            return
        last_emit[0] = now
        try:
            state["progress"] = {"current": current, "total": total}
        except (BrokenPipeError, EOFError, ConnectionError, OSError):
            pass

    legit_txns = run_legitimate_simulation(
        users=users, cards=cards, merchants=merchants,
        sim_start=sim_start, sim_end=sim_end, rng=rng,
        progress_callback=on_card_done,
    )

    # ── Stage 3 ── fraud injection ─────────────────────────────────────
    state["stage"] = "fraud"
    state["progress"] = None
    all_txns = list(legit_txns)
    fraud_summary: dict[str, int] = {}
    for ScenarioCls in ALL_SCENARIOS:
        name = ScenarioCls.SCENARIO_NAME
        n = int(fraud_counts.get(name, 20))
        scenario = ScenarioCls(users=users, cards=cards, merchants=merchants, rng=rng)
        new_txns = scenario.generate(n=n, sim_start=sim_start, sim_end=sim_end)
        all_txns.extend(new_txns)
        fraud_summary[name] = len(new_txns)

    all_txns.sort(key=lambda tx: tx.timestamp)

    # ── Stage 4 ── load to Postgres ────────────────────────────────────
    state["stage"] = "loading"
    total_tx = len(all_txns)
    state["progress"] = {"current": 0, "total": total_tx}

    last_load_emit = [0.0]
    def on_load_progress(processed: int, total: int) -> None:
        # Same throttle as the legitimate stage — fire on completion always,
        # otherwise rate-limit to avoid hammering the manager pipe.
        now = time.time()
        if now - last_load_emit[0] < 0.4 and processed != total:
            return
        last_load_emit[0] = now
        try:
            state["progress"] = {"current": processed, "total": total}
        except (BrokenPipeError, EOFError, ConnectionError, OSError):
            pass

    chunk_size = int(cfg.get(
        "transaction_insert_chunk_size",
        getattr(project_config, "TRANSACTION_INSERT_CHUNK_SIZE", 10_000),
    ))

    insertion = export_postgres(
        users, cards, merchants, all_txns,
        dsn=project_config.POSTGRES,
        tx_chunk_size=chunk_size,
        progress_callback=on_load_progress,
    )

    total_fraud = sum(fraud_summary.values())
    state["counts"] = {
        "users":        len(users),
        "cards":        len(cards),
        "merchants":    len(merchants),
        "transactions": len(all_txns),
        "fraud":        total_fraud,
        "legitimate":   len(all_txns) - total_fraud,
    }
    state["insertion"]       = insertion
    state["fraud_breakdown"] = fraud_summary
    state["stage"]           = "done"
    state["status"]          = "completed"
    state["finished_at"]     = datetime.utcnow().isoformat() + "Z"
