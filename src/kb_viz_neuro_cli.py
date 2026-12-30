"""Read-only neuro bridge and explicit-feedback CLI for dsh-kb-viz (stage 2B).

Connects the reviewed pure engine (``kb_viz_neuro.py``) with the metadata-only
knowledge-base analyzer (``kb_viz_data.py``) and optional read-only memory
metadata (JSON/JSONL files under ``memory_root``).

Safety contract
---------------
* Read-only actions (``status``, ``graph``, ``activate``, ``candidates``) never
  open files for writing, never create directories, and never invoke
  ``kb_viz_memory.py`` (avoiding audit side effects).
* Mutating actions (``feedback``, ``rollback``) only touch
  ``<data_dir>/neuro/`` via ``NeuroStore`` (atomic state write + idempotent
  event ledger + single-step backup).
* No note bodies, full prose, private business records or credentials are ever
  emitted or persisted.
* Pure Python standard library; no daemon, no network calls.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    from . import kb_viz_data, kb_viz_neuro as neuro
except ImportError:  # flat layout used by the installed plugin
    import kb_viz_data
    import kb_viz_neuro as neuro

ACTIONS = ("status", "graph", "activate", "candidates", "feedback", "rollback")
READ_ACTIONS = frozenset({"status", "graph", "activate", "candidates"})
INTERNAL_MAX_NODES = 2000
INTERNAL_MAX_EDGES = 10000
RISK_TAGS = frozenset({"状态/待核实", "P0", "P1", "风险", "冲突", "待核实"})
HISTORY_TAGS = {
    "superseded": "superseded",
    "revoked": "revoked",
    "archived": "archived",
    "stale": "stale",
}


def _default_data_dir() -> str:
    return str(Path.home() / ".dsh" / "kb-viz-evolution")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_title(raw: Any, fallback: str) -> str:
    text = str(raw or "").replace("\r", " ").replace("\n", " ").replace("\t", " ").strip()
    text = "".join(ch for ch in text if ord(ch) >= 32)[:140].strip()
    if not text:
        return fallback[:140]
    try:
        return neuro._safe_text(text, "title", max_len=160)
    except neuro.NeuroError:
        return fallback[:140]


def _clean_tags(raw_tags: Any) -> list[str]:
    if not isinstance(raw_tags, Sequence) or isinstance(raw_tags, (str, bytes)):
        return []
    out: list[str] = []
    for item in raw_tags:
        text = "".join(ch for ch in str(item or "").strip() if ord(ch) >= 32)[:80]
        if not text:
            continue
        try:
            neuro._safe_text(text, "tag", max_len=80)
        except neuro.NeuroError:
            continue
        if text not in out:
            out.append(text)
        if len(out) >= 20:
            break
    return out


def _classify_page(page: Mapping[str, Any]) -> tuple[str, str, str, str, str, dict[str, float]]:
    """Map a KB metadata page into (region, role, state, confidence, importance, signals)."""
    rel = str(page.get("path", "")).replace("\\", "/")
    folder = str(page.get("folder", ""))
    name = str(page.get("name", ""))
    page_type = str(page.get("type", ""))
    tags = set(_clean_tags(page.get("tags", ())))
    degree = int(page.get("in", 0)) + int(page.get("out", 0))

    state = "active"
    for tag in tags:
        lowered = tag.lower()
        for marker, mapped in HISTORY_TAGS.items():
            if marker in lowered:
                state = mapped
                break

    risk = 0.0
    if tags & RISK_TAGS or any("待核实" in tag or "冲突" in tag for tag in tags):
        risk = 0.75

    if rel == "AGENTS.md" or rel.startswith("高价值/画像/记忆系统/01_rules/") or page_type == "rule":
        region, role = "frontal", "modulatory"
    elif rel == "index.md" or name.startswith("MOC-") or page_type == "moc":
        region, role = "thalamus", "interneuron"
    elif folder == "原始资料":
        region, role = "sensory", "sensory"
    elif folder == "输出":
        region, role = "motor", "motor"
    elif folder == "模板库" or page_type == "template":
        region, role = "cerebellum", "motor"
    elif (
        rel.startswith("高价值/画像/情景账本/")
        or rel.startswith("高价值/画像/记忆系统/02_scenes/")
        or rel.startswith("高价值/画像/记忆系统/04_archive/")
    ):
        region, role = "hippocampus", "interneuron"
    elif risk >= 0.7:
        region, role = "amygdala", "modulatory"
    else:
        region, role = "cortex", "interneuron"

    if "状态/已沉淀" in tags:
        confidence = "high"
    elif "状态/待核实" in tags:
        confidence = "low"
    else:
        confidence = "medium"

    if region in ("frontal", "thalamus") or degree >= 5:
        importance = "high"
    elif degree >= 2:
        importance = "medium"
    else:
        importance = "low"

    signals = {
        "imp": neuro.SIGNAL_IMPORTANCE[importance],
        "conf": neuro.SIGNAL_CONFIDENCE[confidence],
        "risk": risk,
        "recent": 0.5 if str(page.get("updated", "")).strip() else 0.2,
    }
    return region, role, state, confidence, importance, signals


def _infer_edge_kind(src_page: Mapping[str, Any], dst_page: Mapping[str, Any]) -> str:
    src_path = str(src_page.get("path", ""))
    dst_path = str(dst_page.get("path", ""))
    src_name = str(src_page.get("name", ""))
    dst_name = str(dst_page.get("name", ""))
    if src_path.startswith("高价值/来源/") or dst_path.startswith("高价值/来源/"):
        return "cites"
    if (
        src_path == "index.md"
        or dst_path == "index.md"
        or src_name.startswith("MOC-")
        or dst_name.startswith("MOC-")
        or src_page.get("type") == "moc"
        or dst_page.get("type") == "moc"
    ):
        return "part_of"
    if src_path.startswith("输出/") and dst_path.startswith("高价值/"):
        return "supports"
    if src_path.startswith("高价值/主题/") and dst_path.startswith("高价值/概念/"):
        return "extends"
    return "related"


def _safe_iso_date(value: Any) -> str:
    text = str(value or "").strip()[:10]
    if len(text) == 10:
        try:
            neuro._parse_iso_date(text)
            return text
        except neuro.NeuroError:
            pass
    return "1970-01-01"


def _read_memory_metadata(
    memory_root: Path | None,
    kb_root: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Read-only scan of memory metadata JSON/JSONL without invoking kb_viz_memory.py.

    Returns ``(memory_neurons, memory_links, consolidation_inputs)``.
    """
    if memory_root is None or not memory_root.is_dir():
        return [], [], []

    neurons: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    consolidation_inputs: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _rel_meta_path(file_path: Path) -> str | None:
        try:
            rel = file_path.resolve().relative_to(kb_root.resolve()).as_posix()
            return neuro.validate_relative_path(rel)
        except (ValueError, OSError, neuro.NeuroError):
            return None

    # 1. Frontal rules metadata (01_rules/rules.json)
    rules_file = memory_root / "01_rules" / "rules.json"
    if rules_file.is_file() and rules_file.stat().st_size <= 2 * 1024 * 1024:
        try:
            raw_rules = json.loads(rules_file.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            raw_rules = None
        items = raw_rules.get("rules", []) if isinstance(raw_rules, dict) else (raw_rules if isinstance(raw_rules, list) else [])
        rel_rules = _rel_meta_path(rules_file)
        for index, item in enumerate(items[:100]):
            if not isinstance(item, Mapping):
                continue
            raw_id = str(item.get("id") or f"r{index + 1}").strip()
            clean_id = "".join(ch for ch in raw_id if ch.isalnum() or ch in ("_", "-", ".", ":"))[:80]
            if not clean_id:
                continue
            neuron_id = f"memory:rule:{clean_id}"
            if neuron_id in seen_ids:
                continue
            status = str(item.get("status", "active")).lower()
            state = status if status in neuro.NEURON_STATES else "active"
            title = _clean_title(item.get("title") or item.get("name") or clean_id, clean_id)
            meta: dict[str, Any] = {
                "content_hash": _sha256_text(f"{neuron_id}|{title}|{state}"),
                "folder": "记忆系统",
                "type": "rule",
            }
            if rel_rules:
                meta["path"] = rel_rules
            try:
                neuron = neuro.make_neuron(
                    neuron_id,
                    title=title,
                    kind="memory",
                    region="frontal",
                    role="modulatory",
                    state=state,
                    confidence="high",
                    importance="high",
                    tags=_clean_tags(item.get("tags", ())),
                    meta=meta,
                    signals={"imp": 1.0, "conf": 1.0, "risk": 0.4, "recent": 0.5},
                )
            except neuro.NeuroError:
                continue
            seen_ids.add(neuron_id)
            neurons.append(neuron)

    # 2. Hippocampus scenes metadata (02_scenes/*/memory.jsonl)
    scenes_dir = memory_root / "02_scenes"
    if scenes_dir.is_dir():
        for scene_dir in sorted(scenes_dir.iterdir()):
            if not scene_dir.is_dir():
                continue
            scene_name = "".join(ch for ch in scene_dir.name if ch.isalnum() or ch in ("_", "-", "."))[:60]
            if not scene_name:
                continue
            jsonl_file = scene_dir / "memory.jsonl"
            if not jsonl_file.is_file() or jsonl_file.stat().st_size > 2 * 1024 * 1024:
                continue
            rel_scene = _rel_meta_path(jsonl_file)
            try:
                lines = jsonl_file.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for idx, line in enumerate(lines[:300]):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, Mapping):
                    continue
                raw_id = str(rec.get("id") or f"m{idx + 1}").strip()
                clean_id = "".join(ch for ch in raw_id if ch.isalnum() or ch in ("_", "-", ".", ":"))[:80]
                if not clean_id:
                    continue
                neuron_id = f"memory:{scene_name}:{clean_id}"
                if neuron_id in seen_ids:
                    continue
                raw_state = str(rec.get("status", "active")).lower()
                state = raw_state if raw_state in neuro.NEURON_STATES else "active"
                raw_imp = str(rec.get("importance", "medium")).lower()
                importance = raw_imp if raw_imp in neuro.IMPORTANCE_LEVELS else "medium"
                raw_conf = str(rec.get("confidence", "medium")).lower()
                confidence = raw_conf if raw_conf in neuro.CONFIDENCE_LEVELS else "medium"
                title = _clean_title(rec.get("title") or rec.get("key") or rec.get("topic") or clean_id, clean_id)
                updated = _safe_iso_date(rec.get("updated") or rec.get("last_hit") or rec.get("created"))
                meta = {
                    "content_hash": _sha256_text(f"{neuron_id}|{title}|{state}|{updated}"),
                    "folder": f"记忆系统/{scene_name}",
                    "type": "memory",
                }
                if rel_scene:
                    meta["path"] = rel_scene
                try:
                    neuron = neuro.make_neuron(
                        neuron_id,
                        title=title,
                        kind="memory",
                        region="hippocampus",
                        role="interneuron",
                        state=state,
                        confidence=confidence,
                        importance=importance,
                        tags=_clean_tags(rec.get("tags", ())),
                        meta=meta,
                    )
                except neuro.NeuroError:
                    continue
                seen_ids.add(neuron_id)
                neurons.append(neuron)

                if state == "active":
                    sessions_raw = rec.get("supporting_sessions")
                    if isinstance(sessions_raw, list):
                        sessions = [str(item) for item in sessions_raw if str(item).strip()][:20]
                    else:
                        hits_count = int(rec.get("hits", 1) or 1)
                        sessions = [f"{scene_name}:s{i + 1}" for i in range(max(1, min(hits_count, 5)))]
                    days_raw = rec.get("days_since_last_hit", 0.0)
                    try:
                        days_val = max(0.0, float(days_raw))
                    except (TypeError, ValueError):
                        days_val = 0.0
                    consolidation_inputs.append(
                        {
                            "id": neuron_id,
                            "importance": importance,
                            "confidence": confidence,
                            "supporting_sessions": sessions,
                            "days_since_last_hit": days_val,
                        }
                    )

                for rel_kind in ("supersedes", "contradicts"):
                    target_raw = rec.get(rel_kind)
                    if isinstance(target_raw, str) and target_raw.strip():
                        links.append({"from": neuron_id, "to": target_raw.strip(), "kind": rel_kind, "updated": updated})

    return neurons, links, consolidation_inputs


