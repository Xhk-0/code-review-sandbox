"""Synthetic-fixture tests for the knowledge-base visualization analyzer."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from src.kb_viz_data import analyze, extract_wikilinks, parse_frontmatter

SRC = Path(__file__).resolve().parents[1] / "src" / "kb_viz_data.py"


def make_vault(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    (root / "高价值" / "概念").mkdir(parents=True)
    (root / "高价值" / "来源").mkdir(parents=True)
    (root / "高价值" / "概念" / "甲.md").write_text(
        "---\ntitle: 甲\n type: concept\ntags: [领域/知识管理, 状态/已沉淀]\ncreated: 2026-01-01\n---\n"
        "见 [[乙]] 与 [[不存在]]。\n```\n[[代码块忽略]]\n```\n",
        encoding="utf-8",
    )
    (root / "高价值" / "来源" / "乙.md").write_text(
        "---\ntitle: 乙\ntype: source\ntags: [领域/知识管理]\n---\n回指 [[甲]]。\n",
        encoding="utf-8",
    )
    (root / "index.md").write_text("- [[甲]]\n", encoding="utf-8")
    (root / ".hidden").mkdir()
    (root / ".hidden" / "跳过.md").write_text("[[甲]]", encoding="utf-8")
    return root


def test_parse_frontmatter_and_links():
    fm = parse_frontmatter("---\ntitle: A\ntype: concept\ntags: [x, y]\n---\nbody")
    assert fm["title"] == "A"
    assert fm["type"] == "concept"
    assert fm["tags"] == ["x", "y"]
    assert extract_wikilinks("见 [[甲|别名]] 与 [[乙#小节]]\n```\n[[忽略]]\n```") == ["甲", "乙"]


def test_analyze_counts_and_health(tmp_path):
    root = make_vault(tmp_path)
    snap = analyze(root)
    assert snap["stats"]["pages"] == 3  # index.md + 甲 + 乙
    assert snap["stats"]["types"]["concept"] == 1
    assert snap["stats"]["types"]["source"] == 1
    assert snap["stats"]["edges"] == 3  # index→甲, 甲→乙, 乙→甲
    assert snap["stats"]["red_links"] == 1
    assert snap["health"]["red_links"][0]["target"] == "不存在"
    assert snap["stats"]["index_covered"] == 1
    assert snap["stats"]["index_missing"] == 2
    assert snap["stats"]["orphans"] == 0
    assert all("代码块忽略" not in json.dumps(snap) for _ in [0])


def test_cli_outputs_json_and_rejects_missing_root(tmp_path):
    root = make_vault(tmp_path)
    ok = subprocess.run(
        [sys.executable, str(SRC), "--root", str(root)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(ok.stdout)["stats"]["pages"] == 3
    bad = subprocess.run(
        [sys.executable, str(SRC), "--root", str(tmp_path / "nope")],
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 2
