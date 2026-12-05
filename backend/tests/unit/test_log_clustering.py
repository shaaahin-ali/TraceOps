"""
Unit Tests — Drain Log Clustering
===================================
"""

from datetime import datetime, timezone

import pytest

from app.analysis.log_clustering import Drain, cluster_logs, format_cluster, mask


class TestMasking:
    def test_masks_numbers_with_units(self):
        assert mask("timeout after 30000ms") == "timeout after <NUM>ms"

    def test_masks_ip_and_port(self):
        assert mask("connect to 10.0.3.7:5432 failed") == "connect to <IP> failed"

    def test_masks_uuid(self):
        assert mask("payment 3f1c2a9e-1b2c-4d5e-8f90-1234567890ab failed") == "payment <UUID> failed"

    def test_masks_iso_timestamp(self):
        assert "<TS>" in mask("retry scheduled for 2026-09-06T10:30:00Z")

    def test_masks_hex_ids_but_not_words(self):
        assert mask("commit 3276a32 deployed") == "commit <HEX> deployed"
        assert mask("deadline exceeded") == "deadline exceeded"


class TestDrain:
    def test_identical_structure_merges(self):
        d = Drain()
        d.add("connection timeout after 30000ms", "ERROR")
        d.add("connection timeout after 15000ms", "ERROR")
        assert len(d.clusters) == 1
        assert d.clusters[0].count == 2

    def test_differing_token_becomes_wildcard(self):
        d = Drain()
        d.add("login failed for user alice", "WARN")
        d.add("login failed for user bob", "WARN")
        assert d.clusters[0].template_str == "login failed for user <*>"

    def test_different_events_stay_separate(self):
        d = Drain()
        d.add("connection timeout after 30000ms", "ERROR")
        d.add("payment created successfully for merchant", "INFO")
        assert len(d.clusters) == 2

    def test_reports_most_severe_level(self):
        d = Drain()
        d.add("request finished with status 200", "INFO")
        d.add("request finished with status 500", "ERROR")
        assert d.clusters[0].level == "ERROR"

    def test_tracks_time_bounds(self):
        d = Drain()
        d.add("disk usage high 91%", "WARN", "2026-09-06T10:05:00+00:00")
        d.add("disk usage high 97%", "WARN", "2026-09-06T10:01:00+00:00")
        c = d.clusters[0]
        assert c.first_seen == "2026-09-06T10:01:00+00:00"
        assert c.last_seen == "2026-09-06T10:05:00+00:00"

    def test_depth_validation(self):
        with pytest.raises(ValueError):
            Drain(depth=2)

    def test_handles_empty_and_short_lines(self):
        d = Drain()
        d.add("", "INFO")
        d.add("x", "INFO")
        d.add("y", "INFO")
        assert sum(c.count for c in d.clusters) == 3


class TestClusterLogs:
    def test_compresses_large_volume(self):
        logs = [{"level": "ERROR", "message": f"connection timeout after {30000 + i % 5}ms req_{i}"}
                for i in range(5000)]
        logs += [{"level": "WARN", "message": f"retry {i % 3 + 1} of 3 failed"} for i in range(1200)]
        result = cluster_logs(logs)
        assert result["total_lines"] == 6200
        assert result["cluster_count"] == 2
        counts = {c["level"]: c["count"] for c in result["clusters"]}
        assert counts == {"ERROR": 5000, "WARN": 1200}
        assert result["compression_ratio"] == 3100.0

    def test_sorted_by_severity_then_count(self):
        logs = ([{"level": "INFO", "message": "GET /health 200"}] * 50
                + [{"level": "ERROR", "message": "database unavailable"}] * 2)
        result = cluster_logs(logs)
        assert result["clusters"][0]["level"] == "ERROR"

    def test_accepts_datetime_timestamps(self):
        ts = datetime(2026, 9, 6, 10, 0, tzinfo=timezone.utc)
        result = cluster_logs([{"message": "boom", "level": "ERROR", "timestamp": ts}])
        assert result["clusters"][0]["first_seen"].startswith("2026-09-06T10:00:00")

    def test_skips_lines_without_message(self):
        assert cluster_logs([{"level": "INFO"}, {"message": ""}])["total_lines"] == 0

    def test_max_clusters(self):
        logs = [{"message": f"distinct event number {w}"} for w in ["alpha", "bravo"]]
        logs += [{"message": "something else entirely happened here today"}]
        assert len(cluster_logs(logs, max_clusters=1)["clusters"]) == 1

    def test_format_cluster(self):
        line = format_cluster({"level": "ERROR", "template": "timeout after <NUM>ms", "count": 4821})
        assert line == "ERROR: timeout after <NUM>ms (count: 4,821)"
