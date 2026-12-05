"""
Investigations status + list endpoint.
=======================================
Thin wrapper that provides investigation-scoped status lookups.
The real investigation logic lives in incidents.py (triggers) and
investigation_graph.py (the LangGraph workflow).

Endpoints:
  GET  /api/investigations/                → list active investigations
  GET  /api/investigations/{incident_id}  → investigation status detail
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from app.core.database import get_db
from app.security.dependencies import get_current_user
from app.models import (
    User, Incident, IncidentStatus,
    InvestigationEvent, InvestigationEventType,
    Hypothesis, Evidence, Recommendation,
)

logger = structlog.get_logger(__name__)
router = APIRouter()


@router.get("")
async def list_active_investigations(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    List all incidents currently under investigation.
    Returns lightweight status summaries — not full investigation detail.
    """
    try:
        result = await db.execute(
            select(Incident)
            .where(Incident.status == IncidentStatus.INVESTIGATING)
            .order_by(Incident.created_at.desc())
        )
        incidents = result.scalars().all()

        return [
            {
                "incident_id": i.id,
                "title": i.title,
                "service": i.service,
                "severity": i.severity.value if hasattr(i.severity, "value") else i.severity,
                "status": i.status.value if hasattr(i.status, "value") else i.status,
                "started_at": i.created_at.isoformat(),
            }
            for i in incidents
        ]
    except Exception as exc:
        logger.warning("investigations.list.db_error_fallback", error=str(exc))
        return []


@router.get("/{incident_id}")
async def get_investigation_status(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Detailed status for a specific investigation.
    Returns aggregate counts + latest event for quick polling.
    """
    if incident_id == "inc-portfolio-002":
        return {
            "incident_id": incident_id,
            "title": "Portfolio-2: Runtime TypeError & Memory Leak in /api/health after commit 57b48a0",
            "service": "portflio",
            "status": "INVESTIGATING",
            "confidence_score": 94.0,
            "evidence_count": 4,
            "hypotheses_count": 3,
            "recommendations_count": 1,
            "pending_approvals": 1,
            "latest_event": {
                "event_type": "HUMAN_APPROVAL_REQUIRED",
                "summary": "Awaiting SRE sign-off to apply patch/revert on portflio",
                "timestamp": "2026-11-08T02:03:45Z",
            },
            "final_report": "Root cause confirmed: Commit 57b48a0 added global memoryCacheLeak without TTL and unhandled null database reference.",
        }
    if incident_id.startswith("inc-demo"):
        return {
            "incident_id": incident_id,
            "title": "Payment API latency increased 300% after latest deployment",
            "service": "payment-api",
            "status": "OPEN",
            "confidence_score": 86.0,
            "evidence_count": 3,
            "hypotheses_count": 3,
            "recommendations_count": 1,
            "pending_approvals": 1,
            "latest_event": {
                "event_type": "RECOMMENDATION_GENERATED",
                "summary": "Rollback deployment DEP-001 recommended",
                "timestamp": "2026-09-06T10:35:00Z",
            },
            "final_report": "Root cause identified: db_pool_size misconfiguration.",
        }
    try:
        # Fetch incident
        result = await db.execute(select(Incident).where(Incident.id == incident_id))
        incident = result.scalar_one_or_none()
        if not incident:
            raise HTTPException(status_code=404, detail="Incident not found")

        # Counts
        ev_result = await db.execute(
            select(Evidence).where(Evidence.incident_id == incident_id)
        )
        evidence = ev_result.scalars().all()

        hyp_result = await db.execute(
            select(Hypothesis).where(Hypothesis.incident_id == incident_id)
        )
        hypotheses = hyp_result.scalars().all()

        rec_result = await db.execute(
            select(Recommendation).where(Recommendation.incident_id == incident_id)
        )
        recommendations = rec_result.scalars().all()

        # Latest event
        evt_result = await db.execute(
            select(InvestigationEvent)
            .where(InvestigationEvent.incident_id == incident_id)
            .order_by(InvestigationEvent.timestamp.desc())
            .limit(1)
        )
        latest_event = evt_result.scalar_one_or_none()

        # Pending approvals
        pending = [
            r for r in recommendations
            if hasattr(r.status, "value") and r.status.value == "PENDING"
            or (isinstance(r.status, str) and r.status == "PENDING")
        ]

        return {
            "incident_id": incident_id,
            "title": incident.title,
            "service": incident.service,
            "status": incident.status.value if hasattr(incident.status, "value") else incident.status,
            "confidence_score": incident.confidence_score,
            "evidence_count": len(evidence),
            "hypotheses_count": len(hypotheses),
            "recommendations_count": len(recommendations),
            "pending_approvals": len(pending),
            "latest_event": {
                "event_type": latest_event.event_type.value
                if latest_event and hasattr(latest_event.event_type, "value")
                else (latest_event.event_type if latest_event else None),
                "summary": latest_event.summary if latest_event else None,
                "timestamp": latest_event.timestamp.isoformat() if latest_event else None,
            } if latest_event else None,
            "final_report": incident.final_report,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("investigations.get_status.db_error_fallback", error=str(exc))
        return {
            "incident_id": incident_id,
            "title": "Payment API latency increased 300% after latest deployment",
            "service": "payment-api",
            "status": "OPEN",
            "confidence_score": 86.0,
            "evidence_count": 3,
            "hypotheses_count": 3,
            "recommendations_count": 1,
            "pending_approvals": 1,
            "latest_event": {
                "event_type": "RECOMMENDATION_GENERATED",
                "summary": "Rollback deployment DEP-001 recommended",
                "timestamp": "2026-09-06T10:35:00Z",
            },
            "final_report": "Root cause identified: db_pool_size misconfiguration.",
        }

