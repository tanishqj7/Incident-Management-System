"""
Incident management service.
Handles incident retrieval, status transitions, RCA submission, and MTTR calculation.
"""
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, case
import redis.asyncio as aioredis
import json

from backend.models.pg_models import Incident, RCA, IncidentStatus, Severity
from backend.services.state_machine import transition_incident, IncidentTransitionError, RCARequiredError
from backend.utils.config import settings

logger = logging.getLogger(__name__)

# Severity sort order for dashboard (P0 first)
SEVERITY_ORDER = case(
    (Incident.severity == Severity.P0, 0),
    (Incident.severity == Severity.P1, 1),
    (Incident.severity == Severity.P2, 2),
    else_=3,
)


class IncidentService:
    def __init__(self, db: AsyncSession, redis: aioredis.Redis, signals_col):
        self.db = db
        self.redis = redis
        self.signals_col = signals_col

    async def list_incidents(self) -> list[dict]:
        """
        Return all incidents sorted by severity (P0 → P1 → P2), then created_at desc.
        Served from Redis cache when available.
        """
        cached = await self.redis.get(settings.CACHE_KEY_INCIDENTS)
        if cached:
            return json.loads(cached)

        result = await self.db.execute(
            select(Incident)
            .order_by(SEVERITY_ORDER, desc(Incident.created_at))
        )
        incidents = result.scalars().all()
        data = [i.to_dict() for i in incidents]

        # Cache for short TTL (real-time dashboard)
        await self.redis.set(
            settings.CACHE_KEY_INCIDENTS,
            json.dumps(data),
            ex=settings.CACHE_TTL_SECS,
        )
        return data

    async def get_incident(self, incident_id: str) -> dict | None:
        """Get incident with linked signals from MongoDB."""
        result = await self.db.execute(
            select(Incident).where(Incident.id == incident_id)
        )
        incident = result.scalar_one_or_none()
        if not incident:
            return None

        # Fetch linked signals from MongoDB
        cursor = self.signals_col.find(
            {"incident_id": incident_id},
            {"_id": 1, "component_id": 1, "severity": 1, "message": 1, "timestamp": 1, "received_at": 1}
        ).sort("received_at", -1).limit(100)
        signals = await cursor.to_list(length=100)

        # Convert ObjectId/datetime for JSON serialization
        for s in signals:
            for k in ("timestamp", "received_at"):
                if isinstance(s.get(k), datetime):
                    s[k] = s[k].isoformat()

        detail = incident.to_dict()
        detail["signals"] = signals

        # Include RCA if present
        if incident.rca_id:
            result_rca = await self.db.execute(
                select(RCA).where(RCA.id == incident.rca_id)
            )
            rca = result_rca.scalar_one_or_none()
            detail["rca"] = rca.to_dict() if rca else None
        else:
            detail["rca"] = None

        return detail

    async def update_status(self, incident_id: str, new_status: str) -> dict:
        """
        Transition incident to a new status.
        Enforces State Pattern rules — raises on invalid transitions.
        """
        result = await self.db.execute(
            select(Incident).where(Incident.id == incident_id).with_for_update()
        )
        incident = result.scalar_one_or_none()

        if not incident:
            raise ValueError(f"Incident {incident_id} not found")

        # State machine validates the transition
        validated_status = transition_incident(incident, new_status)

        incident.status = IncidentStatus(validated_status)
        incident.updated_at = datetime.now(timezone.utc)
        await self.db.commit()
        await self.db.refresh(incident)

        # Bust cache
        await self.redis.delete(settings.CACHE_KEY_INCIDENTS)

        return incident.to_dict()

    async def submit_rca(self, incident_id: str, rca_data: dict) -> dict:
        """
        Submit Root Cause Analysis for an incident.
        Validates all fields, computes MTTR, links RCA to incident.
        """
        result = await self.db.execute(
            select(Incident).where(Incident.id == incident_id).with_for_update()
        )
        incident = result.scalar_one_or_none()

        if not incident:
            raise ValueError(f"Incident {incident_id} not found")

        if incident.rca_id:
            raise ValueError(f"Incident {incident_id} already has an RCA submitted.")

        # Validate RCA fields
        self._validate_rca(rca_data)

        start_time = rca_data["start_time"]
        end_time = rca_data["end_time"]

        if isinstance(start_time, str):
            start_time = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
        if isinstance(end_time, str):
            end_time = datetime.fromisoformat(end_time.replace("Z", "+00:00"))

        if end_time <= start_time:
            raise ValueError("end_time must be after start_time")

        rca = RCA(
            incident_id=incident_id,
            start_time=start_time,
            end_time=end_time,
            root_cause=rca_data["root_cause"],
            fix_applied=rca_data["fix_applied"],
            prevention_steps=rca_data["prevention_steps"],
        )
        self.db.add(rca)
        await self.db.flush()  # Get RCA id before commit

        # Calculate MTTR (seconds)
        mttr = (end_time - start_time).total_seconds()

        incident.rca_id = rca.id
        incident.mttr_seconds = mttr
        incident.updated_at = datetime.now(timezone.utc)

        await self.db.commit()
        await self.db.refresh(rca)
        await self.db.refresh(incident)

        # Bust cache
        await self.redis.delete(settings.CACHE_KEY_INCIDENTS)

        logger.info(f"RCA submitted for incident {incident_id}. MTTR={mttr:.1f}s ({mttr/60:.1f} min)")

        return {
            "rca": rca.to_dict(),
            "incident": incident.to_dict(),
            "mttr_seconds": mttr,
            "mttr_minutes": round(mttr / 60, 2),
        }

    def _validate_rca(self, data: dict):
        """Validate all required RCA fields are present and non-empty."""
        required = ["start_time", "end_time", "root_cause", "fix_applied", "prevention_steps"]
        missing = [f for f in required if not data.get(f)]
        if missing:
            raise ValueError(f"RCA is incomplete. Missing fields: {missing}")

        valid_root_causes = [
            "DATABASE_FAILURE", "CACHE_FAILURE", "NETWORK_PARTITION",
            "MEMORY_EXHAUSTION", "CPU_SPIKE", "DISK_FULL",
            "DEPENDENCY_TIMEOUT", "CONFIGURATION_ERROR", "DEPLOYMENT_ISSUE", "UNKNOWN"
        ]
        if data["root_cause"] not in valid_root_causes:
            raise ValueError(f"root_cause must be one of: {valid_root_causes}")

    async def get_active_incident_count(self) -> int:
        """For observability metrics."""
        result = await self.db.execute(
            select(Incident).where(
                Incident.status.in_([IncidentStatus.OPEN, IncidentStatus.INVESTIGATING])
            )
        )
        return len(result.scalars().all())
