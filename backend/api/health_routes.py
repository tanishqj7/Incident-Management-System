from fastapi import APIRouter
from fastapi.responses import JSONResponse
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from backend.utils.db import engine, get_redis, get_mongo_client
from backend.workers.queue_worker import signal_queue

router = APIRouter()

@router.get("/health")
async def health():
    checks = {}

    try:
        async with AsyncSession(engine) as db:
            await db.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = str(e)

    try:
        redis = await get_redis()
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = str(e)

    try:
        client = get_mongo_client()
        await client.admin.command("ping")
        checks["mongo"] = "ok"
    except Exception as e:
        checks["mongo"] = str(e)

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
