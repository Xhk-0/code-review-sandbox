"""Stage 2B integration tests: graph sampling fix, neuro CLI bridge, host/client contracts.

All fixtures are synthetic and isolated under ``tmp_path``. No real knowledge
base content, business records, personal data or credentials are used.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from src import kb_viz_data, kb_viz_neuro_cli, kb_viz_parts

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "src" / "kb_viz_neuro_cli.py"
HOST = ROOT / "src" / "kb_viz_host.js"
CLIENT = ROOT / "src" / "kb_viz_client.js"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _tree_snapshot(root: Path) -> dict[str, bytes | None]:
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): (path.read_bytes() if path.is_file() else None)
        for path in sorted(root.rglob("*"))
    }


def _run_neuro_cli(*args: str) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, "-B", str(CLI), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    payload = json.loads(proc.stdout) if proc.stdout.strip() else {}
    return proc.returncode, payload


def _build_full_synthetic_vault(tmp_path: Path) -> tuple[Path, Path]:
    vault = tmp_path / "vault"
    mem = vault / "高价值" / "画像" / "记忆系统"

    _write(vault / "AGENTS.md", "---\ntitle: 契约规则\ntype: rule\n---\n[[核心概念]]\n")
    _write(vault / "index.md", "---\ntitle: 全局索引\ntype: moc\n---\n- [[核心概念]]\n- [[主题综述]]\n")
    _write(
        vault / "高价值" / "主题" / "MOC-图谱.md",
        "---\ntitle: MOC-图谱\ntype: moc\ntags: [状态/已沉淀]\nupdated: 2026-12-20\n---\n[[核心概念]] [[风险待核实]]\n",
    )
    _write(
        vault / "高价值" / "概念" / "核心概念.md",
        "---\ntitle: 核心概念\ntype: concept\ntags: [状态/已沉淀]\nupdated: 2026-12-25\n---\n"
        "SECRET_PROSE_BODY_MUST_NOT_LEAK 关联 [[主题综述]] 与 [[来源甲]]。\n",
    )
    _write(
        vault / "高价值" / "主题" / "主题综述.md",
        "---\ntitle: 主题综述\ntype: topic\ntags: [状态/已沉淀]\nupdated: 2026-12-24\n---\n扩展 [[核心概念]]。\n",
    )
    _write(
        vault / "高价值" / "概念" / "风险待核实.md",
        "---\ntitle: 风险待核实\ntype: concept\ntags: [状态/待核实]\nupdated: 2026-12-23\n---\n见 [[核心概念]]。\n",
    )
    _write(
        vault / "高价值" / "概念" / "已废弃条目.md",
        "---\ntitle: 已废弃条目\ntype: concept\ntags: [revoked]\nupdated: 2026-12-01\n---\n旧指向 [[核心概念]]。\n",
    )
    _write(
        vault / "高价值" / "来源" / "来源甲.md",
        "---\ntitle: 来源甲\ntype: source\ntags: [状态/已沉淀]\nupdated: 2026-12-22\n---\n支撑 [[核心概念]]。\n",
    )
    _write(
        vault / "模板库" / "工作流" / "标准流程.md",
        "---\ntitle: 标准流程\ntype: template\nupdated: 2026-12-18\n---\n调用 [[核心概念]]。\n",
    )
    _write(
        vault / "输出" / "2026-12-29_演示报告.md",
        "---\ntitle: 演示报告\ntype: report\nupdated: 2026-12-29\n---\n引用 [[核心概念]]。\n",
    )
    _write(
        vault / "原始资料" / "收件箱" / "新笔记.md",
        "---\ntitle: 新笔记\nupdated: 2026-12-29\n---\n[[核心概念]]\n",
    )

    # Read-only memory metadata fixtures (no kb_viz_memory.py calls)
    _write(
        mem / "01_rules" / "rules.json",
        json.dumps(
            {
                "rules": [
                    {"id": "R1", "title": "只读规则基线", "status": "active", "tags": ["状态/已沉淀"]},
                ]
            },
            ensure_ascii=False,
        ),
    )
    _write(
        mem / "02_scenes" / "ops" / "memory.jsonl",
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "m1",
                        "title": "高频巩固记忆",
                        "body": "PRIVATE_MEMORY_BODY_NEVER_EMIT",
                        "status": "active",
                        "importance": "high",
                        "confidence": "high",
                        "supporting_sessions": ["s1", "s2", "s3"],
                        "days_since_last_hit": 1,
                        "updated": "2026-12-28",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "m2",
                        "title": "冲突旧记忆",
                        "status": "active",
                        "importance": "medium",
                        "confidence": "medium",
                        "supporting_sessions": ["s1"],
                        "days_since_last_hit": 120,
                        "contradicts": "m1",
                        "updated": "2026-08-01",
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
    )
    return vault, mem


# ---------------------------------------------------------------------------
# 1. Graph sampling fix & N24 regression


def test_sampling_fix_includes_high_value_pages_and_preserves_n24_metrics(tmp_path):
    vault = tmp_path / "large_vault"
    # Replicate the real KB condition: many 模板库 + 输出 pages that used to crowd out 高价值
    for idx in range(35):
        _write(vault / "模板库" / f"tpl_{idx:03d}.md", f"---\ntitle: 模板{idx}\ntype: template\n---\n[[核心枢纽]]\n")
    for idx in range(95):
        _write(vault / "输出" / f"out_{idx:03d}.md", f"---\ntitle: 输出{idx}\ntype: report\n---\n[[核心枢纽]]\n")
    _write(
        vault / "高价值" / "概念" / "核心枢纽.md",
        "---\ntitle: 核心枢纽\ntype: concept\ntags: [状态/已沉淀]\n---\n[[概念001]] [[概念002]]\n",
    )
    for idx in range(1, 60):
        _write(
            vault / "高价值" / "概念" / f"概念{idx:03d}.md",
            f"---\ntitle: 概念{idx}\ntype: concept\n---\n[[核心枢纽]]\n",
        )
    _write(vault / "高价值" / "概念" / "孤立概念页.md", "---\ntitle: 孤立概念页\ntype: concept\n---\n无链接\n")
    _write(vault / "高价值" / "概念" / "_template.md", "---\ntitle: 模板\n---\n无链接\n")
    _write(vault / "高价值" / "主题" / "_template.md", "---\ntitle: 模板\n---\n无链接\n")

    snap = kb_viz_data.analyze(vault, max_nodes=120, max_edges=400)
    folders_in_nodes = [node["folder"] for node in snap["nodes"]]
    hv_count = sum(1 for folder in folders_in_nodes if folder == "高价值")
    tpl_count = sum(1 for folder in folders_in_nodes if folder == "模板库")
    out_count = sum(1 for folder in folders_in_nodes if folder == "输出")

    assert len(snap["nodes"]) == 120
    assert hv_count >= 60, f"expected 高价值 majority, got {hv_count}"
    assert tpl_count >= 10 and out_count >= 10
    assert snap["nodes"][0]["path"] == "高价值/概念/核心枢纽.md"
    assert len(snap["edges"]) > 50

    # N24 metrics remain intact
    assert snap["stats"]["pages"] == 35 + 95 + 60 + 3
    assert snap["stats"]["orphans"] == 1
    assert snap["health"]["orphans"] == ["高价值/概念/孤立概念页.md"]
    assert snap["stats"]["duplicates"] == 0
    assert snap["stats"]["structural_duplicates"] == 1


# ---------------------------------------------------------------------------
# 2. kb_viz_neuro_cli: read-only guarantees, activation, candidates, feedback, rollback


def test_neuro_cli_readonly_actions_never_write_or_leak_prose(tmp_path):
    vault, mem = _build_full_synthetic_vault(tmp_path)
    data_dir = tmp_path / "plugin_data"
    before_vault = _tree_snapshot(vault)
    before_data = _tree_snapshot(data_dir)

    code_s, status = _run_neuro_cli(
        "status", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir)
    )
    assert code_s == 0 and status["ok"] is True and status["internal_graph"] is True
    assert status["degraded"] is False and status["state_exists"] is False
    assert status["regions"]["cortex"] >= 2
    assert status["regions"]["amygdala"] >= 1
    assert status["regions"]["thalamus"] >= 1
    assert status["regions"]["cerebellum"] >= 1
    assert status["regions"]["motor"] >= 1
    assert status["regions"]["frontal"] >= 1
    assert status["regions"]["hippocampus"] >= 2
    assert status["regions"]["sensory"] >= 1

    code_g, graph = _run_neuro_cli(
        "graph", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir)
    )
    assert code_g == 0 and graph["ok"] is True
    assert len(graph["neurons"]) == status["neuron_count"]
    assert graph["nt_counts"]["gaba"] >= 1

    code_a, act = _run_neuro_cli(
        "activate",
        "--root", str(vault),
        "--memory-root", str(mem),
        "--data-dir", str(data_dir),
        "--query", "核心概念",
    )
    assert code_a == 0 and act["ok"] is True and act["read_only"] is True
    assert "page:高价值/概念/核心概念.md" in act["initial_active"]
    assert "page:高价值/概念/已废弃条目.md" not in act["fired"]

    code_c, cand = _run_neuro_cli(
        "candidates", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir)
    )
    assert code_c == 0 and cand["ok"] is True and cand["proposal_only"] is True and cand["deleted"] == []
    assert any(item["id"] == "memory:ops:m1" for item in cand["consolidation"])

    # Strictly zero writes across vault, memory audit dir, and data_dir
    assert _tree_snapshot(vault) == before_vault
    assert _tree_snapshot(data_dir) == before_data
    assert not (mem / "04_archive").exists()

    # Zero prose/body leakage
    combined = json.dumps([status, graph, act, cand], ensure_ascii=False)
    assert "SECRET_PROSE_BODY_MUST_NOT_LEAK" not in combined
    assert "PRIVATE_MEMORY_BODY_NEVER_EMIT" not in combined


def test_neuro_cli_region_filter_include_history_and_input_validation(tmp_path):
    vault, mem = _build_full_synthetic_vault(tmp_path)
    data_dir = tmp_path / "plugin_data"

    code_r, filtered = _run_neuro_cli(
        "graph", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir), "--region", "cortex"
    )
    assert code_r == 0 and filtered["ok"] is True
    primary_cortex = [node for node in filtered["neurons"] if not node.get("context")]
    assert primary_cortex and all(node["region"] == "cortex" for node in primary_cortex)
    assert filtered["synapses"]

    # Cross-region pathways & memory anchors: hippocampus, frontal, sensory, motor all light up with edges
    for reg in ("hippocampus", "frontal", "sensory", "motor"):
        code_reg, reg_graph = _run_neuro_cli(
            "graph", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir), "--region", reg
        )
        assert code_reg == 0 and reg_graph["ok"] is True
        primary_reg = [node for node in reg_graph["neurons"] if not node.get("context")]
        primary_ids = {node["id"] for node in primary_reg}
        assert primary_reg and all(node["region"] == reg for node in primary_reg), f"missing primary nodes for {reg}"
        assert reg_graph["synapses"], f"expected connected synapses for region {reg}"
        assert all(
            syn["from"] in primary_ids or syn["to"] in primary_ids for syn in reg_graph["synapses"]
        ), f"non-touching edge leaked into {reg} subgraph"

    code_bad_r, bad_r = _run_neuro_cli(
        "graph", "--root", str(vault), "--data-dir", str(data_dir), "--region", "unknown_region"
    )
    assert code_bad_r == 2 and bad_r["ok"] is False

    code_h0, act_default = _run_neuro_cli(
        "activate", "--root", str(vault), "--data-dir", str(data_dir), "--query", "已废弃条目"
    )
    assert code_h0 == 0 and "page:高价值/概念/已废弃条目.md" not in act_default["fired"]

    code_h1, act_hist = _run_neuro_cli(
        "activate", "--root", str(vault), "--data-dir", str(data_dir), "--query", "已废弃条目", "--include-history"
    )
    assert code_h1 == 0 and "page:高价值/概念/已废弃条目.md" in act_hist["fired"]

    code_bad_fb, bad_fb = _run_neuro_cli(
        "feedback", "--root", str(vault), "--data-dir", str(data_dir),
        "--event-id", "evt-bad", "--feedback-action", "delete", "--targets", "e:none",
    )
    assert code_bad_fb == 2 and bad_fb["ok"] is False
    assert not (data_dir / "neuro").exists()


def test_neuro_cli_memory_anchors_connect_hippocampus_and_frontal_readonly(tmp_path):
    vault, mem = _build_full_synthetic_vault(tmp_path)
    _write(
        mem / "记忆系统总览.md",
        "---\ntitle: 记忆系统总览\ntype: topic\n---\n关联 [[核心概念]]。\n",
    )
    _write(
        mem / "01_rules" / "CHANGELOG.md",
        "---\ntitle: 规则变更记录\ntype: rule\n---\n无显式双链。\n",
    )
    _write(
        mem / "02_scenes" / "ops" / "SCENE.md",
        "---\ntitle: ops 场景\ntype: topic\n---\n无显式双链。\n",
    )
    data_dir = tmp_path / "plugin_data"
    before_vault = _tree_snapshot(vault)

    code_h, hippo = _run_neuro_cli(
        "graph", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir), "--region", "hippocampus"
    )
    assert code_h == 0 and hippo["ok"] is True
    hippo_pairs = {(syn["from"], syn["to"]) for syn in hippo["synapses"]}
    assert ("memory:ops:m1", "page:高价值/画像/记忆系统/02_scenes/ops/SCENE.md") in hippo_pairs
    assert ("page:高价值/画像/记忆系统/02_scenes/ops/SCENE.md", "page:高价值/画像/记忆系统/记忆系统总览.md") in hippo_pairs

    code_f, frontal = _run_neuro_cli(
        "graph", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir), "--region", "frontal"
    )
    assert code_f == 0 and frontal["ok"] is True
    frontal_pairs = {(syn["from"], syn["to"]) for syn in frontal["synapses"]}
    assert ("memory:rule:R1", "page:AGENTS.md") in frontal_pairs
    assert ("memory:rule:R1", "page:高价值/画像/记忆系统/01_rules/CHANGELOG.md") in frontal_pairs
    assert ("page:高价值/画像/记忆系统/01_rules/CHANGELOG.md", "page:AGENTS.md") in frontal_pairs

    # Strictly read-only
    assert _tree_snapshot(vault) == before_vault
    assert not (data_dir / "neuro").exists()


def test_neuro_cli_region_display_cropped_counts_context_neighbors_and_tiny_limit(tmp_path):
    vault = tmp_path / "crop_vault"
    data_dir = tmp_path / "plugin_data"
    links = " ".join(f"[[概念{idx:02d}]]" for idx in range(10))
    _write(vault / "index.md", f"---\ntitle: 索引\ntype: moc\n---\n{links}\n")
    for idx in range(10):
        _write(vault / "高价值" / "概念" / f"概念{idx:02d}.md", f"---\ntitle: 概念{idx:02d}\ntype: concept\n---\n")

    # 1 primary thalamus node + 10 cross-region cortex neighbors -> cropped to 6 total (1 + 5)
    code1, g1 = _run_neuro_cli(
        "graph", "--root", str(vault), "--data-dir", str(data_dir), "--region", "thalamus", "--max-nodes", "6"
    )
    assert code1 == 0 and g1["ok"] is True
    prim1 = [n for n in g1["neurons"] if not n.get("context")]
    ctx1 = [n for n in g1["neurons"] if n.get("context")]
    assert len(prim1) == 1 and len(ctx1) == 5
    assert g1["display_cropped"] is True

    # Tiny display_limit (<4) omits cross-region neighbors -> still reports display_cropped=True
    code2, g2 = _run_neuro_cli(
        "graph", "--root", str(vault), "--data-dir", str(data_dir), "--region", "thalamus", "--max-nodes", "2"
    )
    assert code2 == 0 and g2["ok"] is True
    assert len(g2["neurons"]) == 1 and g2["display_cropped"] is True

    # Large enough limit fits all 1 primary + 10 neighbors + all 10 edges -> display_cropped=False
    code3, g3 = _run_neuro_cli(
        "graph", "--root", str(vault), "--data-dir", str(data_dir), "--region", "thalamus", "--max-nodes", "20"
    )
    assert code3 == 0 and g3["ok"] is True
    assert len(g3["neurons"]) == 11 and len(g3["synapses"]) == 10
    assert g3["display_cropped"] is False


def test_neuro_cli_uses_full_internal_graph_while_cropping_graph_display(tmp_path):
    vault = tmp_path / "full_vault"
    data_dir = tmp_path / "plugin_data"
    _write(vault / "AGENTS.md", "---\ntitle: 规则契约\ntype: rule\n---\n[[核心中心]]\n")
    _write(vault / "index.md", "---\ntitle: 索引\ntype: moc\n---\n[[核心中心]]\n")
    _write(vault / "原始资料" / "收件箱" / "新条目.md", "---\ntitle: 新条目\n---\n[[核心中心]]\n")
    _write(vault / "高价值" / "概念" / "核心中心.md", "---\ntitle: 核心中心\ntype: concept\n---\n")
    for idx in range(50):
        _write(vault / "高价值" / "概念" / f"概念_{idx:03d}.md", f"---\ntitle: 概念_{idx:03d}\ntype: concept\n---\n[[核心中心]]\n")
    for idx in range(40):
        _write(vault / "输出" / f"报告_{idx:03d}.md", f"---\ntitle: 报告_{idx:03d}\ntype: report\n---\n[[核心中心]]\n")
    # Isolated deep concept that will be outside a small display crop (max_nodes=25)
    _write(vault / "高价值" / "概念" / "冷门深层概念.md", "---\ntitle: 冷门深层概念\ntype: concept\n---\n独立条目\n")

    code_s, status = _run_neuro_cli("status", "--root", str(vault), "--data-dir", str(data_dir), "--max-nodes", "25")
    assert code_s == 0 and status["internal_graph"] is True
    assert status["neuron_count"] == 95
    assert status["regions"]["sensory"] == 1
    assert status["regions"]["frontal"] == 1

    code_g, graph = _run_neuro_cli("graph", "--root", str(vault), "--data-dir", str(data_dir), "--max-nodes", "25")
    assert code_g == 0 and graph["internal_graph"] is True
    assert graph["internal_neuron_count"] == 95
    assert graph["display_cropped"] is True
    assert len(graph["neurons"]) == 25
    # All populated regions (including sensory, frontal, motor, thalamus, cortex) stay represented with edges
    shown_regions = {node["region"] for node in graph["neurons"]}
    assert {"sensory", "frontal", "motor", "thalamus", "cortex"}.issubset(shown_regions)
    shown_by_id = {node["id"]: node["region"] for node in graph["neurons"]}
    edge_regions = {shown_by_id[syn["from"]] for syn in graph["synapses"] if syn["from"] in shown_by_id} | {
        shown_by_id[syn["to"]] for syn in graph["synapses"] if syn["to"] in shown_by_id
    }
    assert {"sensory", "frontal", "motor", "thalamus", "cortex"}.issubset(edge_regions)

    code_a, act = _run_neuro_cli(
        "activate", "--root", str(vault), "--data-dir", str(data_dir), "--max-nodes", "25", "--query", "冷门深层概念"
    )
    assert code_a == 0 and "page:高价值/概念/冷门深层概念.md" in act["fired"]


def test_neuro_cli_explicit_feedback_idempotency_corrupt_fallback_and_rollback(tmp_path):
    vault, mem = _build_full_synthetic_vault(tmp_path)
    data_dir = tmp_path / "plugin_data"
    before_vault = _tree_snapshot(vault)

    code_g, graph = _run_neuro_cli(
        "graph", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir)
    )
    assert code_g == 0 and graph["synapses"]
    target_edge = graph["synapses"][0]
    edge_id = target_edge["id"]
    w0 = target_edge["w"]

    code_f1, fb1 = _run_neuro_cli(
        "feedback",
        "--root", str(vault),
        "--memory-root", str(mem),
        "--data-dir", str(data_dir),
        "--event-id", "evt-2b-1",
        "--feedback-action", "reinforce",
        "--targets", edge_id,
        "--reward", "0.8",
        "--actor", "user",
    )
    assert code_f1 == 0 and fb1["ok"] is True and fb1["duplicate"] is False and fb1["revision"] == 1
    assert fb1["changed"] and abs(fb1["changed"][0]["new"]) > abs(w0)

    # Idempotent replay
    code_f2, fb2 = _run_neuro_cli(
        "feedback",
        "--root", str(vault),
        "--memory-root", str(mem),
        "--data-dir", str(data_dir),
        "--event-id", "evt-2b-1",
        "--feedback-action", "reinforce",
        "--targets", edge_id,
        "--reward", "0.8",
    )
    assert code_f2 == 0 and fb2["duplicate"] is True and fb2["revision"] == 1

    # Explicit inhibit feedback
    code_f3, fb3 = _run_neuro_cli(
        "feedback",
        "--root", str(vault),
        "--memory-root", str(mem),
        "--data-dir", str(data_dir),
        "--event-id", "evt-2b-2",
        "--feedback-action", "inhibit",
        "--targets", edge_id,
        "--reward", "0.5",
    )
    assert code_f3 == 0 and fb3["ok"] is True and fb3["revision"] == 2

    # Rollback restores revision 1
    code_rb, rb = _run_neuro_cli("rollback", "--data-dir", str(data_dir))
    assert code_rb == 0 and rb["ok"] is True and rb["revision"] == 1

    # Corrupt state.json degrades gracefully on read-only calls without crashing
    state_file = data_dir / "neuro" / "state.json"
    state_file.write_text("{corrupt-json", encoding="utf-8")
    code_deg, deg = _run_neuro_cli(
        "status", "--root", str(vault), "--memory-root", str(mem), "--data-dir", str(data_dir)
    )
    assert code_deg == 0 and deg["ok"] is True and deg["degraded"] is True and deg["reason"] == "state_corrupt"

    # Vault and memory remain completely untouched
    assert _tree_snapshot(vault) == before_vault
    assert set(p.name for p in data_dir.iterdir()) == {"neuro"}


def test_neuro_cli_feedback_works_after_new_kb_edge_added(tmp_path):
    vault, mem = _build_full_synthetic_vault(tmp_path)
    data_dir = tmp_path / "plugin_data"

    _, graph1 = _run_neuro_cli("graph", "--root", str(vault), "--data-dir", str(data_dir))
    first_edge = graph1["synapses"][0]["id"]
    code1, _ = _run_neuro_cli(
        "feedback", "--root", str(vault), "--data-dir", str(data_dir),
        "--event-id", "evt-init", "--feedback-action", "reinforce", "--targets", first_edge,
    )
    assert code1 == 0

    # Add a brand-new KB page linking to 核心概念 after state.json already exists
    _write(
        vault / "高价值" / "概念" / "新增节点.md",
        "---\ntitle: 新增节点\ntype: concept\nupdated: 2026-12-29\n---\n[[核心概念]]\n",
    )
    _, graph2 = _run_neuro_cli("graph", "--root", str(vault), "--data-dir", str(data_dir))
    new_edge = next(syn["id"] for syn in graph2["synapses"] if "新增节点.md" in syn["from_path"])
    code2, fb2 = _run_neuro_cli(
        "feedback", "--root", str(vault), "--data-dir", str(data_dir),
        "--event-id", "evt-new-edge", "--feedback-action", "reinforce", "--targets", new_edge,
    )
    assert code2 == 0 and fb2["ok"] is True and fb2["changed"]


# ---------------------------------------------------------------------------
# 3. Host / Client / Parts 2B contracts & Node.js syntax verification (N25)


def test_2b_host_client_parts_contracts_and_no_view_neuro():
    host_src = HOST.read_text(encoding="utf-8")
    for token in [
        "kb_viz_neuro_cli.py",
        "neuroCli",
        "NEURO_ACTIONS",
        "NEURO_READ_ACTIONS",
        "neuro: Schema.object(",
        "neuroEnabled",
        "isNeuroEnabled",
        "kill_switch",
        "`${ROUTE}/neuro`",
        "kb_viz_neuro",
        "blockedOrigin",
        "jsonContentType",
    ]:
        assert token in host_src, token
    # Maintainer decision 2026-12-29: keep feedback/rollback available on the agent tool.
    neuro_tool_block = host_src.split("name: 'kb_viz_neuro'", 1)[1].split(
        "if (typeof off === 'function')", 1
    )[0]
    assert "enum: ['status', 'graph', 'activate', 'candidates', 'feedback', 'rollback']" in neuro_tool_block
    for token in ["event_id", "feedback_action", "targets", "reward", "session", "detail"]:
        assert token in neuro_tool_block, token
    assert "shell: true" not in host_src
    assert "eval(" not in host_src

    client_src = CLIENT.read_text(encoding="utf-8")
    for token in [
        "NEURO_API = '/plugins/dsh-kb-viz/neuro'",
        "function neuroGet(",
        "function neuroPost(",
        "基础星图",
        "类脑分区",
        "神经激活",
        "有用·强化",
        "无关·抑制",
        "撤销上次反馈",
        "候选提案",
        "['graph', '关系图', 'view-graph']",
        "neuroKeyOf",
        "selectRegion",
        "loadNeuroGraph(normalized)",
        "activateReqSeqRef",
        "clearActivation",
        "regionFilterRef",
    ]:
        assert token in client_src, token
    assert "view-neuro" not in client_src
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", client_src)
    assert "http://" not in client_src and "https://" not in client_src

    part_ids = {item["id"] for item in kb_viz_parts.CATALOG}
    assert "view-graph" in part_ids
    assert "view-neuro" not in part_ids


def test_2b_js_syntax_check_with_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    client_check = subprocess.run([node, "--check", str(CLIENT)], capture_output=True, text=True)
    assert client_check.returncode == 0, client_check.stderr

    # kb_viz_host.js uses ESM imports; verify syntax via module parsing without executing imports.
    host_code = HOST.read_text(encoding="utf-8")
    host_check = subprocess.run(
        [node, "--input-type=module", "--check"],
        input=host_code,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert host_check.returncode == 0, host_check.stderr

    # Verify dual-compat kill switch helper logic (neuro.enabled and neuroEnabled) directly in Node.
    match = re.search(r"export function isNeuroEnabled\([\s\S]*?\n\}", host_code)
    assert match is not None
    helper_js = match.group(0).replace("export ", "") + """
