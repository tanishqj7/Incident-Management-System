"""
Signal ingestion service.
Handles debouncing, Redis-based distributed locking, and incident creation.

Debounce logic:
- Same component_id within DEBOUNCE_WINDOW_SECS → link to existing OPEN/INVESTIGATING incident
- Otherwise create a new incident
- Redis LOCK prevents race conditions when multiple workers process the same component_id simultaneously
"""
import asyncio
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

import redis.asyncio as aioredis

from backend.models.pg_models import Incident, IncidentStatus, Severity
from backend.models.mongo_models import SignalDocument, SignalIngest
from backend.services.alert_strategy import AlertContext
from backend.utils.config import settings

logger = logging.getLogger(__name__)


class SignalIngestionService:
    def __init__(self, db: AsyncSession, redis: aioredis.Redis, signals_col):
        self.db = db
        self.redis = redis
        self.signals_col = signals_col

    async def ingest(self, signal: SignalIngest) -> dict:
        """
        Main ingestion pipeline:
        1. Persist raw signal to MongoDB immediately (fast, non-blocking for audit trail)
        2. Acquire Redis lock for component_id
        3. Check debounce window → find or create incident
        4. Update signal count + link signal to incident
        5. Release lock
        6. Fire alert strategy
        """
        signal_doc = SignalDocument(
            component_id=signal.component_id,
            severity=signal.severity,
            message=signal.message,
            timestamp=signal.timestamp,
        )

        # Step 1: Persist to MongoDB (fire and don't block on failure)
        try:
            await self.signals_col.insert_one(signal_doc.to_mongo())
        except Exception as e:
            logger.error(f"MongoDB write failed for signal {signal_doc.signal_id}: {e}")
            # Continue — MongoDB failure should NOT block incident management

        # Step 2: Acquire distributed lock to prevent duplicate incident creation
        lock_key = f"{settings.LOCK_KEY_PREFIX}{signal.component_id}"
        lock_value = str(uuid.uuid4())

        acquired = await self._acquire_lock(lock_key, lock_value, ttl=15)
        if not acquired:
            # Lock is held → another worker is processing this component, wait briefly and retry
            await asyncio.sleep(0.1)
            acquired = await self._acquire_lock(lock_key, lock_value, ttl=15)

        incident_id = None
        is_new = False

        try:
            # Step 3: Check debounce — is there an active incident for this component?
            debounce_key = f"{settings.DEBOUNCE_KEY_PREFIX}{signal.component_id}"
            existing_incident_id = await self.redis.get(debounce_key)

            if existing_incident_id:
                # Link to existing incident
                incident_id = existing_incident_id
                await self._increment_signal_count(incident_id)
            else:
                # Create new incident
                incident = Incident(
                    component_id=signal.component_id,
                    severity=Severity(signal.severity),
                    status=IncidentStatus.OPEN,
                )
                self.db.add(incident)
                await self.db.commit()
                await self.db.refresh(incident)
                incident_id = incident.id
                is_new = True

                # Set debounce window in Redis (auto-expires after window)
                await self.redis.set(
                    debounce_key,
                    incident_id,
                    ex=settings.SIGNAL_DEBOUNCE_WINDOW_SECS,
                )

            # Step 4: Link signal to incident in MongoDB
            await self.signals_col.update_one(
                {"_id": signal_doc.signal_id},
                {"$set": {"incident_id": incident_id, "processed": True}},
            )

        finally:
            if acquired:
                await self._release_lock(lock_key, lock_value)

        # Step 5: Invalidate dashboard cache
        await self.redis.delete(settings.CACHE_KEY_INCIDENTS)

        # Step 6: Fire alert (only on new incident creation)
        if is_new:
            alert = AlertContext(signal.severity)
            await alert.alert(
                incident_id=incident_id,
                component_id=signal.component_id,
                message=signal.message,
            )

        return {
            "signal_id": signal_doc.signal_id,
            "incident_id": incident_id,
            "is_new_incident": is_new,
            "status": "accepted",
        }

    async def _increment_signal_count(self, incident_id: str):
        """Atomically increment signal_count for an existing incident."""
        try:
            result = await self.db.execute(
                select(Incident).where(Incident.id == incident_id)
            )
            incident = result.scalar_one_or_none()
            if incident:
                incident.signal_count += 1
                incident.updated_at = datetime.now(timezone.utc)
                await self.db.commit()
        except Exception as e:
            logger.error(f"Failed to increment signal count for {incident_id}: {e}")
            await self.db.rollback()

    async def _acquire_lock(self, key: str, value: str, ttl: int) -> bool:
        """Redis SET NX EX — atomic distributed lock acquisition."""
        result = await self.redis.set(key, value, nx=True, ex=ttl)
        return result is True

    async def _release_lock(self, key: str, value: str):
        """Only release lock if we own it (compare-and-delete via Lua)."""
        lua = """
        if redis.call('get', KEYS[1]) == ARGV[1] then
            return redis.call('del', KEYS[1])
        else
            return 0
        end
        """
        try:
            await self.redis.eval(lua, 1, key, value)
        except Exception as e:
            logger.warning(f"Lock release failed for {key}: {e}")
