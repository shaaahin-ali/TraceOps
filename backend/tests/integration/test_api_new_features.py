"""
Integration Tests — Webhooks, Simulator, Export, Log Clusters, Repositories
=============================================================================
HTTP-level tests with the database mocked out.
"""

import hashlib
import hmac
import json
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.core.database import get_db
from app.models import UserRole
from app.security.dependencies import get_current_user


def _user(role="SRE"):
    u = MagicMock()
    u.id, u.name, u.email, u.role, u.is_active = "u-1", "Test", "t@x.dev", UserRole(role), True
    return u


@pytest_asyncio.fixture
async def client():
    from app.api import incidents, repositories, webhooks

    app = FastAPI()

    async def no_db():
        yield AsyncMock()

    app.dependency_overrides[get_db] = no_db
    app.dependency_overrides[get_current_user] = lambda: _user()
    app.include_router(incidents.router, prefix="/api/incidents")
    app.include_router(repositories.router, prefix="/api/repositories")
    app.include_router(webhooks.router, prefix="/api/webhooks")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


# ── Export & clusters (demo incident needs no DB) ─────────────

class TestExport:
    async def test_markdown_export(self, client):
        r = await client.get("/api/incidents/inc-demo-001/export")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/markdown")
        assert "attachment" in r.headers["content-disposition"] and ".md" in r.headers["content-disposition"]
        body = r.text
        assert "# Postmortem: Payment API latency" in body
        assert "Database connection pool exhaustion" in body
        assert "Dominant Log Patterns" in body

    async def test_html_export(self, client):
        r = await client.get("/api/incidents/inc-demo-001/export?format=html")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/html")
        assert r.text.startswith("<!doctype html>")

    async def test_bad_format_rejected(self, client):
        assert (await client.get("/api/incidents/inc-demo-001/export?format=pdf")).status_code == 422


class TestLogClusters:
    async def test_demo_clusters(self, client):
        r = await client.get("/api/incidents/inc-demo-001/log-clusters")
        data = r.json()
        assert r.status_code == 200
        assert data["total_lines"] > 300
        assert data["cluster_count"] < 15
        assert data["clusters"][0]["level"] == "ERROR"
        assert "TooManyConnectionsError" in data["clusters"][0]["template"] or any(
            "TooManyConnectionsError" in c["template"] for c in data["clusters"])


class TestSimulator:
    async def test_lists_scenarios(self, client):
        r = await client.get("/api/incidents/simulate/scenarios")
        assert {s["key"] for s in r.json()} == {"db_pool", "oom", "stripe_timeout"}

    async def test_unknown_scenario_400(self, client):
        r = await client.post("/api/incidents/simulate", json={"scenario": "nope"})
        assert r.status_code == 400

    async def test_simulate_persists_everything_and_starts_investigation(self, client):
        from app.api import incidents
        db = MagicMock()
        db.commit = AsyncMock()

        async def fake_db():
            yield db

        client._transport.app.dependency_overrides[get_db] = fake_db
        with patch.object(incidents, "_run_investigation_background", new=AsyncMock()) as run:
            r = await client.post("/api/incidents/simulate", json={"scenario": "db_pool"})
        assert r.status_code == 201, r.text
        assert r.json()["service"] == "payment-api"
        assert r.json()["severity"] == "CRITICAL"
        added = [c.args[0] for c in db.add.call_args_list]
        assert {type(o).__name__ for o in added} >= {"Deployment", "Incident", "InvestigationEvent"}
        bulk = [o for c in db.add_all.call_args_list for o in c.args[0]]
        assert {type(o).__name__ for o in bulk} == {"LogEntry", "Metric"}
        run.assert_awaited_once()

    async def test_simulate_db_down_is_503_not_fake_success(self, client):
        db = MagicMock()
        db.commit = AsyncMock(side_effect=ConnectionError("db down"))

        async def fake_db():
            yield db

        client._transport.app.dependency_overrides[get_db] = fake_db
        r = await client.post("/api/incidents/simulate", json={"scenario": "oom", "investigate": False})
        assert r.status_code == 503


# ── Webhooks ──────────────────────────────────────────────────

def _sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


WORKFLOW_FAIL = {
    "action": "completed",
    "repository": {"full_name": "acme/payment-api", "name": "payment-api",
                   "clone_url": "https://github.com/acme/payment-api.git"},
    "workflow_run": {"id": 4242, "name": "Deploy", "head_branch": "main", "head_sha": "3276a32",
                     "conclusion": "failure", "updated_at": "2026-09-06T10:20:00Z",
                     "head_commit": {"message": "Improve DB handling", "author": {"name": "Sam"}}},
}


