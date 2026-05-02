"""
Async signal queue worker.
Provides backpressure handling via bounded asyncio.Queue.
Workers drain the queue and call SignalIngestionService.

Handles up to SIGNAL_QUEUE_MAX_SIZE signals in-memory before applying backpressure.
This prevents crashes when the persistence layer is slow.
"""
import asyncio
import logging
import time
from collections import deque
from typing import Any

from backend.utils.config import settings

logger = logging.getLogger(__name__)


class SignalQueue:
    """
    Bounded async queue with backpressure.
    When full, the oldest items are dropped with a warning (shed load).
    In production, replace drop with circuit breaker / 429 response.
    """

    def __init__(self, maxsize: int = None):
        self._maxsize = maxsize or settings.SIGNAL_QUEUE_MAX_SIZE
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=self._maxsize)
        self._total_received = 0
        self._total_processed = 0
        self._dropped = 0
        self._window_counts: deque = deque()  # (timestamp, count) for rate computation

    async def enqueue(self, item: Any) -> bool:
        """
        Enqueue signal. Returns True if accepted, False if backpressure triggered.
        Non-blocking — uses put_nowait to avoid blocking the HTTP handler.
        """
        self._total_received += 1
        self._window_counts.append((time.monotonic(), 1))

        try:
            self._queue.put_nowait(item)
            return True
        except asyncio.QueueFull:
            self._dropped += 1
            if self._dropped % 100 == 1:
                logger.warning(
                    f"Signal queue full ({self._maxsize} capacity). "
                    f"Dropped {self._dropped} signals total. Apply backpressure."
                )
            return False

    async def dequeue(self) -> Any:
        """Block until an item is available."""
        item = await self._queue.get()
        self._total_processed += 1
        return item

    def task_done(self):
        self._queue.task_done()

    def signals_per_sec(self) -> float:
        """Compute signal throughput in a rolling 5-second window."""
        now = time.monotonic()
        cutoff = now - 5.0
        while self._window_counts and self._window_counts[0][0] < cutoff:
            self._window_counts.popleft()
        return sum(c for _, c in self._window_counts) / 5.0

    @property
    def qsize(self) -> int:
        return self._queue.qsize()

    @property
    def stats(self) -> dict:
        return {
            "total_received": self._total_received,
            "total_processed": self._total_processed,
            "dropped": self._dropped,
            "queue_depth": self.qsize,
            "signals_per_sec": round(self.signals_per_sec(), 2),
        }


# Global singleton queue
signal_queue = SignalQueue()


async def queue_worker(worker_id: int, process_fn):
    """
    Worker coroutine that drains the signal queue.
    process_fn is an async callable that takes a signal payload dict.
    """
    logger.info(f"Signal queue worker {worker_id} started.")
    while True:
        try:
            payload = await signal_queue.dequeue()
            await process_fn(payload)
        except asyncio.CancelledError:
            logger.info(f"Worker {worker_id} shutting down.")
            break
        except Exception as e:
            logger.error(f"Worker {worker_id} error processing signal: {e}", exc_info=True)
        finally:
            signal_queue.task_done()


async def start_workers(num_workers: int, process_fn) -> list[asyncio.Task]:
    """Start N worker coroutines. Returns task handles for graceful shutdown."""
    tasks = [
        asyncio.create_task(queue_worker(i, process_fn), name=f"signal_worker_{i}")
        for i in range(num_workers)
    ]
    logger.info(f"Started {num_workers} signal queue workers.")
    return tasks
