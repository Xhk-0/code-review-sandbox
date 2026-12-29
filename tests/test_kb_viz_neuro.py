"""Boundary tests for the stage-2A neuro engine.

All fixtures are synthetic.  No real KB page, memory record, business data or
credential is used.  ``tmp_path`` keeps every write away from the repository.
"""

from __future__ import annotations

import hashlib
import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from src import kb_viz_neuro as neuro


# ---------------------------------------------------------------------------
# Fixtures and helpers


def make_node(name: str, *, title: str | None = None, content_hash: str | None = None, **kwargs):
    meta = {
        "path": f"kb/{name}.md",
        "content_hash": content_hash or hashlib.sha256(name.encode("utf-8")).hexdigest(),
    }
    return neuro.make_neuron(f"page:{name}", title=title or name, meta=meta, **kwargs)


def make_event(
    event_id: str = "evt-1",
    *,
    action: str = "reinforce",
    targets: list[str] | None = None,
    reward: float = 1.0,
    actor: str = "user",
    detail: str = "explicit confirmation",
):
    return {
        "event_id": event_id,
        "ts": "2026-12-29T10:00:00+08:00",
        "actor": actor,
        "action": action,
        "targets": targets or ["e:page:a|page:b|supports"],
        "reward": reward,
        "session": "synthetic-session",
        "detail": detail,
        "schema_version": 1,
    }


def pair_graph(*, importance: str = "medium"):
    a = make_node("a", title="alpha beta gamma", signals={"imp": 1.0, "conf": 1.0})
    b = make_node("b", title="beta")
    edge = neuro.make_synapse("page:a", "page:b", "supports", importance=importance)
    return a, b, edge, neuro.make_graph([a, b], [edge])


def tree(root: Path) -> dict[str, bytes | None]:
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): (path.read_bytes() if path.is_file() else None)
        for path in sorted(root.rglob("*"))
    }


# ---------------------------------------------------------------------------
# N01-N07: structure, weighting, activation and budgets


def test_n01_soma_hash_and_body_whitelist():
    secret = "SYNTHETIC_BODY_MUST_NOT_BE_STORED"
    neuron = neuro.make_neuron(
        "page:a",
        title="Alpha",
        meta={"path": "kb/a.md", "content_hash": "a" * 64, "body": secret, "content": secret},
    )
    assert neuron["soma_sha256"] == neuro.soma_digest(neuron)
    assert len(neuron["soma_sha256"]) == 64
    assert set(neuron["meta"]) == {"path", "content_hash"}
    state = neuro.state_from_graph(neuro.make_graph([neuron], []))
    serialized = json.dumps(state, ensure_ascii=False)
    assert secret not in serialized
    assert "body" not in serialized


def test_node_gate_and_xmj_initial_seed_contract():
    nodes = [
        make_node(f"n{index}", title=f"alpha {index}", signals={"imp": index / 10.0, "conf": 0.5})
        for index in range(10)
    ]
    graph = neuro.make_graph(nodes, [])
    result = neuro.activate(graph, "alpha")
    expected = sorted(
        sorted(nodes, key=lambda item: (-1.0, -item["salience"], item["id"]))[:8],
        key=lambda item: item["id"],
    )
    assert len(result["initial_active"]) == 8
    assert result["initial_active"] == [item["id"] for item in expected]
    assert len(result["fired"]) <= 12
    assert result["activation_steps"][0]["step"] == 1


def test_n02_parallel_edges_dedupe_and_deterministic_aggregation():
    a = make_node("a", title="alpha beta gamma")
    b = make_node("b", title="beta")
    strong = neuro.make_synapse("page:a", "page:b", "supports", confidence="high", importance="high")
    weak = neuro.make_synapse("page:a", "page:b", "supports", confidence="low", importance="low", hits=9)
    extended = neuro.make_synapse("page:a", "page:b", "extends", confidence="high", importance="medium")
    normalized = neuro.normalize_synapses([weak, strong, extended])
    assert len(normalized) == 2
    supports = [edge for edge in normalized if edge["kind"] == "supports"][0]
    assert supports["w"] == strong["w"] == 0.96
    graph = neuro.make_graph([a, b], [weak, strong, extended])
    result = neuro.activate(graph, "alpha beta gamma")
    assert "page:b" in result["fired"]
    inputs = result["explanation"]["page:b"]["inputs"]
    assert {item["edge"] for item in inputs} == {strong["id"], extended["id"]}
    assert abs(sum(item["w_eff"] for item in inputs) - (0.96 + 0.70)) < 1e-9


