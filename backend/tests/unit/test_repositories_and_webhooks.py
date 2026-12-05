"""
Unit Tests — Tracked Repositories & GitHub Webhook Parsing
============================================================
Repository tests build throw-away Git repos in tmp_path, so they exercise
real git operations (clone --mirror, fetch, diff) with no network.
"""

import hashlib
import hmac

import pytest
from git import Actor, Repo

from app.core.config import get_settings
from app.services import repositories as repos
from app.services.github_webhooks import parse_event, service_from_repo_name, verify_signature


# ── Fixtures ──────────────────────────────────────────────────

@pytest.fixture
def isolated_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "repos_dir", str(tmp_path / "repos"))
    return tmp_path


def _make_repo(path, files: dict[str, str], message: str) -> Repo:
    repo = Repo.init(path) if not (path / ".git").exists() else Repo(path)
    for name, content in files.items():
        (path / name).write_text(content)
        repo.index.add([name])
    actor = Actor("Dev", "dev@example.com")
    repo.index.commit(message, author=actor, committer=actor)
    return repo


@pytest.fixture
def upstream(tmp_path):
    path = tmp_path / "upstream"
    path.mkdir()
    _make_repo(path, {"config.py": "POOL = 10\n"}, "initial")
    return path


# ── Registry ──────────────────────────────────────────────────

class TestRegistry:
    def test_unregistered_service_falls_back_to_lab_repo(self, isolated_registry):
        assert repos.resolve_repo_path("unknown-svc") == repos.default_repo_path()

    def test_register_local_repo(self, isolated_registry, upstream):
        info = repos.register_repository("orders", local_path=str(upstream))
        assert info["healthy"] and info["commit_count"] == 1
        assert repos.resolve_repo_path("orders") == upstream.resolve()

    def test_register_rejects_non_git_dir(self, isolated_registry, tmp_path):
        with pytest.raises(repos.RepositoryError):
            repos.register_repository("orders", local_path=str(tmp_path))

    @pytest.mark.parametrize("url", [
        "ssh://git@github.com/a/b.git", "file:///etc", "git@github.com:a/b.git",
        "http://github.com/a/b", "https://user:pw@github.com/a/b.git",
    ])
    def test_rejects_unsafe_urls(self, isolated_registry, url):
        with pytest.raises(repos.RepositoryError):
            repos.register_repository("orders", url=url)

    @pytest.mark.parametrize("name", ["../etc", "Has Space", "", "a/b"])
    def test_rejects_bad_service_names(self, isolated_registry, upstream, name):
        with pytest.raises(repos.RepositoryError):
            repos.register_repository(name, local_path=str(upstream))

    def test_requires_exactly_one_source(self, isolated_registry, upstream):
        with pytest.raises(repos.RepositoryError):
            repos.register_repository("orders")
        with pytest.raises(repos.RepositoryError):
            repos.register_repository("orders", url="https://github.com/a/b", local_path=str(upstream))

    def test_remote_mirror_clone_and_sync_picks_up_new_commits(self, isolated_registry, upstream, monkeypatch):
        # Allow a local path to stand in for an https remote
        monkeypatch.setattr(repos, "validate_remote_url", lambda u: u)
        info = repos.register_repository("orders", url=str(upstream))
        assert info["source"] == "remote" and info["commit_count"] == 1

        _make_repo(upstream, {"config.py": "POOL = None\n"}, "remove pool limit")
        synced = repos.sync_repository("orders")
        assert synced["commit_count"] == 2
        assert synced["head_message"] == "remove pool limit"

    def test_remove_deletes_only_our_mirror(self, isolated_registry, upstream, monkeypatch):
        repos.register_repository("local-svc", local_path=str(upstream))
        assert repos.remove_repository("local-svc")
        assert upstream.exists()  # user's checkout untouched

        monkeypatch.setattr(repos, "validate_remote_url", lambda u: u)
        mirror = repos.register_repository("remote-svc", url=str(upstream))["path"]
        assert repos.remove_repository("remote-svc")
        assert not (isolated_registry / "repos" / "remote-svc").exists()
        assert not repos.remove_repository("remote-svc")
        assert mirror

    def test_find_by_full_name(self, isolated_registry, upstream, monkeypatch):
        monkeypatch.setattr(repos, "validate_remote_url", lambda u: u)
        monkeypatch.setattr(repos, "repo_full_name", lambda u: "Acme/Orders")
        repos.register_repository("orders", url=str(upstream))
        assert repos.find_service_by_full_name("acme/orders") == "orders"

    def test_list_includes_builtin_lab(self, isolated_registry):
        services = {r["service"]: r for r in repos.list_repositories()}
        assert services["payment-api"]["source"] == "builtin"

    def test_token_is_not_persisted(self, isolated_registry, monkeypatch):
        monkeypatch.setattr(get_settings(), "github_token", "ghp_secret123")
        env = repos._auth_env("https://github.com/a/b.git")
        assert "ghp_secret123" not in str(env)  # base64-encoded header only
        assert repos._auth_env("https://gitlab.com/a/b.git") == {}
        assert "ghp_secret123" not in repos._scrub("fatal: https://ghp_secret123@github.com")


