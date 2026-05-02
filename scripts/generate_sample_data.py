#!/usr/bin/env python3
"""
IMS Sample Data Generator
Simulates real-world failure scenarios:
  1. RDBMS outage (P0) — burst of 50 signals
  2. Cache failure (P2) — burst of 30 signals
  3. MCP Host degradation (P1) — burst of 20 signals
  4. Async Queue backup (P1) — burst of 15 signals

Usage:
    python scripts/generate_sample_data.py --url http://localhost:8000

Requires: pip install httpx asyncio
"""
import asyncio
import httpx
import argparse
import json
from datetime import datetime, timezone, timedelta
import random

BASE_URL = "http://localhost:8000"


SCENARIOS = [
    {
        "name": "RDBMS Outage (P0)",
        "component_id": "RDBMS_PRIMARY_01",
        "severity": "P0",
        "messages": [
            "Connection pool exhausted: max_connections=100 reached",
            "Query timeout after 30000ms on table incidents",
            "Deadlock detected on transaction id 445982",
            "Replication lag critical: 45s behind primary",
            "FATAL: too many connections for role 'ims_user'",
        ],
        "count": 50,
        "burst_delay": 0.05,
    },
    {
        "name": "Cache Cluster Failure (P2)",
        "component_id": "CACHE_CLUSTER_01",
        "severity": "P2",
        "messages": [
            "Redis MISSES spiking: hit_rate=12% (expected >90%)",
            "Cache eviction rate abnormally high: 15000 keys/sec",
            "Redis OOM: maxmemory policy triggered",
            "Sentinel failover initiated for cache-primary",
        ],
        "count": 30,
        "burst_delay": 0.08,
    },
    {
        "name": "MCP Host Degradation (P1)",
        "component_id": "MCP_HOST_CLUSTER_03",
        "severity": "P1",
        "messages": [
            "Tool call latency p99=4200ms (SLO: <500ms)",
            "MCP host rejecting requests: circuit breaker OPEN",
            "Health check failed: /health returned 503",
            "Tool execution timeout: fetch_crm_data exceeded 10s",
        ],
        "count": 20,
        "burst_delay": 0.1,
    },
    {
        "name": "Async Queue Backup (P1)",
        "component_id": "ASYNC_QUEUE_CELERY_01",
        "severity": "P1",
        "messages": [
            "Queue depth critical: 85000 pending tasks",
            "Worker pool saturated: 0 idle workers",
            "Task ETA exceeded: mean_wait=42s (SLO: <5s)",
            "Dead letter queue growing: 2400 failed tasks",
        ],
        "count": 15,
        "burst_delay": 0.12,
    },
]


async def send_signal(client: httpx.AsyncClient, component_id: str, severity: str, message: str, ts: datetime):
    payload = {
        "component_id": component_id,
        "severity": severity,
        "message": message,
        "timestamp": ts.isoformat(),
    }
    try:
        r = await client.post(f"{BASE_URL}/signals", json=payload, timeout=10)
        return r.status_code
    except Exception as e:
        return f"ERR:{e}"


async def run_scenario(client: httpx.AsyncClient, scenario: dict):
    print(f"\n🚨 Scenario: {scenario['name']}")
    print(f"   Component: {scenario['component_id']} | Severity: {scenario['severity']} | Signals: {scenario['count']}")

    base_ts = datetime.now(timezone.utc)
    ok = 0
    for i in range(scenario["count"]):
        msg = random.choice(scenario["messages"])
        ts = base_ts + timedelta(seconds=i * 0.1)
        code = await send_signal(client, scenario["component_id"], scenario["severity"], msg, ts)
        if code == 202:
            ok += 1
        elif i % 10 == 0:
            print(f"   Sent {i}/{scenario['count']}… (status={code})")
        await asyncio.sleep(scenario["burst_delay"])

    print(f"   ✅ Sent {ok}/{scenario['count']} signals accepted.")


async def show_summary(client: httpx.AsyncClient):
    print("\n📊 Incident Summary:")
    try:
        r = await client.get(f"{BASE_URL}/incidents", timeout=10)
        incidents = r.json()
        for inc in incidents:
            print(f"   [{inc['severity']}] {inc['component_id'][:40]:<40} | {inc['status']:<14} | signals={inc['signal_count']}")
        print(f"\n   Total incidents created: {len(incidents)}")
    except Exception as e:
        print(f"   Could not fetch incidents: {e}")


async def health_check(client: httpx.AsyncClient) -> bool:
    try:
        r = await client.get(f"{BASE_URL}/health", timeout=5)
        h = r.json()
        print(f"✅ Backend healthy: {h.get('checks', {})}")
        return True
    except Exception as e:
        print(f"❌ Backend not reachable at {BASE_URL}: {e}")
        return False


async def main(url: str, scenario_names: list[str] | None):
    global BASE_URL
    BASE_URL = url.rstrip("/")

    async with httpx.AsyncClient() as client:
        print(f"🔗 Connecting to IMS at {BASE_URL}")
        if not await health_check(client):
            print("Start the backend first: docker compose up")
            return

        scenarios_to_run = SCENARIOS
        if scenario_names:
            scenarios_to_run = [s for s in SCENARIOS if s["component_id"] in scenario_names]

        for scenario in scenarios_to_run:
            await run_scenario(client, scenario)
            await asyncio.sleep(1)  # brief pause between scenarios

        await asyncio.sleep(2)  # allow queue workers to drain
        await show_summary(client)

    print("\n🎉 Sample data generation complete.")
    print(f"   Open the dashboard: http://localhost:8080")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="IMS Sample Data Generator")
    parser.add_argument("--url", default="http://localhost:8000", help="Backend URL")
    parser.add_argument(
        "--only",
        nargs="*",
        choices=["RDBMS_PRIMARY_01", "CACHE_CLUSTER_01", "MCP_HOST_CLUSTER_03", "ASYNC_QUEUE_CELERY_01"],
        help="Run only specific component scenarios",
    )
    args = parser.parse_args()
    asyncio.run(main(args.url, args.only))
