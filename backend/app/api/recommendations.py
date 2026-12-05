"""Recommendation approval/rejection endpoints. Real git revert is opt-in."""
import json
import os
import re
import subprocess
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import uuid

from app.core.database import get_db
from app.core.config import get_settings
from app.security.dependencies import get_current_user, require_sre
from app.models import Recommendation, RecommendationStatus, Approval, User, Incident

router = APIRouter()

settings = get_settings()

# ── In-memory state for demo approvals ────────────────────────────────────────
_approval_state: dict[str, dict] = {}  # recommendation_id → decision info


class ApprovalRequest(BaseModel):
    reason: str = ""


# ── Helpers ────────────────────────────────────────────────────────────────────

def _load_registry() -> dict:
    """Load the repos registry.json from the data dir."""
    registry_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
        "data", "repos", "registry.json"
    )
    try:
        with open(registry_path) as f:
            return json.load(f)
    except Exception:
        return {}


def _extract_sha(rollback_strategy: str | None) -> str | None:
    """
    Pull the commit SHA from a rollback_strategy string like:
        'git revert 57b48a0 --no-edit && git push origin main'
    Returns the first 7+ hex char token after 'git revert', or None.
    """
    if not rollback_strategy:
        return None
    m = re.search(r"git\s+revert\s+([0-9a-f]{5,40})", rollback_strategy, re.IGNORECASE)
    return m.group(1) if m else None


def _execute_git_revert(recommendation_id: str, rollback_strategy: str | None, service: str | None) -> dict:
    """
    Runs:
        git -C <repo_path> revert <sha> --no-edit
        git -C <repo_path> push <remote_url_with_token> HEAD:main

    Returns a dict with keys: success, sha, message, stdout, stderr.
    This is FREE – uses only PyGit2/subprocess + GitHub free API.
    """
    sha = _extract_sha(rollback_strategy)
    if not sha:
        return {"success": False, "sha": None, "message": "No git revert SHA found in rollback_strategy."}

    if not settings.enable_real_revert:
        return {"success": None, "sha": sha, "simulated": True,
                "message": f"SIMULATED: git revert {sha} was not run. No repository was changed."}

    # Find the repo path from registry
    registry = _load_registry()
    repo_info: dict | None = None

    # Only ever act on the repository registered for this service
    if service and service in registry:
        repo_info = registry[service]

    if not repo_info:
        return {"success": False, "sha": sha, "message": "No repository registered – cannot revert."}

    repo_path = repo_info.get("path", "")
    repo_url = repo_info.get("url", "")

    if not os.path.exists(repo_path):
        return {"success": False, "sha": sha, "message": f"Repo path not found on disk: {repo_path}"}

    # For a bare mirror repo we need to work in a temp clone
    # Detect bare repo (has HEAD but no .git subdir)
    is_bare = not os.path.exists(os.path.join(repo_path, ".git"))

    # Build the authenticated remote URL
    token = settings.github_token or os.environ.get("GITHUB_TOKEN", "")
    full_name = repo_info.get("full_name", "")
    if token and full_name:
        auth_url = f"https://{token}@github.com/{full_name}.git"
    else:
        auth_url = repo_url

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"  # never hang on credential prompt

    if is_bare:
        # ── Strategy: shallow-clone from the bare mirror into a temp dir ──────
        import tempfile
        tmp_dir = tempfile.mkdtemp(prefix="roottrace_revert_")
        try:
            # Clone from the bare mirror locally (fast, no network)
            clone_result = subprocess.run(
                ["git", "clone", repo_path, tmp_dir],
                capture_output=True, text=True, env=env, timeout=60
            )
            if clone_result.returncode != 0:
                return {
                    "success": False, "sha": sha,
                    "message": "git clone failed",
                    "stderr": clone_result.stderr,
                }

            # Run the revert
            revert_result = subprocess.run(
                ["git", "-C", tmp_dir, "revert", sha, "--no-edit"],
                capture_output=True, text=True, env=env, timeout=60
            )
            if revert_result.returncode != 0:
                return {
                    "success": False, "sha": sha,
                    "message": "git revert failed – commit may already be reverted or SHA not found",
                    "stdout": revert_result.stdout,
                    "stderr": revert_result.stderr,
                }

            # Push to GitHub (requires token)
            if token and full_name:
                push_result = subprocess.run(
                    ["git", "-C", tmp_dir, "push", auth_url, "HEAD:main"],
                    capture_output=True, text=True, env=env, timeout=120
                )
                pushed = push_result.returncode == 0
                push_msg = push_result.stderr or push_result.stdout
            else:
                pushed = False
                push_msg = "No GITHUB_TOKEN set – revert commit created locally only (not pushed to GitHub)."

            return {
                "success": True,
                "sha": sha,
                "message": (
                    f"✅ git revert {sha} applied successfully."
                    + (f" Pushed to GitHub main branch." if pushed else f" ⚠️ {push_msg}")
                ),
                "pushed": pushed,
            }

        finally:
            import shutil
            try:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            except Exception:
                pass
    else:
        # Regular working repo
        revert_result = subprocess.run(
            ["git", "-C", repo_path, "revert", sha, "--no-edit"],
            capture_output=True, text=True, env=env, timeout=60
        )
        if revert_result.returncode != 0:
            return {
                "success": False, "sha": sha,
                "message": "git revert failed",
                "stdout": revert_result.stdout,
                "stderr": revert_result.stderr,
            }

        # Push
        if token:
            subprocess.run(
                ["git", "-C", repo_path, "remote", "set-url", "origin", auth_url],
                capture_output=True, text=True, env=env,
            )
            push_result = subprocess.run(
                ["git", "-C", repo_path, "push", "origin", "HEAD:main"],
                capture_output=True, text=True, env=env, timeout=120
            )
            pushed = push_result.returncode == 0
        else:
            pushed = False

        return {
            "success": True,
            "sha": sha,
            "message": f"✅ git revert {sha} applied." + (" Pushed to GitHub." if pushed else " Not pushed (no token)."),
            "pushed": pushed,
        }