def test_n03_initial_weight_table_modifiers_and_clip():
    assert neuro.initial_weight("supports", confidence="high", importance="medium") == 0.8
    assert neuro.initial_weight("supports", confidence="high", importance="high") == 0.96
    assert neuro.initial_weight("extends", confidence="low", importance="low") == 0.28
    assert neuro.initial_weight("contradicts", confidence="high", importance="high") == -0.96
    assert neuro.initial_weight("supersedes", confidence="high", importance="high") == -1.0
    assert neuro.initial_weight("related", confidence="high", importance="high") == 0.42
    assert neuro.initial_weight("supports", status="状态/待核实", importance="medium") == 0.56
    edge = neuro.make_synapse("page:a", "page:b", "supports", confidence="high", importance="high")
    assert edge["nt"] == "glutamate" and edge["w"] == 0.96
    gaba = neuro.make_synapse("page:a", "page:b", "contradicts", confidence="high", importance="high")
    assert gaba["nt"] == "gaba" and gaba["w"] == -0.96


def test_n04_glutamate_positive_edge_fires_while_gaba_suppresses():
    a, b, support, _ = pair_graph()
    single = neuro.make_graph([a, b], [support])
    only_support = neuro.activate(single, "alpha beta gamma")
    assert "page:b" in only_support["fired"]

    contradiction = neuro.make_synapse("page:a", "page:b", "contradicts", importance="medium")
    both = neuro.make_graph([a, b], [support, contradiction])
    suppressed = neuro.activate(both, "alpha beta gamma")
    assert "page:b" not in suppressed["fired"]
    assert suppressed["explanation"]["page:a"]["current"] >= suppressed["explanation"]["page:a"]["threshold"]
    assert any(item["kind"] == "contradicts" for item in suppressed["conflict_candidates"])


def test_n05_all_or_none_boundary_and_sensory_floor_not_inverted():
    a = make_node("a", title="alpha beta gamma", signals={"imp": 1.0, "conf": 1.0})
    b = make_node("b", title="beta")
    query = "alpha beta gamma"
    bias = neuro.query_bias(b, query)
    edge = neuro.make_synapse("page:a", "page:b", "part_of", importance="medium")
    gain = neuro.clip(0.8 + 0.6 * bias, 0.8, 1.4)
    threshold = bias + gain * edge["w"]
    b["threshold"] = threshold
    at_boundary = neuro.activate(neuro.make_graph([a, b], [edge]), query)
    assert "page:b" in at_boundary["fired"]
    assert at_boundary["explanation"]["page:b"]["current"] == pytest.approx(threshold)

    b_below = make_node("b", title="beta")
    b_below["threshold"] = threshold + 1e-9
    below = neuro.activate(neuro.make_graph([a, b_below], [edge]), query)
    assert "page:b" not in below["fired"]

    assert neuro.threshold_floor(0.30) == 0.21
    assert neuro.threshold_for("sensory", 0.0) == 0.30
    assert neuro.threshold_for("sensory", 1.0) == 0.21
    for region, base in neuro.REGION_THRESHOLDS.items():
        for salience in (0.0, 0.25, 0.5, 0.75, 1.0):
            assert neuro.threshold_for(region, salience) <= base
            assert neuro.threshold_floor(base) <= base * 0.70 + 1e-9


def test_n06_region_topk_global_budget_hops_and_edge_budget():
    seed = make_node("seed", title="alpha", region="cortex")
    targets = [
        make_node(f"t{index}", title=f"target{index}", region="thalamus") for index in range(7)
    ]
    edges = [neuro.make_synapse("page:seed", f"page:t{index}", "supports", importance="high") for index in range(7)]
    region_result = neuro.activate(neuro.make_graph([seed] + targets, edges), "alpha")
    fired_targets = [identifier for identifier in region_result["fired"] if identifier.startswith("page:t")]
    assert len(fired_targets) == neuro.REGION_TOP_K["thalamus"] == 4

    regions = ["sensory", "hippocampus", "cortex", "thalamus", "cerebellum", "motor"]
    wide_targets = [
        make_node(f"w{index}", title=f"wide{index}", region=regions[index % len(regions)])
        for index in range(24)
    ]
    wide_edges = [
        neuro.make_synapse("page:seed", f"page:w{index}", "supports", confidence="high", importance="high")
        for index in range(24)
    ]
    capped = neuro.activate(neuro.make_graph([seed] + wide_targets, wide_edges), "alpha")
    assert len(capped["fired"]) <= 12
    assert len(capped["fired"]) == 12

    chain = [make_node(f"h{index}", title="alpha" if index == 0 else f"hop{index}") for index in range(5)]
    chain_edges = [
        neuro.make_synapse(f"page:h{index}", f"page:h{index + 1}", "supports", confidence="high", importance="high")
        for index in range(4)
    ]
    hop_result = neuro.activate(neuro.make_graph(chain, chain_edges), "alpha")
    assert "page:h0" in hop_result["fired"]
    assert "page:h2" in hop_result["fired"]
    assert "page:h3" in hop_result["fired"]
    assert "page:h4" not in hop_result["fired"]
    assert hop_result["num_hops"] == 3

    limited = neuro.activate(
        neuro.make_graph([seed] + targets, edges), "alpha", max_expanded_edges=2
    )
    assert limited["expanded_edges"] == 2
    assert limited["truncated"] is True
    assert len([item for item in limited["fired"] if item.startswith("page:t")]) == 2


