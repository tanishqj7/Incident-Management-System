"""
State Pattern for Incident lifecycle management.
Each state encapsulates its own valid transitions and guards.

OPEN → INVESTIGATING → RESOLVED → CLOSED
Invalid transitions raise IncidentTransitionError.
"""
import logging
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.models.pg_models import Incident, IncidentStatus

logger = logging.getLogger(__name__)


class IncidentTransitionError(Exception):
    """Raised when an invalid state transition is attempted."""
    pass


class RCARequiredError(Exception):
    """Raised when closure is attempted without a valid RCA."""
    pass


class IncidentState(ABC):
    """Abstract state — defines what transitions are legal from this state."""

    @abstractmethod
    def advance(self, incident: "Incident") -> "IncidentStatus":
        ...

    @abstractmethod
    def status_name(self) -> str:
        ...

    def __repr__(self):
        return f"<IncidentState:{self.status_name()}>"


class OpenState(IncidentState):
    def advance(self, incident: "Incident") -> str:
        return "INVESTIGATING"

    def status_name(self) -> str:
        return "OPEN"


class InvestigatingState(IncidentState):
    def advance(self, incident: "Incident") -> str:
        return "RESOLVED"

    def status_name(self) -> str:
        return "INVESTIGATING"


class ResolvedState(IncidentState):
    def advance(self, incident: "Incident") -> str:
        # Guard: RCA must exist before CLOSED
        if not incident.rca_id:
            raise RCARequiredError(
                f"Incident {incident.id} cannot be CLOSED without a complete RCA. "
                "Submit RCA via POST /incidents/{id}/rca first."
            )
        return "CLOSED"

    def status_name(self) -> str:
        return "RESOLVED"


class ClosedState(IncidentState):
    def advance(self, incident: "Incident") -> str:
        raise IncidentTransitionError(
            f"Incident {incident.id} is already CLOSED. No further transitions allowed."
        )

    def status_name(self) -> str:
        return "CLOSED"


# Factory — maps status string → State object
_STATE_MAP = {
    "OPEN": OpenState,
    "INVESTIGATING": InvestigatingState,
    "RESOLVED": ResolvedState,
    "CLOSED": ClosedState,
}


def get_state(status: str) -> IncidentState:
    cls = _STATE_MAP.get(status.upper())
    if not cls:
        raise ValueError(f"Unknown incident status: {status}")
    return cls()


def transition_incident(incident: "Incident", target_status: str) -> str:
    """
    Validate and perform a state transition.
    Returns the new status string.
    Raises IncidentTransitionError or RCARequiredError on invalid transitions.
    """
    current_state = get_state(incident.status.value)
    expected_next = current_state.advance(incident)

    if expected_next != target_status.upper():
        raise IncidentTransitionError(
            f"Invalid transition: {incident.status.value} → {target_status}. "
            f"Expected next state: {expected_next}"
        )

    logger.info(f"Incident {incident.id}: {incident.status.value} → {target_status}")
    return target_status.upper()
