from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.services.incident_service import IncidentService
from backend.utils.db import get_db, get_redis, get_signals_collection

router = APIRouter()

@router.get("/incidents")
async def list_incidents(db: AsyncSession = Depends(get_db)):
    redis = await get_redis()
    svc = IncidentService(db, redis, get_signals_collection())
    return await svc.list_incidents()


@router.get("/incidents/{incident_id}")
async def get_incident(incident_id: str, db: AsyncSession = Depends(get_db)):
    redis = await get_redis()
    svc = IncidentService(db, redis, get_signals_collection())
    detail = await svc.get_incident(incident_id)

    if not detail:
        raise HTTPException(status_code=404, detail="Incident not found")

    return detail