def test_n07_attention_is_ephemeral_and_activation_is_read_only(tmp_path):
    a, b, support, graph = pair_graph()
    before_graph = json.loads(json.dumps(graph, ensure_ascii=False))
    before_tree = tree(tmp_path)
    first = neuro.activate(graph, "alpha beta gamma")
    second = neuro.activate(graph, "alpha beta")
    assert "page:b" in first["fired"] and "page:b" in second["fired"]
    assert first["explanation"]["page:b"]["gain"] == pytest.approx(1.0)
    assert second["explanation"]["page:b"]["gain"] == pytest.approx(1.1)
    assert graph == before_graph
    assert tree(tmp_path) == before_tree
    assert not (tmp_path / "neuro").exists()


# ---------------------------------------------------------------------------
# N08-N15: plasticity, history, consolidation and glia


def test_n08_ltp_requires_explicit_feedback_and_is_bounded():
    assert neuro.apply_ltp(0.5, 1.0, 1.0) == pytest.approx(0.5375)
    assert neuro.apply_ltp(0.5, 1.0, 0.0) == pytest.approx(0.5)
    assert neuro.apply_ltp(0.5, 0.0, 1.0) == pytest.approx(0.5)
    assert neuro.apply_ltp(0.98, 1.0, 1.0) <= 1.0
    assert neuro.apply_ltp(0.5, 0.5, 0.5) == pytest.approx(0.5 + 0.05 * 0.5 * 1.25 * 0.5)
    assert neuro.update_eligibility(0.0, True, True) == 1.0
    assert neuro.update_eligibility(0.9, True, False) == pytest.approx(0.81)

    a, b, edge, graph = pair_graph()
    state = neuro.state_from_graph(graph)
    before = state["synapses"][edge["id"]]["w"]
    event = make_event(reward=0.5)
    receipt = neuro.apply_feedback(state, event)
    after = receipt["state"]["synapses"][edge["id"]]["w"]
    assert after > before
    assert receipt["changed"][0]["old"] == before
    assert state["synapses"][edge["id"]]["w"] == before
    duplicate = neuro.apply_feedback(receipt["state"], event)
    assert duplicate["duplicate"] is True
    assert duplicate["state"]["synapses"][edge["id"]]["w"] == after

    zero = neuro.apply_feedback(state, make_event("evt-zero", reward=0.0))
    assert zero["state"]["synapses"][edge["id"]]["w"] == before
    assert zero["state"]["applied_events"] == ["evt-zero"]


def test_n08b_ltd_shrinks_magnitude_without_crossing_zero():
    assert neuro.apply_ltd(0.01, 1.0, 1.0, polarity=+1.0) == 0.0
    assert neuro.apply_ltd(-0.01, 1.0, 1.0, polarity=-1.0) == 0.0
    assert neuro.apply_ltd(0.0, 1.0, 1.0, polarity=+1.0) == 0.0
    assert neuro.apply_ltd(0.0, 1.0, 1.0, polarity=-1.0) == 0.0
    assert neuro.apply_ltd(0.5, 1.0, 1.0, polarity=+1.0) == pytest.approx(0.475)
    assert neuro.apply_ltd(-0.5, 1.0, 1.0, polarity=-1.0) == pytest.approx(-0.475)
    assert neuro.apply_ltd(0.5, 1.0, 0.0) == pytest.approx(0.5)
    assert neuro.apply_ltd(-0.5, 0.0, 1.0, polarity=-1.0) == pytest.approx(-0.5)
    assert neuro.apply_ltd(0.01, 1.0, 1.0, polarity=-1.0) == 0.0
    assert neuro.apply_ltd(-0.01, 1.0, 1.0, polarity=+1.0) == 0.0