class TestWebhook:
    @pytest.fixture(autouse=True)
    def secret(self, monkeypatch):
        monkeypatch.setattr(get_settings(), "github_webhook_secret", "s3cret")

    async def test_rejects_bad_signature(self, client):
        r = await client.post("/api/webhooks/github", content=b"{}",
                              headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": "sha256=00"})
        assert r.status_code == 401

    async def test_ping(self, client):
        body = b'{"zen":"hi"}'
        r = await client.post("/api/webhooks/github", content=body,
                              headers={"X-GitHub-Event": "ping", "X-Hub-Signature-256": _sign("s3cret", body)})
        assert r.status_code == 202 and r.json()["action"] == "ignore"

    async def test_unsigned_rejected_in_production(self, client, monkeypatch):
        monkeypatch.setattr(get_settings(), "github_webhook_secret", "")
        monkeypatch.setattr(get_settings(), "environment", "production")
        r = await client.post("/api/webhooks/github", content=b"{}", headers={"X-GitHub-Event": "ping"})
        assert r.status_code == 503

    async def test_failed_workflow_creates_incident_and_investigates(self, client):
        from app.api import webhooks

        session = MagicMock()
        missing = MagicMock()
        missing.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=missing)
        session.commit = AsyncMock()

        @asynccontextmanager
        async def fake_session():
            yield session

        body = json.dumps(WORKFLOW_FAIL).encode()
        with patch.object(webhooks, "AsyncSessionLocal", fake_session), \
             patch.object(webhooks, "_sync_and_investigate", new=AsyncMock()) as bg:
            r = await client.post("/api/webhooks/github", content=body, headers={
                "X-GitHub-Event": "workflow_run", "X-GitHub-Delivery": "d-1",
                "X-Hub-Signature-256": _sign("s3cret", body)})

        assert r.status_code == 202, r.text
        data = r.json()
        assert data["action"] == "incident" and data["incident_id"]
        added = {type(c.args[0]).__name__: c.args[0] for c in session.add.call_args_list}
        assert added["Deployment"].id == "GH-RUN-4242"
        assert added["Deployment"].status == "FAILED"
        assert added["Incident"].service == "payment-api"
        bg.assert_awaited_once()
        assert bg.await_args.args[-1] == data["incident_id"]

    async def test_redelivery_is_idempotent(self, client):
        from app.api import webhooks

        session = MagicMock()
        existing = MagicMock()
        existing.scalar_one_or_none.return_value = object()
        session.execute = AsyncMock(return_value=existing)

        @asynccontextmanager
        async def fake_session():
            yield session

        body = json.dumps(WORKFLOW_FAIL).encode()
        with patch.object(webhooks, "AsyncSessionLocal", fake_session):
            r = await client.post("/api/webhooks/github", content=body, headers={
                "X-GitHub-Event": "workflow_run", "X-Hub-Signature-256": _sign("s3cret", body)})
        assert r.json()["action"] == "duplicate"
        session.add.assert_not_called()

    async def test_push_triggers_background_sync(self, client):
        from app.api import webhooks
        payload = {"ref": "refs/heads/main", "after": "abc1234", "repository": WORKFLOW_FAIL["repository"],
                   "commits": [{"modified": ["app/config.py"]}], "head_commit": {"id": "abc1234"}}
        body = json.dumps(payload).encode()
        with patch.object(webhooks, "_sync_and_investigate", new=AsyncMock()) as bg:
            r = await client.post("/api/webhooks/github", content=body, headers={
                "X-GitHub-Event": "push", "X-Hub-Signature-256": _sign("s3cret", body)})
        assert r.json()["action"] == "sync"
        assert r.json()["changed_files"] == ["app/config.py"]
        bg.assert_awaited_once()
        assert bg.await_args.args[-1] is None  # no incident → no investigation


# ── Repositories API ──────────────────────────────────────────

class TestRepositoriesApi:
    async def test_list(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr(get_settings(), "repos_dir", str(tmp_path))
        r = await client.get("/api/repositories")
        assert r.status_code == 200
        assert any(x["service"] == "payment-api" for x in r.json())

    async def test_invalid_url_is_400(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr(get_settings(), "repos_dir", str(tmp_path))
        r = await client.post("/api/repositories", json={"service": "x", "url": "ssh://evil"})
        assert r.status_code == 400

    async def test_regular_user_cannot_add(self, client):
        client._transport.app.dependency_overrides[get_current_user] = lambda: _user("USER")
        r = await client.post("/api/repositories", json={"service": "x", "url": "https://github.com/a/b"})
        assert r.status_code == 403

    async def test_delete_unknown_404(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr(get_settings(), "repos_dir", str(tmp_path))
        assert (await client.delete("/api/repositories/nothing-here")).status_code == 404
