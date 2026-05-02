"""
MongoDB document schemas for raw signal storage.
Acts as the audit log / data lake for all incoming signals.
"""
from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel, Field, field_validator
import uuid


class SignalDocument(BaseModel):
    """Raw signal document stored in MongoDB."""
    _id: Optional[str] = None
    signal_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    component_id: str
    severity: str  # P0, P1, P2
    message: str
    timestamp: datetime
    incident_id: Optional[str] = None  # linked after debouncing
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    processed: bool = False

    @field_validator("severity")
    @classmethod
    def validate_severity(cls, v):
        if v not in ("P0", "P1", "P2"):
            raise ValueError(f"Invalid severity: {v}. Must be P0, P1, or P2")
        return v

    def to_mongo(self) -> dict:
        d = self.model_dump()
        d["_id"] = d.pop("signal_id")
        # Convert datetimes to UTC-aware
        for k in ("timestamp", "received_at"):
            if isinstance(d[k], datetime) and d[k].tzinfo is None:
                d[k] = d[k].replace(tzinfo=timezone.utc)
        return d

    class Config:
        arbitrary_types_allowed = True


class SignalIngest(BaseModel):
    """Incoming signal payload from POST /signals."""
    component_id: str = Field(..., min_length=1, max_length=255)
    severity: str
    message: str = Field(..., min_length=1, max_length=5000)
    timestamp: datetime

    @field_validator("severity")
    @classmethod
    def validate_severity(cls, v):
        if v not in ("P0", "P1", "P2"):
            raise ValueError(f"severity must be P0, P1, or P2")
        return v

    @field_validator("timestamp", mode="before")
    @classmethod
    def parse_timestamp(cls, v):
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v
