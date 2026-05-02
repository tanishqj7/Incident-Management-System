# ⚡ Incident Management System (IMS)

A production-grade, high-throughput Incident Management System built to ingest distributed system signals, manage incident lifecycles, and enforce Root Cause Analysis before closure.

---

## Architecture Diagram

```
                          ┌─────────────────────────────────────────────────────┐
                          │                  CLIENT LAYER                        │
                          │     Vue.js Dashboard  (port 8080)                   │
                          │   ┌──────────────┐  ┌──────────┐  ┌─────────────┐  │
                          │   │ Incident List│  │  Detail  │  │  RCA Form   │  │
                          │   └──────┬───────┘  └────┬─────┘  └──────┬──────┘  │
                          └──────────┼───────────────┼───────────────┼──────────┘
                                     │  Axios REST + WebSocket /ws   │
                          ┌──────────▼───────────────▼───────────────▼──────────┐
                          │              FastAPI Backend  (port 8000)            │
                          │                                                      │
                          │  ┌─────────────┐   ┌────────────────────────────┐   │
                          │  │  Rate Limit │   │         API Routes          │   │
                          │  │ Middleware  │   │ /signals  /incidents  /rca  │   │
                          │  └──────┬──────┘   └───────────────┬────────────┘   │
                          │         │                           │                │
                          │  ┌──────▼──────────────────────────▼────────────┐   │
                          │  │          Signal Ingestion Pipeline            │   │
                          │  │                                               │   │
                          │  │  POST /signals → asyncio.Queue (50k cap)     │   │
                          │  │       │                                       │   │
                          │  │  8x Worker Coroutines (async drain)          │   │
                          │  │       │                                       │   │
                          │  │  SignalIngestionService                       │   │
                          │  │  ├─ Redis LOCK (distributed, Lua CAS)        │   │
                          │  │  ├─ Debounce check (10s window via Redis)    │   │
                          │  │  ├─ Create/link Incident (PostgreSQL)        │   │
                          │  │  └─ AlertContext → Strategy Pattern          │   │
                          │  └───────────────────────────────────────────────   │
                          │                                                      │
                          │  ┌──────────────────────────────────────────────┐   │
                          │  │         Workflow Engine (Design Patterns)    │   │
                          │  │                                              │   │
                          │  │  State Pattern:                              │   │
                          │  │  OPEN → INVESTIGATING → RESOLVED → CLOSED   │   │
                          │  │  (invalid transitions raise errors)          │   │
                          │  │                                              │   │
                          │  │  Strategy Pattern (Alerting):                │   │
                          │  │  P0 → CriticalAlertStrategy (page on-call)  │   │
                          │  │  P1 → MediumAlertStrategy  (notify team)    │   │
                          │  │  P2 → LowAlertStrategy     (backlog ticket) │   │
                          │  └──────────────────────────────────────────────   │
                          └──────────────────────────────────────────────────────┘
                                    │              │               │
               ┌────────────────────┼──────────────┼───────────────┼───────────────┐
               ▼                    ▼              ▼               ▼               ▼
      ┌──────────────┐   ┌──────────────┐  ┌───────────┐  ┌──────────────┐
      │  PostgreSQL  │   │   MongoDB    │  │   Redis   │  │  WebSocket   │
      │  (port 5432) │   │  (port 27017)│  │(port 6379)│  │  /ws  (live) │
      │              │   │              │  │           │  │              │
      │ Work Items   │   │ Raw Signals  │  │ • Debounce│  │ Broadcasts:  │
      │ RCA Records  │   │ Audit Log    │  │ • Locks   │  │ - new signal │
      │ MTTR values  │   │ Signal→Incid │  │ • Cache   │  │ - status chg │
      │              │   │ timeseries   │  │ • RateLimit│ │ - rca submit │
      └──────────────┘   └──────────────┘  └───────────┘  └──────────────┘
```

---

## Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| Frontend | Vue 3 + Vite + Pinia | Reactive dashboard, real-time updates |
| Backend | FastAPI + asyncio | Async HTTP API, WebSocket |
| Queue | asyncio.Queue (bounded) | Backpressure + in-memory buffering |
| ORM | SQLAlchemy 2 (async) | PostgreSQL access with transactions |
| Source of Truth | PostgreSQL 16 | Incidents, RCA records (ACID) |
| Signal Store | MongoDB 7 | High-volume raw signals / audit log |
| Cache + Locks | Redis 7 | Debounce, dashboard cache, rate limit, distributed locks |
| Containerization | Docker + Compose | One-command setup |

---

## Setup Instructions (Docker Compose)

### Prerequisites

