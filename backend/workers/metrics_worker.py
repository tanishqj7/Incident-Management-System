"""
Observability worker.
Logs throughput metrics (signals/sec, active incidents) every N seconds.
"""
import asyncio
import logging
from datetime import datetime, timezone

from backend.utils.config import settings

logger = logging.getLogger(__name__)


async def metrics_reporter(queue_stats_fn, active_incidents_fn):
    """
    Periodically logs:
    - signals/sec (rolling 5s window)
    - queue depth
    - active incident count
    - timestamp
    """
    logger.info(f"Metrics reporter started (interval={settings.METRICS_INTERVAL_SECS}s)")
    while True:
        await asyncio.sleep(settings.METRICS_INTERVAL_SECS)
        try:
            stats = queue_stats_fn()
            active = await active_incidents_fn()
            logger.info(
                f"[METRICS] {datetime.now(timezone.utc).isoformat()} | "
                f"signals/sec={stats['signals_per_sec']:.1f} | "
                f"queue_depth={stats['queue_depth']} | "
                f"active_incidents={active} | "
                f"total_processed={stats['total_processed']} | "
                f"dropped={stats['dropped']}"
            )
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Metrics reporter error: {e}")
