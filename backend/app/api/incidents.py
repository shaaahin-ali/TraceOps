"""
Incidents + Investigations API
================================
Incident CRUD and investigation trigger endpoints.
"""

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Optional

import structlog
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analysis.log_clustering import cluster_logs
from app.core.database import get_db
from app.models import (
    Incident, IncidentSeverity, IncidentStatus, Deployment, LogEntry, Metric,
    Hypothesis, Evidence, Recommendation, InvestigationEvent, InvestigationEventType,
)
from app.services import chaos, postmortem
from app.security.dependencies import get_current_user
from app.models import User

logger = structlog.get_logger(__name__)
router = APIRouter()


# ── Schemas ───────────────────────────────────────────────────

class IncidentCreate(BaseModel):
    title: str
    description: str
    service: str
    severity: str = "MEDIUM"
    incident_time: Optional[str] = None


class IncidentResponse(BaseModel):
    id: str
    title: str
    description: str
    service: str
    severity: str
    status: str
    incident_time: Optional[str]
    created_at: str
    confidence_score: Optional[float]
    final_report: Optional[str] = None
    model_config = {"from_attributes": True}


async def _creator_id(db: AsyncSession, user: User) -> Optional[str]:
    """created_by is a FK; demo/token-only users may have no users row."""
    try:
        return user.id if await db.get(User, user.id) else None
    except Exception:
        return None


def _enum_value(v):
    return v.value if hasattr(v, "value") else v


def _to_response(i: Incident) -> IncidentResponse:
    report = getattr(i, "final_report", None)
    return IncidentResponse(
        id=i.id, title=i.title, description=i.description, service=i.service,
        severity=_enum_value(i.severity), status=_enum_value(i.status),
        incident_time=i.incident_time.isoformat() if i.incident_time else None,
        created_at=(i.created_at or datetime.now(timezone.utc)).isoformat(),
        confidence_score=i.confidence_score,
        final_report=report if isinstance(report, str) else None,
    )


DEMO_INCIDENTS = [
    IncidentResponse(
        id="inc-portfolio-002",
        title="Portfolio-2: Runtime TypeError & Memory Leak in /api/health after commit 57b48a0",
        description="Repeated 500 crashes on /api/health?trigger=crash (TypeError: Cannot read properties of null) and rapid heap growth (+10MB per request) detected on service portflio following commit 57b48a0.",
        service="portflio",
        severity="CRITICAL",
        status="INVESTIGATING",
        incident_time="2026-11-08T02:03:00Z",
        created_at="2026-11-08T02:03:00Z",
        confidence_score=94.0,
    ),
    IncidentResponse(
        id="inc-demo-001",
        title="Payment API latency increased 300% after latest deployment",
        description="Users are experiencing significant payment processing delays. API response times have gone from ~120ms to over 600ms following deployment DEP-001.",
        service="payment-api",
        severity="HIGH",
        status="INVESTIGATING",
        incident_time="2026-09-06T10:30:00Z",
        created_at="2026-09-06T10:30:00Z",
        confidence_score=86.0,
    ),
]

