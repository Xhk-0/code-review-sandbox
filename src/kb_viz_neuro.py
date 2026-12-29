"""Stage 2A neuro-inspired engine for dsh-kb-viz (pure Python standard library).

Scope and safety contract
-------------------------
* Deterministic, in-memory algorithms: weighting, sparse activation, plasticity,
  consolidation proposals, glia-style candidates, circuit breaker, cache checks.
* Read-only helpers never open files for writing.  Only ``NeuroStore.feedback`` and
  ``NeuroStore.rollback_last`` write, and only below ``<data_dir>/neuro``.
* Stored payloads are metadata only.  Bodies, full prose and credentials are never
  accepted or persisted.
* No daemon, no network, no third-party dependency, no automatic KB/memory write.

The stage-1 P1/P2 corrections live in ``docs/NEURO-2A-BASELINE.md``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

SCHEMA_VERSION = 1

# Stage-1 blueprint section 5.7 defaults (after the sensory floor correction).
REGION_THRESHOLDS: dict[str, float] = {
    "sensory": 0.30,
    "hippocampus": 0.50,
    "cortex": 0.65,
    "frontal": 0.90,
    "amygdala": 0.75,
    "thalamus": 0.40,
    "cerebellum": 0.60,
    "motor": 0.60,
}
REGION_TOP_K: dict[str, int] = {
    "sensory": 8,
    "hippocampus": 5,
    "cortex": 6,
    "frontal": 3,
    "amygdala": 3,
    "thalamus": 4,
    "cerebellum": 4,
    "motor": 4,
}
ROLES = frozenset({"sensory", "interneuron", "motor", "modulatory", "support"})
NEURON_STATES = frozenset({"active", "stale", "superseded", "revoked", "archived", "quarantined"})
HISTORY_STATES = frozenset({"superseded", "revoked", "archived"})
CONFIDENCE_LEVELS = frozenset({"high", "medium", "low", "n/a"})
IMPORTANCE_LEVELS = frozenset({"high", "medium", "low", "n/a"})

RELATION_WEIGHTS: dict[str, float] = {
    "supports": 0.80,
    "extends": 0.70,
    "part_of": 0.60,
    "cites": 0.50,
    "related": 0.35,
    "contradicts": -0.80,
    "supersedes": -0.90,
}
RELATION_NT: dict[str, str] = {
    "supports": "glutamate",
    "extends": "glutamate",
    "part_of": "glutamate",
    "cites": "glutamate",
    "related": "glutamate",
    "contradicts": "gaba",
    "supersedes": "gaba",
}
EVIDENCE_KINDS = frozenset({"wikilink", "sources", "memory_ref", "manual", "lint", "verify"})
CONFIDENCE_FACTORS: dict[str, float] = {"high": 1.0, "medium": 0.75, "low": 0.5}
IMPORTANCE_FACTORS: dict[str, float] = {"high": 1.2, "medium": 1.0, "low": 0.8}
STATUS_CONFIDENCE: dict[str, float] = {"状态/已沉淀": 1.0, "状态/待核实": 0.7}

SIGNAL_IMPORTANCE: dict[str, float] = {"high": 1.0, "medium": 0.6, "low": 0.3, "n/a": 0.3}
SIGNAL_CONFIDENCE: dict[str, float] = {"high": 1.0, "medium": 0.6, "low": 0.3, "n/a": 0.3}

ETA_LTP = 0.05
DELTA = 0.5
RHO = 0.9
MU = 0.05
ALPHA = 0.5
TAU_BASE_DAYS = 90.0
SEED_BIAS = 0.5
SEED_K = 8
GLOBAL_MAX_FIRED = 12
MAX_HOPS = 3
MAX_EXPANDED_EDGES = 200
PRUNE_WEIGHT = 0.15
PRUNE_IDLE_DAYS = 90
CONSOLIDATION_THRESHOLD = 0.70

EVENT_ACTIONS = frozenset({"reinforce", "inhibit"})
EVENT_ACTORS = frozenset({"user", "plugin", "workbuddy"})

_NEURON_KEYS = frozenset(
    {
        "id", "kind", "title", "region", "role", "state", "confidence",
        "importance", "signals", "salience", "threshold", "x", "myelin_access",
        "tags", "aliases", "meta", "soma_sha256",
    }
)
_META_KEYS = frozenset({"path", "content_hash", "folder", "type"})
_SYNAPSE_KEYS = frozenset(
    {
        "id", "from", "to", "kind", "nt", "w", "w_base", "myelin",
        "eligibility", "hits", "last_active", "evidence", "source_paths",
    }
)
_STATE_KEYS = frozenset({"schema_version", "neurons", "synapses", "applied_events", "revision"})
_EVENT_KEYS = frozenset(
    {"event_id", "ts", "actor", "action", "targets", "reward", "session", "detail", "schema_version"}
)
_SIGNAL_KEYS = frozenset({"imp", "conf", "risk", "recent"})

_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?i)\b(?:api[_-]?key|token|password|secret)\s*[:=]\s*\S{6,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{10,}"),
)
_FORBIDDEN_PAYLOAD_KEYS = frozenset({"body", "content", "text", "raw", "tldr", "summary", "note", "notes"})
_ID_RE = re.compile(r"^(?:page|memory):\S(?:.*\S)?$")
_EVENT_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_TERM_RE = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]+")


class NeuroError(ValueError):
    """Raised for an invalid neuro-layer input or state."""


class NeuroStateError(NeuroError):
    """Raised when persisted neuro state is missing or invalid."""


# ---------------------------------------------------------------------------
# Primitive helpers


def clip(value: float, low: float, high: float) -> float:
    if low > high:
        raise NeuroError("clip bounds are inverted")
    return max(low, min(high, float(value)))


def _unit(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise NeuroError(f"{name} must be a number")
    number = float(value)
    if math.isnan(number) or math.isinf(number) or not 0.0 <= number <= 1.0:
        raise NeuroError(f"{name} must be within [0, 1]")
    return number


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise NeuroError(f"{name} must be a positive integer")
    return value


def _safe_text(value: Any, name: str, max_len: int = 160, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise NeuroError(f"{name} must be a string")
    if any(ord(ch) < 32 for ch in value):
        raise NeuroError(f"{name} must not contain control characters")
    if not allow_empty and not value.strip():
        raise NeuroError(f"{name} must not be empty")
    if len(value) > max_len:
        raise NeuroError(f"{name} is too long")
    if any(pattern.search(value) for pattern in _SECRET_PATTERNS):
        raise NeuroError(f"{name} looks like a credential and is refused")
    return value


def validate_relative_path(path: Any) -> str:
    """Validate a KB-relative metadata path; never accept private caches or traversal."""
    if not isinstance(path, str) or not path:
        raise NeuroError("path must be a non-empty string")
    normalized = path.replace("\\", "/")
    if normalized.startswith(("/", "~")) or re.match(r"^[A-Za-z]:", normalized):
        raise NeuroError("path must be relative")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise NeuroError("path traversal is refused")
    normalized = "/".join(parts)
    lowered = normalized.lower()
    if ".scan-cache" in lowered or "/.env" in f"/{lowered}" or lowered.endswith(".env"):
        raise NeuroError("private cache and credential files are refused")
    return normalized


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _assert_no_body_payload(value: Any, path: str = "payload") -> None:
    """Reject prose-bearing keys in cached/persisted opaque payloads."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise NeuroError(f"{path} has a non-string key")
            if key.lower() in _FORBIDDEN_PAYLOAD_KEYS:
                raise NeuroError(f"{path}.{key} is prose/body and is refused")
            _assert_no_body_payload(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _assert_no_body_payload(item, f"{path}[{index}]")
    elif isinstance(value, str):
        if len(value) > 20000:
            raise NeuroError(f"{path} is too large for metadata storage")
        if any(pattern.search(value) for pattern in _SECRET_PATTERNS):
            raise NeuroError(f"{path} looks like a credential and is refused")


def threshold_floor(theta_base: float) -> float:
    """P1-2: floor is min(0.35, 0.70 * base), never above base."""
    base = float(theta_base)
    if not 0.0 < base <= 1.0:
        raise NeuroError("theta_base must be within (0, 1]")
    return min(0.35, base * 0.70)


def threshold_for(region: str, salience: float, *, theta_base: float | None = None) -> float:
    base = REGION_THRESHOLDS.get(region) if theta_base is None else float(theta_base)
    if base is None:
        raise NeuroError(f"unknown region: {region}")
    s_value = _unit(salience, "salience")
    floor = threshold_floor(base)
    return round(clip(base - 0.10 * s_value, floor, base), 6)


def tau_for(salience: float, *, tau_base_days: float = TAU_BASE_DAYS) -> float:
    s_value = _unit(salience, "salience")
    if tau_base_days <= 0:
        raise NeuroError("tau_base_days must be positive")
    return tau_base_days * (1.0 + 0.5 * s_value)


def salience_score(imp: float, conf: float, risk: float, recent: float) -> float:
    return round(0.45 * _unit(imp, "imp") + 0.25 * _unit(conf, "conf")
                 + 0.20 * _unit(risk, "risk") + 0.10 * _unit(recent, "recent"), 6)


def query_terms(query: str) -> list[str]:
    if not isinstance(query, str):
        raise NeuroError("query must be a string")
    if len(query) > 500 or any(ord(ch) < 32 for ch in query):
        raise NeuroError("query is too long or contains control characters")
    return list(dict.fromkeys(_TERM_RE.findall(query.lower())))


def query_bias(neuron: Mapping[str, Any], query: str, terms: Sequence[str] | None = None) -> float:
    """Deterministic lexical relevance in [0, 1] (not a semantic embedding)."""
    token_list = list(terms) if terms is not None else query_terms(query)
    if not token_list:
        return 0.0
    title = str(neuron.get("title", "")).lower()
    tags = [str(tag).lower() for tag in neuron.get("tags", ())]
    aliases = [str(alias).lower() for alias in neuron.get("aliases", ())]
    neuron_id = str(neuron.get("id", "")).lower()
    if query.strip().lower() and query.strip().lower() in title:
        return 1.0
    total = 0.0
    for term in token_list:
        if term in title:
            total += 1.0
        elif any(term in tag for tag in tags) or any(term in alias for alias in aliases):
            total += 0.9
        elif term in neuron_id:
            total += 0.75
    return round(total / len(token_list), 6)


# ---------------------------------------------------------------------------
# Neuron / synapse construction and validation


def soma_digest(neuron: Mapping[str, Any]) -> str:
    """Hash of the soma summary (id/title/kind/whitelisted metadata); no body."""
    summary = {
        "id": neuron.get("id"),
        "kind": neuron.get("kind"),
        "title": neuron.get("title"),
        "meta": neuron.get("meta", {}),
    }
    return _sha256_text(_canonical_json(summary))


def make_neuron(
    neuron_id: str,
    *,
    title: str,
    kind: str = "page",
    region: str = "cortex",
    role: str = "interneuron",
    state: str = "active",
    confidence: str = "n/a",
    importance: str = "n/a",
    tags: Sequence[str] = (),
    aliases: Sequence[str] = (),
    meta: Mapping[str, Any] | None = None,
    signals: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a whitelisted neuron. Unknown metadata keys (e.g. body) are dropped."""
    if not isinstance(neuron_id, str) or len(neuron_id) > 300 or not _ID_RE.match(neuron_id):
        raise NeuroError("neuron id must start with 'page:' or 'memory:' and have no spaces-only value")
    _safe_text(neuron_id, "neuron id", max_len=300)
    if kind not in ("page", "memory"):
        raise NeuroError("kind must be 'page' or 'memory'")
    _safe_text(title, "title")
    if region not in REGION_THRESHOLDS:
        raise NeuroError(f"unknown region: {region}")
    if role not in ROLES:
        raise NeuroError(f"invalid role: {role}")
    if state not in NEURON_STATES:
        raise NeuroError(f"invalid state: {state}")
    if confidence not in CONFIDENCE_LEVELS:
        raise NeuroError(f"invalid confidence: {confidence}")
    if importance not in IMPORTANCE_LEVELS:
        raise NeuroError(f"invalid importance: {importance}")
    clean_tags = [_safe_text(tag, "tag", max_len=80) for tag in list(tags)[:20]]
    clean_aliases = [_safe_text(alias, "alias", max_len=80) for alias in list(aliases)[:20]]

    raw_meta = dict(meta or {})
    clean_meta: dict[str, str] = {}
    if "path" in raw_meta and raw_meta["path"] not in (None, ""):
        clean_meta["path"] = validate_relative_path(raw_meta["path"])
    if "content_hash" in raw_meta and raw_meta["content_hash"] not in (None, ""):
        content_hash = str(raw_meta["content_hash"]).lower()
        if not _HASH_RE.match(content_hash):
            raise NeuroError("content_hash must be a 64-character sha256 hex string")
        clean_meta["content_hash"] = content_hash
    if "folder" in raw_meta and raw_meta["folder"] not in (None, ""):
        clean_meta["folder"] = _safe_text(str(raw_meta["folder"]), "folder", max_len=80)
    if "type" in raw_meta and raw_meta["type"] not in (None, ""):
        clean_meta["type"] = _safe_text(str(raw_meta["type"]), "type", max_len=80)

    raw_signals = dict(signals or {})
    imp = _unit(raw_signals.get("imp", SIGNAL_IMPORTANCE[importance]), "signals.imp")
    conf = _unit(raw_signals.get("conf", SIGNAL_CONFIDENCE[confidence]), "signals.conf")
    risk = _unit(raw_signals.get("risk", 0.0), "signals.risk")
    recent = _unit(raw_signals.get("recent", 0.0), "signals.recent")
    clean_signals = {"imp": imp, "conf": conf, "risk": risk, "recent": recent}
    salience = salience_score(imp, conf, risk, recent)

    neuron: dict[str, Any] = {
        "id": neuron_id,
        "kind": kind,
        "title": title,
        "region": region,
        "role": role,
        "state": state,
        "confidence": confidence,
        "importance": importance,
        "signals": clean_signals,
        "salience": salience,
        "threshold": threshold_for(region, salience),
        "x": 0.0,
        "myelin_access": 0.0,
        "tags": clean_tags,
        "aliases": clean_aliases,
        "meta": clean_meta,
    }
    neuron["soma_sha256"] = soma_digest(neuron)
    return neuron


def validate_neuron(neuron: Any) -> None:
    if not isinstance(neuron, Mapping) or set(neuron.keys()) != _NEURON_KEYS:
        raise NeuroError("neuron fields do not match the whitelist")
    if not isinstance(neuron["id"], str) or not _ID_RE.match(neuron["id"]):
        raise NeuroError("invalid neuron id")
    _safe_text(neuron["title"], "title")
    if neuron["kind"] not in ("page", "memory"):
        raise NeuroError("invalid kind")
    if neuron["region"] not in REGION_THRESHOLDS:
        raise NeuroError("invalid region")
    if neuron["role"] not in ROLES or neuron["state"] not in NEURON_STATES:
        raise NeuroError("invalid role or state")
    if neuron["confidence"] not in CONFIDENCE_LEVELS or neuron["importance"] not in IMPORTANCE_LEVELS:
        raise NeuroError("invalid confidence or importance")
    signals = neuron["signals"]
    if not isinstance(signals, Mapping) or set(signals.keys()) != _SIGNAL_KEYS:
        raise NeuroError("invalid signals")
    for key in _SIGNAL_KEYS:
        _unit(signals[key], f"signals.{key}")
    _unit(neuron["salience"], "salience")
    threshold = _unit(neuron["threshold"], "threshold")
    if threshold <= 0.0:
        raise NeuroError("threshold must be greater than zero")
    if not isinstance(neuron["x"], (int, float)) or isinstance(neuron["x"], bool):
        raise NeuroError("x must be numeric")
    _unit(neuron["myelin_access"], "myelin_access")
    if not isinstance(neuron["tags"], list) or not isinstance(neuron["aliases"], list):
        raise NeuroError("tags/aliases must be lists")
    if len(neuron["tags"]) > 20 or len(neuron["aliases"]) > 20:
        raise NeuroError("too many tags or aliases")
    for tag in list(neuron["tags"]) + list(neuron["aliases"]):
        _safe_text(tag, "tag/alias", max_len=80)
    meta = neuron["meta"]
    if not isinstance(meta, Mapping) or not set(meta.keys()).issubset(_META_KEYS):
        raise NeuroError("invalid neuron metadata")
    if "path" in meta:
        validate_relative_path(meta["path"])
    if "content_hash" in meta and not _HASH_RE.match(str(meta["content_hash"]).lower()):
        raise NeuroError("invalid content_hash")
    if "folder" in meta:
        _safe_text(str(meta["folder"]), "folder", max_len=80)
    if "type" in meta:
        _safe_text(str(meta["type"]), "type", max_len=80)
    if neuron["soma_sha256"] != soma_digest(neuron):
        raise NeuroError("soma hash mismatch")


def initial_weight(
    kind: str,
    *,
    confidence: str | None = None,
    importance: str | None = None,
    status: str | None = None,
) -> float:
    if kind not in RELATION_WEIGHTS:
        raise NeuroError(f"unknown relation kind: {kind}")
    if confidence in CONFIDENCE_FACTORS:
        conf_factor = CONFIDENCE_FACTORS[confidence]
    elif confidence in (None, "n/a") and status in STATUS_CONFIDENCE:
        conf_factor = STATUS_CONFIDENCE[status]
    else:
        conf_factor = 1.0
    imp_factor = IMPORTANCE_FACTORS.get(importance, 1.0) if importance else 1.0
    return round(clip(RELATION_WEIGHTS[kind] * conf_factor * imp_factor, -1.0, 1.0), 6)


def make_synapse(
    source: str,
    target: str,
    kind: str,
    *,
    edge_id: str | None = None,
    confidence: str = "high",
    importance: str = "medium",
    status: str | None = None,
    myelin: float = 0.0,
    eligibility: float = 0.0,
    hits: int = 0,
    last_active: str = "1970-01-01",
    evidence: str = "wikilink",
    source_paths: Sequence[str] = (),
) -> dict[str, Any]:
    if kind not in RELATION_WEIGHTS:
        raise NeuroError(f"unknown relation kind: {kind}")
    if not isinstance(source, str) or not _ID_RE.match(source):
        raise NeuroError("invalid synapse source")
    if not isinstance(target, str) or not _ID_RE.match(target):
        raise NeuroError("invalid synapse target")
    identifier = edge_id if edge_id is not None else f"e:{source}|{target}|{kind}"
    _safe_text(identifier, "edge id", max_len=700)
    if evidence not in EVIDENCE_KINDS:
        raise NeuroError(f"invalid evidence kind: {evidence}")
    if isinstance(hits, bool) or not isinstance(hits, int) or hits < 0:
        raise NeuroError("hits must be a non-negative integer")
    _safe_text(last_active, "last_active", max_len=32)
    _parse_iso_date(last_active)
    cleaned_paths = [validate_relative_path(item) for item in list(source_paths)[:20]]
    return {
        "id": identifier,
        "from": source,
        "to": target,
        "kind": kind,
        "nt": RELATION_NT[kind],
        "w": initial_weight(kind, confidence=confidence, importance=importance, status=status),
        "w_base": round(RELATION_WEIGHTS[kind], 6),
        "myelin": _unit(myelin, "myelin"),
        "eligibility": _unit(eligibility, "eligibility"),
        "hits": hits,
        "last_active": last_active,
        "evidence": evidence,
        "source_paths": cleaned_paths,
    }


def validate_synapse(edge: Any) -> None:
    if not isinstance(edge, Mapping) or set(edge.keys()) != _SYNAPSE_KEYS:
        raise NeuroError("synapse fields do not match the whitelist")
    if not isinstance(edge["id"], str) or not edge["id"]:
        raise NeuroError("invalid edge id")
    _safe_text(edge["id"], "edge id", max_len=700)
    if not isinstance(edge["from"], str) or not _ID_RE.match(edge["from"]):
        raise NeuroError("invalid synapse source")
    if not isinstance(edge["to"], str) or not _ID_RE.match(edge["to"]):
        raise NeuroError("invalid synapse target")
    if edge["kind"] not in RELATION_WEIGHTS or edge["nt"] != RELATION_NT[edge["kind"]]:
        raise NeuroError("invalid relation kind or neurotransmitter")
    for key in ("w", "w_base"):
        value = edge[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not -1.0 <= float(value) <= 1.0:
            raise NeuroError(f"{key} must be within [-1, 1]")
    for key in ("myelin", "eligibility"):
        _unit(edge[key], key)
    if isinstance(edge["hits"], bool) or not isinstance(edge["hits"], int) or edge["hits"] < 0:
        raise NeuroError("hits must be a non-negative integer")
    _safe_text(edge["last_active"], "last_active", max_len=32)
    _parse_iso_date(edge["last_active"])
    if edge["evidence"] not in EVIDENCE_KINDS:
        raise NeuroError("invalid evidence kind")
    if not isinstance(edge["source_paths"], list):
        raise NeuroError("source_paths must be a list")
    for path in edge["source_paths"]:
        validate_relative_path(path)


def effective_weight(weight: float, myelin: float, *, alpha: float = ALPHA) -> float:
    w_value = float(weight)
    if not -1.0 <= w_value <= 1.0:
        raise NeuroError("weight must be within [-1, 1]")
    m_value = _unit(myelin, "myelin")
    return clip(w_value * (1.0 + alpha * m_value), -1.0, 1.0)


def normalize_synapses(synapses: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate identical (from,to,kind,nt) edges deterministically, keeping the strongest."""
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    for edge in synapses:
        validate_synapse(edge)
        candidate = copy.deepcopy(dict(edge))
        key = (candidate["from"], candidate["to"], candidate["kind"], candidate["nt"])
        groups.setdefault(key, []).append(candidate)
    result: list[dict[str, Any]] = []
    for group in groups.values():
        group.sort(
            key=lambda item: (
                -abs(float(item["w"])),
                -int(item["hits"]),
                -float(item["myelin"]),
                -float(item["eligibility"]),
                item["id"],
                _canonical_json(item),
            )
        )
        result.append(group[0])
    result.sort(key=lambda item: (item["from"], item["to"], item["kind"], item["id"]))
    return result


def make_graph(neurons: Iterable[Mapping[str, Any]], synapses: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    clean_neurons: dict[str, dict[str, Any]] = {}
    for neuron in neurons:
        validate_neuron(neuron)
        identifier = str(neuron["id"])
        if identifier in clean_neurons:
            raise NeuroError(f"duplicate neuron id: {identifier}")
        clean_neurons[identifier] = copy.deepcopy(dict(neuron))
    clean_synapses = normalize_synapses(synapses)
    for edge in clean_synapses:
        if edge["from"] not in clean_neurons or edge["to"] not in clean_neurons:
            raise NeuroError(f"synapse {edge['id']} references an unknown neuron")
    return {
        "schema_version": SCHEMA_VERSION,
        "neurons": [clean_neurons[key] for key in sorted(clean_neurons)],
        "synapses": clean_synapses,
    }


def _graph_parts(graph: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(graph, Mapping):
        raise NeuroError("graph must be a mapping")
    raw_neurons = graph.get("neurons")
    raw_synapses = graph.get("synapses", graph.get("edges"))
    if raw_neurons is None or raw_synapses is None:
        raise NeuroError("graph requires neurons and synapses")
    neurons = [dict(item) for item in (raw_neurons.values() if isinstance(raw_neurons, Mapping) else raw_neurons)]
    synapses = [dict(item) for item in (raw_synapses.values() if isinstance(raw_synapses, Mapping) else raw_synapses)]
    for neuron in neurons:
        validate_neuron(neuron)
    by_id: dict[str, dict[str, Any]] = {}
    for neuron in neurons:
        if neuron["id"] in by_id:
            raise NeuroError(f"duplicate neuron id: {neuron['id']}")
        by_id[neuron["id"]] = neuron
    normalized = normalize_synapses(synapses)
    for edge in normalized:
        if edge["from"] not in by_id or edge["to"] not in by_id:
            raise NeuroError(f"synapse {edge['id']} references an unknown neuron")
    return [by_id[key] for key in sorted(by_id)], normalized


# ---------------------------------------------------------------------------
# Sparse activation (strictly read-only)


def _node_gate(neuron: Mapping[str, Any], include_history: bool) -> int:
    if neuron["state"] == "quarantined":
        return 0
    if neuron["state"] in HISTORY_STATES and not include_history:
        return 0
    return 1


def _sigmoid(value: float) -> float:
    if value >= 60:
        return 1.0
    if value <= -60:
        return 0.0
    return 1.0 / (1.0 + math.exp(-value))


def activate(
    graph: Mapping[str, Any],
    query: str,
    *,
    include_history: bool = False,
    top_k: Mapping[str, int] | None = None,
    max_fired: int = GLOBAL_MAX_FIRED,
    max_hops: int = MAX_HOPS,
    max_expanded_edges: int = MAX_EXPANDED_EDGES,
    seed_k: int = SEED_K,
) -> dict[str, Any]:
    """Sparse all-or-none activation. Never writes files or mutates the input graph."""
    started = time.perf_counter()
    terms = query_terms(query)
    max_fired = _positive_int(max_fired, "max_fired")
    max_hops = _positive_int(max_hops, "max_hops")
    max_expanded_edges = _positive_int(max_expanded_edges, "max_expanded_edges")
    seed_k = _positive_int(seed_k, "seed_k")
    neuron_list, synapses = _graph_parts(graph)
    neurons = {neuron["id"]: neuron for neuron in neuron_list}

    k_map = dict(REGION_TOP_K)
    if top_k:
        for region, value in top_k.items():
            if region not in REGION_TOP_K:
                raise NeuroError(f"unknown top_k region: {region}")
            k_map[region] = _positive_int(value, "top_k")

    bias = {identifier: query_bias(neuron, query, terms) for identifier, neuron in neurons.items()}
    gains = {identifier: clip(0.8 + 0.6 * value, 0.8, 1.4) for identifier, value in bias.items()}
    seeds = sorted(
        (
            identifier
            for identifier, neuron in neurons.items()
            if bias[identifier] > SEED_BIAS and _node_gate(neuron, include_history)
        ),
        key=lambda identifier: (-bias[identifier], -neurons[identifier]["salience"], identifier),
    )[:seed_k]
    seed_set = set(seeds)

    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "query": query,
        "initial_active": sorted(seed_set),
        "fired": [],
        "explanation": {},
        "activation_steps": [],
        "conflict_candidates": [],
        "expanded_edges": 0,
        "num_hops": 0,
        "truncated": False,
        "degraded": False,
        "budgets": {"max_fired": max_fired, "max_hops": max_hops, "max_expanded_edges": max_expanded_edges},
    }
    if not seeds:
        result["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
        return result

    edges_by_src: dict[str, list[dict[str, Any]]] = {}
    for edge in synapses:
        edges_by_src.setdefault(edge["from"], []).append(edge)
    active_prev = set(seed_set)
    fired: set[str] = set()
    first_step: dict[str, int] = {}
    paths: dict[str, list[str]] = {identifier: [identifier] for identifier in seed_set}
    explanations: dict[str, dict[str, Any]] = {}
    conflicts: dict[str, dict[str, Any]] = {}
    expanded = 0
    truncated = False

    for step in range(1, max_hops + 1):
        included: list[dict[str, Any]] = []
        # normalize_synapses() sorts by (from, to, kind, id), so iterating sources in
        # sorted order and then each source's stable edge list preserves the old order.
        for source in sorted(active_prev):
            for edge in edges_by_src.get(source, ()):
                if expanded >= max_expanded_edges:
                    truncated = True
                    break
                expanded += 1
                included.append(edge)
            if expanded >= max_expanded_edges:
                break

        incoming_sum: dict[str, float] = {}
        incoming_terms: dict[str, list[tuple[dict[str, Any], float]]] = {}
        for edge in included:
            w_eff = effective_weight(float(edge["w"]), float(edge["myelin"]))
            incoming_sum[edge["to"]] = incoming_sum.get(edge["to"], 0.0) + w_eff
            incoming_terms.setdefault(edge["to"], []).append((edge, w_eff))
            if edge["kind"] in ("contradicts", "supersedes"):
                conflicts[edge["id"]] = {
                    "edge": edge["id"],
                    "from": edge["from"],
                    "to": edge["to"],
                    "kind": edge["kind"],
                    "action": "review_conflict",
                }

        candidates: dict[str, list[dict[str, Any]]] = {}
        for identifier, neuron in neurons.items():
            gate = _node_gate(neuron, include_history)
            if not gate:
                continue
            current = bias[identifier] + gains[identifier] * incoming_sum.get(identifier, 0.0) * gate
            threshold = float(neuron["threshold"])
            if current >= threshold:
                probability = _sigmoid((current - threshold) / 0.08)
                candidates.setdefault(neuron["region"], []).append(
                    {
                        "id": identifier,
                        "region": neuron["region"],
                        "current": current,
                        "threshold": threshold,
                        "probability": probability,
                    }
                )

        kept: list[dict[str, Any]] = []
        for region, items in candidates.items():
            items.sort(key=lambda item: (-item["probability"], -item["current"], item["id"]))
            kept.extend(items[: k_map[region]])
        kept.sort(key=lambda item: (-item["probability"], -item["current"], item["id"]))

        selected: set[str] = set()
        newly_fired: list[str] = []
        for item in kept:
            identifier = item["id"]
            if identifier in fired:
                selected.add(identifier)
            elif len(fired) < max_fired:
                fired.add(identifier)
                selected.add(identifier)
                newly_fired.append(identifier)
                first_step[identifier] = step

        if not selected:
            break

        for identifier in newly_fired:
            positive_terms = [
                (edge, w_eff) for edge, w_eff in incoming_terms.get(identifier, []) if w_eff > 0
            ]
            if positive_terms:
                predecessor = max(positive_terms, key=lambda pair: (pair[1], pair[0]["id"]))[0]["from"]
                base_path = paths.get(predecessor, [predecessor])
                paths[identifier] = [identifier] if identifier in base_path else base_path + [identifier]
            else:
                paths[identifier] = [identifier]

        for identifier in selected:
            neuron = neurons[identifier]
            terms_list = incoming_terms.get(identifier, [])
            top_inputs = sorted(terms_list, key=lambda pair: (-abs(pair[1]), pair[0]["id"]))[:5]
            gate = _node_gate(neuron, include_history)
            explanations[identifier] = {
                "id": identifier,
                "region": neuron["region"],
                "bias": bias[identifier],
                "gain": gains[identifier],
                "threshold": float(neuron["threshold"]),
                "current": bias[identifier] + gains[identifier] * incoming_sum.get(identifier, 0.0) * gate,
                "probability": _sigmoid(
                    (bias[identifier] + gains[identifier] * incoming_sum.get(identifier, 0.0) * gate
                     - float(neuron["threshold"])) / 0.08
                ),
                "first_step": first_step.get(identifier, step),
                "path": paths.get(identifier, [identifier]),
                "inputs": [
                    {
                        "edge": edge["id"],
                        "from": edge["from"],
                        "nt": edge["nt"],
                        "w": edge["w"],
                        "w_eff": w_eff,
                        "contribution": gains[identifier] * w_eff * gate,
                    }
                    for edge, w_eff in top_inputs
                ],
            }

        result["activation_steps"].append(
            {"step": step, "active": sorted(selected), "explored_edges": len(included)}
        )
        active_prev = selected
        if not newly_fired:
            break

    result["fired"] = sorted(fired)
    result["explanation"] = {identifier: explanations[identifier] for identifier in sorted(explanations)}
    result["conflict_candidates"] = [conflicts[key] for key in sorted(conflicts)]
    result["expanded_edges"] = expanded
    result["num_hops"] = len(result["activation_steps"])
    result["truncated"] = truncated
    result["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return result


# ---------------------------------------------------------------------------
# Plasticity (explicit feedback only; pure functions)


def update_eligibility(previous: float, pre_active: bool, post_active: bool, *, rho: float = RHO) -> float:
    return min(1.0, rho * _unit(previous, "eligibility") + (1.0 if pre_active and post_active else 0.0))


def _edge_sign(weight: float, polarity: float) -> float:
    if weight > 0:
        return 1.0
    if weight < 0:
        return -1.0
    return 1.0 if polarity >= 0 else -1.0


def apply_ltp(
    weight: float,
    eligibility: float,
    reward: float,
    *,
    polarity: float = 1.0,
    eta: float = ETA_LTP,
    delta: float = DELTA,
) -> float:
    w_value = clip(weight, -1.0, 1.0)
    e_value = _unit(eligibility, "eligibility")
    r_value = _unit(reward, "reward")
    if r_value == 0.0 or e_value == 0.0:
        return w_value
    change = eta * e_value * (1.0 + delta * r_value) * (1.0 - abs(w_value)) * _edge_sign(w_value, polarity)
    return clip(w_value + change, -1.0, 1.0)


def apply_ltd(
    weight: float,
    eligibility: float,
    reward: float,
    *,
    polarity: float = 1.0,
    eta: float = ETA_LTP,
) -> float:
    """Explicit negative feedback shrinks magnitude; it never flips or deletes the edge."""
    w_value = clip(weight, -1.0, 1.0)
    e_value = _unit(eligibility, "eligibility")
    r_value = _unit(reward, "reward")
    if w_value == 0.0:
        return 0.0
    if r_value == 0.0 or e_value == 0.0:
        return w_value
    sign = 1.0 if w_value > 0 else -1.0
    delta = eta * e_value * r_value * (1.0 - abs(w_value))
    return clip(sign * max(0.0, abs(w_value) - delta), -1.0, 1.0)


def decay_weight(weight: float, w_base: float, days: float, tau_days: float = TAU_BASE_DAYS) -> float:
    if days < 0 or tau_days <= 0:
        raise NeuroError("days must be >= 0 and tau_days > 0")
    w_value = clip(weight, -1.0, 1.0)
    base = clip(w_base, -1.0, 1.0)
    return clip(base + (w_value - base) * math.exp(-float(days) / float(tau_days)), -1.0, 1.0)


def decay_synapses(
    synapses: Iterable[Mapping[str, Any]],
    *,
    days_elapsed: float,
    tau_base_days: float = TAU_BASE_DAYS,
    salience: float = 0.0,
    idle_days: Mapping[str, float] | None = None,
) -> list[dict[str, Any]]:
    if days_elapsed < 0:
        raise NeuroError("days_elapsed must be >= 0")
    tau = tau_for(salience, tau_base_days=tau_base_days)
    result: list[dict[str, Any]] = []
    for edge in normalize_synapses(synapses):
        days = float(idle_days.get(edge["id"], days_elapsed)) if idle_days else float(days_elapsed)
        if days < 0:
            raise NeuroError("idle days must be >= 0")
        updated = copy.deepcopy(edge)
        updated["w"] = decay_weight(float(edge["w"]), float(edge["w_base"]), days, tau)
        result.append(updated)
    return result


def update_myelin(edge: Mapping[str, Any], *, increment: float = MU) -> dict[str, Any]:
    validate_synapse(edge)
    if increment < 0:
        raise NeuroError("myelin increment must be >= 0")
    updated = copy.deepcopy(dict(edge))
    updated["myelin"] = clip(float(updated["myelin"]) + float(increment), 0.0, 1.0)
    return updated


# ---------------------------------------------------------------------------
# Consolidation and glia proposals (read-only, never destructive)


def consolidation_score(
    supporting_sessions: Iterable[str],
    importance: str,
    confidence: str,
    days_since_last_hit: float,
) -> float:
    if importance not in IMPORTANCE_LEVELS or confidence not in CONFIDENCE_LEVELS:
        raise NeuroError("invalid importance or confidence")
    if days_since_last_hit < 0:
        raise NeuroError("days_since_last_hit must be >= 0")
    sessions = {str(item) for item in supporting_sessions if str(item)}
    i_imp = SIGNAL_IMPORTANCE[importance]
    i_conf = SIGNAL_CONFIDENCE[confidence]
    i_recent = math.exp(-float(days_since_last_hit) / 90.0)
    return round(
        0.40 * min(1.0, len(sessions) / 3.0) + 0.25 * i_imp + 0.20 * i_conf + 0.15 * i_recent,
        6,
    )


def consolidation_eligible(
    score: float, support_count: int, importance: str, confidence: str
) -> bool:
    if support_count < 0:
        raise NeuroError("support_count must be >= 0")
    return score >= CONSOLIDATION_THRESHOLD and (
        support_count >= 2 or (importance == "high" and confidence == "high")
    )


def consolidation_candidates(memories: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Return proposals only.  No memory/page file is opened or written."""
    proposals: list[dict[str, Any]] = []
    for item in memories:
        identifier = item.get("id")
        if not isinstance(identifier, str) or not _ID_RE.match(identifier):
            raise NeuroError("invalid memory id")
        importance = item.get("importance", "n/a")
        confidence = item.get("confidence", "n/a")
        sessions = list(item.get("supporting_sessions", ()))
        unique_sessions = {str(session) for session in sessions if str(session)}
        days = float(item.get("days_since_last_hit", 0.0))
        score = consolidation_score(unique_sessions, importance, confidence, days)
        if consolidation_eligible(score, len(unique_sessions), importance, confidence):
            proposals.append(
                {
                    "id": identifier,
                    "action": "propose_consolidation",
                    "score": score,
                    "support_sessions": len(unique_sessions),
                    "reason": "threshold_met",
                    "apply": False,
                }
            )
    proposals.sort(key=lambda proposal: (-proposal["score"], proposal["id"]))
    return proposals


def _parse_iso_date(value: str, field: str = "last_active") -> date:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as exc:
        raise NeuroError(f"{field} must start with an ISO date") from exc


def microglia_candidates(
    graph: Mapping[str, Any],
    *,
    idle_days: Mapping[str, float] | None = None,
    now: str | date | None = None,
) -> dict[str, Any]:
    """Return review/prune candidates.  Nothing is mutated or deleted."""
    neuron_list, synapses = _graph_parts(graph)
    today = _parse_iso_date(now) if isinstance(now, str) else (now if isinstance(now, date) else date.today())
    candidates: list[dict[str, Any]] = []
    degree = {neuron["id"]: 0 for neuron in neuron_list}
    for edge in synapses:
        degree[edge["from"]] += 1
        degree[edge["to"]] += 1
        w_eff = effective_weight(float(edge["w"]), float(edge["myelin"]))
        days = float(idle_days.get(edge["id"])) if idle_days and edge["id"] in idle_days else max(
            0, (today - _parse_iso_date(edge["last_active"])).days
        )
        if abs(w_eff) < PRUNE_WEIGHT and days > PRUNE_IDLE_DAYS:
            candidates.append(
                {"action": "prune_candidate", "target": edge["id"], "w_eff": w_eff, "idle_days": days}
            )
        if edge["kind"] in ("contradicts", "supersedes"):
            candidates.append({"action": "review_conflict", "target": edge["id"]})
    for identifier, count in degree.items():
        if count == 0:
            candidates.append({"action": "review_isolate", "target": identifier})

    by_hash: dict[str, list[str]] = {}
    for neuron in neuron_list:
        content_hash = neuron["meta"].get("content_hash")
        if content_hash:
            by_hash.setdefault(content_hash, []).append(neuron["id"])
    for content_hash, members in sorted(by_hash.items()):
        if len(members) > 1:
            candidates.append(
                {"action": "review_duplicate", "targets": sorted(members), "content_hash": content_hash}
            )
    candidates.sort(key=lambda item: (item["action"], str(item["target"] if "target" in item else item["targets"])))
    return {"proposal_only": True, "deleted": [], "candidates": candidates}


def astrocyte_maintain(
    graph: Mapping[str, Any], *, writer: Callable[[dict[str, Any]], Any] | None = None
) -> dict[str, Any]:
    """Deterministic validation/index build; optionally hand the complete index to writer."""
    neuron_list, synapses = _graph_parts(graph)
    by_region: dict[str, list[str]] = {}
    out_edges: dict[str, list[str]] = {}
    in_edges: dict[str, list[str]] = {}
    for neuron in neuron_list:
        by_region.setdefault(neuron["region"], []).append(neuron["id"])
        out_edges[neuron["id"]] = []
        in_edges[neuron["id"]] = []
    for edge in synapses:
        out_edges[edge["from"]].append(edge["id"])
        in_edges[edge["to"]].append(edge["id"])
    index = {
        "neuron_ids": sorted(neuron["id"] for neuron in neuron_list),
        "synapse_ids": sorted(edge["id"] for edge in synapses),
        "by_region": {key: sorted(value) for key, value in by_region.items()},
        "out_edges": {key: sorted(value) for key, value in out_edges.items()},
        "in_edges": {key: sorted(value) for key, value in in_edges.items()},
    }
    written = False
    if writer is not None:
        writer(index)
        written = True
    return {"index": index, "written": written, "proposal_only": False}


# ---------------------------------------------------------------------------
# Cache validity, circuit breaker and fallback


def cache_payload_hash(payload: Any) -> str:
    _assert_no_body_payload(payload)
    return _sha256_text(_canonical_json(payload))


def build_cache_entry(
    payload: Any,
    source_hashes: Mapping[str, str],
    *,
    ttl_seconds: float = 30.0,
    created_at: float | None = None,
) -> dict[str, Any]:
    if ttl_seconds <= 0:
        raise NeuroError("ttl_seconds must be positive")
    hashes = {str(key): str(value) for key, value in source_hashes.items()}
    return {
        "cache_hash": cache_payload_hash(payload),
        "source_hashes": hashes,
        "ttl_seconds": float(ttl_seconds),
        "created_at": float(time.time() if created_at is None else created_at),
        "payload": copy.deepcopy(payload),
    }


def cache_is_valid(
    entry: Mapping[str, Any],
    source_hashes: Mapping[str, str],
    *,
    now: float | None = None,
) -> bool:
    try:
        if not isinstance(entry, Mapping):
            return False
        payload = entry["payload"]
        expected_hash = entry["cache_hash"]
        ttl = float(entry["ttl_seconds"])
        created_at = float(entry["created_at"])
        stored_sources = {str(key): str(value) for key, value in dict(entry["source_hashes"]).items()}
    except (KeyError, TypeError, ValueError):
        return False
    if ttl <= 0:
        return False
    current = float(time.time() if now is None else now)
    age = current - created_at
    if age < 0 or age > ttl:
        return False
    if stored_sources != {str(key): str(value) for key, value in source_hashes.items()}:
        return False
    try:
        return expected_hash == cache_payload_hash(payload)
    except NeuroError:
        return False


def get_valid_cache(
    entry: Mapping[str, Any],
    source_hashes: Mapping[str, str],
    *,
    now: float | None = None,
) -> Any | None:
    if not cache_is_valid(entry, source_hashes, now=now):
        return None
    return copy.deepcopy(entry["payload"])


class CircuitBreaker:
    """Per-region sliding-window breaker: errors >= 3 or 2 consecutive timeouts opens for 300s."""

    def __init__(
        self,
        *,
        window_size: int = 10,
        error_threshold: int = 3,
        timeout_streak_threshold: int = 2,
        cooldown_seconds: float = 300.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.window_size = _positive_int(window_size, "window_size")
        self.error_threshold = _positive_int(error_threshold, "error_threshold")
        self.timeout_streak_threshold = _positive_int(timeout_streak_threshold, "timeout_streak_threshold")
        if cooldown_seconds <= 0:
            raise NeuroError("cooldown_seconds must be positive")
        self.cooldown_seconds = float(cooldown_seconds)
        self.clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._regions: dict[str, dict[str, Any]] = {}

    def _state(self, region: str) -> dict[str, Any]:
        if not isinstance(region, str) or not region:
            raise NeuroError("region must be a non-empty string")
        if region not in self._regions:
            self._regions[region] = {
                "status": "closed",
                "open_until": 0.0,
                "outcomes": deque(maxlen=self.window_size),
                "probe_in_flight": False,
            }
        return self._regions[region]

    def allow(self, region: str = "default", *, now: float | None = None) -> bool:
        current = float(self.clock() if now is None else now)
        with self._lock:
            state = self._state(region)
            if state["status"] == "open":
                if current < state["open_until"]:
                    return False
                state["status"] = "half_open"
                state["probe_in_flight"] = False
            if state["status"] == "half_open":
                if state["probe_in_flight"]:
                    return False
                state["probe_in_flight"] = True
                return True
            return True

    def record(
        self, region: str = "default", *, ok: bool, timed_out: bool = False, now: float | None = None
    ) -> None:
        current = float(self.clock() if now is None else now)
        with self._lock:
            state = self._state(region)
            if state["status"] == "half_open":
                state["probe_in_flight"] = False
                if ok:
                    state["status"] = "closed"
                    state["open_until"] = 0.0
                    state["outcomes"].clear()
                else:
                    state["status"] = "open"
                    state["open_until"] = current + self.cooldown_seconds
                return
            if state["status"] == "open":
                return
            state["outcomes"].append({"error": (not ok) or bool(timed_out), "timeout": bool(timed_out)})
            errors = sum(1 for item in state["outcomes"] if item["error"])
            streak = 0
            for item in reversed(state["outcomes"]):
                if not item["timeout"]:
                    break
                streak += 1
            if errors >= self.error_threshold or streak >= self.timeout_streak_threshold:
                state["status"] = "open"
                state["open_until"] = current + self.cooldown_seconds
                state["probe_in_flight"] = False

    def status(self, region: str = "default") -> str:
        with self._lock:
            return self._state(region)["status"]

    def snapshot(self) -> dict[str, str]:
        with self._lock:
            return {region: state["status"] for region, state in sorted(self._regions.items())}


def _fallback_value(fallback: Any) -> Any:
    return fallback() if callable(fallback) else fallback


def run_with_fallback(
    action: Callable[[], Any],
    *,
    fallback: Any = None,
    breaker: CircuitBreaker | None = None,
    region: str = "default",
    now: float | None = None,
) -> Any:
    if breaker is not None and not breaker.allow(region, now=now):
        return {
            "ok": False,
            "degraded": True,
            "reason": "circuit_open",
            "region": region,
            "fallback": _fallback_value(fallback),
        }
    try:
        result = action()
    except Exception as exc:  # fall back explicitly; the caller sees degraded + reason
        if breaker is not None:
            breaker.record(region, ok=False, timed_out=isinstance(exc, TimeoutError), now=now)
        return {
            "ok": False,
            "degraded": True,
            "reason": type(exc).__name__,
            "region": region,
            "fallback": _fallback_value(fallback),
        }
    if breaker is not None:
        breaker.record(region, ok=True, now=now)
    return result


def activate_with_fallback(
    graph: Mapping[str, Any],
    query: str,
    *,
    fallback: Any = None,
    breaker: CircuitBreaker | None = None,
    region: str = "default",
    **kwargs: Any,
) -> Any:
    return run_with_fallback(
        lambda: activate(graph, query, **kwargs),
        fallback=fallback,
        breaker=breaker,
        region=region,
    )


def neuro_enabled(config: Mapping[str, Any] | None) -> bool:
    if not isinstance(config, Mapping):
        return False
    neuro = config.get("neuro")
    return isinstance(neuro, Mapping) and neuro.get("enabled") is True


def run_if_enabled(config: Mapping[str, Any] | None, action: Callable[[], Any], *, fallback: Any = None) -> Any:
    if neuro_enabled(config):
        return action()
    return {
        "enabled": False,
        "skipped": True,
        "degraded": False,
        "reason": "kill_switch",
        "fallback": _fallback_value(fallback),
    }


# ---------------------------------------------------------------------------
# State, feedback, event ledger (only writers below <data_dir>/neuro)


_STATE_FIELD_ORDER = ("schema_version", "neurons", "synapses", "applied_events", "revision")


def state_from_graph(graph: Mapping[str, Any]) -> dict[str, Any]:
    neuron_list, synapses = _graph_parts(graph)
    return {
        "schema_version": SCHEMA_VERSION,
        "neurons": {neuron["id"]: copy.deepcopy(neuron) for neuron in neuron_list},
        "synapses": {edge["id"]: copy.deepcopy(edge) for edge in synapses},
        "applied_events": [],
        "revision": 0,
    }


def state_to_graph(state: Mapping[str, Any]) -> dict[str, Any]:
    validate_state(state)
    return make_graph(list(state["neurons"].values()), list(state["synapses"].values()))


def validate_state(state: Any) -> None:
    if not isinstance(state, Mapping) or set(state.keys()) != _STATE_KEYS:
        raise NeuroStateError("state fields do not match the whitelist")
    if state["schema_version"] != SCHEMA_VERSION:
        raise NeuroStateError("unsupported state schema")
    if not isinstance(state["neurons"], Mapping) or not isinstance(state["synapses"], Mapping):
        raise NeuroStateError("state neurons/synapses must be mappings")
    for key, neuron in state["neurons"].items():
        validate_neuron(neuron)
        if key != neuron["id"]:
            raise NeuroStateError("neuron key/id mismatch")
    for key, edge in state["synapses"].items():
        validate_synapse(edge)
        if key != edge["id"]:
            raise NeuroStateError("synapse key/id mismatch")
        if edge["from"] not in state["neurons"] or edge["to"] not in state["neurons"]:
            raise NeuroStateError("synapse references an unknown neuron")
    applied = state["applied_events"]
    if not isinstance(applied, list) or any(not isinstance(item, str) for item in applied):
        raise NeuroStateError("applied_events must be a list of strings")
    if len(set(applied)) != len(applied):
        raise NeuroStateError("applied_events contains duplicates")
    if isinstance(state["revision"], bool) or not isinstance(state["revision"], int) or state["revision"] < 0:
        raise NeuroStateError("revision must be a non-negative integer")


def normalize_event(event: Mapping[str, Any], *, now: float | None = None) -> dict[str, Any]:
    if not isinstance(event, Mapping):
        raise NeuroError("event must be a mapping")
    unknown = set(event.keys()) - _EVENT_KEYS
    if unknown:
        raise NeuroError(f"event contains unknown fields: {sorted(unknown)}")
    normalized = dict(event)
    if "ts" not in normalized:
        stamp = datetime.fromtimestamp(time.time() if now is None else now, tz=timezone.utc)
        normalized["ts"] = stamp.isoformat()
    normalized.setdefault("schema_version", SCHEMA_VERSION)
    normalized.setdefault("session", "")
    normalized.setdefault("detail", "")
    return normalized


def validate_event(event: Any) -> None:
    if not isinstance(event, Mapping) or set(event.keys()) != _EVENT_KEYS:
        raise NeuroError("event fields do not match the whitelist")
    if not isinstance(event["event_id"], str) or not _EVENT_ID_RE.match(event["event_id"]):
        raise NeuroError("invalid event_id")
    _safe_text(event["ts"], "timestamp", max_len=40)
    _parse_iso_date(event["ts"], "timestamp")
    if event["actor"] not in EVENT_ACTORS:
        raise NeuroError("invalid actor")
    if event["action"] not in EVENT_ACTIONS:
        raise NeuroError("only explicit reinforce/inhibit events may be persisted in 2A")
    targets = event["targets"]
    if not isinstance(targets, list) or not targets or len(targets) > 50:
        raise NeuroError("targets must contain 1-50 edge ids")
    if any(not isinstance(target, str) or not target for target in targets):
        raise NeuroError("targets must be edge ids")
    if len(set(targets)) != len(targets):
        raise NeuroError("targets must be unique")
    _unit(event["reward"], "reward")
    _safe_text(event["session"], "session", max_len=120, allow_empty=True)
    _safe_text(event["detail"], "detail", max_len=160, allow_empty=True)
    if event["schema_version"] != SCHEMA_VERSION:
        raise NeuroError("unsupported event schema_version")


def apply_feedback(
    state: Mapping[str, Any],
    event: Mapping[str, Any],
    *,
    eligibility: Mapping[str, float] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Pure LTP/LTD application.  Persistence is handled separately by NeuroStore."""
    validate_state(state)
    normalized = normalize_event(event, now=now)
    validate_event(normalized)
    if eligibility is not None:
        for key, value in eligibility.items():
            _unit(value, f"eligibility[{key}]")
    new_state = copy.deepcopy(dict(state))
    event_id = normalized["event_id"]
    if event_id in new_state["applied_events"]:
        return {"state": new_state, "event_id": event_id, "changed": [], "duplicate": True}

    changed: list[dict[str, Any]] = []
    reward = float(normalized["reward"])
    for target in normalized["targets"]:
        edge = new_state["synapses"].get(target)
        if edge is None:
            raise NeuroError(f"unknown target edge: {target}")
        trace = 1.0 if eligibility is None else float(eligibility.get(target, 1.0))
        old_weight = float(edge["w"])
        polarity = 1.0 if edge["nt"] == "glutamate" else -1.0
        if reward > 0 and trace > 0:
            if normalized["action"] == "reinforce":
                new_weight = apply_ltp(old_weight, trace, reward, polarity=polarity)
            else:
                new_weight = apply_ltd(old_weight, trace, reward, polarity=polarity)
            if new_weight != old_weight:
                changed.append({"edge": target, "old": old_weight, "new": new_weight})
            edge["w"] = new_weight
            edge["eligibility"] = clip(max(float(edge["eligibility"]), trace), 0.0, 1.0)
            edge["last_active"] = str(normalized["ts"])[:10]
    new_state["applied_events"].append(event_id)
    new_state["revision"] = int(new_state["revision"]) + 1
    return {"state": new_state, "event_id": event_id, "changed": changed, "duplicate": False}


def atomic_write_json(path: str | os.PathLike[str], data: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", delete=False, dir=str(target.parent),
            prefix=f".{target.name}.", suffix=".tmp",
        ) as handle:
            tmp_name = handle.name
            json.dump(data, handle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
        tmp_name = None
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass


class NeuroStore:
    """Event-ledger + atomic state store confined to ``<data_dir>/neuro``."""

    def __init__(self, data_dir: str | os.PathLike[str], *, lock_timeout: float = 5.0) -> None:
        self.data_dir = Path(data_dir)
        self.neuro_dir = self.data_dir / "neuro"
        self.state_path = self.neuro_dir / "state.json"
        self.backup_path = self.neuro_dir / "state.bak.json"
        self.events_path = self.neuro_dir / "events.jsonl"
        self.lock_path = self.neuro_dir / ".neuro.lock"
        self.lock_timeout = float(lock_timeout)
        self._thread_lock = threading.RLock()

    @contextmanager
    def _lock(self) -> Iterable[None]:
        with self._thread_lock:
            self.neuro_dir.mkdir(parents=True, exist_ok=True)
            deadline = time.monotonic() + self.lock_timeout
            fd: int | None = None
            while fd is None:
                try:
                    fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                except FileExistsError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("timed out waiting for neuro state lock")
                    time.sleep(0.01)
            try:
                os.write(fd, f"{os.getpid()}:{threading.get_ident()}".encode("ascii"))
                yield
            finally:
                try:
                    os.close(fd)
                finally:
                    try:
                        self.lock_path.unlink()
                    except FileNotFoundError:
                        pass

    def load_state(
        self, *, baseline: Mapping[str, Any] | None = None, with_status: bool = False
    ) -> Any:
        recovered = False
        reason = ""
        loaded: Mapping[str, Any] | None = None
        if self.state_path.exists():
            try:
                loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
                validate_state(loaded)
            except (OSError, ValueError, NeuroError, TypeError):
                loaded = None
                recovered = True
                reason = "state_corrupt"
        else:
            recovered = True
            reason = "state_missing"
        if loaded is None:
            if baseline is None:
                raise NeuroStateError("neuro state is missing or corrupt and no baseline was supplied")
            validate_state(baseline)
            loaded = copy.deepcopy(dict(baseline))
        state = copy.deepcopy(dict(loaded))
        if with_status:
            return state, {"recovered": recovered, "reason": reason, "degraded": recovered}
        return state

    def save_state(self, state: Mapping[str, Any]) -> None:
        validate_state(state)
        atomic_write_json(self.state_path, state)

    def read_events(self) -> list[dict[str, Any]]:
        if not self.events_path.exists():
            return []
        events: list[dict[str, Any]] = []
        try:
            lines = self.events_path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise NeuroStateError("cannot read event ledger") from exc
        for line in lines:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                validate_event(event)
            except (ValueError, NeuroError) as exc:
                raise NeuroStateError("event ledger contains an invalid record") from exc
            events.append(event)
        return events

    def _append_event(self, event: Mapping[str, Any]) -> None:
        line = json.dumps(dict(event), ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        with open(self.events_path, "a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())

    def _ledger_ids(self) -> set[str]:
        return {str(event["event_id"]) for event in self.read_events()}

    def feedback(
        self,
        event: Mapping[str, Any],
        *,
        eligibility: Mapping[str, float] | None = None,
        baseline: Mapping[str, Any] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        normalized = normalize_event(event, now=now)
        validate_event(normalized)
        event_id = str(normalized["event_id"])
        with self._lock():
            current, status = self.load_state(baseline=baseline, with_status=True)
            if event_id in current["applied_events"]:
                return {
                    "ok": True, "duplicate": True, "event_id": event_id,
                    "state": current, "changed": [], "status": status,
                }
            receipt = apply_feedback(current, normalized, eligibility=eligibility)
            new_state = receipt["state"]
            atomic_write_json(self.backup_path, current)
            ledger_ids = self._ledger_ids()
            appended = False
            old_size = self.events_path.stat().st_size if self.events_path.exists() else 0
            try:
                if event_id not in ledger_ids:
                    self._append_event(normalized)
                    appended = True
                self.save_state(new_state)
            except Exception:
                if appended and self.events_path.exists():
                    with open(self.events_path, "r+b") as handle:
                        handle.truncate(old_size)
                raise
            return {
                "ok": True, "duplicate": False, "event_id": event_id,
                "state": new_state, "changed": receipt["changed"], "status": status,
            }

    def rollback_last(self) -> dict[str, Any]:
        with self._lock():
            if not self.backup_path.exists():
                return {"ok": False, "reason": "no_backup"}
            try:
                restored = json.loads(self.backup_path.read_text(encoding="utf-8"))
                validate_state(restored)
            except (OSError, ValueError, NeuroError, TypeError):
                return {"ok": False, "reason": "backup_corrupt"}
            self.save_state(restored)
            return {"ok": True, "state": restored}
