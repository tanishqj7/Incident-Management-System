from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, field_validator

from backend.services.incident_service import IncidentService
from backend.utils.db import get_db, get_redis, get_signals_collection

router = APIRouter()

class StatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def validate_status(cls, v):
        valid = {"INVESTIGATING", "RESOLVED", "CLOSED"}
        if v.upper() not in valid:
            raise ValueError(f"status must be one of {valid}")
        return v.upper()


@router.patch("/incidents/{incident_id}/status")
async def update_status(
    incident_id: str,
    body: StatusUpdate,
    db: AsyncSession = Depends(get_db),
):
    redis = await get_redis()
    svc = IncidentService(db, redis, get_signals_collection())

    try:
        return await svc.update_status(incident_id, body.status)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=422, detail=str(e))
