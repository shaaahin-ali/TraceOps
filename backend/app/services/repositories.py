"""
Tracked Repository Registry
============================
Maps a service name (e.g. 'payment-api') to the Git repository that holds
its code, so the investigation agent can inspect commits and diffs for ANY
service — not only the bundled incident-lab repo.

Remote repositories are cloned as bare mirrors under `settings.repos_dir`.
A mirror is read-only from our side, so syncing is a plain
`git remote update --prune` with no merge conflicts possible.

The registry itself is a small JSON file next to the mirrors. It works even
when the database is down, and survives restarts.

🎓 SECURITY:
- Only https:// URLs are accepted for remote clones (no ssh://, file://, ext::)
- Service names are validated (they become directory names)
- GITHUB_TOKEN is passed via GIT_CONFIG_* env vars for private repos, so it is
  never written into the mirror's .git/config or the registry file
"""

from __future__ import annotations

import base64
import json
import re
import os
import shutil
import stat
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import structlog
from git import Repo, InvalidGitRepositoryError, NoSuchPathError

from app.core.config import get_settings

logger = structlog.get_logger(__name__)

_SERVICE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")
_lock = threading.Lock()


class RepositoryError(Exception):
    """Raised for invalid input or a failed git operation."""


# ── Paths ─────────────────────────────────────────────────────

def _repos_dir() -> Path:
    path = Path(get_settings().repos_dir).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _registry_file() -> Path:
    return _repos_dir() / "registry.json"


def default_repo_path() -> Path:
    """The bundled incident-lab repository, used when a service is not registered."""
    return Path(get_settings().incident_lab_repo_path).resolve()


def _rmtree(path: Path) -> None:
    """rmtree that also removes git's read-only object files (needed on Windows)."""
    def _make_writable(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)

    if Path(path).exists():
        shutil.rmtree(path, onerror=_make_writable)


# ── Validation ────────────────────────────────────────────────

def normalize_service(service: str) -> str:
    service = (service or "").strip().lower()
    if not _SERVICE_PATTERN.match(service):
        raise RepositoryError(
            f"Invalid service name {service!r}: use lowercase letters, digits, '.', '_' or '-'"
        )
    return service


def validate_remote_url(url: str) -> str:
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise RepositoryError("Only https:// repository URLs are supported")
    if parsed.username or parsed.password:
        raise RepositoryError("Do not embed credentials in the URL; set GITHUB_TOKEN instead")
    return url


def repo_full_name(url: str) -> str | None:
    """'https://github.com/acme/payments.git' -> 'acme/payments'."""
    try:
        parts = urlparse(url).path.strip("/").removesuffix(".git").split("/")
        return "/".join(parts[-2:]) if len(parts) >= 2 else None
    except Exception:
        return None


# ── Registry persistence ──────────────────────────────────────

