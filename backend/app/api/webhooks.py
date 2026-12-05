"""
GitHub Webhook Ingestion
=========================
POST /api/webhooks/github

Point a GitHub repository webhook (content type: application/json) at this
endpoint and select the events: push, workflow_run, deployment_status.

- Failed workflow runs / deployments open an incident, record the failed
  deployment, and start an investigation automatically.
- Pushes keep the mirrored repository up to date so the agent can read the
  newest commits and diffs.

Authentication is GitHub's HMAC signature (X-Hub-Signature-256) — set the same
secret in GitHub and in GITHUB_WEBHOOK_SECRET.
"""

import asyncio
import json
import uuid
from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.models import (
    Deployment, Incident, IncidentSeverity, IncidentStatus,
    InvestigationEvent, InvestigationEventType,
)
from app.services import repositories as repos
from app.services.github_webhooks import parse_event, verify_signature

logger = structlog.get_logger(__name__)
router = APIRouter()


def _parse_time(value: str | None) -> datetime:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return datetime.now(timezone.utc)


def _ensure_tracked(service: str, full_name: str | None, clone_url: str | None) -> str:
    """Return the service the repo is tracked under, mirror-cloning it if new."""
    existing = repos.find_service_by_full_name(full_name) if full_name else None
    if existing:
        repos.sync_repository(existing)
        return existing
    if repos.get_repository(service):
        repos.sync_repository(service)
        return service
    if clone_url:
        repos.register_repository(service, url=clone_url)
    return service


async def _sync_and_investigate(
    service: str, full_name: str | None, clone_url: str | None, incident_id: str | None,
) -> None:
    try:
        await asyncio.to_thread(_ensure_tracked, service, full_name, clone_url)
    except Exception as exc:
        # The investigation can still use logs/metrics/deployments without git
        logger.warning("webhook.repo_sync_failed", service=service, error=str(exc))

    if incident_id and get_settings().webhook_auto_investigate:
        from app.api.incidents import _run_investigation_background
        await _run_investigation_background(incident_id)


@router.post("/github", status_code=202)
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: str = Header(default=""),
    x_github_delivery: str = Header(default=""),
    x_hub_signature_256: str | None = Header(default=None),
):
    settings = get_settings()
    body = await request.body()

    if settings.github_webhook_secret:
        if not verify_signature(settings.github_webhook_secret, body, x_hub_signature_256):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")
    elif settings.environment == "production":
        raise HTTPException(status_code=503, detail="GITHUB_WEBHOOK_SECRET is not configured")
    else:
        logger.warning("webhook.unsigned_accepted", hint="Set GITHUB_WEBHOOK_SECRET")

    try:
        payload = json.loads(body or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Body must be JSON")

    action = parse_event(x_github_event, payload, settings.webhook_incident_on_push)
    service = repos.find_service_by_full_name(action.repo_full_name or "") or action.service
    logger.info("webhook.received", github_event=x_github_event, delivery=x_github_delivery,
                kind=action.kind, reason=action.reason, service=service)

    result = {
        "event": x_github_event,
        "delivery": x_github_delivery,
        "action": action.kind,
        "reason": action.reason,
        "service": service,
        "commit_sha": action.commit_sha,
        "changed_files": action.changed_files[:50],
        "incident_id": None,
    }

    if action.kind == "ignore":
        return result

    if action.kind == "sync":
        background_tasks.add_task(_sync_and_investigate, service, action.repo_full_name, action.clone_url, None)
        return result

    # ── incident ──────────────────────────────────────────────
    dep = action.deployment
    inc = action.incident
    try:
        async with AsyncSessionLocal() as db:
            # GitHub re-delivers on timeouts — the deployment id makes this idempotent
            if (await db.execute(select(Deployment).where(Deployment.id == dep["id"]))).scalar_one_or_none():
                result["action"] = "duplicate"
                return result

            db.add(Deployment(
                id=dep["id"], service=service, version=dep["version"][:100],
                commit_sha=dep["commit_sha"] or "unknown", status=dep["status"],
                deployed_at=_parse_time(dep["deployed_at"]), deployed_by=dep["deployed_by"],
                deployment_metadata={**dep["metadata"], "repository": action.repo_full_name},
            ))
            incident = Incident(
                id=str(uuid.uuid4()),
                title=inc["title"],
                description=inc["description"],
                service=service,
                severity=IncidentSeverity(inc["severity"]),
                status=IncidentStatus.OPEN,
                incident_time=_parse_time(inc["incident_time"]),
                created_at=datetime.now(timezone.utc),
            )
            db.add(incident)
            db.add(InvestigationEvent(
                id=str(uuid.uuid4()), incident_id=incident.id, agent_node="github_webhook",
                event_type=InvestigationEventType.INCIDENT_RECEIVED,
                summary=f"Opened from GitHub {x_github_event}: {action.reason} ({action.repo_full_name})",
            ))
            await db.commit()
            result["incident_id"] = incident.id
    except Exception as exc:
        logger.error("webhook.persist_failed", error=str(exc))
        # 5xx makes GitHub mark the delivery failed so it can be redelivered
        raise HTTPException(status_code=503, detail="Database unavailable; delivery not processed")

    background_tasks.add_task(
        _sync_and_investigate, service, action.repo_full_name, action.clone_url, result["incident_id"],
    )
    return result