def build_neuro_snapshot(
    kb_root: Path,
    *,
    memory_root: Path | None = None,
    data_dir: Path | None = None,
    internal_max_nodes: int = INTERNAL_MAX_NODES,
    internal_max_edges: int = INTERNAL_MAX_EDGES,
) -> dict[str, Any]:
    """Build a strictly read-only full-KB internal neuro graph from KB + optional memory metadata."""
    snap = kb_viz_data.analyze(
        kb_root,
        max_nodes=internal_max_nodes,
        max_edges=internal_max_edges,
        include_all_folders=True,
    )
    pages_by_path: dict[str, dict[str, Any]] = {}
    neurons: list[dict[str, Any]] = []
    id_to_page: dict[str, dict[str, Any]] = {}

    for node in snap["nodes"]:
        rel = str(node["path"]).replace("\\", "/")
        try:
            rel_valid = neuro.validate_relative_path(rel)
        except neuro.NeuroError:
            continue
        neuron_id = f"page:{rel_valid}"
        region, role, state, confidence, importance, signals = _classify_page(node)
        title = _clean_title(node.get("title") or node.get("name"), node.get("name", rel_valid))
        updated = _safe_iso_date(node.get("updated"))
        meta = {
            "path": rel_valid,
            "content_hash": _sha256_text(f"{rel_valid}|{title}|{updated}"),
            "folder": str(node.get("folder", ""))[:80],
            "type": str(node.get("type", ""))[:80],
        }
        try:
            neuron = neuro.make_neuron(
                neuron_id,
                title=title,
                kind="page",
                region=region,
                role=role,
                state=state,
                confidence=confidence,
                importance=importance,
                tags=_clean_tags(node.get("tags", ())),
                meta=meta,
                signals=signals,
            )
        except neuro.NeuroError:
            continue
        pages_by_path[rel_valid] = node
        id_to_page[neuron_id] = node
        neurons.append(neuron)

    synapses: list[dict[str, Any]] = []
    for edge in snap["edges"]:
        src_rel = str(edge.get("from", "")).replace("\\", "/")
        dst_rel = str(edge.get("to", "")).replace("\\", "/")
        if src_rel not in pages_by_path or dst_rel not in pages_by_path:
            continue
        src_page = pages_by_path[src_rel]
        dst_page = pages_by_path[dst_rel]
        kind = _infer_edge_kind(src_page, dst_page)
        src_tags = set(_clean_tags(src_page.get("tags", ())))
        status = "状态/待核实" if "状态/待核实" in src_tags else ("状态/已沉淀" if "状态/已沉淀" in src_tags else None)
        last_active = _safe_iso_date(src_page.get("updated") or dst_page.get("updated"))
        try:
            synapses.append(
                neuro.make_synapse(
                    f"page:{src_rel}",
                    f"page:{dst_rel}",
                    kind,
                    confidence="n/a" if status else "medium",
                    importance="medium",
                    status=status,
                    last_active=last_active,
                    evidence="wikilink",
                    source_paths=[src_rel],
                )
            )
        except neuro.NeuroError:
            continue

    mem_neurons, mem_links, consolidation_inputs = _read_memory_metadata(memory_root, kb_root)
    existing_ids = {neuron["id"] for neuron in neurons}
    for mem_neuron in mem_neurons:
        if mem_neuron["id"] not in existing_ids:
            neurons.append(mem_neuron)
            existing_ids.add(mem_neuron["id"])

    existing_edge_pairs: set[tuple[str, str, str]] = {
        (edge["from"], edge["to"], edge["kind"]) for edge in synapses
    }

    def _add_anchor_synapse(src_id: str, dst_id: str | None, *, last_active: str = "1970-01-01") -> None:
        if not dst_id or dst_id == src_id or src_id not in existing_ids or dst_id not in existing_ids:
            return
        key = (src_id, dst_id, "part_of")
        if key in existing_edge_pairs:
            return
        try:
            synapses.append(
                neuro.make_synapse(
                    src_id,
                    dst_id,
                    "part_of",
                    confidence="high",
                    importance="medium",
                    last_active=last_active,
                    evidence="memory_ref",
                )
            )
            existing_edge_pairs.add(key)
        except neuro.NeuroError:
            return

    for link in mem_links:
        src_id = link["from"]
        raw_target = link["to"]
        candidates = [raw_target]
        if not raw_target.startswith(("page:", "memory:")):
            scene_prefix = src_id.rsplit(":", 1)[0]
            candidates.append(f"{scene_prefix}:{raw_target}")
        dst_id = next((cand for cand in candidates if cand in existing_ids), None)
        if dst_id and dst_id != src_id:
            edge_key = (src_id, dst_id, link["kind"])
            if edge_key not in existing_edge_pairs:
                try:
                    synapses.append(
                        neuro.make_synapse(
                            src_id,
                            dst_id,
                            link["kind"],
                            confidence="high",
                            importance="medium",
                            last_active=link["updated"],
                            evidence="memory_ref",
                        )
                    )
                    existing_edge_pairs.add(edge_key)
                except neuro.NeuroError:
                    continue

    # Read-only structural anchor links so memory neurons & scene/rule docs join the KB backbone.
    mem_rel_prefix = ""
    if memory_root is not None and memory_root.is_dir():
        try:
            rel_mem = memory_root.resolve().relative_to(kb_root.resolve()).as_posix()
            mem_rel_prefix = neuro.validate_relative_path(rel_mem)
        except (ValueError, OSError, neuro.NeuroError):
            mem_rel_prefix = ""

    overview_anchor = next(
        (
            cand
            for cand in (
                f"page:{mem_rel_prefix}/记忆系统总览.md" if mem_rel_prefix else "",
                "page:index.md",
            )
            if cand and cand in existing_ids
        ),
        None,
    )
    rules_anchor = next(
        (
            cand
            for cand in (
                "page:AGENTS.md",
                overview_anchor or "",
            )
            if cand and cand in existing_ids
        ),
        None,
    )
    changelog_anchor = (
        f"page:{mem_rel_prefix}/01_rules/CHANGELOG.md"
        if mem_rel_prefix and f"page:{mem_rel_prefix}/01_rules/CHANGELOG.md" in existing_ids
        else None
    )

    if changelog_anchor:
        _add_anchor_synapse(changelog_anchor, rules_anchor)
        if overview_anchor and overview_anchor != rules_anchor:
            _add_anchor_synapse(changelog_anchor, overview_anchor)

    if mem_rel_prefix and overview_anchor:
        scene_prefix_path = f"{mem_rel_prefix}/02_scenes/"
        archive_prefix_path = f"{mem_rel_prefix}/04_archive/"
        for rel_path in pages_by_path:
            if rel_path.startswith(scene_prefix_path) or rel_path.startswith(archive_prefix_path):
                _add_anchor_synapse(f"page:{rel_path}", overview_anchor)

    for mem_neuron in mem_neurons:
        nid = mem_neuron["id"]
        if nid.startswith("memory:rule:"):
            _add_anchor_synapse(nid, rules_anchor)
            if changelog_anchor:
                _add_anchor_synapse(nid, changelog_anchor)
        elif nid.startswith("memory:") and mem_neuron.get("region") == "hippocampus":
            parts = nid.split(":", 2)
            scene_name = parts[1] if len(parts) >= 3 else ""
            scene_doc = (
                f"page:{mem_rel_prefix}/02_scenes/{scene_name}/SCENE.md"
                if mem_rel_prefix and scene_name
                else ""
            )
            target = scene_doc if scene_doc and scene_doc in existing_ids else overview_anchor
            _add_anchor_synapse(nid, target)

    baseline_graph = neuro.make_graph(neurons, synapses)
    baseline_state = neuro.state_from_graph(baseline_graph)

    degraded = False
    reason = "baseline_only"
    state_exists = False
    overlaid_state = baseline_state

    if data_dir is not None:
        store = neuro.NeuroStore(data_dir)
        state_exists = store.state_path.exists()
        if state_exists:
            loaded, status = store.load_state(baseline=baseline_state, with_status=True)
            if status["recovered"]:
                degraded = True
                reason = str(status["reason"] or "state_corrupt")
            else:
                reason = "state_loaded"
                overlaid_state = neuro.state_from_graph(baseline_graph)
                overlaid_state["applied_events"] = list(loaded.get("applied_events", []))
                overlaid_state["revision"] = int(loaded.get("revision", 0))
                for edge_id, saved_edge in loaded.get("synapses", {}).items():
                    if edge_id in overlaid_state["synapses"]:
                        target_edge = overlaid_state["synapses"][edge_id]
                        target_edge["w"] = float(saved_edge["w"])
                        target_edge["myelin"] = float(saved_edge["myelin"])
                        target_edge["eligibility"] = float(saved_edge["eligibility"])
                        target_edge["hits"] = int(saved_edge["hits"])
                        target_edge["last_active"] = str(saved_edge["last_active"])

    graph = neuro.state_to_graph(overlaid_state)
    return {
        "snap": snap,
        "graph": graph,
        "state": overlaid_state,
        "id_to_page": id_to_page,
        "consolidation_inputs": consolidation_inputs,
        "memory_count": len(mem_neurons),
        "state_exists": state_exists,
        "degraded": degraded,
        "reason": reason,
    }