def test_n08c_inhibit_feedback_paths_are_sign_safe_and_idempotent(tmp_path):
    a = make_node("a", title="alpha")
    b = make_node("b", title="beta")
    c = make_node("c", title="gamma")
    positive = neuro.make_synapse("page:a", "page:b", "supports", importance="high")
    negative = neuro.make_synapse("page:a", "page:c", "contradicts", importance="high")
    positive["w"] = 0.01
    negative["w"] = -0.01
    state = neuro.state_from_graph(neuro.make_graph([a, b, c], [positive, negative]))
    before = json.loads(json.dumps(state))
    event = make_event(
        "evt-inhibit", action="inhibit", targets=[positive["id"], negative["id"]], reward=1.0
    )

    receipt = neuro.apply_feedback(state, event)
    assert receipt["duplicate"] is False
    assert state == before
    assert receipt["state"]["synapses"][positive["id"]]["w"] == 0.0
    assert receipt["state"]["synapses"][negative["id"]]["w"] == 0.0
    assert len(receipt["changed"]) == 2
    assert {item["edge"] for item in receipt["changed"]} == {positive["id"], negative["id"]}
    duplicate = neuro.apply_feedback(receipt["state"], event)
    assert duplicate["duplicate"] is True
    assert duplicate["changed"] == []
    assert duplicate["state"]["synapses"][positive["id"]]["w"] == 0.0

    store = neuro.NeuroStore(tmp_path / "data")
    store.save_state(state)
    stored = store.feedback(event)
    assert stored["duplicate"] is False
    assert stored["state"]["synapses"][positive["id"]]["w"] == 0.0
    assert stored["state"]["synapses"][negative["id"]]["w"] == 0.0
    stored_duplicate = store.feedback(event)
    assert stored_duplicate["duplicate"] is True
    assert stored_duplicate["state"]["revision"] == 1
    assert len(store.read_events()) == 1
    assert state == before


def test_n09_decay_returns_to_baseline_and_low_edge_becomes_candidate():
    value = neuro.decay_weight(0.8, 0.5, 90.0, 90.0)
    assert value == pytest.approx(0.5 + 0.3 * math.exp(-1.0))
    assert neuro.decay_weight(0.8, 0.5, 100000.0, 90.0) == pytest.approx(0.5)
    assert neuro.tau_for(0.0) == 90.0
    assert neuro.tau_for(0.5) == 112.5

    a = make_node("a", title="alpha")
    b = make_node("b", title="beta")
    edge = neuro.make_synapse("page:a", "page:b", "related", importance="medium")
    edge["w"] = 0.10
    edge["last_active"] = "2020-01-01"
    graph = neuro.make_graph([a, b], [edge])
    before = json.loads(json.dumps(graph))
    result = neuro.microglia_candidates(graph, now="2026-12-29", idle_days={edge["id"]: 100.0})
    assert any(item["action"] == "prune_candidate" and item["target"] == edge["id"] for item in result["candidates"])
    assert result["deleted"] == []
    assert graph == before

    above_baseline = json.loads(json.dumps(edge))
    above_baseline["w"] = 0.8
    decayed = neuro.decay_synapses([above_baseline], days_elapsed=100.0)
    assert 0.35 < decayed[0]["w"] < 0.8
    assert edge["w"] == 0.10


def test_n10_history_and_revoked_nodes_are_gated():
    a = make_node("a", title="alpha")
    revoked = make_node("old", title="old", state="revoked")
    quarantined = make_node("bad", title="bad", state="quarantined")
    edges = [
        neuro.make_synapse("page:a", "page:old", "supports", confidence="high", importance="high"),
        neuro.make_synapse("page:a", "page:bad", "supports", confidence="high", importance="high"),
    ]
    graph = neuro.make_graph([a, revoked, quarantined], edges)
    default = neuro.activate(graph, "alpha")
    assert "page:old" not in default["fired"]
    assert "page:bad" not in default["fired"]
    history = neuro.activate(graph, "alpha", include_history=True)
    assert "page:old" in history["fired"]
    assert "page:bad" not in history["fired"]
    assert "page:old" not in default["initial_active"]


def test_n11_contradiction_edge_emits_only_review_candidate():
    a, b, support, _ = pair_graph()
    contradict = neuro.make_synapse("page:a", "page:b", "contradicts", confidence="high", importance="medium")
    graph = neuro.make_graph([a, b], [support, contradict])
    result = neuro.activate(graph, "alpha beta gamma")
    candidates = [item for item in result["conflict_candidates"] if item["edge"] == contradict["id"]]
    assert len(candidates) == 1
    assert candidates[0]["action"] == "review_conflict"
    assert "page:b" not in result["fired"]


