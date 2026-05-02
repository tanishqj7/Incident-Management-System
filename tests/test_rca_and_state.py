"""
Unit tests for:
- RCA validation logic (IncidentService._validate_rca)
- State machine transitions (state_machine.transition_incident)
"""
import pytest
from unittest.mock import MagicMock, AsyncMock
from datetime import datetime, timezone, timedelta

from backend.services.state_machine import transition_incident, IncidentTransitionError, RCARequiredError
from backend.services.incident_service import IncidentService
from backend.models.pg_models import Incident, IncidentStatus, Severity


# ────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────
def make_incident(status: str, rca_id: str | None = None) -> Incident:
    inc = Incident()
    inc.id = "test-incident-001"
    inc.component_id = "RDBMS_PRIMARY_01"
    inc.severity = Severity.P0
    inc.status = IncidentStatus(status)
    inc.rca_id = rca_id
    inc.signal_count = 1
    return inc


# ────────────────────────────────────────────────────────────
# State Machine Tests
# ────────────────────────────────────────────────────────────
class TestStateMachine:

    def test_open_to_investigating(self):
        inc = make_incident("OPEN")
        result = transition_incident(inc, "INVESTIGATING")
        assert result == "INVESTIGATING"

    def test_investigating_to_resolved(self):
        inc = make_incident("INVESTIGATING")
        result = transition_incident(inc, "RESOLVED")
        assert result == "RESOLVED"

    def test_resolved_to_closed_with_rca(self):
        inc = make_incident("RESOLVED", rca_id="some-rca-id")
        result = transition_incident(inc, "CLOSED")
        assert result == "CLOSED"

    def test_resolved_to_closed_without_rca_raises(self):
        inc = make_incident("RESOLVED", rca_id=None)
        with pytest.raises(RCARequiredError):
            transition_incident(inc, "CLOSED")

    def test_open_to_resolved_invalid(self):
        inc = make_incident("OPEN")
        with pytest.raises(IncidentTransitionError):
            transition_incident(inc, "RESOLVED")

    def test_open_to_closed_invalid(self):
        inc = make_incident("OPEN")
        with pytest.raises(IncidentTransitionError):
            transition_incident(inc, "CLOSED")

    def test_investigating_to_closed_invalid(self):
        inc = make_incident("INVESTIGATING")
        with pytest.raises(IncidentTransitionError):
            transition_incident(inc, "CLOSED")

    def test_closed_is_terminal(self):
        inc = make_incident("CLOSED", rca_id="some-rca-id")
        with pytest.raises(IncidentTransitionError):
            transition_incident(inc, "OPEN")

    def test_backward_transition_invalid(self):
        inc = make_incident("RESOLVED")
        with pytest.raises(IncidentTransitionError):
            transition_incident(inc, "INVESTIGATING")


# ────────────────────────────────────────────────────────────
# RCA Validation Tests
# ────────────────────────────────────────────────────────────
class TestRCAValidation:

    def make_svc(self):
        db = AsyncMock()
        redis = AsyncMock()
        signals_col = AsyncMock()
        return IncidentService(db, redis, signals_col)

    def valid_rca(self):
        now = datetime.now(timezone.utc)
        return {
            "start_time": (now - timedelta(hours=1)).isoformat(),
            "end_time": now.isoformat(),
            "root_cause": "DATABASE_FAILURE",
            "fix_applied": "Restarted replica and promoted standby.",
            "prevention_steps": "Add automated failover. Set up pg_bouncer.",
        }

    def test_valid_rca_passes(self):
        svc = self.make_svc()
        svc._validate_rca(self.valid_rca())  # Should not raise

    def test_missing_root_cause_raises(self):
        svc = self.make_svc()
        data = self.valid_rca()
        data["root_cause"] = ""
        with pytest.raises(ValueError, match="Missing fields"):
            svc._validate_rca(data)

    def test_missing_fix_applied_raises(self):
        svc = self.make_svc()
        data = self.valid_rca()
        data["fix_applied"] = ""
        with pytest.raises(ValueError, match="Missing fields"):
            svc._validate_rca(data)

    def test_missing_prevention_steps_raises(self):
        svc = self.make_svc()
        data = self.valid_rca()
        data["prevention_steps"] = ""
        with pytest.raises(ValueError, match="Missing fields"):
            svc._validate_rca(data)

    def test_invalid_root_cause_category_raises(self):
        svc = self.make_svc()
        data = self.valid_rca()
        data["root_cause"] = "MADE_UP_REASON"
        with pytest.raises(ValueError, match="root_cause must be one of"):
            svc._validate_rca(data)

    def test_all_valid_root_cause_categories(self):
        svc = self.make_svc()
        valid_causes = [
            "DATABASE_FAILURE", "CACHE_FAILURE", "NETWORK_PARTITION",
            "MEMORY_EXHAUSTION", "CPU_SPIKE", "DISK_FULL",
            "DEPENDENCY_TIMEOUT", "CONFIGURATION_ERROR", "DEPLOYMENT_ISSUE", "UNKNOWN"
        ]
        for cause in valid_causes:
            data = self.valid_rca()
            data["root_cause"] = cause
            svc._validate_rca(data)  # None should raise

    def test_partial_rca_missing_multiple_fields(self):
        svc = self.make_svc()
        data = {"start_time": "", "end_time": "", "root_cause": "", "fix_applied": "", "prevention_steps": ""}
        with pytest.raises(ValueError, match="Missing fields"):
            svc._validate_rca(data)

    @pytest.mark.asyncio
    async def test_end_time_before_start_time_raises(self):
        svc = self.make_svc()
        now = datetime.now(timezone.utc)
        data = self.valid_rca()
        data["start_time"] = now.isoformat()
        data["end_time"] = (now - timedelta(hours=1)).isoformat()

        # Mock incident with no existing RCA
        mock_inc = make_incident("RESOLVED", rca_id=None)
        svc.db.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: mock_inc))

        with pytest.raises(ValueError, match="end_time must be after start_time"):
            await svc.submit_rca("test-incident-001", data)