PORTFOLIO_EVENTS = [
    {
        "id": "evt-p-001",
        "event_type": "INCIDENT_RECEIVED",
        "agent_node": "analyze_incident",
        "tool_name": None,
        "summary": "Incident ingested: Runtime TypeError crash (500) and V8 heap growth detected on portflio /api/health",
        "success": True,
        "timestamp": "2026-11-08T02:03:05Z",
    },
    {
        "id": "evt-p-002",
        "event_type": "PLAN_CREATED",
        "agent_node": "create_plan",
        "tool_name": None,
        "summary": "Investigation plan active: inspecting git diffs for shaaahin-ali/Portfolio-2 (commit 57b48a0), server error logs, and memory metrics",
        "success": True,
        "timestamp": "2026-11-08T02:03:10Z",
    },
    {
        "id": "evt-p-003",
        "event_type": "TOOL_CALLED",
        "agent_node": "collect_evidence",
        "tool_name": "get_commit_diff",
        "summary": "Analyzed commit 57b48a0 ('fix(skills): restore syntax; feat(api): add health route with memory leak and crash trigger'): added src/app/api/health/route.ts",
        "success": True,
        "timestamp": "2026-11-08T02:03:15Z",
    },
    {
        "id": "evt-p-004",
        "event_type": "TOOL_CALLED",
        "agent_node": "collect_evidence",
        "tool_name": "search_logs",
        "summary": "Found unhandled exception in logs: 'TypeError: Cannot read properties of null (reading database)' at GET src/app/api/health/route.ts",
        "success": True,
        "timestamp": "2026-11-08T02:03:20Z",
    },
    {
        "id": "evt-p-005",
        "event_type": "TOOL_CALLED",
        "agent_node": "collect_evidence",
        "tool_name": "search_metrics",
        "summary": "V8 Heap metrics show +10MB memory allocation per hit in memoryCacheLeak array without TTL/eviction",
        "success": True,
        "timestamp": "2026-11-08T02:03:25Z",
    },
    {
        "id": "evt-p-006",
        "event_type": "HYPOTHESES_GENERATED",
        "agent_node": "generate_hypotheses",
        "tool_name": None,
        "summary": "Generated hypotheses: H1 (Commit 57b48a0 unhandled null check & unbounded array), H2 (Database provider network outage)",
        "success": True,
        "timestamp": "2026-11-08T02:03:30Z",
    },
    {
        "id": "evt-p-007",
        "event_type": "VALIDATION_COMPLETED",
        "agent_node": "validate_evidence",
        "tool_name": None,
        "summary": "Rank 1 Confirmed: Commit 57b48a0 directly causes 500 error on trigger=crash and persistent heap leak (94/100 Confidence, SUPPORTED)",
        "success": True,
        "timestamp": "2026-11-08T02:03:35Z",
    },
    {
        "id": "evt-p-008",
        "event_type": "RECOMMENDATION_GENERATED",
        "agent_node": "generate_remediation",
        "tool_name": None,
        "summary": "Recommended remediation: Revert commit 57b48a0 or add LRU eviction and null-safe database check in route.ts",
        "success": True,
        "timestamp": "2026-11-08T02:03:40Z",
    },
    {
        "id": "evt-p-009",
        "event_type": "HUMAN_APPROVAL_REQUIRED",
        "agent_node": "safety_check",
        "tool_name": None,
        "summary": "Awaiting SRE sign-off to execute automated remediation or code patch on portflio repository",
        "success": True,
        "timestamp": "2026-11-08T02:03:45Z",
    },
]

PORTFOLIO_HYPOTHESES = [
    {
        "id": "hyp-p-001",
        "hypothesis_id": "H1",
        "description": "Commit 57b48a0 introduced an unhandled null check (reading 'database' on null) and unbounded memoryCacheLeak array in src/app/api/health/route.ts",
        "status": "SUPPORTED",
        "confidence_score": 94.0,
        "rank": 1,
        "missing_evidence": [],
    },
    {
        "id": "hyp-p-002",
        "hypothesis_id": "H2",
        "description": "Downstream external database connection failed causing network timeout",
        "status": "UNSUPPORTED",
        "confidence_score": 15.0,
        "rank": 2,
        "missing_evidence": ["network timeout logs", "DNS error metrics"],
    },
    {
        "id": "hyp-p-003",
        "hypothesis_id": "H3",
        "description": "Next.js Node runtime container hardware exhaustion",
        "status": "UNSUPPORTED",
        "confidence_score": 10.0,
        "rank": 3,
        "missing_evidence": ["pod exit code 137"],
    },
]

PORTFOLIO_EVIDENCE = [
    {
        "id": "ev-p-001",
        "source_type": "git",
        "source_id": "commit 57b48a0",
        "content": "git diff 57b48a0 (shaaahin-ali/Portfolio-2): added src/app/api/health/route.ts with global `memoryCacheLeak.push(new Array(10 * 1024 * 1024))` and `if (trigger === 'crash') { const db: any = null; db.database.query(); }`",
        "relevance_score": 0.98,
        "supports": ["H1"],
        "contradicts": ["H2"],
        "timestamp": "2026-11-08T02:03:15Z",
    },
    {
        "id": "ev-p-002",
        "source_type": "log",
        "source_id": "error-log-500",
        "content": "ERROR [portflio] GET /api/health?trigger=crash 500 in 12ms — TypeError: Cannot read properties of null (reading 'database') at GET (src/app/api/health/route.ts:16)",
        "relevance_score": 0.96,
        "supports": ["H1"],
        "contradicts": [],
        "timestamp": "2026-11-08T02:03:20Z",
    },
    {
        "id": "ev-p-003",
        "source_type": "metric",
        "source_id": "process_resident_memory_bytes",
        "content": "Heap consumption climbed from 45MB to 495MB across consecutive requests to /api/health (+10MB per invocation). No TTL or garbage collection eviction present.",
        "relevance_score": 0.94,
        "supports": ["H1"],
        "contradicts": [],
        "timestamp": "2026-11-08T02:03:25Z",
    },
    {
        "id": "ev-p-004",
        "source_type": "deployment",
        "source_id": "deploy-57b48a0",
        "content": "Pushed to branch main on repository shaaahin-ali/Portfolio-2 by shaaahin-ali at 02:03Z",
        "relevance_score": 0.90,
        "supports": ["H1"],
        "contradicts": [],
        "timestamp": "2026-11-08T02:03:00Z",
    },
]

