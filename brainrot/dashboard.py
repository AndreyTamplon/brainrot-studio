"""Drafts and operational metrics in the currently authenticated workspace."""

import json
import math
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import store

router = APIRouter(prefix="/api")


class Draft(BaseModel):
    """A brief can be saved before choosing speakers or a background."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1, max_length=800, pattern=r"\S")
    background_id: str = Field(default="", max_length=256)
    speaker_ids: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(
        default_factory=list, max_length=3
    )
    instructions: str = Field(default="", max_length=2500)
    subtitles: bool = True
    duration: int = Field(default=45, ge=15, le=90)
    language: Literal["ru", "en"] = "ru"

    @field_validator("speaker_ids")
    @classmethod
    def unique_speakers(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Участники не должны повторяться")
        return value


@contextmanager
def draft_db():
    with store.connection() as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS drafts (
                id TEXT PRIMARY KEY, updated REAL NOT NULL, body TEXT NOT NULL
            )"""
        )
        yield db


@router.get("/drafts")
def drafts():
    with draft_db() as db:
        rows = db.execute("SELECT id, updated, body FROM drafts ORDER BY updated DESC, rowid DESC")
        return [
            {"id": row["id"], "updated": row["updated"], **json.loads(row["body"])} for row in rows
        ]


@router.post("/drafts", status_code=201)
def create_draft(body: Draft):
    draft_id, updated = uuid.uuid4().hex, time.time()
    with draft_db() as db:
        db.execute(
            "INSERT INTO drafts(id, updated, body) VALUES(?, ?, ?)",
            (draft_id, updated, body.model_dump_json()),
        )
    return {"id": draft_id, "updated": updated, **body.model_dump()}


@router.put("/drafts/{draft_id}")
def update_draft(draft_id: str, body: Draft):
    updated = time.time()
    with draft_db() as db:
        result = db.execute(
            "UPDATE drafts SET updated=?, body=? WHERE id=?",
            (updated, body.model_dump_json(), draft_id),
        )
        if not result.rowcount:
            raise HTTPException(404, "Черновик не найден")
    return {"id": draft_id, "updated": updated, **body.model_dump()}


@router.delete("/drafts/{draft_id}")
def delete_draft(draft_id: str):
    with draft_db() as db:
        if not db.execute("DELETE FROM drafts WHERE id=?", (draft_id,)).rowcount:
            raise HTTPException(404, "Черновик не найден")
    return {"ok": True}


@router.get("/stats")
def stats(days: Annotated[int, Query(ge=1, le=365)] = 30):
    """Select by creation time. Costs include all jobs, ratios only completed jobs."""
    now = time.time()
    # Aggregate independently so an event can never duplicate a charge.
    with store.connection() as db:
        jobs = db.execute(
            """
            WITH cohort AS (
                SELECT id, status, MAX(0, updated-created) AS seconds
                FROM jobs WHERE created BETWEEN ? AND ?
            ), usage AS (
                SELECT c.job_id,
                    SUM(CASE WHEN c.status='settled' THEN c.amount ELSE 0 END) AS spent,
                    SUM(CASE WHEN c.status!='settled' THEN c.amount ELSE 0 END) AS held,
                    SUM(c.tokens) AS tokens, COUNT(*) AS calls
                FROM charges c JOIN cohort ON cohort.id=c.job_id GROUP BY c.job_id
            ), retries AS (
                SELECT e.job_id, COUNT(*) AS count
                FROM events e JOIN cohort ON cohort.id=e.job_id
                WHERE e.kind='retry_scheduled' GROUP BY e.job_id
            )
            SELECT cohort.status, cohort.seconds,
                COALESCE(usage.spent, 0) AS spent, COALESCE(usage.held, 0) AS held,
                COALESCE(usage.calls, 0) AS calls, COALESCE(usage.tokens, 0) AS tokens,
                COALESCE(retries.count, 0) AS retries
            FROM cohort LEFT JOIN usage ON usage.job_id=cohort.id
            LEFT JOIN retries ON retries.job_id=cohort.id
            """,
            (now - days * 86400, now),
        ).fetchall()
    counts = Counter(job["status"] for job in jobs)
    done = [job for job in jobs if job["status"] in {"ready", "needs_review", "failed"}]
    seconds = sorted(job["seconds"] for job in done)
    n, ready = len(done), counts["ready"]
    return {
        "days": days,
        "total": len(jobs),
        "completed": n,
        "ready": ready,
        "failed": counts["failed"],
        "needs_review": counts["needs_review"],
        "active": counts["queued"] + counts["running"],
        "cancelled": counts["cancelled"],
        "spent": math.fsum(job["spent"] for job in jobs),
        "held": math.fsum(job["held"] for job in jobs),
        "calls": sum(job["calls"] for job in jobs),
        "tokens": sum(job["tokens"] for job in jobs),
        "retries": sum(job["retries"] for job in jobs),
        "success_rate": ready / n if n else None,
        "cost_per_ready": math.fsum(job["spent"] for job in done) / ready if ready else None,
        "avg_seconds": math.fsum(seconds) / n if n else None,
        "p95_seconds": seconds[math.ceil(0.95 * n) - 1] if n else None,
        "avg_tokens": sum(job["tokens"] for job in done) / n if n else None,
    }