def test_n12_consolidation_threshold_and_proposals_do_not_write(tmp_path):
    good = neuro.make_neuron(
        "memory:m1", title="Memory one", kind="memory", region="hippocampus",
        importance="high", confidence="high",
        meta={"content_hash": "b" * 64},
    )
    weak = neuro.make_neuron(
        "memory:m2", title="Memory two", kind="memory", region="hippocampus",
        importance="medium", confidence="medium",
        meta={"content_hash": "c" * 64},
    )
    memories = [
        {"id": good["id"], "importance": "high", "confidence": "high",
         "supporting_sessions": ["s1", "s2"], "days_since_last_hit": 0.0, "body": "NOT_READ"},
        {"id": weak["id"], "importance": "medium", "confidence": "medium",
         "supporting_sessions": ["s1"], "days_since_last_hit": 1000.0},
    ]
    before = json.loads(json.dumps(memories, ensure_ascii=False))
    proposals = neuro.consolidation_candidates(memories)
    assert proposals == [
        {
            "id": "memory:m1", "action": "propose_consolidation", "score": pytest.approx(0.866667),
            "support_sessions": 2, "reason": "threshold_met", "apply": False,
        }
    ]
    assert memories == before
    assert tree(tmp_path) == {}
    assert neuro.consolidation_score(["s1", "s2"], "high", "high", 0.0) == pytest.approx(0.866667)
    assert neuro.consolidation_score(["s1"], "medium", "medium", 1000.0) < 0.70


def test_n13_consolidation_requires_cross_session_or_high_both():
    assert neuro.consolidation_eligible(0.80, 1, "medium", "high") is False
    assert neuro.consolidation_eligible(0.80, 1, "high", "high") is True
    assert neuro.consolidation_eligible(0.80, 2, "medium", "medium") is True
    assert neuro.consolidation_eligible(0.69, 5, "high", "high") is False
    assert neuro.consolidation_score(["s1", "s1"], "high", "high", 0.0) == pytest.approx(
        neuro.consolidation_score(["s1"], "high", "high", 0.0)
    )


def test_n14_myelin_raises_gain_not_sign_or_baseline():
    edge = neuro.make_synapse("page:a", "page:b", "supports", importance="medium")
    assert neuro.effective_weight(0.5, 0.0) == pytest.approx(0.5)
    assert neuro.effective_weight(0.5, 1.0) == pytest.approx(0.75)
    assert neuro.effective_weight(-0.5, 1.0) == pytest.approx(-0.75)
    assert neuro.effective_weight(0.0, 1.0) == 0.0
    edge["myelin"] = 0.98
    updated = neuro.update_myelin(edge, increment=0.05)
    assert updated["myelin"] == 1.0
    assert updated["w"] == edge["w"] and updated["w_base"] == edge["w_base"]
    assert updated["nt"] == edge["nt"] == "glutamate"
    assert edge["myelin"] == 0.98


def test_n15_microglia_only_proposes_and_never_mutates(tmp_path):
    a = make_node("a", title="alpha")
    b = make_node("b", title="beta")
    c = make_node("c", title="gamma", content_hash="d" * 64)
    d = make_node("d", title="delta", content_hash="d" * 64)
    e = make_node("e", title="epsilon")
    low = neuro.make_synapse("page:a", "page:b", "related", importance="medium")
    low["w"] = 0.1
    low["last_active"] = "2020-01-01"
    conflict = neuro.make_synapse("page:c", "page:d", "contradicts", importance="medium")
    graph = neuro.make_graph([a, b, c, d, e], [low, conflict])
    before = json.loads(json.dumps(graph, ensure_ascii=False))
    result = neuro.microglia_candidates(graph, now="2026-12-29", idle_days={low["id"]: 100.0})
    actions = {item["action"] for item in result["candidates"]}
    assert {"prune_candidate", "review_conflict", "review_isolate", "review_duplicate"} <= actions
    assert result["proposal_only"] is True
    assert result["deleted"] == []
    assert graph == before
    assert tree(tmp_path) == {}


# ---------------------------------------------------------------------------
# N16-N23: maintenance, cache, breaker, fallback, persistence and privacy


