"""
Alerting Strategy Pattern.
Each severity level has a distinct alerting strategy.
Strategy is selected at runtime based on incident severity.
"""
import logging
from abc import ABC, abstractmethod
from typing import Dict, Type

logger = logging.getLogger(__name__)


class AlertStrategy(ABC):
    """Abstract base for alerting strategies."""

    @abstractmethod
    async def send_alert(self, incident_id: str, component_id: str, message: str) -> None:
        ...

    @abstractmethod
    def priority_label(self) -> str:
        ...


class CriticalAlertStrategy(AlertStrategy):
    """P0 — RDBMS/core infra failures. Highest urgency."""

    async def send_alert(self, incident_id: str, component_id: str, message: str) -> None:
        logger.critical(
            f"[P0 CRITICAL ALERT] 🔴 Incident={incident_id} | Component={component_id} | "
            f"Message={message} | Action: PAGE ON-CALL IMMEDIATELY"
        )
        # In production: integrate PagerDuty / OpsGenie / SNS here

    def priority_label(self) -> str:
        return "CRITICAL"


class MediumAlertStrategy(AlertStrategy):
    """P1 — Degraded but recoverable service failures."""

    async def send_alert(self, incident_id: str, component_id: str, message: str) -> None:
        logger.warning(
            f"[P1 MEDIUM ALERT] 🟡 Incident={incident_id} | Component={component_id} | "
            f"Message={message} | Action: Notify on-call team"
        )
        # In production: Slack webhook / email

    def priority_label(self) -> str:
        return "MEDIUM"


class LowAlertStrategy(AlertStrategy):
    """P2 — Minor/non-critical degradation (cache miss, etc)."""

    async def send_alert(self, incident_id: str, component_id: str, message: str) -> None:
        logger.info(
            f"[P2 LOW ALERT] 🟢 Incident={incident_id} | Component={component_id} | "
            f"Message={message} | Action: Track in backlog"
        )
        # In production: create Jira ticket / log to monitoring system

    def priority_label(self) -> str:
        return "LOW"


# Strategy registry — maps severity → strategy class
_STRATEGY_MAP: Dict[str, Type[AlertStrategy]] = {
    "P0": CriticalAlertStrategy,
    "P1": MediumAlertStrategy,
    "P2": LowAlertStrategy,
}


class AlertContext:
    """
    Context that selects and executes the correct alerting strategy
    based on the incident severity. Encapsulates strategy swapping.
    """

    def __init__(self, severity: str):
        strategy_cls = _STRATEGY_MAP.get(severity.upper(), LowAlertStrategy)
        self._strategy: AlertStrategy = strategy_cls()

    async def alert(self, incident_id: str, component_id: str, message: str) -> None:
        await self._strategy.send_alert(incident_id, component_id, message)

    @property
    def priority(self) -> str:
        return self._strategy.priority_label()