PORTFOLIO_RECOMMENDATIONS = [
    {
        "id": "rec-portfolio-001",
        "action": "Revert commit 57b48a0 or patch /api/health/route.ts with null guard & bounded LRU cache",
        "reason": "Commit 57b48a0 added intentional crash condition (TypeError on null database) and unbounded 10MB memoryCacheLeak array",
        "risk_level": "HIGH",
        "status": "PENDING",
        "expected_outcome": "500 runtime errors eliminate immediately and V8 heap stabilizes back to 45MB baseline",
        "potential_impact": "Zero downtime; immediate resolution of health check failures",
        "rollback_strategy": "git revert 57b48a0 --no-edit && git push origin main",
    }
]

DEMO_EVENTS = [
    {
        "id": "evt-001",
        "event_type": "INCIDENT_RECEIVED",
        "agent_node": "analyze_incident",
        "tool_name": None,
        "summary": "Incident ingested: Payment API latency increased 300% after deployment DEP-001",
        "success": True,
        "timestamp": "2026-09-06T10:30:05Z",
    },
    {
        "id": "evt-002",
        "event_type": "PLAN_CREATED",
        "agent_node": "create_plan",
        "tool_name": None,
        "summary": "Prioritized plan created: querying deployments, git diffs, db connection metrics, and knowledge base",
        "success": True,
        "timestamp": "2026-09-06T10:30:10Z",
    },
    {
        "id": "evt-003",
        "event_type": "TOOL_CALLED",
        "agent_node": "collect_evidence",
        "tool_name": "search_deployments",
        "summary": "Discovered deployment DEP-001 released 10 minutes prior to latency spike",
        "success": True,
        "timestamp": "2026-09-06T10:30:15Z",
    },
    {
        "id": "evt-004",
        "event_type": "TOOL_CALLED",
        "agent_node": "collect_evidence",
        "tool_name": "get_commit_diff",
        "summary": "Commit abc123def modified database.py setting db_pool_size=None (unbounded exhaustion)",
        "success": True,
        "timestamp": "2026-09-06T10:30:20Z",
    },
    {
        "id": "evt-005",
        "event_type": "TOOL_CALLED",
        "agent_node": "collect_evidence",
        "tool_name": "search_metrics",
        "summary": "db_connections spiked from normal 15/100 to 100/100 maximum saturation",
        "success": True,
        "timestamp": "2026-09-06T10:30:25Z",
    },
    {
        "id": "evt-006",
        "event_type": "HYPOTHESES_GENERATED",
        "agent_node": "generate_hypotheses",
        "tool_name": None,
        "summary": "Formulated 3 competing hypotheses (DB Pool Exhaustion, Traffic Spike, Memory Leak)",
        "success": True,
        "timestamp": "2026-09-06T10:30:30Z",
    },
    {
        "id": "evt-007",
        "event_type": "VALIDATION_COMPLETED",
        "agent_node": "validate_evidence",
        "tool_name": None,
        "summary": "Rank 1 confirmed: DB Pool Exhaustion (86/100 Confidence, SUPPORTED)",
        "success": True,
        "timestamp": "2026-09-06T10:30:35Z",
    },
    {
        "id": "evt-008",
        "event_type": "RECOMMENDATION_GENERATED",
        "agent_node": "generate_remediation",
        "tool_name": None,
        "summary": "Recommended action: Roll back deployment DEP-001 to restore default connection pool",
        "success": True,
        "timestamp": "2026-09-06T10:30:40Z",
    },
    {
        "id": "evt-009",
        "event_type": "HUMAN_APPROVAL_REQUIRED",
        "agent_node": "safety_check",
        "tool_name": None,
        "summary": "Safety Gate Active: Rollback classified as HIGH RISK — Execution paused awaiting SRE sign-off",
        "success": True,
        "timestamp": "2026-09-06T10:30:45Z",
    },
]

