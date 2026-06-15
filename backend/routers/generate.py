"""
POST /api/generate            — start a new generation job (returns job)
GET  /api/generate            — list recent jobs (newest first)
GET  /api/generate/status     — convenience: is a job running right now?
GET  /api/generate/{job_id}   — fetch one job
"""

from __future__ import annotations
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services import generator_service as gs

router = APIRouter(prefix="/api/generate", tags=["generate"])


class GenerationRequest(BaseModel):
    seed: Optional[int] = Field(
        None,
        description=(
            "Optional RNG seed override. Leave null for a fresh seed each run "
            "(recommended — repeating a seed produces identical UUIDs and "
            "every row will be skipped by the ON CONFLICT clause)."
        ),
    )


@router.post("")
def start(payload: Optional[GenerationRequest] = None):
    if gs.is_busy():
        raise HTTPException(status_code=409, detail="A generation job is already running")
    seed = payload.seed if payload else None
    try:
        job = gs.start_generation(seed_override=seed)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return job


@router.get("/status")
def status():
    return {"busy": gs.is_busy()}


@router.get("")
def history():
    return gs.list_jobs()


@router.get("/{job_id}")
def fetch(job_id: str):
    job = gs.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