const assert = (cond, msg) => { if (!cond) throw new Error(msg); };
assert(isNeuroEnabled({ neuro: { enabled: true }, neuroEnabled: true }, {}) === true, 'default true');
assert(isNeuroEnabled({ neuro: { enabled: false }, neuroEnabled: true }, {}) === false, 'cfg.neuro.enabled false');
assert(isNeuroEnabled({ neuro: { enabled: true }, neuroEnabled: false }, {}) === false, 'cfg.neuroEnabled false');
assert(isNeuroEnabled({ neuro: { enabled: true }, neuroEnabled: true }, { neuro: { enabled: false } }) === false, 'raw neuro.enabled false');
assert(isNeuroEnabled({ neuro: { enabled: true }, neuroEnabled: true }, { neuroEnabled: false }) === false, 'raw neuroEnabled false');
"""
    helper_check = subprocess.run([node, "-e", helper_js], capture_output=True, text=True, encoding="utf-8")
    assert helper_check.returncode == 0, helper_check.stderr


def test_2b_client_initial_race_and_region_switch_activation_cleanup():
    """Execute StarGraph from kb_viz_client.js in Node with deferred fetch to verify P1-1 & P1-2."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")

    harness = r"""
const fs = require('fs');
const vm = require('vm');
const assert = (cond, msg) => { if (!cond) throw new Error(msg); };

const clientCode = fs.readFileSync(process.argv[1], 'utf8');

// Minimal synchronous React hooks harness supporting StarGraph component execution
let currentHooks = [];
let hookIdx = 0;
let pendingEffects = [];
let cleanups = [];
let scheduled = false;
let lastTree = null;
let rootRenderFn = null;

function depsChanged(prev, next) {
  if (!prev || !next) return true;
  if (prev.length !== next.length) return true;
  for (let i = 0; i < prev.length; i += 1) {
    if (!Object.is(prev[i], next[i])) return true;
  }
  return false;
}

const React = {
  createElement(type, props, ...children) {
    return { type, props: Object.assign({}, props || {}, { children }) };
  },
  useState(init) {
    const idx = hookIdx++;
    if (currentHooks.length <= idx) {
      currentHooks.push(typeof init === 'function' ? init() : init);
    }
    const setState = val => {
      const next = typeof val === 'function' ? val(currentHooks[idx]) : val;
      if (!Object.is(currentHooks[idx], next)) {
        currentHooks[idx] = next;
        scheduleRender();
      }
    };
    return [currentHooks[idx], setState];
  },
  useRef(init) {
    const idx = hookIdx++;
    if (currentHooks.length <= idx) currentHooks.push({ current: init });
    return currentHooks[idx];
  },
  useMemo(fn, deps) {
    const idx = hookIdx++;
    const prev = currentHooks[idx];
    if (!prev || depsChanged(prev.deps, deps)) {
      const value = fn();
      currentHooks[idx] = { value, deps };
      return value;
    }
    return prev.value;
  },
  useCallback(fn, deps) {
    return React.useMemo(() => fn, deps);
  },
  useEffect(fn, deps) {
    const idx = hookIdx++;
    const prev = currentHooks[idx];
    if (!prev || depsChanged(prev.deps, deps)) {
      currentHooks[idx] = { deps };
      pendingEffects.push({ idx, fn });
    }
  },
};

function renderNow() {
  scheduled = false;
  hookIdx = 0;
  pendingEffects = [];
  lastTree = rootRenderFn();
  const effects = pendingEffects.slice();
  pendingEffects = [];
  effects.forEach(({ idx, fn }) => {
    if (typeof cleanups[idx] === 'function') cleanups[idx]();
    cleanups[idx] = fn();
  });
}

function scheduleRender() {
  if (!scheduled) scheduled = true;
}

async function flush() {
  for (let i = 0; i < 8; i += 1) {
    await new Promise(r => setImmediate(r));
    if (scheduled) renderNow();
  }
}

function findAll(node, pred, out = []) {
  if (!node || typeof node !== 'object') return out;
  if (Array.isArray(node)) {
    node.forEach(item => findAll(item, pred, out));
    return out;
  }
  if (pred(node)) out.push(node);
  if (node.props && node.props.children) findAll(node.props.children, pred, out);
  return out;
}

function textOf(node) {
  if (node === null || node === undefined || typeof node === 'boolean') return '';
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (node.props && node.props.children) return textOf(node.props.children);
  return '';
}

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

const requests = [];
function fakeFetch(url) {
  const d = deferred();
  requests.push({ url: String(url), d });
  return d.promise.then(payload => ({
    ok: true,
    status: 200,
    json: () => Promise.resolve(payload),
  }));
}

let StarGraphComp = null;
const sandbox = {
  console,
  Promise,
  setTimeout,
  clearTimeout,
  Map, Set, Object, Array, Math, Number, String, Boolean, Date, RegExp, JSON,
  encodeURIComponent,
  fetch: fakeFetch,
  document: {
    documentElement: {},
    body: {},
    getElementById: () => null,
    createElement: () => ({ style: {}, setAttribute: () => {}, appendChild: () => {} }),
    head: { appendChild: () => {} },
  },
  window: {
    addEventListener: () => {},
    removeEventListener: () => {},
    matchMedia: () => null,
    __ModuleLoader__: {
      load(def) {
        // Expose StarGraph cleanly via eval inside the factory wrapper? No: load module and intercept Panel.
        const mod = def.factory(name => {
          if (name === 'react') return React;
          return {};
        });
        // Grab StarGraph from Panel render tree by rendering Panel once? Simpler: evaluate factory with instrumentation in sandbox only.
        sandbox.__loadedMod = mod;
      },
    },
  },
};

// Load kb_viz_client.js unmodified, and expose StarGraph only inside test VM by wrapping factory source cleanly
const patchedForTest = clientCode.replace(
  /return \{\r?\n(\s+)inject: \['slots'\],/,
  "window.__TEST_STAR_GRAPH__ = StarGraph;\n  return {\n$1inject: ['slots'],"
);
assert(patchedForTest !== clientCode, 'failed to locate return block in kb_viz_client.js');
vm.runInNewContext(patchedForTest, sandbox);
StarGraphComp = sandbox.window.__TEST_STAR_GRAPH__;
assert(typeof StarGraphComp === 'function', 'StarGraph function not captured');

const baseSnap = {
  root: 'C:\\vault',
  nodes: [
    { path: '高价值/概念/核心.md', title: '核心', name: '核心', type: 'concept', in: 2, out: 1 },
    { path: '高价值/来源/来源A.md', title: '来源A', name: '来源A', type: 'source', in: 1, out: 1 },
  ],
  edges: [
    { from: '高价值/概念/核心.md', to: '高价值/来源/来源A.md' },
  ],
};

const allGraphPayload = {
  ok: true,
  degraded: false,
  reason: 'baseline_only',
  regions: { cortex: 10, hippocampus: 2, motor: 2, frontal: 2, sensory: 2, thalamus: 1, amygdala: 1, cerebellum: 1 },
  neurons: [
    { id: 'page:高价值/概念/核心.md', kind: 'page', title: '全脑节点', region: 'cortex', path: '高价值/概念/核心.md', out: 1, in: 1, context: false },
    { id: 'page:高价值/来源/来源A.md', kind: 'page', title: '全脑来源', region: 'cortex', path: '高价值/来源/来源A.md', out: 1, in: 1, context: false },
  ],
  synapses: [
    { id: 'e:all', from: 'page:高价值/概念/核心.md', to: 'page:高价值/来源/来源A.md', from_path: '高价值/概念/核心.md', to_path: '高价值/来源/来源A.md', kind: 'cites', nt: 'glutamate', w: 0.6, w_eff: 0.6 },
  ],
};

const hippoPayload = {
  ok: true,
  degraded: false,
  reason: 'baseline_only',
  region_filter: 'hippocampus',
  regions: allGraphPayload.regions,
  neurons: [
    { id: 'memory:ops:m1', kind: 'memory', title: '海马记忆1', region: 'hippocampus', path: '高价值/画像/记忆系统/02_scenes/ops/memory.jsonl', out: 1, in: 0, context: false },
    { id: 'page:高价值/画像/记忆系统/02_scenes/ops/SCENE.md', kind: 'page', title: 'ops场景', region: 'hippocampus', path: '高价值/画像/记忆系统/02_scenes/ops/SCENE.md', out: 1, in: 1, context: false },
    { id: 'page:高价值/画像/记忆系统/记忆系统总览.md', kind: 'page', title: '记忆系统总览', region: 'cortex', path: '高价值/画像/记忆系统/记忆系统总览.md', out: 0, in: 1, context: true },
  ],
  synapses: [
    { id: 'e:h1', from: 'memory:ops:m1', to: 'page:高价值/画像/记忆系统/02_scenes/ops/SCENE.md', from_path: '高价值/画像/记忆系统/02_scenes/ops/memory.jsonl', to_path: '高价值/画像/记忆系统/02_scenes/ops/SCENE.md', kind: 'part_of', nt: 'glutamate', w: 0.6, w_eff: 0.6 },
    { id: 'e:h2', from: 'page:高价值/画像/记忆系统/02_scenes/ops/SCENE.md', to: 'page:高价值/画像/记忆系统/记忆系统总览.md', from_path: '高价值/画像/记忆系统/02_scenes/ops/SCENE.md', to_path: '高价值/画像/记忆系统/记忆系统总览.md', kind: 'part_of', nt: 'glutamate', w: 0.6, w_eff: 0.6 },
  ],
};

const motorPayload = {
  ok: true,
  degraded: false,
  reason: 'baseline_only',
  region_filter: 'motor',
  regions: allGraphPayload.regions,
  neurons: [
    { id: 'page:输出/报告.md', kind: 'page', title: '运动报告', region: 'motor', path: '输出/报告.md', out: 1, in: 0, context: false },
    { id: 'page:高价值/概念/核心.md', kind: 'page', title: '核心', region: 'cortex', path: '高价值/概念/核心.md', out: 0, in: 1, context: true },
  ],
  synapses: [
    { id: 'e:m1', from: 'page:输出/报告.md', to: 'page:高价值/概念/核心.md', from_path: '输出/报告.md', to_path: '高价值/概念/核心.md', kind: 'supports', nt: 'glutamate', w: 0.8, w_eff: 0.8 },
  ],
};

const activatePayload = {
  ok: true,
  read_only: true,
  initial_active: ['memory:ops:m1'],
  fired: ['page:高价值/画像/记忆系统/02_scenes/ops/SCENE.md'],
  expanded_edges: 2,
  num_hops: 1,
  elapsed_ms: 12,
  nodes: {
    'memory:ops:m1': hippoPayload.neurons[0],
    'page:高价值/画像/记忆系统/02_scenes/ops/SCENE.md': hippoPayload.neurons[1],
  },
  explanation: {},
  conflict_candidates: [],
};

(async () => {
  rootRenderFn = () => StarGraphComp({ snap: baseSnap });
  renderNow();

  // Initial mount fired action=graph (requests[0]), keep it unresolved to simulate slow initial load
  assert(requests.length === 1 && requests[0].url.includes('action=graph') && !requests[0].url.includes('region='), 'expected initial graph request');
  const slowInitialReq = requests[0];

  // Switch to 类脑分区 (triggers loadNeuroGraph('') + loadCandidates)
  const neuroBtn = findAll(lastTree, n => n.props && n.props.label === '类脑分区')[0];
  assert(neuroBtn, 'missing 类脑分区 button');
  neuroBtn.props.onClick();
  await flush();

  // Resolve the neuro-mode graph load so region buttons render with counts, still keeping slowInitialReq pending!
  const modeGraphReq = requests.find(r => r !== slowInitialReq && r.url.includes('action=graph'));
  const candReq = requests.find(r => r.url.includes('action=candidates'));
  if (candReq) candReq.d.resolve({ ok: true, consolidation: [], microglia: [] });
  modeGraphReq.d.resolve(allGraphPayload);
  await flush();

  // Click 海马体 region filter
  const hippoBtn = findAll(lastTree, n => n.props && typeof n.props.label === 'string' && n.props.label.startsWith('海马体'))[0];
  assert(hippoBtn, 'missing 海马体 button');
  hippoBtn.props.onClick();
  await flush();

  const hippoReq = requests.find(r => r.url.includes('region=hippocampus'));
  assert(hippoReq, 'clicking 海马体 must request action=graph&region=hippocampus');
  hippoReq.d.resolve(hippoPayload);
  await flush();
  assert(textOf(lastTree).includes('节点 3') && textOf(lastTree).includes('边 2'), 'expected hippocampus 3 nodes / 2 edges before late initial resolve');

  // P1-1 check: resolve stale initial request LATE -> must NOT overwrite hippocampus (3 nodes / 2 edges) with all-regions (2 nodes / 1 edge)
  slowInitialReq.d.resolve(allGraphPayload);
  await flush();
  assert(textOf(lastTree).includes('节点 3') && textOf(lastTree).includes('边 2'), 'P1-1 FAILED: stale initial graph response overwrote selected region!');

  // P1-2a check: run 神经激活, confirm activation banner appears, then switch to 运动输出 -> activation must be cleared!
  const queryInput = findAll(lastTree, n => n.type === 'input' && n.props && n.props['aria-label'] === '神经激活查询')[0];
  assert(queryInput, 'missing 神经激活查询 input');
  queryInput.props.onChange({ target: { value: '海马' } });
  await flush();
  const actBtn = findAll(lastTree, n => n.props && n.props.label === '神经激活')[0];
  assert(actBtn, 'missing 神经激活 button');
  actBtn.props.onClick();
  await flush();
  const actReq1 = requests.filter(r => r.url.includes('action=activate')).pop();
  assert(actReq1, 'expected activate request 1');
  actReq1.d.resolve(activatePayload);
  await flush();
  assert(textOf(lastTree).includes('只读检索不改写权重'), 'expected activation banner after activate');

  const motorBtn = findAll(lastTree, n => n.props && typeof n.props.label === 'string' && n.props.label.startsWith('运动输出'))[0];
  assert(motorBtn, 'missing 运动输出 button');
  motorBtn.props.onClick();
  await flush();
  const motorReq = requests.find(r => r.url.includes('region=motor'));
  assert(motorReq, 'expected motor graph request');
  motorReq.d.resolve(motorPayload);
  await flush();
  assert(!textOf(lastTree).includes('只读检索不改写权重'), 'P1-2a FAILED: stale activation was not cleared on region switch!');

  // P1-2b check: start in-flight activate, switch region BEFORE it resolves, then resolve late -> must stay cleared!
  const actBtn2 = findAll(lastTree, n => n.props && n.props.label === '神经激活')[0];
  actBtn2.props.onClick();
  await flush();
  const actReq2 = requests.filter(r => r.url.includes('action=activate')).pop();
  assert(actReq2 && actReq2 !== actReq1, 'expected in-flight activate request 2');

  const frontalBtn = findAll(lastTree, n => n.props && typeof n.props.label === 'string' && n.props.label.startsWith('额叶'))[0];
  frontalBtn.props.onClick();
  await flush();
  const frontalReq = requests.find(r => r.url.includes('region=frontal'));
  frontalReq.d.resolve(motorPayload);
  actReq2.d.resolve(activatePayload);
  await flush();
  assert(!textOf(lastTree).includes('只读检索不改写权重'), 'P1-2b FAILED: stale in-flight activation landed after region switch!');

  console.log('CLIENT_BEHAVIOR_TESTS_OK');
})().catch(err => {
  console.error(err);
  process.exit(1);
});
"""
    proc = subprocess.run(
        [node, "-e", harness, str(CLIENT)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert proc.returncode == 0, f"STDOUT={proc.stdout}\nSTDERR={proc.stderr}"
    assert "CLIENT_BEHAVIOR_TESTS_OK" in proc.stdout