- Docker ≥ 24.0
- Docker Compose ≥ 2.20

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd ims
```

### 2. Start all services

```bash
docker compose up --build
```

This starts:
- PostgreSQL on `localhost:5432`
- MongoDB on `localhost:27017`
- Redis on `localhost:6379`
- FastAPI backend on `localhost:8000`
- Vue frontend on `localhost:8080`

### 3. Verify health

```bash
curl http://localhost:8000/health
```

Expected:
```json
{
  "status": "healthy",
  "checks": { "postgres": "ok", "mongo": "ok", "redis": "ok" }
}
```

### 4. Open the dashboard

```
http://localhost:8080
```

### 5. Generate sample data

```bash
# From your host (requires Python + httpx)
pip install httpx
python scripts/generate_sample_data.py --url http://localhost:8000

# OR from inside Docker
docker exec ims_backend python /app/scripts/generate_sample_data.py
```

---

## Running Tests

```bash
# Install test deps locally
pip install -r backend/requirements.txt

# Run unit tests
cd ims
pytest tests/ -v
```

Tests cover:
- All 9 valid/invalid state transitions
- RCA field validation (missing fields, invalid root cause, end < start)
- MTTR calculation correctness

---

## API Documentation

Interactive docs available at: `http://localhost:8000/docs`

### Signal Ingestion

#### `POST /signals`
Ingest a raw system signal. Returns immediately (async queue).

**Request:**
```json
{
  "component_id": "RDBMS_PRIMARY_01",
  "severity": "P0",
  "message": "Connection pool exhausted",
  "timestamp": "2024-01-15T10:30:00Z"
}
```

**Response `202 Accepted`:**
```json
{
  "status": "accepted",
  "queue_depth": 4
}
```

**Rate limit:** 60,000 signals/minute. Returns `429` if exceeded.  
**Backpressure:** Returns `503` if internal queue exceeds 50,000 items.

---

### Incidents

#### `GET /incidents`
List all incidents sorted by severity (P0 → P1 → P2), then newest first.  
Served from Redis cache (10s TTL) to avoid DB hammering.

**Response:**
```json
[
  {
    "id": "uuid",
    "component_id": "RDBMS_PRIMARY_01",
    "severity": "P0",
    "status": "INVESTIGATING",
    "signal_count": 47,
    "created_at": "...",
    "updated_at": "...",
    "rca_id": null,
    "mttr_seconds": null
  }
]
```

#### `GET /incidents/{id}`
Get incident detail including linked signals from MongoDB and RCA if submitted.

#### `PATCH /incidents/{id}/status`
Advance incident to the next state.

**Valid transitions only:**
```
OPEN → INVESTIGATING → RESOLVED → CLOSED
```
Attempting `OPEN → RESOLVED` returns `422`. Attempting `RESOLVED → CLOSED` without RCA returns `422`.

**Request:**
```json
{ "status": "INVESTIGATING" }
```

---

### RCA

#### `POST /incidents/{id}/rca`
Submit Root Cause Analysis. Required before CLOSED transition.

**Request:**
```json
{
  "start_time": "2024-01-15T09:00:00Z",
  "end_time": "2024-01-15T10:30:00Z",
  "root_cause": "DATABASE_FAILURE",
  "fix_applied": "Promoted standby replica, flushed connection pool.",
  "prevention_steps": "Add read replica, configure pg_bouncer, set connection limits."
}
```

Valid `root_cause` values:
`DATABASE_FAILURE`, `CACHE_FAILURE`, `NETWORK_PARTITION`, `MEMORY_EXHAUSTION`, `CPU_SPIKE`, `DISK_FULL`, `DEPENDENCY_TIMEOUT`, `CONFIGURATION_ERROR`, `DEPLOYMENT_ISSUE`, `UNKNOWN`

**Response** includes `mttr_seconds` and `mttr_minutes` computed automatically.

---

### Observability

#### `GET /health`
Returns health of all subsystems (PostgreSQL, MongoDB, Redis) + queue stats.

#### `GET /metrics`
Returns current queue depth, signals/sec, active incident count.

Console logs throughput every 5 seconds:
```
[METRICS] 2024-01-15T10:00:05Z | signals/sec=342.1 | queue_depth=128 | active_incidents=3 | total_processed=17100 | dropped=0
```

#### `WebSocket /ws`
Connect for real-time push events:
```json
{ "event": "incident_updated", "data": { ...incident } }
{ "event": "rca_submitted", "data": { "rca": {...}, "incident": {...} } }
{ "event": "signal_processed", "data": { "is_new_incident": true, "incident_id": "..." } }
```

---

## Backpressure Handling

The system is designed to never crash under load. Here's how:

### 1. Bounded Async Queue (Primary Backpressure)

```
POST /signals → asyncio.Queue(maxsize=50,000)
                     │
         ┌───────────┴───────────┐
     Queue full?              Queue has space?
         │                        │
    Return 503              Put item (non-blocking)
    "Backpressure"          Return 202 Accepted
    applied                      │
                          8 worker coroutines
                          drain queue async
```

