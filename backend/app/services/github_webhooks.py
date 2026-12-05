"""
GitHub Webhook Parsing
=======================
Pure functions that turn a GitHub webhook delivery into a RootTrace action.
Kept free of I/O so every event shape is unit-testable.

Handled events:
- ping                         → acknowledge
- push                         → sync the tracked repo (optionally open an incident)
- workflow_run (failure)       → open incident + record failed deployment
- deployment_status (failure)  → open incident + record failed deployment
Everything else is acknowledged and ignored.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

FAILED_CONCLUSIONS = {"failure", "timed_out", "startup_failure"}
FAILED_DEPLOY_STATES = {"failure", "error"}


@dataclass
class WebhookAction:
    kind: Literal["ignore", "sync", "incident"]
    reason: str
    repo_full_name: str | None = None
    clone_url: str | None = None
    service: str | None = None
    commit_sha: str | None = None
    changed_files: list[str] = field(default_factory=list)
    incident: dict[str, Any] | None = None
    deployment: dict[str, Any] | None = None


def verify_signature(secret: str, body: bytes, signature_header: str | None) -> bool:
    """Validate GitHub's X-Hub-Signature-256 header (constant-time compare)."""
    if not secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.removeprefix("sha256="))


def service_from_repo_name(name: str) -> str:
    """'Payments_API' -> 'payments_api' (must satisfy the registry's service pattern)."""
    cleaned = re.sub(r"[^a-z0-9._-]", "-", (name or "").lower()).strip("-.") or "unknown-service"
    return cleaned[:100]


def _first_line(text: str | None) -> str:
    return (text or "").strip().splitlines()[0] if (text or "").strip() else ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _repo_bits(payload: dict[str, Any]) -> tuple[str | None, str | None, str]:
    repo = payload.get("repository") or {}
    return repo.get("full_name"), repo.get("clone_url"), service_from_repo_name(repo.get("name", ""))


def parse_event(event: str, payload: dict[str, Any], incident_on_push: bool = False) -> WebhookAction:
    full_name, clone_url, service = _repo_bits(payload)
    base = dict(repo_full_name=full_name, clone_url=clone_url, service=service)

    if event == "ping":
        return WebhookAction(kind="ignore", reason="pong", **base)

    if event == "push":
        return _parse_push(payload, incident_on_push, base)

    if event == "workflow_run":
        return _parse_workflow_run(payload, base)

    if event == "deployment_status":
        return _parse_deployment_status(payload, base)

    return WebhookAction(kind="ignore", reason=f"event '{event}' not handled", **base)


def _parse_push(payload: dict[str, Any], incident_on_push: bool, base: dict) -> WebhookAction:
    if payload.get("deleted"):
        return WebhookAction(kind="ignore", reason="branch deleted", **base)

    commits = payload.get("commits") or []
    files: list[str] = []
    for c in commits:
        for key in ("added", "modified", "removed"):
            files.extend(c.get(key) or [])
    files = sorted(set(files))
    head = payload.get("head_commit") or {}
    sha = payload.get("after") or head.get("id")
    branch = (payload.get("ref") or "").removeprefix("refs/heads/")

    action = WebhookAction(
        kind="sync", reason=f"push of {len(commits)} commit(s) to {branch}",
        commit_sha=sha, changed_files=files, **base,
    )
    if not incident_on_push:
        return action

    author = (head.get("author") or {}).get("name") or (payload.get("pusher") or {}).get("name", "unknown")
    action.kind = "incident"
    action.incident = {
        "title": f"Change pushed to {base['service']}@{branch}: {_first_line(head.get('message'))}"[:480],
        "description": (
            f"{len(commits)} commit(s) pushed to {base['repo_full_name']} on '{branch}' by {author}.\n"
            f"Head commit: {sha}\nMessage: {head.get('message', '').strip()}\n"
            f"Changed files ({len(files)}): {', '.join(files[:25])}"
        ),
        "severity": "LOW",
        "incident_time": head.get("timestamp") or _now(),
    }
    action.deployment = {
        "id": f"GH-PUSH-{(sha or '')[:12]}",
        "version": branch or "unknown",
        "commit_sha": (sha or "")[:40],
        "status": "PUSHED",
        "deployed_at": head.get("timestamp") or _now(),
        "deployed_by": author,
        "metadata": {"source": "github_push", "files": files[:100], "compare": payload.get("compare")},
    }
    return action


