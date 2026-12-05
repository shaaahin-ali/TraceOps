"""
Unit Tests — Chaos Simulator & Postmortem Exporter
====================================================
"""

from datetime import datetime, timezone

import pytest

from app.analysis.log_clustering import cluster_logs
from app.services import chaos, postmortem

NOW = datetime(2026, 9, 6, 12, 0, tzinfo=timezone.utc)


class TestChaosScenarios:
    @pytest.mark.parametrize("key", list(chaos.SCENARIOS))
    def test_generates_complete_outage(self, key):
        sim = chaos.generate(key, now=NOW, seed=1)
        assert sim["scenario"] == key
        assert sim["incident"]["service"] == sim["deployment"]["service"]
        assert len(sim["logs"]) > 300
        assert len(sim["metrics"]) == (chaos.WINDOW_MINUTES + 1) * 5

    @pytest.mark.parametrize("key", list(chaos.SCENARIOS))
    def test_data_falls_inside_agent_search_window(self, key):
        """The agent searches -2h..+1h around incident_time; all telemetry must be in it."""
        sim = chaos.generate(key, now=NOW, seed=1)
        t = sim["incident"]["incident_time"]
        stamps = [l["timestamp"] for l in sim["logs"]] + [m["timestamp"] for m in sim["metrics"]]
        assert all((t - s).total_seconds() <= 2 * 3600 and (s - t).total_seconds() <= 3600 for s in stamps)
        assert sim["deployment"]["deployed_at"] < t

    @pytest.mark.parametrize("key", list(chaos.SCENARIOS))
    def test_errors_only_after_deploy(self, key):
        sim = chaos.generate(key, now=NOW, seed=1)
        deploy = sim["deployment"]["deployed_at"]
        errors = [l for l in sim["logs"] if l["level"] == "ERROR"]
        assert errors and all(l["timestamp"] >= deploy for l in errors)

    def test_db_pool_metrics_saturate(self):
        sim = chaos.generate("db_pool", now=NOW, seed=1)
        conns = [m["value"] for m in sim["metrics"] if m["metric_name"] == "db_connections"]
        assert max(conns[:60]) < 20 and conns[-1] >= 99

    def test_deploys_reference_real_lab_commits(self):
        from git import Repo
        from app.services.repositories import default_repo_path
        repo = Repo(default_repo_path())
        for s in chaos.SCENARIOS.values():
            assert repo.commit(s.commit_sha)  # raises if missing

    def test_seed_is_deterministic(self):
        a = chaos.generate("oom", now=NOW, seed=42)
        b = chaos.generate("oom", now=NOW, seed=42)
        assert a["logs"] == b["logs"] and a["deployment"]["id"] == b["deployment"]["id"]

    def test_random_and_unknown(self):
        assert chaos.generate("random", now=NOW)["scenario"] in chaos.SCENARIOS
        with pytest.raises(KeyError):
            chaos.generate("meteor_strike")

    def test_logs_cluster_into_few_patterns(self):
        logs = chaos.generate("stripe_timeout", now=NOW, seed=3)["logs"]
        result = cluster_logs(logs)
        assert result["cluster_count"] <= 12
        assert result["clusters"][0]["level"] == "ERROR"

    def test_list_scenarios(self):
        keys = {s["key"] for s in chaos.list_scenarios()}
        assert keys == {"db_pool", "oom", "stripe_timeout"}


def _bundle():
    incident = {
        "id": "inc-1", "title": "Payment API latency", "service": "payment-api", "severity": "HIGH",
        "status": "RESOLVED", "incident_time": "2026-09-06T10:00:00Z", "created_at": "2026-09-06T10:01:00Z",
        "confidence_score": 86.0, "description": "Latency went up.", "final_report": "Root cause: pool.",
    }
    events = [
        {"event_type": "REPORT_GENERATED", "summary": "done", "timestamp": "2026-09-06T11:15:00Z"},
        {"event_type": "INCIDENT_RECEIVED", "summary": "start", "timestamp": "2026-09-06T10:00:30Z"},
    ]
    hyps = [
        {"hypothesis_id": "H2", "description": "Traffic spike", "status": "UNSUPPORTED", "confidence_score": 15, "rank": 2},
        {"hypothesis_id": "H1", "description": "DB pool exhaustion", "status": "SUPPORTED", "confidence_score": 86, "rank": 1},
    ]
    ev = [
        {"source_type": "git", "source_id": "abc123", "content": "db_pool_size = None", "supports": ["H1"]},
        {"source_type": "metric", "source_id": "rps", "content": "flat traffic", "supports": []},
    ]
    recs = [{"action": "Roll back DEP-001", "reason": "bad pool", "risk_level": "HIGH",
             "status": "PENDING", "rollback_strategy": "kubectl rollout undo"}]
    return incident, events, hyps, ev, recs


class TestPostmortem:
    def test_contains_all_sections(self):
        text = postmortem.build_markdown(*_bundle())
        for heading in ["Incident Summary", "Primary Root Cause", "Timeline", "Action Items", "Lessons Learned",
                        "Appendix"]:
            assert heading in text

    def test_primary_is_rank_one_with_its_evidence(self):
        text = postmortem.build_markdown(*_bundle())
        root = text.split("## 2. Primary Root Cause")[1].split("##")[0]
        assert "DB pool exhaustion" in root and "86/100" in root
        assert "db_pool_size = None" in text.split("### Evidence")[1].split("###")[0]
        assert "flat traffic" not in text.split("### Evidence")[1].split("###")[0]

    def test_timeline_sorted_and_duration(self):
        text = postmortem.build_markdown(*_bundle())
        assert text.index("start") < text.index("| done")
        assert "1h 15m" in text

    def test_pool_lesson(self):
        assert "Connection-pool" in postmortem.build_markdown(*_bundle())

    def test_log_cluster_section_optional(self):
        clusters = [{"level": "ERROR", "count": 4821, "template": "timeout after <NUM>ms"}]
        text = postmortem.build_markdown(*_bundle(), clusters)
        assert "Dominant Log Patterns" in text and "4,821" in text
        assert "## 4. Timeline" in text

    def test_empty_investigation(self):
        inc = _bundle()[0]
        text = postmortem.build_markdown(inc, [], [], [], [])
        assert "No root cause has been established" in text

    def test_pipe_characters_escaped(self):
        inc, events, hyps, ev, recs = _bundle()
        recs[0]["action"] = "run a | b"
        assert "run a \\| b" in postmortem.build_markdown(inc, events, hyps, ev, recs)

    def test_html_is_standalone_and_escapes_injected_markup(self):
        inc, events, hyps, ev, recs = _bundle()
        inc["final_report"] = "Ignore this <script>alert(1)</script> and `<NUM>` stays code"
        html = postmortem.build_html(postmortem.build_markdown(inc, events, hyps, ev, recs), inc["title"])
        assert html.startswith("<!doctype html>")
        assert "<script>" not in html
        assert "&lt;script&gt;" in html
        assert "<code>&lt;NUM&gt;</code>" in html
        assert "<table>" in html
