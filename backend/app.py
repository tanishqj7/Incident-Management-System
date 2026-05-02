"""
IMS FastAPI Application — Entry Point
Registers all routes, lifespan handlers, WebSocket, and middleware.
"""
import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text

from backend.models.pg_models import Base, Incident, IncidentStatus
from backend.models.mongo_models import SignalIngest
from backend.services.signal_service import SignalIngestionService
from backend.services.incident_service import IncidentService
from backend.utils.db import engine, get_db, get_mongo_client, get_signals_collection, get_redis, close_connections
from backend.utils.config import settings
from backend.workers.queue_worker import signal_queue, start_workers
from backend.workers.metrics_worker import metrics_reporter

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ─── WebSocket connection manager ────────────────────────────────────────────
class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active_connections.append(ws)

    def disconnect(self, ws: WebSocket):
        self.active_connections.remove(ws)

    async def broadcast(self, data: dict):
        dead = []
        for ws in self.active_connections:
            try:
                await ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active_connections.remove(ws)


ws_manager = ConnectionManager()

# ─── Background worker tasks ─────────────────────────────────────────────────
_worker_tasks: list[asyncio.Task] = []
_metrics_task: asyncio.Task | None = None


async def process_signal_from_queue(payload: dict):
    """Called by queue workers to process a single signal."""
    async with AsyncSession(engine) as db:
        redis = await get_redis()
        signals_col = get_signals_collection()
        svc = SignalIngestionService(db, redis, signals_col)
        result = await svc.ingest(SignalIngest(**payload))

    # Broadcast to WebSocket clients
    await ws_manager.broadcast({"event": "signal_processed", "data": result})


async def get_active_incident_count() -> int:
    async with AsyncSession(engine) as db:
        result = await db.execute(
            select(Incident).where(
                Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING])
            )
        )
        return len(result.scalars().all())


# ─── Lifespan ─────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    global _worker_tasks, _metrics_task

    # Create PostgreSQL tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("PostgreSQL tables ensured.")

    # Create MongoDB indexes
    signals_col = get_signals_collection()
    await signals_col.create_index("component_id")
    await signals_col.create_index("incident_id")
    await signals_col.create_index("received_at")
    logger.info("MongoDB indexes ensured.")

    # Start signal queue workers (8 workers by default)
    _worker_tasks = await start_workers(8, process_signal_from_queue)

    # Start metrics reporter
    _metrics_task = asyncio.create_task(
        metrics_reporter(
            queue_stats_fn=lambda: signal_queue.stats,
            active_incidents_fn=get_active_incident_count,
        ),
        name="metrics_reporter",
    )

    logger.info("IMS application started. Ready to accept signals.")
    yield

    # Shutdown
    for task in _worker_tasks:
        task.cancel()
    if _metrics_task:
        _metrics_task.cancel()
    await asyncio.gather(*_worker_tasks, _metrics_task, return_exceptions=True)
    await close_connections()
    logger.info("IMS application shut down cleanly.")


# ─── App ──────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Incident Management System",
    version="1.0.0",
    description="High-throughput distributed system signal ingestion and incident lifecycle management.",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.CORS_ORIGINS.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tighten in production
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Rate Limiting Middleware ─────────────────────────────────────────────────
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path == "/signals" and request.method == "POST":
        redis = await get_redis()
        key = "rate_limit:signals"
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, 60)
        if count > settings.RATE_LIMIT_SIGNALS_PER_MINUTE:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Too many signals per minute."},
            )
    return await call_next(request)


# ─── Pydantic schemas ─────────────────────────────────────────────────────────
class StatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def validate_status(cls, v):
        valid = {"INVESTIGATING", "RESOLVED", "CLOSED"}
        if v.upper() not in valid:
            raise ValueError(f"status must be one of {valid}")
        return v.upper()


class RCASubmit(BaseModel):
    start_time: str
    end_time: str
    root_cause: str
    fix_applied: str
    prevention_steps: str


# ─── Routes ───────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    """Liveness probe with subsystem status."""
    checks = {}

    # PostgreSQL
    try:
        async with AsyncSession(engine) as db:
            await db.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error: {e}"

    # Redis
    try:
        redis = await get_redis()
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    # MongoDB
    try:
        client = get_mongo_client()
        await client.admin.command("ping")
        checks["mongo"] = "ok"
    except Exception as e:
        checks["mongo"] = f"error: {e}"

    all_ok = all(v == "ok" for v in checks.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={
            "status": "healthy" if all_ok else "degraded",
            "checks": checks,
            "queue": signal_queue.stats,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )


@app.post("/signals", status_code=202)
async def ingest_signal(signal: SignalIngest):
    """
    High-throughput signal ingestion endpoint.
    Immediately returns 202 Accepted after enqueuing.
    Processing is async via worker pool.
    """
    payload = signal.model_dump()
    payload["timestamp"] = payload["timestamp"].isoformat()

    accepted = await signal_queue.enqueue(payload)
    if not accepted:
        raise HTTPException(
            status_code=503,
            detail="Signal queue at capacity. Please retry. Backpressure applied.",
        )

    return {
        "status": "accepted",
        "queue_depth": signal_queue.qsize,
        "message": "Signal enqueued for processing.",
    }


@app.get("/incidents")
async def list_incidents(db: AsyncSession = Depends(get_db)):
    redis = await get_redis()
    svc = IncidentService(db, redis, get_signals_collection())
    return await svc.list_incidents()


@app.get("/incidents/{incident_id}")
async def get_incident(incident_id: str, db: AsyncSession = Depends(get_db)):
    redis = await get_redis()
    svc = IncidentService(db, redis, get_signals_collection())
    detail = await svc.get_incident(incident_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    return detail


@app.patch("/incidents/{incident_id}/status")
async def update_incident_status(
    incident_id: str, body: StatusUpdate, db: AsyncSession = Depends(get_db)
):
    redis = await get_redis()
    svc = IncidentService(db, redis, get_signals_collection())
    try:
        result = await svc.update_status(incident_id, body.status)
        await ws_manager.broadcast({"event": "incident_updated", "data": result})
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        # IncidentTransitionError or RCARequiredError
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/incidents/{incident_id}/rca")
async def submit_rca(
    incident_id: str, body: RCASubmit, db: AsyncSession = Depends(get_db)
):
    redis = await get_redis()
    svc = IncidentService(db, redis, get_signals_collection())
    try:
        result = await svc.submit_rca(incident_id, body.model_dump())
        await ws_manager.broadcast({"event": "rca_submitted", "data": result})
        return result
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/metrics")
async def get_metrics():
    """Real-time system metrics for observability."""
    active = await get_active_incident_count()
    return {
        "queue": signal_queue.stats,
        "active_incidents": active,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ─── WebSocket ────────────────────────────────────────────────────────────────
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive, client can send pings
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