def _parse_workflow_run(payload: dict[str, Any], base: dict) -> WebhookAction:
    run = payload.get("workflow_run") or {}
    conclusion = run.get("conclusion")
    if payload.get("action") != "completed" or conclusion not in FAILED_CONCLUSIONS:
        return WebhookAction(kind="ignore", reason=f"workflow_run {payload.get('action')}/{conclusion}", **base)

    head = run.get("head_commit") or {}
    sha = run.get("head_sha") or head.get("id") or ""
    branch = run.get("head_branch") or "unknown"
    author = (head.get("author") or {}).get("name") or (run.get("actor") or {}).get("login", "unknown")
    when = run.get("updated_at") or run.get("run_started_at") or _now()
    name = run.get("name") or "workflow"

    return WebhookAction(
        kind="incident",
        reason=f"workflow '{name}' {conclusion}",
        commit_sha=sha,
        incident={
            "title": f"CI/CD workflow '{name}' failed on {base['service']} ({branch})"[:480],
            "description": (
                f"GitHub Actions workflow '{name}' finished with conclusion '{conclusion}' "
                f"for {base['repo_full_name']} on branch '{branch}'.\n"
                f"Commit: {sha}\nAuthor: {author}\n"
                f"Commit message: {(head.get('message') or '').strip()}\n"
                f"Run: {run.get('html_url', '')}"
            ),
            "severity": "HIGH" if branch in ("main", "master", "production", "prod") else "MEDIUM",
            "incident_time": when,
        },
        deployment={
            "id": f"GH-RUN-{run.get('id')}",
            "version": branch,
            "commit_sha": sha[:40],
            "status": "FAILED",
            "deployed_at": when,
            "deployed_by": author,
            "metadata": {"source": "github_workflow_run", "workflow": name,
                         "conclusion": conclusion, "url": run.get("html_url")},
        },
        **base,
    )


def _parse_deployment_status(payload: dict[str, Any], base: dict) -> WebhookAction:
    status = payload.get("deployment_status") or {}
    deployment = payload.get("deployment") or {}
    state = status.get("state")
    if state not in FAILED_DEPLOY_STATES:
        return WebhookAction(kind="ignore", reason=f"deployment_status {state}", **base)

    sha = deployment.get("sha") or ""
    env = status.get("environment") or deployment.get("environment") or "unknown"
    when = status.get("created_at") or _now()
    creator = (deployment.get("creator") or {}).get("login", "unknown")

    return WebhookAction(
        kind="incident",
        reason=f"deployment to {env} {state}",
        commit_sha=sha,
        incident={
            "title": f"Deployment of {base['service']} to {env} failed"[:480],
            "description": (
                f"GitHub deployment {deployment.get('id')} of {base['repo_full_name']} "
                f"(ref '{deployment.get('ref')}', commit {sha}) to '{env}' reported state '{state}'.\n"
                f"Details: {status.get('description') or 'n/a'}\nTriggered by: {creator}\n"
                f"Logs: {status.get('log_url') or status.get('target_url') or 'n/a'}"
            ),
            "severity": "CRITICAL" if env.lower() in ("production", "prod") else "HIGH",
            "incident_time": when,
        },
        deployment={
            "id": f"GH-DEP-{deployment.get('id')}",
            "version": deployment.get("ref") or "unknown",
            "commit_sha": sha[:40],
            "status": "FAILED",
            "deployed_at": when,
            "deployed_by": creator,
            "metadata": {"source": "github_deployment_status", "environment": env, "state": state},
        },
        **base,
    )