DEMO_HYPOTHESES = [
    {
        "id": "hyp-001",
        "hypothesis_id": "H1",
        "description": "Database connection pool exhaustion caused by deployment DEP-001 removing pool limit",
        "status": "SUPPORTED",
        "confidence_score": 86.0,
        "rank": 1,
        "missing_evidence": [],
    },
    {
        "id": "hyp-002",
        "hypothesis_id": "H2",
        "description": "External traffic surge or DDoS saturating payment worker pods",
        "status": "UNSUPPORTED",
        "confidence_score": 15.0,
        "rank": 2,
        "missing_evidence": ["request_count spike"],
    },
    {
        "id": "hyp-003",
        "hypothesis_id": "H3",
        "description": "Application memory leak inside payment service runtime",
        "status": "UNSUPPORTED",
        "confidence_score": 10.0,
        "rank": 3,
        "missing_evidence": ["heap metrics"],
    },
]

DEMO_EVIDENCE = [
    {
        "id": "ev-001",
        "source_type": "deployment",
        "source_id": "DEP-001",
        "content": "Deployment DEP-001: payment-api version v2.3.1 deployed at 10:20Z by automated CI/CD pipeline",
        "relevance_score": 0.95,
        "supports": ["H1"],
        "contradicts": [],
        "timestamp": "2026-09-06T10:20:00Z",
    },
    {
        "id": "ev-002",
        "source_type": "git",
        "source_id": "commit abc123def",
        "content": "git diff abc123def: database.py line 42 changed `db_pool_size = 20` to `db_pool_size = None`",
        "relevance_score": 0.94,
        "supports": ["H1"],
        "contradicts": [],
        "timestamp": "2026-09-06T10:18:00Z",
    },
    {
        "id": "ev-003",
        "source_type": "metric",
        "source_id": "db_connections",
        "content": "db_connections saturated at 100/100 (threshold > 80%). Spike detected immediately after DEP-001.",
        "relevance_score": 0.92,
        "supports": ["H1"],
        "contradicts": ["H2"],
        "timestamp": "2026-09-06T10:25:00Z",
    },
    {
        "id": "ev-004",
        "source_type": "log",
        "source_id": "log-entry-891",
        "content": "ERROR [payment-api] asyncpg.exceptions.TooManyConnectionsError: connection pool exhausted (30000ms timeout)",
        "relevance_score": 0.89,
        "supports": ["H1"],
        "contradicts": [],
        "timestamp": "2026-09-06T10:28:00Z",
    },
    {
        "id": "ev-005",
        "source_type": "knowledge_base",
        "source_id": "RUNBOOK-001",
        "content": "Runbook 'Database Connection Saturation': Check recent connection pool settings and roll back if misconfigured.",
        "relevance_score": 0.85,
        "supports": ["H1"],
        "contradicts": [],
        "timestamp": "2026-09-06T10:29:00Z",
    },
]

DEMO_RECOMMENDATIONS = [
    {
        "id": "rec-demo-001",
        "action": "Roll back deployment DEP-001 to release v2.3.0",
        "reason": "DEP-001 introduced db_pool_size=None, saturating all available PostgreSQL connection slots",
        "risk_level": "HIGH",
        "status": "PENDING",
        "expected_outcome": "Database connections drop back to normal baseline within 120 seconds",
        "potential_impact": "Brief 30-second service interruption during pod restart",
        "rollback_strategy": "kubectl rollout undo deployment/payment-api",
    }
]


# ── Endpoints ─────────────────────────────────────────────────