The HTTP handler uses `put_nowait()` — it never blocks. If the queue is full, it immediately returns `503`, letting the caller back off. This ensures the HTTP thread is never blocked waiting for slow DB writes.

### 2. Rate Limiting (Upstream Guard)

Redis-based counter (`INCR` + `EXPIRE`) limits signals to **60,000/minute** at the API boundary. Excess traffic gets a `429` before even entering the queue.

### 3. Worker Pool Isolation

8 async worker coroutines drain the queue independently. A slow MongoDB write on worker 3 doesn't block workers 1, 2, 4–8. Workers catch individual exceptions and continue.

### 4. MongoDB Non-Blocking Write

MongoDB signal writes are attempted first. If they fail, the error is logged but processing continues — the incident creation in PostgreSQL is not blocked by MongoDB latency. The audit log is best-effort; incident management is not.

### 5. Redis Lock with TTL

Each distributed lock has a 15-second TTL. If a worker crashes holding a lock, the TTL automatically releases it, preventing permanent deadlock.

### 6. Connection Pool Pre-Warming

SQLAlchemy pool is configured with `pool_size=20, max_overflow=40` and `pool_pre_ping=True` to handle transient DB failures gracefully.

---

## Design Patterns

### State Pattern (Incident Lifecycle)
Each status (`OPEN`, `INVESTIGATING`, `RESOLVED`, `CLOSED`) is an object that knows its valid next states. Invalid transitions raise `IncidentTransitionError`. The `RESOLVED → CLOSED` state additionally guards for RCA presence, raising `RCARequiredError` if missing.

### Strategy Pattern (Alerting)
`AlertContext` selects the correct strategy at runtime:
- `P0` → `CriticalAlertStrategy` — logs CRITICAL, hooks into PagerDuty in production
- `P1` → `MediumAlertStrategy` — logs WARNING, hooks into Slack
- `P2` → `LowAlertStrategy` — logs INFO, creates backlog ticket

Swapping strategies requires zero changes to calling code.

---

## Project Structure

```
ims/
├── backend/
│   ├── api/
│   │   ├── signal_routes.py      # POST /signals
│   │   ├── incident_routes.py    # GET /incidents, GET /incidents/{id}
│   │   ├── rca_routes.py         # POST /incidents/{id}/rca
│   │   ├── status_routes.py      # PATCH /incidents/{id}/status
│   │   ├── health_routes.py      # GET /health
│   │   └── metrics_routes.py     # GET /metrics
│   ├── models/
│   │   ├── pg_models.py          # SQLAlchemy ORM (Incident, RCA)
│   │   └── mongo_models.py       # Pydantic signal schemas
│   ├── services/
│   │   ├── signal_service.py     # Debounce + ingestion pipeline
│   │   ├── incident_service.py   # CRUD + RCA + MTTR
│   │   ├── state_machine.py      # State Pattern
│   │   └── alert_strategy.py     # Strategy Pattern
│   ├── workers/
│   │   ├── queue_worker.py       # Bounded queue + worker pool
│   │   └── metrics_worker.py     # Throughput reporter
│   ├── utils/
│   │   ├── config.py             # Pydantic settings
│   │   └── db.py                 # DB connection management
│   ├── main.py                   # FastAPI app + lifespan
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── views/
│   │   │   ├── IncidentList.vue  # Dashboard with auto-refresh
│   │   │   ├── IncidentDetail.vue# Signals + status control
│   │   │   └── RCAForm.vue       # RCA submission form
│   │   ├── stores/
│   │   │   └── incidents.js      # Pinia state store
│   │   ├── router/index.js       # Vue Router
│   │   ├── api.js                # Axios client
│   │   ├── App.vue               # Layout + WebSocket
│   │   └── main.js
│   ├── vite.config.js
│   ├── package.json
│   └── Dockerfile
├── scripts/
│   └── generate_sample_data.py   # Burst signal simulator
├── tests/
│   └── test_rca_and_state.py     # Unit tests
├── docker-compose.yml
├── pytest.ini
└── README.md
```

---

## Edge Cases Handled

| Edge Case | Handling |
|---|---|
| Duplicate signal flood | Redis debounce key (10s window) + distributed lock |
| DB failure | asyncpg pool with pre-ping; retry logic in `get_db_with_retry` |
| Missing RCA on close | `RCARequiredError` enforced in State Pattern |
| Invalid status transitions | `IncidentTransitionError` raised, returns 422 |
| Concurrent incident creation | Redis `SET NX` lock (Lua CAS for safe release) |
| Queue overflow | Bounded `asyncio.Queue`, returns 503 on full |
| Large payload signals | 5000-char message limit on `SignalIngest` |
| Partial RCA submission | All fields validated before DB write |
| Time mismatch (end < start) | Explicit check, raises `ValueError` |
| Cache inconsistency | Cache invalidated on every write; short TTL (10s) |
| MongoDB write failure | Logged, does not block incident creation |
