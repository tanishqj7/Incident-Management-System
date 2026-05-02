"""
PostgreSQL models using SQLAlchemy ORM.
Source of truth for Work Items (Incidents) and RCA records.
"""
import enum
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Integer, DateTime, Enum, ForeignKey,
    Float, Text, Index, event
)
from sqlalchemy.orm import relationship, declarative_base
from sqlalchemy.dialects.postgresql import UUID
import uuid

Base = declarative_base()


class Severity(str, enum.Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"


class IncidentStatus(str, enum.Enum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


# Valid state transitions — State Pattern enforced at DB model level
VALID_TRANSITIONS = {
    IncidentStatus.OPEN: {IncidentStatus.INVESTIGATING},
    IncidentStatus.INVESTIGATING: {IncidentStatus.RESOLVED},
    IncidentStatus.RESOLVED: {IncidentStatus.CLOSED},
    IncidentStatus.CLOSED: set(),
}


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    component_id = Column(String(255), nullable=False, index=True)
    severity = Column(Enum(Severity), nullable=False, index=True)
    status = Column(Enum(IncidentStatus), nullable=False, default=IncidentStatus.OPEN, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    signal_count = Column(Integer, nullable=False, default=1)
    # rca_id is a convenience denorm — the authoritative FK lives on RCA.incident_id
    rca_id = Column(String(36), nullable=True)
    mttr_seconds = Column(Float, nullable=True)

    # ONE-TO-ONE: RCA owns the FK (incident_id); we access it via back_populates
    rca = relationship(
        "RCA",
        back_populates="incident",
        foreign_keys="RCA.incident_id",
        uselist=False,
        lazy="select",
    )

    __table_args__ = (
        Index("ix_incidents_component_status", "component_id", "status"),
        Index("ix_incidents_severity_created", "severity", "created_at"),
    )

    def can_transition_to(self, new_status: IncidentStatus) -> bool:
        return new_status in VALID_TRANSITIONS.get(self.status, set())

    def to_dict(self):
        return {
            "id": self.id,
            "component_id": self.component_id,
            "severity": self.severity.value if self.severity else None,
            "status": self.status.value if self.status else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "signal_count": self.signal_count,
            "rca_id": self.rca_id,
            "mttr_seconds": self.mttr_seconds,
        }


class RCA(Base):
    __tablename__ = "rca"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    # This is the single source-of-truth FK for the one-to-one relationship
    incident_id = Column(String(36), ForeignKey("incidents.id"), nullable=False, unique=True)
    start_time = Column(DateTime(timezone=True), nullable=False)
    end_time = Column(DateTime(timezone=True), nullable=False)
    root_cause = Column(String(255), nullable=False)
    fix_applied = Column(Text, nullable=False)
    prevention_steps = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))

    # MANYTOONE from RCA → Incident (many RCAs could theoretically exist per incident,
    # but unique=True on incident_id enforces one-to-one at the DB level)
    incident = relationship(
        "Incident",
        back_populates="rca",
        foreign_keys=[incident_id],
    )

    def to_dict(self):
        return {
            "id": self.id,
            "incident_id": self.incident_id,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "root_cause": self.root_cause,
            "fix_applied": self.fix_applied,
            "prevention_steps": self.prevention_steps,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }