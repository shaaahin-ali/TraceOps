"""
Chaos Outage Simulator
=======================
Generates a complete, realistic outage on demand: the incident, the bad
deployment, ~1,000 log lines and per-minute metrics that degrade right after
the deploy. Investigations then run against this data exactly as they would
against production telemetry.

Every scenario's deployment points at a real buggy commit in the incident-lab
repository, so the agent finds a genuine diff as evidence.

Pure functions only — the API layer persists the result.
"""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

WINDOW_MINUTES = 100        # telemetry history generated before "now"
DEPLOY_AT_MINUTE = 70       # deploy happens this many minutes into the window


@dataclass(frozen=True)
class Scenario:
    key: str
    name: str
    summary: str
    service: str
    severity: str
    commit_sha: str
    version: str
    title: str
    description: str
    # minute offset since deploy (negative = before) -> metric values
    metrics: Callable[[int, random.Random], dict[str, float]]
    # minute offset, rng -> list of (level, message)
    logs: Callable[[int, random.Random], list[tuple[str, str]]]


def _healthy_logs(rng: random.Random) -> list[tuple[str, str]]:
    lines = []
    for _ in range(rng.randint(4, 7)):
        lines.append(("INFO", f"POST /api/v1/payments 201 in {rng.randint(80, 160)}ms "
                              f"request_id=req_{uuid.UUID(int=rng.getrandbits(128)).hex[:10]}"))
    if rng.random() < 0.3:
        lines.append(("INFO", f"GET /health 200 in {rng.randint(1, 4)}ms"))
    return lines


# ── Scenario A: DB pool saturation ────────────────────────────

def _db_pool_metrics(m: int, rng: random.Random) -> dict[str, float]:
    if m < 0:
        return {"db_connections": rng.uniform(12, 18), "api_latency_ms": rng.uniform(105, 135),
                "error_rate": rng.uniform(0.1, 0.4), "db_query_latency_ms": rng.uniform(6, 11),
                "memory_percent": rng.uniform(42, 48)}
    ramp = min(1.0, m / 8)
    return {"db_connections": 15 + 85 * ramp, "api_latency_ms": 120 + 520 * ramp + rng.uniform(-30, 60),
            "error_rate": 0.3 + 11.5 * ramp + rng.uniform(-1, 1), "db_query_latency_ms": 9 + 880 * ramp,
            "memory_percent": rng.uniform(44, 50)}


def _db_pool_logs(m: int, rng: random.Random) -> list[tuple[str, str]]:
    if m < 0:
        return _healthy_logs(rng)
    lines = [("INFO", f"POST /api/v1/payments 201 in {rng.randint(450, 900)}ms")]
    for _ in range(rng.randint(8, 14)):
        lines.append(("ERROR", f"asyncpg.exceptions.TooManyConnectionsError: connection pool exhausted "
                               f"after {rng.choice([30000, 30001, 30002])}ms waiting for connection "
                               f"(pool_size=None, active={rng.randint(97, 100)})"))
    for _ in range(rng.randint(3, 6)):
        lines.append(("WARN", f"retry {rng.randint(1, 3)} of 3 failed acquiring DB connection "
                              f"for payment pay_{rng.randint(10000, 99999)}"))
    if rng.random() < 0.4:
        lines.append(("ERROR", "FATAL: sorry, too many clients already (max_connections=100)"))
    return lines


# ── Scenario B: memory leak / OOMKilled ───────────────────────

def _oom_metrics(m: int, rng: random.Random) -> dict[str, float]:
    if m < 0:
        mem = rng.uniform(38, 44)
    else:
        # Sawtooth: climbs ~2.4%/min, pod restarts when it hits ~97%
        mem = 40 + (m * 2.4) % 57
    return {"memory_percent": mem, "api_latency_ms": 120 + max(0, mem - 70) * 9 + rng.uniform(-10, 20),
            "error_rate": 0.2 + (6 if mem > 92 else 0) + rng.uniform(0, 0.5),
            "db_connections": rng.uniform(12, 20), "db_query_latency_ms": rng.uniform(7, 12)}


def _oom_logs(m: int, rng: random.Random) -> list[tuple[str, str]]:
    lines = _healthy_logs(rng)
    if m < 0:
        return lines
    mem = 40 + (m * 2.4) % 57
    lines.append(("INFO", f"payment cache size={rng.randint(1000, 9000) * (m + 1)} entries, no eviction configured"))
    if mem > 80:
        lines.append(("WARN", f"GC pause {rng.randint(400, 1600)}ms; heap usage {mem:.0f}% of 512MB limit"))
    if mem > 92:
        pod = f"payment-api-7d9f8b-{rng.choice(['x2k4', 'q8m1', 'z3n7'])}"
        lines.append(("ERROR", f"Container {pod} OOMKilled (exit code 137) memory limit 512Mi exceeded"))
        lines.append(("ERROR", "upstream connect error or disconnect/reset before headers. reset reason: connection termination"))
    return lines


# ── Scenario C: third-party gateway timeout ───────────────────

def _stripe_metrics(m: int, rng: random.Random) -> dict[str, float]:
    if m < 0:
        return {"api_latency_ms": rng.uniform(110, 140), "error_rate": rng.uniform(0.1, 0.3),
                "db_connections": rng.uniform(12, 18), "db_query_latency_ms": rng.uniform(6, 10),
                "memory_percent": rng.uniform(42, 47)}
    return {"api_latency_ms": rng.uniform(6500, 9500), "error_rate": rng.uniform(18, 27),
            "db_connections": rng.uniform(14, 22), "db_query_latency_ms": rng.uniform(6, 11),
            "memory_percent": rng.uniform(45, 52)}