def test_n16_astrocyte_index_is_deterministic_and_fails_before_writer():
    a = make_node("a", title="alpha")
    b = make_node("b", title="beta")
    edge = neuro.make_synapse("page:a", "page:b", "supports")
    graph = neuro.make_graph([a, b], [edge])
    first = neuro.astrocyte_maintain(graph)
    second = neuro.astrocyte_maintain(graph)
    assert first["index"] == second["index"]
    assert first["index"]["neuron_ids"] == ["page:a", "page:b"]
    assert first["index"]["out_edges"]["page:a"] == [edge["id"]]
    captured: list[dict] = []
    neuro.astrocyte_maintain(graph, writer=captured.append)
    assert captured == [first["index"]]

    called = {"value": False}

    def writer(_payload):
        called["value"] = True

    bad = {"neurons": graph["neurons"], "synapses": [neuro.make_synapse("page:a", "page:ghost", "supports")]}
    with pytest.raises(neuro.NeuroError):
        neuro.astrocyte_maintain(bad, writer=writer)
    assert called["value"] is False


def test_n17_cache_ttl_hash_and_source_mismatch_are_rejected():
    payload = {"nodes": [{"id": "page:a", "title": "Alpha"}]}
    entry = neuro.build_cache_entry(payload, {"page:a": "hash-1"}, ttl_seconds=30, created_at=100.0)
    assert neuro.cache_is_valid(entry, {"page:a": "hash-1"}, now=110.0) is True
    assert neuro.get_valid_cache(entry, {"page:a": "hash-1"}, now=110.0) == payload
    assert neuro.cache_is_valid(entry, {"page:a": "hash-1"}, now=130.0) is True
    assert neuro.cache_is_valid(entry, {"page:a": "hash-1"}, now=130.001) is False
    assert neuro.cache_is_valid(entry, {"page:a": "hash-2"}, now=110.0) is False
    entry["payload"]["nodes"][0]["id"] = "page:other"
    assert neuro.cache_is_valid(entry, {"page:a": "hash-1"}, now=110.0) is False
    assert neuro.cache_is_valid({"cache_hash": "x"}, {"page:a": "hash-1"}, now=110.0) is False
    with pytest.raises(neuro.NeuroError):
        neuro.build_cache_entry({"body": "synthetic private prose"}, {"page:a": "hash-1"})


def test_n18_circuit_breaker_open_half_open_single_probe_close():
    clock = [1000.0]
    breaker = neuro.CircuitBreaker(clock=lambda: clock[0], cooldown_seconds=300.0)
    for _ in range(3):
        assert breaker.allow("cortex") is True
        breaker.record("cortex", ok=False, now=clock[0])
    assert breaker.status("cortex") == "open"
    assert breaker.allow("cortex") is False
    clock[0] += 301.0
    assert breaker.allow("cortex") is True
    assert breaker.status("cortex") == "half_open"
    assert breaker.allow("cortex") is False
    breaker.record("cortex", ok=True, now=clock[0])
    assert breaker.status("cortex") == "closed"
    assert breaker.allow("cortex") is True

    timeout_breaker = neuro.CircuitBreaker(clock=lambda: clock[0])
    assert timeout_breaker.allow("sensory") is True
    timeout_breaker.record("sensory", ok=False, timed_out=True, now=clock[0])
    assert timeout_breaker.status("sensory") == "closed"
    assert timeout_breaker.allow("sensory") is True
    timeout_breaker.record("sensory", ok=False, timed_out=True, now=clock[0])
    assert timeout_breaker.status("sensory") == "open"


def test_n19_engine_exception_degrades_with_static_fallback():
    result = neuro.run_with_fallback(lambda: 1 / 0, fallback=lambda: {"static_snapshot": True})
    assert result["ok"] is False and result["degraded"] is True
    assert result["reason"] == "ZeroDivisionError"
    assert result["fallback"] == {"static_snapshot": True}

    invalid = neuro.activate_with_fallback({"neurons": []}, "alpha", fallback={"legacy": 1})
    assert invalid["degraded"] is True
    assert invalid["fallback"] == {"legacy": 1}

    clock = [0.0]
    breaker = neuro.CircuitBreaker(clock=lambda: clock[0])
    for _ in range(3):
        breaker.record("cortex", ok=False, now=clock[0])
    skipped = neuro.run_with_fallback(lambda: {"should_not_run": True}, fallback="static",
                                      breaker=breaker, region="cortex", now=clock[0])
    assert skipped["degraded"] is True
    assert skipped["reason"] == "circuit_open"
    assert skipped["fallback"] == "static"