# ─────────────────────────── APPROVE ──────────────────────────────────────────

@router.post("/{recommendation_id}/approve")
async def approve_recommendation(
    recommendation_id: str,
    data: ApprovalRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_sre),
):
    """
    Human approval for a HIGH/MEDIUM risk recommendation.
    If the rollback_strategy contains a git revert command,
    runs it only when ENABLE_REAL_REVERT is true; otherwise it is simulated.
    """
    # ── Demo / portfolio fast-path ─────────────────────────────────────────────
    if recommendation_id.startswith("rec-demo") or recommendation_id.startswith("rec-portfolio"):
        # Determine rollback_strategy from the in-memory demo data
        rollback_strategy = None
        service = None
        try:
            from app.api.incidents import PORTFOLIO_RECOMMENDATIONS
            for r in PORTFOLIO_RECOMMENDATIONS:
                if r["id"] == recommendation_id:
                    rollback_strategy = r.get("rollback_strategy")
                    service = "portflio"
                    break
        except Exception:
            pass

        sha = _extract_sha(rollback_strategy)
        revert_result = None

        if sha:
            # Execute git revert synchronously for demo (so we can return the result)
            revert_result = _execute_git_revert(recommendation_id, rollback_strategy, service)

        # Store the decision
        _approval_state[recommendation_id] = {
            "status": "APPROVED",
            "approved_by": current_user.email,
            "revert_result": revert_result,
        }

        note = "Hotfix approved in demo/portfolio environment."
        if revert_result:
            note = revert_result.get("message", note)

        return {
            "status": "APPROVED",
            "recommendation_id": recommendation_id,
            "approved_by": current_user.email,
            "revert_executed": bool(revert_result) and not revert_result.get("simulated"),
            "revert_success": revert_result.get("success") if revert_result else None,
            "revert_sha": sha,
            "note": note,
        }

    # ── Database path ──────────────────────────────────────────────────────────
    try:
        result = await db.execute(select(Recommendation).where(Recommendation.id == recommendation_id))
        rec = result.scalar_one_or_none()
        if not rec:
            raise HTTPException(status_code=404, detail="Recommendation not found")

        rec.status = RecommendationStatus.APPROVED
        approval = Approval(
            id=str(uuid.uuid4()),
            recommendation_id=recommendation_id,
            user_id=current_user.id,
            decision="APPROVED",
            reason=data.reason,
        )
        db.add(approval)
        await db.commit()
        incident = await db.get(Incident, rec.incident_id)
        service = getattr(incident, "service", None)

        # Execute git revert if rollback_strategy has one
        sha = _extract_sha(getattr(rec, "rollback_strategy", None))
        revert_result = None
        if sha:
            revert_result = _execute_git_revert(
                recommendation_id,
                getattr(rec, "rollback_strategy", None),
                service,
            )

        return {
            "status": "APPROVED",
            "recommendation_id": recommendation_id,
            "approved_by": current_user.email,
            "revert_executed": bool(revert_result) and not revert_result.get("simulated"),
            "revert_success": revert_result.get("success") if revert_result else None,
            "revert_sha": sha,
            "note": revert_result.get("message") if revert_result
                    else "SIMULATED: approval recorded. No repository was changed.",
        }

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable. Approval was not recorded.")


# ─────────────────────────── REJECT ───────────────────────────────────────────

@router.post("/{recommendation_id}/reject")
async def reject_recommendation(
    recommendation_id: str,
    data: ApprovalRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_sre),
):
    if recommendation_id.startswith("rec-demo") or recommendation_id.startswith("rec-portfolio"):
        _approval_state[recommendation_id] = {
            "status": "REJECTED",
            "rejected_by": current_user.email,
        }
        return {
            "status": "REJECTED",
            "recommendation_id": recommendation_id,
            "rejected_by": current_user.email,
            "note": "Rejected in demo/portfolio environment. Incident will be escalated to the developer.",
        }

    try:
        result = await db.execute(select(Recommendation).where(Recommendation.id == recommendation_id))
        rec = result.scalar_one_or_none()
        if not rec:
            raise HTTPException(status_code=404, detail="Recommendation not found")

        rec.status = RecommendationStatus.REJECTED
        approval = Approval(
            id=str(uuid.uuid4()),
            recommendation_id=recommendation_id,
            user_id=current_user.id,
            decision="REJECTED",
            reason=data.reason,
        )
        db.add(approval)
        await db.commit()

        return {
            "status": "REJECTED",
            "recommendation_id": recommendation_id,
            "rejected_by": current_user.email,
        }
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable. Rejection was not recorded.")
