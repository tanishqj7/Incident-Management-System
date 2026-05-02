from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.services.incident_service import IncidentService
from backend.utils.db import get_db, get_redis, get_signals_collection
from pydantic import BaseModel

router = APIRouter()

class RCASubmit(BaseModel):
    start_time: str
    end_time: str
    root_cause: str
    fix_applied: str
    prevention_steps: str


@router.post("/incidents/{incident_id}/rca")
async def submit_rca(
    incident_id: str,
    body: RCASubmit,
    db: AsyncSession = Depends(get_db)
):
    redis = await get_redis()
    svc = IncidentService(db, redis, get_signals_collection())

    try:
        return await svc.submit_rca(incident_id, body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