def test_n20_atomic_state_idempotent_events_and_backup(tmp_path):
    store = neuro.NeuroStore(tmp_path / "data")
    a, b, edge, graph = pair_graph()
    baseline = neuro.state_from_graph(graph)
    store.save_state(baseline)
    event = make_event()
    receipt = store.feedback(event)
    assert receipt["ok"] is True and receipt["duplicate"] is False
    assert receipt["state"]["revision"] == 1
    weight_after_first = receipt["state"]["synapses"][edge["id"]]["w"]
    assert weight_after_first > baseline["synapses"][edge["id"]]["w"]

    duplicate = store.feedback(event)
    assert duplicate["duplicate"] is True
    assert duplicate["state"]["synapses"][edge["id"]]["w"] == weight_after_first
    assert duplicate["state"]["revision"] == 1
    assert len(store.read_events()) == 1
    assert store.backup_path.exists()
    assert store.state_path.exists()
    validated = json.loads(store.state_path.read_text(encoding="utf-8"))
    neuro.validate_state(validated)
    leftovers = [path.name for path in store.neuro_dir.iterdir() if path.name.endswith(".tmp") or path.name.endswith(".lock")]
    assert leftovers == []
    assert isinstance(store.state_path.read_bytes(), bytes)


def test_n21_corrupt_state_rebuilds_from_baseline_and_kill_switch_skips_action(tmp_path):
    store = neuro.NeuroStore(tmp_path / "data")
    a, b, edge, graph = pair_graph()
    baseline = neuro.state_from_graph(graph)
    store.save_state(baseline)
    store.state_path.write_text("{not-json", encoding="utf-8")
    recovered, status = store.load_state(baseline=baseline, with_status=True)
    assert status["degraded"] is True and status["recovered"] is True
    assert recovered == baseline
    store.save_state(recovered)
    validated, good_status = store.load_state(baseline=baseline, with_status=True)
    assert good_status["degraded"] is False
    assert validated == baseline

    called = {"value": False}

    def action():
        called["value"] = True
        return {"neuro": True}

    killed = neuro.run_if_enabled({"neuro": {"enabled": False}}, action, fallback={"legacy": True})
    assert killed["skipped"] is True and killed["reason"] == "kill_switch"
    assert killed["fallback"] == {"legacy": True}
    assert called["value"] is False
    assert neuro.neuro_enabled({"neuro": {"enabled": "true"}}) is False
    assert neuro.neuro_enabled({}) is False
    assert neuro.run_if_enabled({"neuro": {"enabled": True}}, lambda: {"neuro": True}) == {"neuro": True}
    with pytest.raises(neuro.NeuroStateError):
        store2 = neuro.NeuroStore(tmp_path / "empty")
        store2.load_state()


def test_n22_privacy_rejects_bodies_credentials_and_private_paths():
    with pytest.raises(neuro.NeuroError):
        neuro.build_cache_entry({"nodes": [{"body": "secret prose"}]}, {"page:a": "hash"})
    for bad_path in ("../private.md", "/abs/private.md", "C:/private.md",
                     "vendor/wiki-notes/.scan-cache-knowledge.json", ".env"):
        with pytest.raises(neuro.NeuroError):
            neuro.validate_relative_path(bad_path)
    with pytest.raises(neuro.NeuroError):
        neuro.make_synapse("page:a", "page:b", "supports", source_paths=["../../secret.md"])
    with pytest.raises(neuro.NeuroError):
        neuro.validate_event(make_event(detail="token=abcdef123456"))
    with pytest.raises(neuro.NeuroError):
        neuro.normalize_event({**make_event(), "body": "hidden prose"})
    with pytest.raises(neuro.NeuroError):
        neuro.make_neuron("page:a", title="sk-" + "abcdefghijklmnopqrstuvwxyz123456")
    with pytest.raises(neuro.NeuroError):
        neuro.make_synapse("page:a", "page:b", "supports", evidence="raw-body")

    neuron = make_node("a", title="alpha")
    state = neuro.state_from_graph(neuro.make_graph([neuron], []))
    serialized = json.dumps(state, ensure_ascii=False).lower()
    assert "body" not in serialized and "password" not in serialized and "private.md" not in serialized


def test_date_fields_are_validated_before_storage():
    with pytest.raises(neuro.NeuroError):
        neuro.make_synapse("page:a", "page:b", "supports", last_active="2026-13-40")
    edge = neuro.make_synapse("page:a", "page:b", "supports")
    edge["last_active"] = "2026-02-30"
    with pytest.raises(neuro.NeuroError):
        neuro.validate_synapse(edge)
    bad_event = make_event()
    bad_event["ts"] = "2026-02-30T10:00:00+08:00"
    with pytest.raises(neuro.NeuroError):
        neuro.validate_event(bad_event)
    assert neuro.make_synapse("page:a", "page:b", "supports", last_active="2026-12-29T10:00:00+08:00")


