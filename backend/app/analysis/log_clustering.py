"""
Log Clustering (Drain)
=======================
Groups thousands of raw log lines into a handful of templates, e.g.

    ERROR  connection timeout after <NUM>ms        × 4,821
    WARN   retry <NUM> of <NUM> failed             × 1,200

so the LLM sees high-signal summaries instead of raw noise.

🎓 HOW DRAIN WORKS (He et al., ICWS 2017):
1. Mask obvious variables (numbers, UUIDs, IPs, hex ids, paths) → tokens.
2. Route the line through a fixed-depth tree: first by token count, then by
   the first few tokens. Lines in the same leaf are probably the same event.
3. In that leaf, pick the most similar existing template. If similarity ≥
   threshold, merge (differing positions become <*>); otherwise start a new
   cluster.
Pure Python, O(n) over lines, no external services.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

WILDCARD = "<*>"

# Order matters: more specific patterns first
_MASKS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<UUID>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<IP>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"), "<TS>"),
    (re.compile(r"\b0x[0-9a-f]+\b", re.I), "<HEX>"),
    (re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b", re.I), "<HEX>"),
    (re.compile(r"\b[a-z]+[_-]\d[\w-]*\b", re.I), "<ID>"),   # req_8f2k, pod-7d9f…
    (re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?=(?:ms|s|m|h|kb|mb|gb|%)?\b)", re.I), "<NUM>"),
]

_SPLIT = re.compile(r"\s+")


def mask(message: str) -> str:
    """Replace variable parts of a log line with typed placeholders."""
    for pattern, token in _MASKS:
        message = pattern.sub(token, message)
    return message


def _is_variable(token: str) -> bool:
    return token.startswith("<") and token.endswith(">")


@dataclass
class LogCluster:
    cluster_id: int
    template: list[str]
    count: int = 0
    levels: dict[str, int] = field(default_factory=dict)
    first_seen: str | None = None
    last_seen: str | None = None
    sample: str = ""

    @property
    def template_str(self) -> str:
        return " ".join(self.template)

    @property
    def level(self) -> str:
        # Report the most severe level present, not the most frequent
        for lvl in ("CRITICAL", "FATAL", "ERROR", "WARN", "WARNING", "INFO", "DEBUG"):
            if lvl in self.levels:
                return "WARN" if lvl == "WARNING" else lvl
        return next(iter(self.levels), "INFO")

    def to_dict(self) -> dict[str, Any]:
        return {
            "cluster_id": self.cluster_id,
            "template": self.template_str,
            "count": self.count,
            "level": self.level,
            "levels": dict(self.levels),
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
            "sample": self.sample,
        }


class Drain:
    """
    Online Drain clusterer.

    Args:
        depth: tree depth including the length layer (≥ 3). depth-2 leading
               tokens are used for routing.
        sim_threshold: fraction of equal tokens needed to join a cluster.
        max_children: max distinct tokens per internal node before routing
                      everything else through a wildcard child.
    """

    def __init__(self, depth: int = 4, sim_threshold: float = 0.5, max_children: int = 100):
        if depth < 3:
            raise ValueError("depth must be >= 3")
        self.prefix_depth = depth - 2
        self.sim_threshold = sim_threshold
        self.max_children = max_children
        self._root: dict[int, dict] = {}
        self.clusters: list[LogCluster] = []

    def add(self, message: str, level: str = "INFO", timestamp: str | None = None) -> LogCluster:
        tokens = [t for t in _SPLIT.split(mask(message.strip())) if t] or [""]
        leaf = self._leaf_for(tokens)

        cluster = self._best_match(leaf, tokens)
        if cluster is None:
            cluster = LogCluster(cluster_id=len(self.clusters) + 1, template=list(tokens), sample=message[:500])
            self.clusters.append(cluster)
            leaf.append(cluster)
        else:
            cluster.template = [a if a == b else WILDCARD for a, b in zip(cluster.template, tokens)]

        cluster.count += 1
        level = (level or "INFO").upper()
        cluster.levels[level] = cluster.levels.get(level, 0) + 1
        if timestamp:
            if cluster.first_seen is None or timestamp < cluster.first_seen:
                cluster.first_seen = timestamp
            if cluster.last_seen is None or timestamp > cluster.last_seen:
                cluster.last_seen = timestamp
        return cluster

    # ── internals ─────────────────────────────────────────────

    def _leaf_for(self, tokens: list[str]) -> list[LogCluster]:
        node = self._root.setdefault(len(tokens), {})
        for depth, token in enumerate(tokens[: self.prefix_depth]):
            key = WILDCARD if _is_variable(token) else token
            if key not in node and len(node) >= self.max_children:
                key = WILDCARD
            is_last = depth == min(self.prefix_depth, len(tokens)) - 1
            node = node.setdefault(key, [] if is_last else {})
            if is_last:
                return node
        # Lines shorter than the prefix depth (or empty) share one leaf per length
        return node.setdefault("__leaf__", []) if isinstance(node, dict) else node

    def _best_match(self, leaf: list[LogCluster], tokens: list[str]) -> LogCluster | None:
        best, best_sim, best_params = None, -1.0, -1
        for cluster in leaf:
            same = params = 0
            for a, b in zip(cluster.template, tokens):
                if a == WILDCARD:
                    params += 1
                elif a == b:
                    same += 1
            sim = same / len(tokens)
            if sim > best_sim or (sim == best_sim and params > best_params):
                best, best_sim, best_params = cluster, sim, params
        return best if best is not None and best_sim >= self.sim_threshold else None


def cluster_logs(
    logs: Iterable[dict[str, Any]],
    sim_threshold: float = 0.5,
    max_clusters: int | None = None,
) -> dict[str, Any]:
    """
    Cluster log dicts with keys 'message', and optionally 'level' and 'timestamp'.

    Returns {'total_lines', 'cluster_count', 'compression_ratio', 'clusters'}
    with clusters sorted by severity, then frequency.
    """
    drain = Drain(sim_threshold=sim_threshold)
    total = 0
    for log in logs:
        msg = log.get("message")
        if not msg:
            continue
        ts = log.get("timestamp")
        drain.add(str(msg), str(log.get("level") or "INFO"), ts.isoformat() if hasattr(ts, "isoformat") else ts)
        total += 1

    severity = {"CRITICAL": 0, "FATAL": 0, "ERROR": 1, "WARN": 2, "INFO": 3, "DEBUG": 4}
    clusters = sorted(drain.clusters, key=lambda c: (severity.get(c.level, 5), -c.count))
    if max_clusters:
        clusters = clusters[:max_clusters]

    return {
        "total_lines": total,
        "cluster_count": len(drain.clusters),
        "compression_ratio": round(total / len(drain.clusters), 1) if drain.clusters else 0.0,
        "clusters": [c.to_dict() for c in clusters],
    }


def format_cluster(cluster: dict[str, Any]) -> str:
    """One-line, LLM-friendly rendering of a cluster."""
    return f"{cluster['level']}: {cluster['template']} (count: {cluster['count']:,})"
