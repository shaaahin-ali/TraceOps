"""
Adversarial Tests — Authentication Hardening
==============================================
Each test pins one previously-open hole so it cannot silently return:
shared bypass passwords, the 'demo*' email shortcut, fail-open on DB outage,
tokens for unknown users, self-assigned ADMIN, and weak production secrets.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.auth import create_token, pwd_context
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models import User, UserRole
from app.security.dependencies import get_current_user


def _db_returning(user):
    db = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = user
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


def _db_down():
    db = MagicMock()
    db.execute = AsyncMock(side_effect=ConnectionError("db down"))
    return db


@pytest_asyncio.fixture
async def make_client():
    from app.api import auth

    clients = []

    async def _make(db):
        app = FastAPI()

        async def override_db():
            yield db

        app.dependency_overrides[get_db] = override_db
        app.include_router(auth.router, prefix="/api/auth")

        @app.get("/whoami")
        async def whoami(user: User = Depends(get_current_user)):
            return {"id": user.id, "role": getattr(user.role, "value", user.role)}

        client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        clients.append(client)
        return client

    yield _make
    for c in clients:
        await c.aclose()


@pytest.fixture
def demo_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_auth_enabled", True)


@pytest.fixture
def demo_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_auth_enabled", False)


def _bearer(user_id: str, role: str = "SRE") -> dict:
    return {"Authorization": f"Bearer {create_token(user_id, role)}"}


def _db_user(role=UserRole.SRE, active=True, password="correct horse"):
    return User(id="u-real", name="Real", email="real@corp.dev", role=role,
                is_active=active, password_hash=pwd_context.hash(password))


# ── Login ─────────────────────────────────────────────────────

class TestLogin:
    @pytest.mark.parametrize("pw", ["password", "pass", "demo", "sre123", "dev123", ""])
    async def test_shared_passwords_no_longer_unlock_admin(self, make_client, demo_on, pw):
        c = await make_client(_db_returning(None))
        r = await c.post("/api/auth/login", json={"email": "admin@roottrace.dev", "password": pw})
        assert r.status_code == 401

    async def test_demo_account_with_its_own_password(self, make_client, demo_on):
        c = await make_client(_db_returning(None))
        r = await c.post("/api/auth/login", json={"email": "sre@roottrace.dev", "password": "sre123"})
        assert r.status_code == 200 and r.json()["role"] == "SRE"

    async def test_demo_email_shortcut_removed(self, make_client, demo_on):
        c = await make_client(_db_returning(None))
        r = await c.post("/api/auth/login", json={"email": "demo-attacker@evil.dev", "password": "demo"})
        assert r.status_code == 401

    async def test_db_outage_fails_closed(self, make_client, demo_on):
        c = await make_client(_db_down())
        r = await c.post("/api/auth/login", json={"email": "anyone@corp.dev", "password": "anything"})
        assert r.status_code == 503
        assert "access_token" not in r.text

    async def test_real_user_login(self, make_client):
        c = await make_client(_db_returning(_db_user()))
        ok = await c.post("/api/auth/login", json={"email": "Real@Corp.dev", "password": "correct horse"})
        bad = await c.post("/api/auth/login", json={"email": "real@corp.dev", "password": "wrong"})
        assert ok.status_code == 200 and bad.status_code == 401

    async def test_deactivated_user_cannot_login(self, make_client):
        c = await make_client(_db_returning(_db_user(active=False)))
        r = await c.post("/api/auth/login", json={"email": "real@corp.dev", "password": "correct horse"})
        assert r.status_code == 401

    async def test_demo_accounts_disabled(self, make_client, demo_off):
        c = await make_client(_db_returning(None))
        assert (await c.post("/api/auth/demo")).status_code == 404
        r = await c.post("/api/auth/login", json={"email": "sre@roottrace.dev", "password": "sre123"})
        assert r.status_code == 401
        assert (await c.get("/api/auth/config")).json() == {"demo_enabled": False}


# ── Tokens ────────────────────────────────────────────────────

class TestTokens:
    async def test_signed_token_for_unknown_user_rejected(self, make_client):
        c = await make_client(_db_returning(None))
        assert (await c.get("/whoami", headers=_bearer("ghost-user", "ADMIN"))).status_code == 401

    async def test_token_for_deactivated_user_rejected(self, make_client):
        c = await make_client(_db_returning(_db_user(active=False)))
        assert (await c.get("/whoami", headers=_bearer("u-real"))).status_code == 401

    async def test_db_outage_does_not_grant_access(self, make_client):
        c = await make_client(_db_down())
        assert (await c.get("/whoami", headers=_bearer("u-real"))).status_code == 503

    async def test_role_comes_from_db_not_token(self, make_client):
        c = await make_client(_db_returning(_db_user(role=UserRole.USER)))
        r = await c.get("/whoami", headers=_bearer("u-real", "ADMIN"))
        assert r.status_code == 200 and r.json()["role"] == "USER"

    async def test_demo_token_only_valid_in_demo_mode(self, make_client, monkeypatch):
        c = await make_client(_db_returning(None))
        monkeypatch.setattr(get_settings(), "demo_auth_enabled", True)
        assert (await c.get("/whoami", headers=_bearer("user-sre-001"))).status_code == 200
        monkeypatch.setattr(get_settings(), "demo_auth_enabled", False)
        assert (await c.get("/whoami", headers=_bearer("user-sre-001"))).status_code == 401

    async def test_garbage_token(self, make_client):
        c = await make_client(_db_returning(None))
        assert (await c.get("/whoami", headers={"Authorization": "Bearer demo-token-123"})).status_code == 401


# ── Registration ──────────────────────────────────────────────

class TestRegister:
    body = {"name": "Eve", "email": "eve@corp.dev", "password": "hunter22"}

    @pytest.mark.parametrize("role", ["ADMIN", "SRE", "admin"])
    async def test_anonymous_cannot_self_assign_elevated_role(self, make_client, role):
        c = await make_client(_db_returning(None))
        r = await c.post("/api/auth/register", json={**self.body, "role": role})
        assert r.status_code == 403

    async def test_anonymous_gets_user_role(self, make_client):
        c = await make_client(_db_returning(None))
        r = await c.post("/api/auth/register", json=self.body)
        assert r.status_code == 201 and r.json()["role"] == "USER"

    async def test_non_admin_cannot_grant_sre(self, make_client):
        c = await make_client(_db_returning(_db_user(role=UserRole.SRE)))
        r = await c.post("/api/auth/register", json={**self.body, "role": "SRE"}, headers=_bearer("u-real"))
        assert r.status_code == 403

    async def test_admin_can_grant_sre(self, make_client):
        admin = _db_user(role=UserRole.ADMIN)
        db = _db_returning(admin)
        # 1st execute: token lookup → admin; 2nd: email uniqueness → none
        none = MagicMock()
        none.scalar_one_or_none.return_value = None
        found = MagicMock()
        found.scalar_one_or_none.return_value = admin
        db.execute = AsyncMock(side_effect=[found, none])
        c = await make_client(db)
        r = await c.post("/api/auth/register", json={**self.body, "role": "SRE"}, headers=_bearer("u-real"))
        assert r.status_code == 201 and r.json()["role"] == "SRE"

    async def test_cannot_register_over_demo_account(self, make_client):
        c = await make_client(_db_returning(None))
        r = await c.post("/api/auth/register", json={**self.body, "email": "admin@roottrace.dev"})
        assert r.status_code == 400


# ── Configuration ─────────────────────────────────────────────

class TestConfig:
    def test_production_rejects_placeholder_secret(self):
        with pytest.raises(ValueError):
            Settings(environment="production", jwt_secret="CHANGE_ME_in_production")

    def test_production_rejects_short_secret(self):
        with pytest.raises(ValueError):
            Settings(environment="production", jwt_secret="short")

    def test_production_defaults_demo_off(self):
        s = Settings(environment="production", jwt_secret="x" * 40)
        assert s.demo_auth_active is False

    def test_development_defaults_demo_on(self):
        assert Settings(environment="development", demo_auth_enabled=None).demo_auth_active is True