def _stripe_logs(m: int, rng: random.Random) -> list[tuple[str, str]]:
    if m < 0:
        return _healthy_logs(rng)
    lines = []
    for _ in range(rng.randint(7, 12)):
        lines.append(("ERROR", f"httpx.ReadTimeout: Stripe API request POST /v1/payment_intents timed out "
                               f"after {rng.choice([30000, 30000, 29998])}ms (no client timeout configured)"))
    for _ in range(rng.randint(2, 5)):
        lines.append(("ERROR", f"Upstream gateway api.stripe.com returned 504 Gateway Timeout "
                               f"request_id=req_{rng.randint(100000, 999999)}"))
    lines.append(("WARN", f"worker thread pool saturated: {rng.randint(60, 64)}/64 busy waiting on external calls"))
    return lines


SCENARIOS: dict[str, Scenario] = {
    s.key: s for s in [
        Scenario(
            key="db_pool", name="Database connection pool saturation",
            summary="Deploy sets db_pool_size=None; Postgres hits max_connections.",
            service="payment-api", severity="CRITICAL", commit_sha="3276a32", version="v2.3.0",
            title="Payment API timing out — database connections saturated after deploy",
            description="Checkout requests are failing with 5xx. p95 latency jumped from ~120ms to over 600ms "
                        "and the DB connection count is pinned at the limit shortly after the latest payment-api deploy.",
            metrics=_db_pool_metrics, logs=_db_pool_logs,
        ),
        Scenario(
            key="oom", name="Memory leak in service pod (OOMKilled)",
            summary="Unbounded in-process cache grows until pods are OOMKilled.",
            service="payment-api", severity="HIGH", commit_sha="7403c4e", version="v2.4.0-rc1",
            title="payment-api pods restarting repeatedly (OOMKilled)",
            description="Pods are being OOMKilled every few minutes since the response-caching release. "
                        "Memory climbs steadily until the 512Mi limit, then the pod restarts and requests fail.",
            metrics=_oom_metrics, logs=_oom_logs,
        ),
        Scenario(
            key="stripe_timeout", name="Third-party Stripe API gateway timeout",
            summary="Client timeout removed; slow Stripe calls exhaust worker threads.",
            service="payment-api", severity="HIGH", commit_sha="6199d1b", version="v2.3.2",
            title="Payments hanging — Stripe API calls timing out",
            description="Payment intents are taking 6-9 seconds or timing out with 504s from the Stripe gateway. "
                        "Error rate is above 20%. Started after the external-service integration change was deployed.",
            metrics=_stripe_metrics, logs=_stripe_logs,
        ),
    ]
}


def list_scenarios() -> list[dict[str, str]]:
    return [{"key": s.key, "name": s.name, "summary": s.summary,
             "service": s.service, "severity": s.severity} for s in SCENARIOS.values()]


def generate(scenario_key: str, now: datetime | None = None, seed: int | None = None) -> dict[str, Any]:
    """
    Build every record for one simulated outage.

    Returns dict with 'incident', 'deployment', 'logs', 'metrics' (plain dicts).
    """
    if scenario_key == "random":
        scenario_key = random.choice(list(SCENARIOS))
    scenario = SCENARIOS.get(scenario_key)
    if scenario is None:
        raise KeyError(f"Unknown scenario {scenario_key!r}. Options: {', '.join(SCENARIOS)} or 'random'")

    rng = random.Random(seed)
    now = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    window_start = now - timedelta(minutes=WINDOW_MINUTES)
    deploy_at = window_start + timedelta(minutes=DEPLOY_AT_MINUTE)
    run_id = uuid.UUID(int=rng.getrandbits(128)).hex[:8] if seed is not None else uuid.uuid4().hex[:8]

    logs: list[dict[str, Any]] = []
    metrics: list[dict[str, Any]] = []
    for minute in range(WINDOW_MINUTES + 1):
        ts = window_start + timedelta(minutes=minute)
        since_deploy = minute - DEPLOY_AT_MINUTE
        for name, value in scenario.metrics(since_deploy, rng).items():
            metrics.append({"service": scenario.service, "metric_name": name, "timestamp": ts,
                            "value": round(max(0.0, value), 2), "metadata": {"simulation": run_id}})
        for i, (level, message) in enumerate(scenario.logs(since_deploy, rng)):
            logs.append({"service": scenario.service, "timestamp": ts + timedelta(seconds=(i * 7) % 60),
                         "level": level, "message": message,
                         "request_id": f"req_{rng.getrandbits(40):010x}",
                         "metadata": {"simulation": run_id}})

    return {
        "scenario": scenario.key,
        "incident": {
            "title": scenario.title,
            "description": f"{scenario.description}\n\n[Simulated outage · scenario={scenario.key} · run={run_id}]",
            "service": scenario.service,
            "severity": scenario.severity,
            "incident_time": now - timedelta(minutes=WINDOW_MINUTES - DEPLOY_AT_MINUTE - 10),
        },
        "deployment": {
            "id": f"SIM-{scenario.key.upper()}-{run_id}",
            "service": scenario.service,
            "version": scenario.version,
            "commit_sha": scenario.commit_sha,
            "status": "SUCCESS",
            "deployed_at": deploy_at,
            "deployed_by": "ci-pipeline (simulated)",
            "metadata": {"simulation": run_id, "scenario": scenario.key},
        },
        "logs": logs,
        "metrics": metrics,
    }