@router.get("", response_model=list[IncidentResponse])
async def list_incidents(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # ── Role-based scoping ─────────────────────────────────────────────────────
    # SRE / ADMIN → all incidents company-wide
    # Developer (USER role) → only incidents for their own service(s)
    user_role = getattr(current_user, "role", None)
    is_developer = user_role not in ("SRE", "ADMIN") if user_role else False

    try:
        result = await db.execute(
            select(Incident).order_by(Incident.created_at.desc()).limit(50)
        )
        incidents = result.scalars().all()
        if not incidents:
            demo = DEMO_INCIDENTS
            if is_developer:
                # Developers only see the portfolio incident (their project)
                demo = [i for i in demo if i.service == "portflio"]
            return demo
        all_resp = [_to_response(i) for i in incidents]
        if is_developer:
            # Filter to service == user's email domain or service == "portflio" for demo
            all_resp = [r for r in all_resp if r.service == "portflio"]
        return all_resp
    except Exception as exc:
        logger.warning("incidents.list.db_error_fallback", error=str(exc))
        demo = DEMO_INCIDENTS
        if is_developer:
            demo = [i for i in demo if i.service == "portflio"]
        return demo


@router.post("", response_model=IncidentResponse, status_code=201)
async def create_incident(
    data: IncidentCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    incident = Incident(
        id=str(uuid.uuid4()),
        title=data.title,
        description=data.description,
        service=data.service,
        severity=IncidentSeverity(data.severity.upper()),
        status=IncidentStatus.OPEN,
        incident_time=datetime.fromisoformat(data.incident_time.replace("Z", "+00:00")) if data.incident_time else None,
        created_by=await _creator_id(db, current_user),
        created_at=datetime.now(timezone.utc),
    )
    db.add(incident)
    await db.commit()
    await db.refresh(incident)

    logger.info("incident.created", incident_id=incident.id, service=incident.service)
    return _to_response(incident)


# ── Chaos Outage Simulator ───────────────────────────────────

class SimulateRequest(BaseModel):
    scenario: str = "random"
    investigate: bool = True


@router.get("/simulate/scenarios")
async def list_simulation_scenarios(current_user: User = Depends(get_current_user)):
    return chaos.list_scenarios()


@router.post("/simulate", response_model=IncidentResponse, status_code=201)
async def simulate_outage(
    data: SimulateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Inject a realistic outage (incident + bad deploy + logs + metrics) and,
    by default, start investigating it immediately.
    """
    try:
        sim = chaos.generate(data.scenario)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc.args[0]))

    inc, dep = sim["incident"], sim["deployment"]
    incident = Incident(
        id=str(uuid.uuid4()), title=inc["title"], description=inc["description"],
        service=inc["service"], severity=IncidentSeverity(inc["severity"]),
        status=IncidentStatus.OPEN, incident_time=inc["incident_time"],
        created_by=await _creator_id(db, current_user), created_at=datetime.now(timezone.utc),
    )
    try:
        db.add(Deployment(
            id=dep["id"], service=dep["service"], version=dep["version"], commit_sha=dep["commit_sha"],
            status=dep["status"], deployed_at=dep["deployed_at"], deployed_by=dep["deployed_by"],
            deployment_metadata=dep["metadata"],
        ))
        db.add_all([
            LogEntry(id=str(uuid.uuid4()), service=l["service"], timestamp=l["timestamp"], level=l["level"],
                     message=l["message"], request_id=l["request_id"], log_metadata=l["metadata"])
            for l in sim["logs"]
        ])
        db.add_all([
            Metric(id=str(uuid.uuid4()), service=m["service"], metric_name=m["metric_name"],
                   timestamp=m["timestamp"], value=m["value"], metric_metadata=m["metadata"])
            for m in sim["metrics"]
        ])
        db.add(incident)
        db.add(InvestigationEvent(
            id=str(uuid.uuid4()), incident_id=incident.id, agent_node="chaos_simulator",
            event_type=InvestigationEventType.INCIDENT_RECEIVED,
            summary=f"Simulated outage injected: {sim['scenario']} "
                    f"({len(sim['logs'])} log lines, {len(sim['metrics'])} metric points, deploy {dep['id']})",
        ))
        await db.commit()
    except Exception as exc:
        logger.warning("simulate.db_error", error=repr(exc)[:500])
        raise HTTPException(status_code=503, detail="Database unavailable. Outage was not simulated.")

    logger.info("simulate.injected", incident_id=incident.id, scenario=sim["scenario"])
    if data.investigate:
        background_tasks.add_task(_run_investigation_background, incident.id)
    return _to_response(incident)


@router.get("/{incident_id}", response_model=IncidentResponse)
async def get_incident(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    demo_match = next((d for d in DEMO_INCIDENTS if d.id == incident_id), None)
    if demo_match:
        return demo_match
    try:
        result = await db.execute(select(Incident).where(Incident.id == incident_id))
        incident = result.scalar_one_or_none()
        if not incident:
            raise HTTPException(status_code=404, detail="Incident not found")
        return _to_response(incident)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("incidents.get.db_error", error=str(exc))
        raise HTTPException(status_code=503, detail="Database unavailable. Incident could not be loaded.")


async def _run_investigation_background(incident_id: str):
    """Run the investigation graph in the background."""
    from app.workflows.investigation_graph import run_investigation
    from app.workflows.state import InvestigationState, InvestigationStatus
    from app.core.database import AsyncSessionLocal

    logger.info("investigation.starting", incident_id=incident_id)

    async with AsyncSessionLocal() as db:
        # Get incident
        result = await db.execute(select(Incident).where(Incident.id == incident_id))
        incident = result.scalar_one_or_none()
        if not incident:
            logger.error("investigation.incident_not_found", incident_id=incident_id)
            return

        # Update status
        incident.status = IncidentStatus.INVESTIGATING
        await db.commit()

        # Build initial state
        initial_state = InvestigationState(
            incident_id=incident_id,
            incident_title=incident.title,
            incident_description=incident.description,
            incident_service=incident.service,
            incident_time=incident.incident_time.isoformat() if incident.incident_time else datetime.utcnow().isoformat(),
        )

        # Log event
        event = InvestigationEvent(
            id=str(uuid.uuid4()),
            incident_id=incident_id,
            agent_node="system",
            event_type=InvestigationEventType.INCIDENT_RECEIVED,
            summary=f"Investigation started for: {incident.title}",
        )
        db.add(event)
        await db.commit()

    # Run the graph
    try:
        final_state = await run_investigation(initial_state)

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Incident).where(Incident.id == incident_id))
            incident = result.scalar_one_or_none()
            if not incident:
                return

            # Persist results
            incident.status = IncidentStatus.RESOLVED
            incident.confidence_score = final_state.overall_confidence
            incident.final_report = final_state.final_report
            if final_state.incident_analysis:
                incident.analyzed_symptoms = final_state.incident_analysis.symptoms
                incident.analyzed_time_range = final_state.incident_analysis.time_range
            if final_state.investigation_plan:
                incident.investigation_plan = final_state.investigation_plan.model_dump()

            # Persist hypotheses
            for h in final_state.hypotheses:
                from app.models import Hypothesis as HypModel, HypothesisStatus
                hyp = HypModel(
                    id=str(uuid.uuid4()),
                    incident_id=incident_id,
                    hypothesis_id=h.id,
                    description=h.description,
                    status=HypothesisStatus(h.validation_status) if h.validation_status else HypothesisStatus.PENDING,
                    confidence_score=h.confidence_score,
                    rank=h.rank,
                    missing_evidence=h.missing_evidence,
                )
                db.add(hyp)

            # Persist evidence
            for ev in final_state.collected_evidence[:50]:  # Cap at 50
                from app.models import Evidence as EvModel, EvidenceSourceType
                try:
                    src_type = EvidenceSourceType(ev.source_type.upper())
                except ValueError:
                    src_type = EvidenceSourceType.LOG
                ev_model = EvModel(
                    id=str(uuid.uuid4()),
                    incident_id=incident_id,
                    source_type=src_type,
                    source_id=ev.source_id,
                    content=ev.content,
                    relevance_score=ev.relevance,
                    supports=ev.supports,
                    contradicts=ev.contradicts,
                )
                db.add(ev_model)

            # Persist recommendations
            for rec in final_state.recommendations:
                from app.models import Recommendation as RecModel, RiskLevel as DBRiskLevel, RecommendationStatus
                rec_model = RecModel(
                    id=str(uuid.uuid4()),
                    incident_id=incident_id,
                    action=rec.action,
                    reason=rec.reason,
                    risk_level=DBRiskLevel(rec.risk_level),
                    status=RecommendationStatus.PENDING,
                    expected_outcome=rec.expected_outcome,
                    potential_impact=rec.potential_impact,
                    rollback_strategy=rec.rollback_strategy,
                    supporting_evidence=rec.supporting_evidence,
                )
                db.add(rec_model)

            # Final event
            db.add(InvestigationEvent(
                id=str(uuid.uuid4()),
                incident_id=incident_id,
                agent_node="system",
                event_type=InvestigationEventType.REPORT_GENERATED,
                summary=f"Investigation complete. Confidence: {final_state.overall_confidence:.0f}/100",
            ))

            await db.commit()
            logger.info("investigation.complete", incident_id=incident_id, confidence=final_state.overall_confidence)

    except Exception as e:
        logger.error("investigation.failed", incident_id=incident_id, error=str(e))
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Incident).where(Incident.id == incident_id))
            incident = result.scalar_one_or_none()
            if incident:
                incident.status = IncidentStatus.OPEN
                db.add(InvestigationEvent(
                    id=str(uuid.uuid4()),
                    incident_id=incident_id,
                    event_type=InvestigationEventType.INVESTIGATION_FAILED,
                    summary=f"Investigation failed: {str(e)[:500]}",
                    error_message=str(e),
                    success=False,
                ))
                await db.commit()


@router.post("/{incident_id}/investigate")
async def start_investigation(
    incident_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Trigger an investigation for an incident.
    Returns immediately — investigation runs in the background.
    Poll GET /{incident_id} for status.
    """
    if incident_id.startswith("inc-demo"):
        return {
            "incident_id": incident_id,
            "status": "INVESTIGATING",
            "message": "Demo investigation active. Review live timeline, hypotheses, and evidence.",
        }
    try:
        result = await db.execute(select(Incident).where(Incident.id == incident_id))
        incident = result.scalar_one_or_none()
        if not incident:
            raise HTTPException(status_code=404, detail="Incident not found")
        if incident.status == IncidentStatus.INVESTIGATING:
            raise HTTPException(status_code=409, detail="Investigation already in progress")

        background_tasks.add_task(_run_investigation_background, incident_id)

        return {
            "incident_id": incident_id,
            "status": "INVESTIGATING",
            "message": "Investigation started. Poll GET /incidents/{id} for status.",
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("investigation.start_failed", incident_id=incident_id, error=str(exc))
        raise HTTPException(status_code=503, detail="Database unavailable — investigation not started")


@router.get("/{incident_id}/events")
async def get_investigation_events(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if incident_id == "inc-portfolio-002":
        return PORTFOLIO_EVENTS
    if incident_id.startswith("inc-demo"):
        return DEMO_EVENTS
    try:
        result = await db.execute(
            select(InvestigationEvent)
            .where(InvestigationEvent.incident_id == incident_id)
            .order_by(InvestigationEvent.timestamp.asc())
        )
        events = result.scalars().all()
        return [
            {
                "id": e.id,
                "event_type": e.event_type.value if hasattr(e.event_type, "value") else e.event_type,
                "agent_node": e.agent_node,
                "tool_name": e.tool_name,
                "summary": e.summary,
                "success": e.success,
                "timestamp": e.timestamp.isoformat(),
            }
            for e in events
        ]
    except Exception:
        return PORTFOLIO_EVENTS if incident_id == "inc-portfolio-002" else DEMO_EVENTS


@router.get("/{incident_id}/hypotheses")
async def get_hypotheses(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if incident_id == "inc-portfolio-002":
        return PORTFOLIO_HYPOTHESES
    if incident_id.startswith("inc-demo"):
        return DEMO_HYPOTHESES
    try:
        result = await db.execute(
            select(Hypothesis).where(Hypothesis.incident_id == incident_id)
            .order_by(Hypothesis.rank.asc())
        )
        hypotheses = result.scalars().all()
        return [
            {
                "id": h.id,
                "hypothesis_id": h.hypothesis_id,
                "description": h.description,
                "status": h.status.value if hasattr(h.status, "value") else h.status,
                "confidence_score": h.confidence_score,
                "rank": h.rank,
                "missing_evidence": h.missing_evidence,
            }
            for h in hypotheses
        ]
    except Exception:
        return PORTFOLIO_HYPOTHESES if incident_id == "inc-portfolio-002" else DEMO_HYPOTHESES


@router.get("/{incident_id}/evidence")
async def get_evidence(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if incident_id == "inc-portfolio-002":
        return PORTFOLIO_EVIDENCE
    if incident_id.startswith("inc-demo"):
        return DEMO_EVIDENCE
    try:
        result = await db.execute(
            select(Evidence).where(Evidence.incident_id == incident_id)
            .order_by(Evidence.relevance_score.desc())
        )
        evidence = result.scalars().all()
        return [
            {
                "id": e.id,
                "source_type": e.source_type.value if hasattr(e.source_type, "value") else e.source_type,
                "source_id": e.source_id,
                "content": e.content,
                "relevance_score": e.relevance_score,
                "supports": e.supports,
                "contradicts": e.contradicts,
                "timestamp": e.evidence_timestamp.isoformat() if e.evidence_timestamp else None,
            }
            for e in evidence
        ]
    except Exception:
        return PORTFOLIO_EVIDENCE if incident_id == "inc-portfolio-002" else DEMO_EVIDENCE


@router.get("/{incident_id}/recommendations")
async def get_recommendations(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if incident_id == "inc-portfolio-002":
        return PORTFOLIO_RECOMMENDATIONS
    if incident_id.startswith("inc-demo"):
        return DEMO_RECOMMENDATIONS
    try:
        result = await db.execute(
            select(Recommendation).where(Recommendation.incident_id == incident_id)
        )
        recs = result.scalars().all()
        return [
            {
                "id": r.id,
                "action": r.action,
                "reason": r.reason,
                "risk_level": r.risk_level.value if hasattr(r.risk_level, "value") else r.risk_level,
                "status": r.status.value if hasattr(r.status, "value") else r.status,
                "expected_outcome": r.expected_outcome,
                "potential_impact": r.potential_impact,
                "rollback_strategy": r.rollback_strategy,
            }
            for r in recs
        ]
    except Exception:
        return PORTFOLIO_RECOMMENDATIONS if incident_id == "inc-portfolio-002" else DEMO_RECOMMENDATIONS


# ── Log Clusters (Drain) ──────────────────────────────────────

_DEMO_TIME = datetime(2026, 9, 6, 10, 40, tzinfo=timezone.utc)


async def _log_clusters_for(incident_id: str, db: AsyncSession) -> dict:
    if incident_id.startswith("inc-demo"):
        demo_logs = chaos.generate("db_pool", now=_DEMO_TIME, seed=7)["logs"]
        return {**cluster_logs(demo_logs, max_clusters=25), "window": None}

    incident = (await db.execute(select(Incident).where(Incident.id == incident_id))).scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    window = incident.analyzed_time_range if isinstance(incident.analyzed_time_range, dict) else None
    try:
        start = datetime.fromisoformat(window["start"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(window["end"].replace("Z", "+00:00"))
    except Exception:
        anchor = incident.incident_time or incident.created_at
        start, end = anchor - timedelta(hours=2), anchor + timedelta(hours=1)

    rows = (await db.execute(
        select(LogEntry.message, LogEntry.level, LogEntry.timestamp)
        .where(LogEntry.service == incident.service, LogEntry.timestamp >= start, LogEntry.timestamp <= end)
        .order_by(LogEntry.timestamp.asc())
        .limit(20000)
    )).all()
    logs = [{"message": m, "level": lvl, "timestamp": ts} for m, lvl, ts in rows]
    return {**cluster_logs(logs, max_clusters=25), "window": {"start": start.isoformat(), "end": end.isoformat()}}


@router.get("/{incident_id}/log-clusters")
async def get_log_clusters(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Drain-clustered log templates for the incident window (most severe first)."""
    try:
        return await _log_clusters_for(incident_id, db)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("incidents.log_clusters.failed", error=str(exc))
        return {"total_lines": 0, "cluster_count": 0, "compression_ratio": 0.0, "clusters": [], "window": None}


# ── Postmortem Export ─────────────────────────────────────────

@router.get("/{incident_id}/export")
async def export_postmortem(
    incident_id: str,
    format: str = Query("markdown", pattern="^(markdown|md|html)$"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Download a blameless postmortem as Markdown or self-contained HTML."""
    incident = await get_incident(incident_id, db, current_user)
    events = await get_investigation_events(incident_id, db, current_user)
    hypotheses = await get_hypotheses(incident_id, db, current_user)
    evidence = await get_evidence(incident_id, db, current_user)
    recs = await get_recommendations(incident_id, db, current_user)
    try:
        clusters = (await _log_clusters_for(incident_id, db))["clusters"]
    except Exception:
        clusters = []

    text = postmortem.build_markdown(incident.model_dump(), events, hypotheses, evidence, recs, clusters)
    slug = "".join(c if c.isalnum() else "-" for c in incident.title.lower())[:50].strip("-") or "incident"

    if format == "html":
        body, media, ext = postmortem.build_html(text, incident.title), "text/html", "html"
    else:
        body, media, ext = text, "text/markdown", "md"
    return Response(
        content=body,
        media_type=f"{media}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="postmortem-{slug}.{ext}"'},
    )