class TestGitToolsUseTrackedRepo:
    async def test_commit_diff_reads_registered_repo(self, isolated_registry, upstream):
        from app.tools.git import get_commit_diff, search_commits
        repo = _make_repo(upstream, {"config.py": "POOL = None\n"}, "remove pool limit")
        sha = repo.head.commit.hexsha[:8]
        repos.register_repository("orders", local_path=str(upstream))

        commits = await search_commits.ainvoke({"service": "orders"})
        assert commits["success"] and commits["count"] == 2

        diff = await get_commit_diff.ainvoke({"commit_sha": sha, "service": "orders"})
        assert diff["success"]
        assert "POOL = None" in diff["file_diffs"][0]["diff"]

        # Same SHA does not exist in the default lab repo
        assert not (await get_commit_diff.ainvoke({"commit_sha": sha}))["success"]


# ── Webhooks ──────────────────────────────────────────────────

REPO = {"full_name": "acme/Payments_API", "name": "Payments_API",
        "clone_url": "https://github.com/acme/Payments_API.git"}


class TestSignature:
    def test_valid_signature(self):
        body = b'{"a":1}'
        sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
        assert verify_signature("s3cret", body, sig)

    @pytest.mark.parametrize("header", [None, "", "sha1=abc", "sha256=deadbeef"])
    def test_invalid_signatures(self, header):
        assert not verify_signature("s3cret", b"{}", header)

    def test_no_secret_never_validates(self):
        assert not verify_signature("", b"{}", "sha256=whatever")


class TestParseEvent:
    def test_service_name_normalisation(self):
        assert service_from_repo_name("Payments_API") == "payments_api"
        assert service_from_repo_name("My Repo!") == "my-repo"
        assert service_from_repo_name("") == "unknown-service"

    def test_ping(self):
        assert parse_event("ping", {"repository": REPO}).kind == "ignore"

    def test_push_syncs_and_collects_files(self):
        payload = {
            "ref": "refs/heads/main", "after": "abc1234def", "repository": REPO,
            "commits": [{"added": ["a.py"], "modified": ["config.py"], "removed": []},
                        {"added": [], "modified": ["config.py"], "removed": ["old.py"]}],
            "head_commit": {"id": "abc1234def", "message": "tune pool", "author": {"name": "Dev"}},
        }
        action = parse_event("push", payload)
        assert action.kind == "sync"
        assert action.changed_files == ["a.py", "config.py", "old.py"]
        assert action.service == "payments_api"
        assert action.incident is None

    def test_push_can_open_incident_when_enabled(self):
        payload = {"ref": "refs/heads/main", "after": "abc1234def", "repository": REPO, "commits": [{}],
                   "head_commit": {"id": "abc1234def", "message": "tune pool\n\nbody", "timestamp": "2026-09-06T10:00:00Z"}}
        action = parse_event("push", payload, incident_on_push=True)
        assert action.kind == "incident"
        assert "tune pool" in action.incident["title"]
        assert action.deployment["id"] == "GH-PUSH-abc1234def"

    def test_branch_delete_ignored(self):
        assert parse_event("push", {"deleted": True, "repository": REPO}).kind == "ignore"

    def test_failed_workflow_run_opens_incident(self):
        payload = {
            "action": "completed", "repository": REPO,
            "workflow_run": {"id": 991, "name": "Deploy", "head_branch": "main", "head_sha": "3276a32aaaa",
                             "conclusion": "failure", "html_url": "https://github.com/x/runs/991",
                             "updated_at": "2026-09-06T10:20:00Z",
                             "head_commit": {"message": "Improve DB handling", "author": {"name": "Sam"}}},
        }
        action = parse_event("workflow_run", payload)
        assert action.kind == "incident"
        assert action.incident["severity"] == "HIGH"
        assert action.deployment == {
            "id": "GH-RUN-991", "version": "main", "commit_sha": "3276a32aaaa", "status": "FAILED",
            "deployed_at": "2026-09-06T10:20:00Z", "deployed_by": "Sam",
            "metadata": {"source": "github_workflow_run", "workflow": "Deploy",
                         "conclusion": "failure", "url": "https://github.com/x/runs/991"},
        }

    @pytest.mark.parametrize("action,conclusion", [("completed", "success"), ("requested", None),
                                                   ("completed", "cancelled")])
    def test_non_failing_workflow_runs_ignored(self, action, conclusion):
        payload = {"action": action, "repository": REPO, "workflow_run": {"conclusion": conclusion}}
        assert parse_event("workflow_run", payload).kind == "ignore"

    def test_failed_production_deployment_is_critical(self):
        payload = {"repository": REPO,
                   "deployment_status": {"state": "failure", "environment": "production"},
                   "deployment": {"id": 5, "sha": "abcdef1234", "ref": "v2.3.1", "creator": {"login": "bot"}}}
        action = parse_event("deployment_status", payload)
        assert action.kind == "incident"
        assert action.incident["severity"] == "CRITICAL"
        assert action.deployment["id"] == "GH-DEP-5"

    def test_successful_deployment_ignored(self):
        payload = {"repository": REPO, "deployment_status": {"state": "success"}, "deployment": {}}
        assert parse_event("deployment_status", payload).kind == "ignore"

    def test_unknown_event_ignored(self):
        assert parse_event("star", {"repository": REPO}).kind == "ignore"
