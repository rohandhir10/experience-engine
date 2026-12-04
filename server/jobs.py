"""Status storage for /api/adapt/start's background engine runs.

Three backends, in priority order:

- REDIS_URL set -> Redis (a JSON blob per job, native TTL via `EX`).
  This is the real fix for polling at any real scale: a status poll
  becomes a single Redis GET instead of a Postgres row read, off the
  SQLAlchemy connection pool entirely (server/db.py's pool_size=10 +
  max_overflow=10 was never going to keep up with hundreds of pollers/
  second hitting Postgres directly). Also what server/task_queue.py's
  RQ workers write to - a poll landing on the FastAPI process and a
  worker updating status from a totally different process/container
  both just talk to the same Redis instance, no coordination needed.
- Else DATABASE_URL set -> Postgres (server/db_models.py::AdaptationJob).
  Kept as the pre-Redis behavior for a deployment that has Postgres but
  not yet Redis configured - still correct, just the thing REDIS_URL
  exists to move off of under real concurrent polling.
- Else -> an in-memory dict, since there's exactly one process (local
  dev, the test suite) and nothing to share state with.
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Literal

Status = Literal["pending", "running", "done", "error"]

# Bounds memory/row growth from jobs nobody ever polls again. Redis uses
# this as a native key TTL (refreshed on every write); the Postgres and
# in-memory backends prune opportunistically on each new job's creation,
# the same tradeoff the original in-memory-only version made.
_JOB_TTL_SECONDS = 3600
_STALE_AFTER_SECONDS = 20 * 60

_redis_client = None


def _use_redis() -> bool:
    return bool(os.environ.get("REDIS_URL"))


def _redis():
    global _redis_client
    if _redis_client is None:
        import redis

        _redis_client = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    return _redis_client


def _redis_key(job_id: str) -> str:
    return f"castia:job:{job_id}"


@dataclass
class _MemoryJob:
    owner_id: str | None = None
    status: Status = "pending"
    result: dict | None = None
    error: str | None = None
    # See set_progress's docstring - only ever meaningful while
    # status="running", and only for a caller that actually reports it
    # (comics chapter jobs; a song job never calls set_progress).
    progress: dict | None = None
    created_at: float = field(default_factory=time.monotonic)
    heartbeat_at: float = field(default_factory=time.monotonic)
    refund_amount: int = 0
    refund_reference: str | None = None
    refund_pending: bool = False


_jobs: dict[str, _MemoryJob] = {}
_jobs_lock = threading.Lock()


def _use_db() -> bool:
    return bool(os.environ.get("DATABASE_URL"))


def create(
    job_id: str,
    owner_id: str | None = None,
    *,
    refund_amount: int = 0,
    refund_reference: str | None = None,
) -> None:
    if refund_amount < 0:
        raise ValueError("refund_amount cannot be negative")
    now = time.time()
    if _use_redis():
        payload = {
            "owner_id": owner_id,
            "status": "pending",
            "result": None,
            "error": None,
            "progress": None,
            "heartbeat_at": now,
            "refund_amount": refund_amount,
            "refund_reference": refund_reference,
            "refund_pending": refund_amount > 0,
        }
        _redis().set(_redis_key(job_id), json.dumps(payload), ex=_JOB_TTL_SECONDS)
        return

    if _use_db():
        from datetime import datetime, timedelta, timezone

        from sqlalchemy import delete

        from . import db
        from .db_models import AdaptationJob

        with db.session_scope() as session:
            cutoff = datetime.now(timezone.utc) - timedelta(seconds=_JOB_TTL_SECONDS)
            session.execute(delete(AdaptationJob).where(AdaptationJob.created_at < cutoff))
            session.add(AdaptationJob(
                id=job_id,
                owner_id=owner_id,
                heartbeat_at=datetime.now(timezone.utc),
                refund_amount=refund_amount,
                refund_reference=refund_reference,
                refund_pending=refund_amount > 0,
            ))
            session.commit()
        return

    with _jobs_lock:
        cutoff = time.monotonic() - _JOB_TTL_SECONDS
        for stale_id in [jid for jid, job in _jobs.items() if job.created_at < cutoff]:
            del _jobs[stale_id]
        _jobs[job_id] = _MemoryJob(
            owner_id=owner_id,
            refund_amount=refund_amount,
            refund_reference=refund_reference,
            refund_pending=refund_amount > 0,
        )


def set_running(job_id: str) -> None:
    _update(job_id, status="running")


def heartbeat(job_id: str) -> None:
    """Record liveness without changing the public job state."""
    _update(job_id, status="running")


def set_progress(job_id: str, progress: dict) -> None:
    """Overwrites the job's in-flight progress snapshot wholesale (never
    merged - see AdaptationJob.progress_json's docstring). Does NOT touch
    status; the caller is expected to have already called set_running.
    Safe to call often - each call is one row update (or one dict
    write), not a growing log."""
    _update(job_id, status="running", progress=progress)


def set_done(job_id: str, result: dict) -> None:
    _update(job_id, status="done", result=result)


def set_error(job_id: str, error: str) -> None:
    _update(job_id, status="error", error=error)


def _update(
    job_id: str,
    *,
    status: Status,
    result: dict | None = None,
    error: str | None = None,
    progress: dict | None = None,
) -> None:
    now = time.time()
    if _use_redis():
        client = _redis()
        key = _redis_key(job_id)
        raw = client.get(key)
        if raw is None:
            return
        data = json.loads(raw)
        data["status"] = status
        data["heartbeat_at"] = now
        if status == "error":
            # Normal engine failures refund in the caller before publishing
            # the terminal state.  Recovery uses its own pending marker.
            data["refund_pending"] = False
        if result is not None:
            data["result"] = result
        if error is not None:
            data["error"] = error
        if progress is not None:
            data["progress"] = progress
        # Refresh the TTL on every write, not just create() - a job still
        # actively running shouldn't expire out from under a slow chapter
        # just because its key is over an hour old.
        client.set(key, json.dumps(data), ex=_JOB_TTL_SECONDS)
        return

    if _use_db():
        from datetime import datetime, timezone
        from . import db
        from .db_models import AdaptationJob

        with db.session_scope() as session:
            row = session.get(AdaptationJob, job_id)
            if row is None:
                return
            row.status = status
            if result is not None:
                row.result_json = result
            if error is not None:
                row.error = error
            if progress is not None:
                row.progress_json = progress
            row.heartbeat_at = datetime.now(timezone.utc)
            if status == "error":
                row.refund_pending = False
            session.commit()
        return

    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            return
        job.status = status
        job.heartbeat_at = time.monotonic()
        if status == "error":
            job.refund_pending = False
        if result is not None:
            job.result = result
        if error is not None:
            job.error = error
        if progress is not None:
            job.progress = progress


def get(job_id: str) -> dict | None:
    """Returns {"status", "result", "error", "progress"}, or None if the
    job is unknown (never created, or pruned past its TTL). `progress` is
    None until (and unless) a caller reports one via set_progress."""
    if _use_redis():
        raw = _redis().get(_redis_key(job_id))
        if raw is None:
            return None
        data = json.loads(raw)
        data.pop("owner_id", None)
        data.pop("heartbeat_at", None)
        data.pop("refund_amount", None)
        data.pop("refund_reference", None)
        data.pop("refund_pending", None)
        return data

    if _use_db():
        from . import db
        from .db_models import AdaptationJob

        with db.session_scope() as session:
            row = session.get(AdaptationJob, job_id)
            if row is None:
                return None
            return {
                "status": row.status,
                "result": row.result_json,
                "error": row.error,
                "progress": row.progress_json,
            }

    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            return None
        return {
            "status": job.status,
            "result": job.result,
            "error": job.error,
            "progress": job.progress,
        }


def recover_stale(refund_callback, *, now: float | None = None) -> int:
    """Fail jobs abandoned by a crashed worker and retry their refund.

    The terminal transition happens before the callback, and the refund
    callback is idempotent.  This makes repeated sweeper runs safe while the
    `refund_pending` marker lets a later run retry if the process dies between
    those two operations.
    """
    now = time.time() if now is None else now
    recovered = 0
    if _use_redis():
        client = _redis()
        for key in client.scan_iter(match="castia:job:*"):
            # WATCH/MULTI makes the transition conditional on the worker not
            # having written a newer state between scan and claim.
            try:
                with client.pipeline() as pipe:
                    pipe.watch(key)
                    raw = pipe.get(key)
                    if raw is None:
                        continue
                    data = json.loads(raw)
                    heartbeat_at = float(data.get("heartbeat_at", 0))
                    pending = data.get("refund_pending", False)
                    stale = data.get("status") in {"pending", "running"} and now - heartbeat_at > _STALE_AFTER_SECONDS
                    retry_refund = data.get("status") == "error" and pending
                    if not stale and not retry_refund:
                        continue
                    data["status"] = "error"
                    data["error"] = "The worker stopped before this chapter finished. Please try again."
                    data["heartbeat_at"] = now
                    pipe.multi()
                    pipe.set(key, json.dumps(data), ex=_JOB_TTL_SECONDS)
                    pipe.execute()
            except Exception as exc:
                # redis-py's WatchError is intentionally not imported here so
                # fakeredis and redis-py share this path; a changed key simply
                # belongs to the next sweep.
                if exc.__class__.__name__ == "WatchError":
                    continue
                raise
            if pending and data.get("owner_id") and data.get("refund_amount", 0):
                try:
                    refund_callback(data["owner_id"], data["refund_amount"], data.get("refund_reference"))
                except Exception:
                    continue
                data["refund_pending"] = False
                client.set(key, json.dumps(data), ex=_JOB_TTL_SECONDS)
            recovered += 1
        return recovered

    if _use_db():
        from datetime import datetime, timedelta, timezone
        from sqlalchemy import select
        from . import db
        from .db_models import AdaptationJob
        cutoff = datetime.fromtimestamp(now - _STALE_AFTER_SECONDS, timezone.utc)
        with db.session_scope() as session:
            rows = session.execute(
                select(AdaptationJob).where(
                    ((AdaptationJob.status.in_(["pending", "running"])) & (AdaptationJob.heartbeat_at < cutoff))
                    | ((AdaptationJob.status == "error") & AdaptationJob.refund_pending.is_(True))
                )
            ).scalars().all()
            for row in rows:
                row.status = "error"
                row.error = "The worker stopped before this chapter finished. Please try again."
                row.heartbeat_at = datetime.now(timezone.utc)
                if row.refund_pending and row.owner_id and row.refund_amount:
                    try:
                        refund_callback(row.owner_id, row.refund_amount, row.refund_reference)
                    except Exception:
                        continue
                    row.refund_pending = False
                recovered += 1
            session.commit()
        return recovered

    with _jobs_lock:
        for job_id, job in _jobs.items():
            stale = job.status in {"pending", "running"} and time.monotonic() - job.heartbeat_at > _STALE_AFTER_SECONDS
            retry_refund = job.status == "error" and job.refund_pending
            if not stale and not retry_refund:
                continue
            job.status = "error"
            job.error = "The worker stopped before this chapter finished. Please try again."
            if job.refund_pending and job.owner_id and job.refund_amount:
                try:
                    refund_callback(job.owner_id, job.refund_amount, job.refund_reference)
                except Exception:
                    continue
                job.refund_pending = False
            recovered += 1
    return recovered


def get_owner(job_id: str) -> str | None:
    """Return the private owner marker without exposing it in job status."""
    if _use_redis():
        raw = _redis().get(_redis_key(job_id))
        return json.loads(raw).get("owner_id") if raw is not None else None

    if _use_db():
        from . import db
        from .db_models import AdaptationJob

        with db.session_scope() as session:
            row = session.get(AdaptationJob, job_id)
            return row.owner_id if row is not None else None

    with _jobs_lock:
        job = _jobs.get(job_id)
        return job.owner_id if job is not None else None
