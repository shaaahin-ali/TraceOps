"""
Integration Tests — Investigations API
========================================
Tests the /api/investigations endpoints:
- GET /api/investigations (list active investigations)
- GET /api/investigations/{incident_id} (investigation status detail)

All DB interactions are mocked — no PostgreSQL required.

Run:
    pytest tests/integration/test_api_investigations.py -v
"""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

try:
    import httpx
    from httpx import AsyncClient, ASGITransport
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not HTTPX_AVAILABLE,
    reason="httpx not installed",
)


def _make_mock_user(role: str = "SRE") -> MagicMock:
    from app.models import UserRole
    user = MagicMock()
    user.id = str(uuid.uuid4())
    user.email = "sre@roottrace.dev"
    user.name = "Test SRE"
    user.role = UserRole(role)
    user.is_active = True
    return user


@pytest_asyncio.fixture
async def investigations_client():
    from fastapi import FastAPI
    from app.api import investigations as investigations_router
    from app.core.database import get_db
    from app.security.dependencies import get_current_user

    app = FastAPI()

    async def override_get_db():
        val = getattr(investigations_router, "get_db", None)
        if val is not None and val is not get_db:
            session = val.return_value if isinstance(val, (MagicMock, AsyncMock)) else val
            yield session
        else:
            yield AsyncMock()

    async def override_get_current_user():
        val = getattr(investigations_router, "get_current_user", None)
        if val is not None and val is not get_current_user:
            return val.return_value if isinstance(val, (MagicMock, AsyncMock)) else val
        return _make_mock_user()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user
    app.include_router(investigations_router.router, prefix="/api/investigations", tags=["investigations"])

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


class TestInvestigationsEndpoints:
    """Tests for the /api/investigations endpoints."""

    @pytest.mark.asyncio
    async def test_list_active_investigations_empty(self, investigations_client):
        """When no active investigations exist, returns an empty list."""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_db.execute = AsyncMock(return_value=mock_result)

        with patch("app.api.investigations.get_db", return_value=mock_db):
            resp = await investigations_client.get("/api/investigations")

        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.asyncio
    async def test_list_active_investigations_with_data(self, investigations_client):
        """Returns summaries of active investigations."""
        from app.models import IncidentSeverity, IncidentStatus

        mock_inc = MagicMock()
        mock_inc.id = "inc-123"
        mock_inc.title = "Payment API Degradation"
        mock_inc.service = "payment-api"
        mock_inc.severity = IncidentSeverity.HIGH
        mock_inc.status = IncidentStatus.INVESTIGATING
        mock_inc.created_at = datetime(2026, 9, 6, 10, 0, 0, tzinfo=timezone.utc)

        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_inc]
        mock_db.execute = AsyncMock(return_value=mock_result)

        with patch("app.api.investigations.get_db", return_value=mock_db):
            resp = await investigations_client.get("/api/investigations")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["incident_id"] == "inc-123"
        assert data[0]["status"] == "INVESTIGATING"

    @pytest.mark.asyncio
    async def test_get_investigation_status_404(self, investigations_client):
        """Returns 404 if incident does not exist."""
        mock_db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db.execute = AsyncMock(return_value=mock_result)

        with patch("app.api.investigations.get_db", return_value=mock_db):
            resp = await investigations_client.get("/api/investigations/non-existent-id")

        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_get_investigation_status_success(self, investigations_client):
        """Returns aggregate status, counts, and latest event."""
        from app.models import IncidentStatus, InvestigationEventType

        mock_inc = MagicMock()
        mock_inc.id = "inc-456"
        mock_inc.title = "Auth Service Latency"
        mock_inc.service = "auth-service"
        mock_inc.status = IncidentStatus.INVESTIGATING
        mock_inc.confidence_score = 85.0
        mock_inc.final_report = "Root cause identified"

        mock_evidence = [MagicMock(), MagicMock()]
        mock_hypotheses = [MagicMock()]
        
        mock_rec = MagicMock()
        mock_rec.status = "PENDING"
        mock_recommendations = [mock_rec]

        mock_event = MagicMock()
        mock_event.event_type = InvestigationEventType.HYPOTHESES_GENERATED
        mock_event.summary = "Generated 3 hypotheses"
        mock_event.timestamp = datetime(2026, 9, 6, 10, 15, 0, tzinfo=timezone.utc)

        mock_db = AsyncMock()
        mock_inc_res = MagicMock()
        mock_inc_res.scalar_one_or_none.return_value = mock_inc

        mock_ev_res = MagicMock()
        mock_ev_res.scalars.return_value.all.return_value = mock_evidence

        mock_hyp_res = MagicMock()
        mock_hyp_res.scalars.return_value.all.return_value = mock_hypotheses

        mock_rec_res = MagicMock()
        mock_rec_res.scalars.return_value.all.return_value = mock_recommendations

        mock_evt_res = MagicMock()
        mock_evt_res.scalar_one_or_none.return_value = mock_event

        mock_db.execute = AsyncMock(side_effect=[
            mock_inc_res,
            mock_ev_res,
            mock_hyp_res,
            mock_rec_res,
            mock_evt_res,
        ])

        with patch("app.api.investigations.get_db", return_value=mock_db):
            resp = await investigations_client.get("/api/investigations/inc-456")

        assert resp.status_code == 200
        data = resp.json()
        assert data["incident_id"] == "inc-456"
        assert data["confidence_score"] == 85.0
        assert data["evidence_count"] == 2
        assert data["hypotheses_count"] == 1
        assert data["recommendations_count"] == 1
        assert data["pending_approvals"] == 1
        assert data["latest_event"]["event_type"] == "HYPOTHESES_GENERATED"
        assert data["final_report"] == "Root cause identified"