def test_n23_atomic_failure_leaves_no_temp_and_concurrent_events_apply_once(tmp_path, monkeypatch):
    target = tmp_path / "state.json"
    original = tmp_path / "original.json"
    original.write_text('{"ok":true}', encoding="utf-8")

    def failing_replace(_source, _destination):
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(neuro.os, "replace", failing_replace)
    with pytest.raises(OSError):
        neuro.atomic_write_json(target, {"a": 1})
    assert target.exists() is False
    assert original.read_text(encoding="utf-8") == '{"ok":true}'
    assert [path.name for path in tmp_path.iterdir() if path.name.endswith(".tmp")] == []
    monkeypatch.undo()

    store = neuro.NeuroStore(tmp_path / "data")
    a, b, edge, graph = pair_graph()
    baseline = neuro.state_from_graph(graph)
    store.save_state(baseline)
    event = make_event()
    with ThreadPoolExecutor(max_workers=6) as pool:
        receipts = list(pool.map(lambda _index: store.feedback(event), range(6)))
    assert sum(1 for item in receipts if not item["duplicate"]) == 1
    assert sum(1 for item in receipts if item["duplicate"]) == 5
    assert len(store.read_events()) == 1
    final = store.load_state()
    assert final["revision"] == 1
    assert all(item["state"]["synapses"][edge["id"]]["w"] == final["synapses"][edge["id"]]["w"]
               for item in receipts)
    assert not store.lock_path.exists()


# ---------------------------------------------------------------------------
# N26-N27: performance envelope and engine-level end-to-end


def test_n26_1000_nodes_5000_edges_within_budget_and_state_limit():
    nodes = [make_node("n0", title="alpha")]
    for index in range(1, 1000):
        nodes.append(make_node(f"n{index}", title=f"node {index}", region="cortex"))
    kinds = ["supports", "extends", "part_of", "cites", "related"]
    edges = []
    for target in range(1, 1000):
        for offset, kind in enumerate(kinds):
            source = (target + offset) % 1000
            if source == target:
                source = (target + 1) % 1000
            edges.append(
                neuro.make_synapse(f"page:n{source}", f"page:n{target}", kind, confidence="high", importance="high")
            )
    for target, kind in zip(range(6, 11), kinds):
        edges.append(neuro.make_synapse("page:n0", f"page:n{target}", kind, confidence="high", importance="high"))
    assert len(nodes) == 1000 and len(edges) == 5000
    graph = neuro.make_graph(nodes, edges)
    result = neuro.activate(graph, "alpha")
    assert result["degraded"] is False
    assert len(result["fired"]) <= 12
    assert result["expanded_edges"] <= 200
    assert result["elapsed_ms"] <= 250.0, result["elapsed_ms"]
    state = neuro.state_from_graph(graph)
    size = len(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert size <= 2_000_000, size


def test_n27_readonly_activation_then_feedback_then_rollback(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    sentinel = kb / "sentinel.md"
    sentinel.write_text("synthetic immutable page", encoding="utf-8")
    data = tmp_path / "data"
    before_kb = tree(kb)

    a, b, edge, graph = pair_graph()
    result = neuro.activate(graph, "alpha beta gamma")
    assert result["degraded"] is False
    assert "page:b" in result["fired"]
    explanation = result["explanation"]["page:b"]
    assert explanation["threshold"] > 0 and explanation["gain"] >= 0.8
    assert {"path", "inputs", "probability", "bias"} <= set(explanation)
    assert tree(kb) == before_kb
    assert not data.exists()

    store = neuro.NeuroStore(data)
    baseline = neuro.state_from_graph(graph)
    store.save_state(baseline)
    event = make_event(reward=0.8, targets=[edge["id"]], detail="verified useful")
    receipt = store.feedback(event)
    assert receipt["changed"]
    updated = receipt["state"]
    assert updated["synapses"][edge["id"]]["w"] > baseline["synapses"][edge["id"]]["w"]
    assert tree(kb) == before_kb
    assert store.state_path.is_relative_to(data / "neuro")
    assert store.events_path.is_relative_to(data / "neuro")
    assert not store.lock_path.exists()

    rolled = store.rollback_last()
    assert rolled["ok"] is True
    assert rolled["state"] == baseline
    assert store.load_state() == baseline
    assert tree(kb) == before_kb
    assert all(not path.name.endswith(".tmp") for path in store.neuro_dir.iterdir())
    assert (data / "neuro" / "events.jsonl").exists()
