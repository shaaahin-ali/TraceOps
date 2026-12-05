"""
RootTrace FastAPI Application Entry Point
==========================================
Wires together:
- CORS middleware
- Authentication routes
- Incident routes
- Investigation routes
- Document routes
- Recommendation/approval routes
- Evaluation routes
- Tracked repository + GitHub webhook routes
- Startup events (DB health check)
"""

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    auth, documents, evaluation, incidents, investigations, recommendations, repositories, webhooks,
)
from app.core.config import get_settings
from app.core.database import engine
from app.core.logging import configure_logging

configure_logging()
logger = structlog.get_logger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Runs on application startup and shutdown.
    Verifies database connectivity gracefully so development/docs remain accessible.
    """
    logger.info("roottrace.startup", environment=settings.environment)
    # Verify DB connection with a short timeout so startup is instantaneous
    try:
        import asyncio
        async def _ping():
            async with engine.connect() as conn:
                await conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        await asyncio.wait_for(_ping(), timeout=1.0)
        logger.info("roottrace.database.connected")
    except Exception:
        logger.info(
            "roottrace.database.demo_mode",
            mode="Active",
            note="Zero-Dependency Demo Mode (In-memory incidents, chaos simulator, and instant auth enabled)",
        )
    yield
    # Shutdown
    try:
        await engine.dispose()
    except Exception:
        pass
    logger.info("roottrace.shutdown")


app = FastAPI(
    title="RootTrace API",
    description="Agentic AI for Evidence-Driven Incident Investigation",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# ── CORS ──────────────────────────────────────────────────────
# Only allow the frontend origin (configurable via env)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lets the browser read the postmortem download filename
    expose_headers=["Content-Disposition"],
)

# ── Route Registration ────────────────────────────────────────
app.include_router(auth.router, prefix="/api/auth", tags=["Authentication"])
app.include_router(incidents.router, prefix="/api/incidents", tags=["Incidents"])
app.include_router(investigations.router, prefix="/api/investigations", tags=["Investigations"])
app.include_router(documents.router, prefix="/api/documents", tags=["Documents"])
app.include_router(recommendations.router, prefix="/api/recommendations", tags=["Recommendations"])
app.include_router(evaluation.router, prefix="/api/evaluation", tags=["Evaluation"])
app.include_router(repositories.router, prefix="/api/repositories", tags=["Repositories"])
app.include_router(webhooks.router, prefix="/api/webhooks", tags=["Webhooks"])


@app.get("/health", tags=["Health"], include_in_schema=False)
@app.get("/api/health", tags=["Health"])
async def health_check():
    """
    Simple liveness probe. Docker and load balancers use this to
    verify the service is running before sending traffic.
    """
    return {"status": "healthy", "service": "roottrace-api", "version": "1.0.0"}