def _load() -> dict[str, dict[str, Any]]:
    try:
        return json.loads(_registry_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as exc:
        logger.warning("repositories.registry_unreadable", error=str(exc))
        return {}


def _save(registry: dict[str, dict[str, Any]]) -> None:
    tmp = _registry_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(registry, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(_registry_file())


# ── Git helpers ───────────────────────────────────────────────

def _auth_env(url: str) -> dict[str, str]:
    """Inject GITHUB_TOKEN for github.com without persisting it anywhere."""
    token = get_settings().github_token
    if not token or urlparse(url).hostname != "github.com":
        return {}
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.extraHeader",
        "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}",
        "GIT_TERMINAL_PROMPT": "0",
    }


def _describe(service: str, entry: dict[str, Any]) -> dict[str, Any]:
    info = {"service": service, **entry}
    try:
        # Close explicitly: GitPython keeps helper processes that lock files on Windows
        with Repo(entry["path"]) as repo:
            head = repo.head.commit
            info["head_sha"] = head.hexsha[:8]
            info["head_message"] = head.message.strip().splitlines()[0] if head.message else ""
            info["head_time"] = head.authored_datetime.isoformat()
            info["commit_count"] = int(repo.git.rev_list("--count", "HEAD"))
        info["healthy"] = True
    except Exception as exc:
        info["healthy"] = False
        info["error"] = str(exc)[:200]
    return info


# ── Public API ────────────────────────────────────────────────

def list_repositories() -> list[dict[str, Any]]:
    registry = _load()
    items = [_describe(s, e) for s, e in sorted(registry.items())]
    # Always surface the built-in lab repo so users can see what the default is
    if "payment-api" not in registry and default_repo_path().exists():
        items.append(_describe("payment-api", {
            "url": None,
            "path": str(default_repo_path()),
            "full_name": None,
            "source": "builtin",
            "added_at": None,
            "last_synced": None,
        }))
    return items


def get_repository(service: str) -> dict[str, Any] | None:
    return _load().get((service or "").strip().lower())


def find_service_by_full_name(full_name: str) -> str | None:
    """Look up which service a GitHub 'owner/name' repo is registered under."""
    full_name = (full_name or "").lower()
    for service, entry in _load().items():
        if (entry.get("full_name") or "").lower() == full_name:
            return service
    return None


def resolve_repo_path(service: str = "") -> Path:
    """Path of the repo to inspect for a service; falls back to the lab repo."""
    entry = get_repository(service) if service else None
    if entry:
        return Path(entry["path"])
    return default_repo_path()


def register_repository(
    service: str,
    url: str | None = None,
    local_path: str | None = None,
) -> dict[str, Any]:
    """
    Track a repository for a service. Exactly one of `url` / `local_path`.
    Remote URLs are mirror-cloned (this may take a while for big repos).
    """
    service = normalize_service(service)
    if bool(url) == bool(local_path):
        raise RepositoryError("Provide exactly one of 'url' or 'local_path'")

    now = datetime.now(timezone.utc).isoformat()

    if local_path:
        path = Path(local_path).expanduser().resolve()
        try:
            Repo(path).close()
        except (InvalidGitRepositoryError, NoSuchPathError):
            raise RepositoryError(f"{path} is not a Git repository")
        entry = {"url": None, "path": str(path), "full_name": None,
                 "source": "local", "added_at": now, "last_synced": now}
    else:
        url = validate_remote_url(url)
        target = _repos_dir() / service
        if target.exists():
            _rmtree(target)
        try:
            Repo.clone_from(url, target, mirror=True, env=_auth_env(url) or None).close()
        except Exception as exc:
            _rmtree(target)
            raise RepositoryError(f"Clone failed: {_scrub(str(exc))}")
        entry = {"url": url, "path": str(target), "full_name": repo_full_name(url),
                 "source": "remote", "added_at": now, "last_synced": now}

    with _lock:
        registry = _load()
        registry[service] = entry
        _save(registry)

    logger.info("repositories.registered", service=service, source=entry["source"])
    return _describe(service, entry)


def sync_repository(service: str) -> dict[str, Any]:
    """Fetch the latest commits for a tracked remote repository."""
    service = normalize_service(service)
    entry = get_repository(service)
    if not entry:
        raise RepositoryError(f"Service {service!r} has no tracked repository")

    if entry.get("source") == "remote":
        try:
            with Repo(entry["path"]) as repo, repo.git.custom_environment(**_auth_env(entry["url"])):
                repo.git.remote("update", "--prune")
        except Exception as exc:
            raise RepositoryError(f"Sync failed: {_scrub(str(exc))}")

    with _lock:
        registry = _load()
        if service in registry:
            registry[service]["last_synced"] = datetime.now(timezone.utc).isoformat()
            _save(registry)
            entry = registry[service]

    logger.info("repositories.synced", service=service)
    return _describe(service, entry)


def remove_repository(service: str) -> bool:
    service = normalize_service(service)
    with _lock:
        registry = _load()
        entry = registry.pop(service, None)
        if entry is None:
            return False
        _save(registry)
    # Only delete mirrors we created — never a user's local checkout
    if entry.get("source") == "remote":
        try:
            _rmtree(Path(entry["path"]))
        except OSError as exc:
            logger.warning("repositories.mirror_cleanup_failed", service=service, error=str(exc))
    logger.info("repositories.removed", service=service)
    return True


def _scrub(message: str) -> str:
    """Never echo tokens back in error messages."""
    token = get_settings().github_token
    if token:
        message = message.replace(token, "***")
    return re.sub(r"Authorization: Basic \S+", "Authorization: ***", message)[:400]
