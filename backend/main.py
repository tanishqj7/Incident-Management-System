"""
IMS — main.py
Clean entrypoint that wires all route modules and lifecycle together.
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.models.pg_models import Base, Incident, IncidentStatus
from backend.models.mongo_models import SignalIngest
from backend.services.signal_service import SignalIngestionService
from backend.utils.db import engine, get_mongo_client, get_signals_collection, get_redis, close_connections
from backend.utils.config import settings
from backend.workers.queue_worker import signal_queue, start_workers
from backend.workers.metrics_worker import metrics_reporter

from backend.api.signal_routes import router as signal_router
from backend.api.incident_routes import router as incident_router
from backend.api.rca_routes import router as rca_router
from backend.api.status_routes import router as status_router
from backend.api.health_routes import router as health_router
from backend.api.metrics_routes import router as metrics_router

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


# ─── WebSocket Manager ────────────────────────────────────────────────────────
class ConnectionManager:
    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)
        logger.info(f"WebSocket connected. Total={len(self.active)}")

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)

    async def broadcast(self, data: dict):
        dead = []
        for ws in self.active:
            try:
                await ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


ws_manager = ConnectionManager()
_worker_tasks: list[asyncio.Task] = []
_metrics_task: asyncio.Task | None = None


async def get_active_incident_count() -> int:
    async with AsyncSession(engine) as db:
        result = await db.execute(
            select(Incident).where(
                Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING])
            )
        )
        return len(result.scalars().all())


async def process_signal_from_queue(payload: dict):
    async with AsyncSession(engine) as db:
        redis = await get_redis()
        signals_col = get_signals_collection()
        svc = SignalIngestionService(db, redis, signals_col)
        result = await svc.ingest(SignalIngest(**payload))
    await ws_manager.broadcast({"event": "signal_processed", "data": result})


# ─── Lifespan ─────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    global _worker_tasks, _metrics_task

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("PostgreSQL schema ready.")

    signals_col = get_signals_collection()
    await signals_col.create_index("component_id")
    await signals_col.create_index("incident_id")
    await signals_col.create_index("received_at")
    logger.info("MongoDB indexes ready.")

    _worker_tasks = await start_workers(8, process_signal_from_queue)

    _metrics_task = asyncio.create_task(
        metrics_reporter(
            queue_stats_fn=lambda: signal_queue.stats,
            active_incidents_fn=get_active_incident_count,
        )
    )

    logger.info("🚀 IMS is live and accepting signals.")
    yield

    for task in _worker_tasks:
        task.cancel()
    if _metrics_task:
        _metrics_task.cancel()
    await asyncio.gather(*_worker_tasks, _metrics_task, return_exceptions=True)
    await close_connections()
    logger.info("IMS shut down cleanly.")


# ─── App ──────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Incident Management System",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Rate Limiting ────────────────────────────────────────────────────────────
@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path == "/signals" and request.method == "POST":
        try:
            redis = await get_redis()
            key = "rate_limit:signals"
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, 60)
            if count > settings.RATE_LIMIT_SIGNALS_PER_MINUTE:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded."},
                )
        except Exception:
            pass  # Don't block on Redis failure
    return await call_next(request)


# ─── Register routers ─────────────────────────────────────────────────────────
app.include_router(health_router)
app.include_router(metrics_router)
app.include_router(signal_router)
app.include_router(incident_router)
app.include_router(rca_router)
app.include_router(status_router)


# ─── WebSocket ────────────────────────────────────────────────────────────────
@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