def _region_counts(neurons: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts = Counter(str(neuron["region"]) for neuron in neurons)
    return {region: counts.get(region, 0) for region in neuro.REGION_THRESHOLDS}


def _nt_counts(synapses: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts = Counter(str(edge["nt"]) for edge in synapses)
    return {"glutamate": counts.get("glutamate", 0), "gaba": counts.get("gaba", 0)}


def _node_summary(
    neuron: Mapping[str, Any],
    page: Mapping[str, Any] | None,
    *,
    context: bool = False,
    syn_in: int | None = None,
    syn_out: int | None = None,
) -> dict[str, Any]:
    meta = neuron.get("meta", {})
    out_count = page.get("out", 0) if page else (syn_out or 0)
    in_count = page.get("in", 0) if page else (syn_in or 0)
    return {
        "id": neuron["id"],
        "kind": neuron["kind"],
        "title": neuron["title"],
        "region": neuron["region"],
        "role": neuron["role"],
        "state": neuron["state"],
        "context": bool(context),
        "threshold": neuron["threshold"],
        "salience": neuron["salience"],
        "confidence": neuron["confidence"],
        "importance": neuron["importance"],
        "path": meta.get("path", ""),
        "folder": meta.get("folder", ""),
        "type": meta.get("type", ""),
        "out": out_count,
        "in": in_count,
    }


def _select_display_subgraph(
    graph: Mapping[str, Any],
    id_to_page: Mapping[str, Mapping[str, Any]],
    *,
    region_filter: str,
    max_nodes: int,
    max_edges: int,
) -> tuple[list[dict[str, Any]], set[str], list[dict[str, Any]], bool]:
    """Select display neurons and synapses with 1-hop cross-region pathways & region balance."""
    all_neurons = list(graph["neurons"])
    all_synapses = list(graph["synapses"])
    neurons_by_id = {neuron["id"]: neuron for neuron in all_neurons}

    syn_in: Counter[str] = Counter()
    syn_out: Counter[str] = Counter()
    adj_neighbors: dict[str, Counter[str]] = {}
    for edge in all_synapses:
        src = edge["from"]
        dst = edge["to"]
        syn_out[src] += 1
        syn_in[dst] += 1
        adj_neighbors.setdefault(src, Counter())[dst] += 1
        adj_neighbors.setdefault(dst, Counter())[src] += 1

    def _rank_key(neuron: Mapping[str, Any]) -> tuple[int, int, float, str]:
        nid = neuron["id"]
        page = id_to_page.get(nid) or {}
        s_deg = syn_in[nid] + syn_out[nid]
        p_deg = int(page.get("in", 0)) + int(page.get("out", 0))
        return (-s_deg, -p_deg, -float(neuron.get("salience", 0.0)), nid)

    display_limit = max(1, int(max_nodes))
    edge_limit = max(1, int(max_edges))

    if region_filter:
        primary_all = sorted(
            [neuron for neuron in all_neurons if neuron["region"] == region_filter],
            key=_rank_key,
        )
        if not primary_all:
            return [], set(), [], False

        primary_all_ids = {neuron["id"] for neuron in primary_all}
        all_cross_neighbor_ids = {
            other
            for nid in primary_all_ids
            for other in adj_neighbors.get(nid, ())
            if other not in primary_all_ids and other in neurons_by_id
        }
        has_cross_neighbors = bool(all_cross_neighbor_ids)

        if has_cross_neighbors and display_limit >= 4:
            primary_cap = max(1, min(len(primary_all), int(display_limit * 0.65)))
            primary_selected = primary_all[:primary_cap]
            primary_sel_ids = {neuron["id"] for neuron in primary_selected}

            neighbor_hits: Counter[str] = Counter()
            for nid in primary_sel_ids:
                for other, count in adj_neighbors.get(nid, {}).items():
                    if other not in primary_all_ids and other in neurons_by_id:
                        neighbor_hits[other] += count

            context_candidates = sorted(
                (neurons_by_id[oid] for oid in neighbor_hits),
                key=lambda neuron: (-neighbor_hits[neuron["id"]],) + _rank_key(neuron),
            )
            neighbor_cap = max(0, display_limit - len(primary_selected))
            context_selected = context_candidates[:neighbor_cap]

            remaining_slots = display_limit - len(primary_selected) - len(context_selected)
            if remaining_slots > 0 and len(primary_all) > primary_cap:
                primary_selected = primary_selected + primary_all[primary_cap : primary_cap + remaining_slots]
                primary_sel_ids = {neuron["id"] for neuron in primary_selected}
        else:
            primary_selected = primary_all[:display_limit]
            primary_sel_ids = {neuron["id"] for neuron in primary_selected}
            context_selected = []

        context_ids = {neuron["id"] for neuron in context_selected}
        selected_neurons = primary_selected + context_selected
        selected_ids = primary_sel_ids | context_ids

        all_region_touching_edges = [
            edge
            for edge in all_synapses
            if edge["from"] in primary_all_ids or edge["to"] in primary_all_ids
        ]
        all_candidate_edges = [
            edge
            for edge in all_region_touching_edges
            if edge["from"] in selected_ids
            and edge["to"] in selected_ids
            and (edge["from"] in primary_sel_ids or edge["to"] in primary_sel_ids)
        ]
        all_candidate_edges.sort(
            key=lambda edge: (
                0 if (edge["from"] in primary_sel_ids and edge["to"] in primary_sel_ids) else 1,
                -abs(float(edge.get("w", 0.0))),
                edge["id"],
            )
        )
        selected_edges = all_candidate_edges[:edge_limit]
        cropped = (
            len(primary_all) > len(primary_selected)
            or len(all_cross_neighbor_ids) > len(context_selected)
            or len(all_region_touching_edges) > len(selected_edges)
        )
        return selected_neurons, context_ids, selected_edges, cropped

    # All-regions view: guarantee each populated region a small floor of connected nodes before global hub fill.
    ranked_all = sorted(all_neurons, key=_rank_key)
    if len(ranked_all) <= display_limit:
        selected_neurons = ranked_all
    else:
        per_region_floor = max(1, min(6, display_limit // 16))
        picked_ids: set[str] = set()
        selected_neurons = []
        for reg in neuro.REGION_THRESHOLDS:
            reg_nodes = [neuron for neuron in ranked_all if neuron["region"] == reg]
            for neuron in reg_nodes[:per_region_floor]:
                if len(selected_neurons) >= display_limit:
                    break
                if neuron["id"] not in picked_ids:
                    selected_neurons.append(neuron)
                    picked_ids.add(neuron["id"])
        for neuron in ranked_all:
            if len(selected_neurons) >= display_limit:
                break
            if neuron["id"] not in picked_ids:
                selected_neurons.append(neuron)
                picked_ids.add(neuron["id"])
        selected_neurons.sort(key=_rank_key)

    selected_ids = {neuron["id"] for neuron in selected_neurons}
    all_filtered_edges = [
        edge for edge in all_synapses if edge["from"] in selected_ids and edge["to"] in selected_ids
    ]
    if len(all_filtered_edges) <= edge_limit:
        selected_edges = all_filtered_edges
    else:
        per_region_edges = max(4, edge_limit // 20)
        picked_edge_ids: set[str] = set()
        selected_edges = []
        for reg in neuro.REGION_THRESHOLDS:
            taken = 0
            for edge in all_filtered_edges:
                if taken >= per_region_edges or len(selected_edges) >= edge_limit:
                    break
                if edge["id"] in picked_edge_ids:
                    continue
                ru = neurons_by_id.get(edge["from"], {}).get("region")
                rv = neurons_by_id.get(edge["to"], {}).get("region")
                if ru == reg or rv == reg:
                    selected_edges.append(edge)
                    picked_edge_ids.add(edge["id"])
                    taken += 1
        for edge in all_filtered_edges:
            if len(selected_edges) >= edge_limit:
                break
            if edge["id"] not in picked_edge_ids:
                selected_edges.append(edge)
                picked_edge_ids.add(edge["id"])

    cropped = len(ranked_all) > len(selected_neurons) or len(all_filtered_edges) > len(selected_edges)
    return selected_neurons, set(), selected_edges, cropped


def _edge_summary(edge: Mapping[str, Any], neurons_by_id: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    src = neurons_by_id.get(edge["from"], {})
    dst = neurons_by_id.get(edge["to"], {})
    return {
        "id": edge["id"],
        "from": edge["from"],
        "to": edge["to"],
        "from_path": src.get("meta", {}).get("path", ""),
        "to_path": dst.get("meta", {}).get("path", ""),
        "kind": edge["kind"],
        "nt": edge["nt"],
        "w": edge["w"],
        "w_base": edge["w_base"],
        "w_eff": round(neuro.effective_weight(float(edge["w"]), float(edge["myelin"])), 6),
        "myelin": edge["myelin"],
        "last_active": edge["last_active"],
    }


def dispatch(args: argparse.Namespace) -> dict[str, Any]:
    action = str(args.action)
    data_dir = Path(args.data_dir or _default_data_dir()).expanduser().resolve()

    if action == "rollback":
        store = neuro.NeuroStore(data_dir)
        rolled = store.rollback_last()
        revision = rolled["state"]["revision"] if rolled.get("ok") and "state" in rolled else None
        return {
            "ok": bool(rolled.get("ok")),
            "action": "rollback",
            "reason": str(rolled.get("reason", "")),
            "revision": revision,
            "schema_version": neuro.SCHEMA_VERSION,
        }

    if not args.root:
        raise neuro.NeuroError("root is required")
    kb_root = Path(args.root).expanduser().resolve()
    memory_root = Path(args.memory_root).expanduser().resolve() if args.memory_root else None

    built = build_neuro_snapshot(
        kb_root,
        memory_root=memory_root,
        data_dir=data_dir,
        internal_max_nodes=int(args.internal_max_nodes),
        internal_max_edges=int(args.internal_max_edges),
    )
    graph = built["graph"]
    state = built["state"]
    id_to_page = built["id_to_page"]
    neurons_by_id = {neuron["id"]: neuron for neuron in graph["neurons"]}

    if action == "status":
        return {
            "ok": True,
            "action": "status",
            "schema_version": neuro.SCHEMA_VERSION,
            "enabled": True,
            "internal_graph": True,
            "degraded": built["degraded"],
            "reason": built["reason"],
            "state_exists": built["state_exists"],
            "revision": state["revision"],
            "applied_events_count": len(state["applied_events"]),
            "neuron_count": len(graph["neurons"]),
            "synapse_count": len(graph["synapses"]),
            "memory_count": built["memory_count"],
            "regions": _region_counts(graph["neurons"]),
            "nt_counts": _nt_counts(graph["synapses"]),
            "kb_stats": built["snap"]["stats"],
        }

    if action == "graph":
        region_filter = str(args.region or "").strip()
        if region_filter and region_filter not in neuro.REGION_THRESHOLDS:
            raise neuro.NeuroError(f"unknown region: {region_filter}")
        selected_neurons, context_ids, selected_edges, display_cropped = _select_display_subgraph(
            graph,
            id_to_page,
            region_filter=region_filter,
            max_nodes=int(args.max_nodes),
            max_edges=int(args.max_edges),
        )
        syn_in_all: Counter[str] = Counter()
        syn_out_all: Counter[str] = Counter()
        for edge in graph["synapses"]:
            syn_out_all[edge["from"]] += 1
            syn_in_all[edge["to"]] += 1
        return {
            "ok": True,
            "action": "graph",
            "schema_version": neuro.SCHEMA_VERSION,
            "root": built["snap"]["root"],
            "internal_graph": True,
            "internal_neuron_count": len(graph["neurons"]),
            "internal_synapse_count": len(graph["synapses"]),
            "display_cropped": display_cropped,
            "degraded": built["degraded"],
            "reason": built["reason"],
            "state_exists": built["state_exists"],
            "revision": state["revision"],
            "region_filter": region_filter,
            "regions": _region_counts(graph["neurons"]),
            "nt_counts": _nt_counts(selected_edges),
            "neurons": [
                _node_summary(
                    neuron,
                    id_to_page.get(neuron["id"]),
                    context=(neuron["id"] in context_ids),
                    syn_in=syn_in_all[neuron["id"]],
                    syn_out=syn_out_all[neuron["id"]],
                )
                for neuron in selected_neurons
            ],
            "synapses": [_edge_summary(edge, neurons_by_id) for edge in selected_edges],
        }

    if action == "activate":
        query = str(args.query or "").strip()
        region_filter = str(args.region or "").strip()
        if region_filter and region_filter not in neuro.REGION_THRESHOLDS:
            raise neuro.NeuroError(f"unknown region: {region_filter}")
        activation = neuro.activate(
            graph,
            query,
            include_history=bool(args.include_history),
            max_fired=int(args.max_fired),
            max_hops=int(args.max_hops),
        )
        fired = activation["fired"]
        explanation = activation["explanation"]
        if region_filter:
            fired = [nid for nid in fired if neurons_by_id.get(nid, {}).get("region") == region_filter]
            explanation = {nid: explanation[nid] for nid in fired if nid in explanation}
        involved = set(activation["initial_active"]) | set(fired)
        for item in explanation.values():
            involved.update(item.get("path", []))
            for inp in item.get("inputs", []):
                involved.add(inp["from"])
        node_lookup = {
            nid: _node_summary(neurons_by_id[nid], id_to_page.get(nid))
            for nid in sorted(involved)
            if nid in neurons_by_id
        }
        return {
            "ok": True,
            "action": "activate",
            "schema_version": neuro.SCHEMA_VERSION,
            "read_only": True,
            "degraded": built["degraded"] or bool(activation.get("degraded")),
            "reason": built["reason"],
            "region_filter": region_filter,
            "query": query,
            "initial_active": activation["initial_active"],
            "fired": fired,
            "explanation": explanation,
            "activation_steps": activation["activation_steps"],
            "conflict_candidates": activation["conflict_candidates"],
            "expanded_edges": activation["expanded_edges"],
            "num_hops": activation["num_hops"],
            "truncated": activation["truncated"],
            "elapsed_ms": activation["elapsed_ms"],
            "nodes": node_lookup,
        }

    if action == "candidates":
        consolidation = neuro.consolidation_candidates(built["consolidation_inputs"])
        microglia = neuro.microglia_candidates(graph)
        return {
            "ok": True,
            "action": "candidates",
            "schema_version": neuro.SCHEMA_VERSION,
            "proposal_only": True,
            "deleted": [],
            "degraded": built["degraded"],
            "reason": built["reason"],
            "consolidation": consolidation,
            "microglia": microglia["candidates"],
        }

    if action == "feedback":
        targets = [item.strip() for item in str(args.targets or "").split(",") if item.strip()]
        if not targets:
            raise neuro.NeuroError("targets is required")
        event_id = str(args.event_id or "").strip()
        if not event_id:
            raise neuro.NeuroError("event_id is required")
        fb_action = str(args.feedback_action or "").strip()
        if fb_action not in neuro.EVENT_ACTIONS:
            raise neuro.NeuroError("feedback_action must be reinforce or inhibit")
        event = {
            "event_id": event_id,
            "actor": str(args.actor or "user").strip(),
            "action": fb_action,
            "targets": targets,
            "reward": float(args.reward),
            "session": str(args.session or "").strip(),
            "detail": str(args.detail or "").strip(),
            "schema_version": neuro.SCHEMA_VERSION,
        }
        store = neuro.NeuroStore(data_dir)
        if store.state_path.exists() and not built["degraded"]:
            try:
                existing_state = store.load_state()
                if any(target not in existing_state["synapses"] for target in targets) and all(
                    target in state["synapses"] for target in targets
                ):
                    store.save_state(state)
            except neuro.NeuroStateError:
                pass
        receipt = store.feedback(event, baseline=state)
        return {
            "ok": bool(receipt.get("ok")),
            "action": "feedback",
            "schema_version": neuro.SCHEMA_VERSION,
            "event_id": receipt["event_id"],
            "duplicate": receipt["duplicate"],
            "changed": receipt["changed"],
            "revision": receipt["state"]["revision"],
            "degraded": bool(receipt["status"].get("degraded")) and receipt["status"].get("reason") == "state_corrupt",
            "store_dir": str(store.neuro_dir),
        }

    raise neuro.NeuroError(f"unknown neuro action: {action}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="dsh-kb-viz neuro bridge CLI")
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--root", default="", help="Knowledge-base root directory")
    parser.add_argument("--memory-root", default="", help="Optional memory-system root directory (read-only)")
    parser.add_argument("--data-dir", default="", help="Isolated plugin data directory (feedback writes under <data_dir>/neuro)")
    parser.add_argument("--max-nodes", type=int, default=120)
    parser.add_argument("--max-edges", type=int, default=400)
    parser.add_argument("--internal-max-nodes", type=int, default=INTERNAL_MAX_NODES)
    parser.add_argument("--internal-max-edges", type=int, default=INTERNAL_MAX_EDGES)
    parser.add_argument("--query", default="")
    parser.add_argument("--region", default="")
    parser.add_argument("--include-history", action="store_true")
    parser.add_argument("--max-fired", type=int, default=neuro.GLOBAL_MAX_FIRED)
    parser.add_argument("--max-hops", type=int, default=neuro.MAX_HOPS)
    parser.add_argument("--event-id", default="")
    parser.add_argument("--feedback-action", default="")
    parser.add_argument("--targets", default="")
    parser.add_argument("--reward", type=float, default=0.8)
    parser.add_argument("--actor", default="user")
    parser.add_argument("--session", default="")
    parser.add_argument("--detail", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        payload = dispatch(args)
    except (neuro.NeuroError, ValueError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    json.dump(payload, sys.stdout, ensure_ascii=False, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
