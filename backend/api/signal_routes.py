from fastapi import APIRouter, HTTPException
from backend.models.mongo_models import SignalIngest
from backend.workers.queue_worker import signal_queue

router = APIRouter()

@router.post("/signals", status_code=202)
async def ingest_signal(signal: SignalIngest):
    payload = signal.model_dump()
    payload["timestamp"] = payload["timestamp"].isoformat()

    accepted = await signal_queue.enqueue(payload)
    if not accepted:
        raise HTTPException(
            status_code=503,
            detail="Signal queue at capacity. Backpressure applied.",
        )

    return {
        "status": "accepted",
        "queue_depth": signal_queue.qsize,
    }
