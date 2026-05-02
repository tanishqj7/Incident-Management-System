from fastapi import APIRouter
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.workers.queue_worker import signal_queue
from backend.models.pg_models import Incident, IncidentStatus
from backend.utils.db import engine

router = APIRouter()

@router.get("/metrics")
async def metrics():
    async with AsyncSession(engine) as db:
        result = await db.execute(
            select(Incident).where(
                Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING])
            )
        )
        active = len(result.scalars().all())

    return {
        "queue": signal_queue.stats,
        "active_incidents": active,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
