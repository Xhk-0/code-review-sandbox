"""Duplicate-name health scope: structural same-name groups are separate."""

from __future__ import annotations

from pathlib import Path

from src.kb_viz_data import analyze


def _write(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\ntitle: demo\n---\n", encoding="utf-8")


def test_structural_duplicates_are_separated_from_actionable_duplicates(tmp_path):
    root = tmp_path / "vault"
    _write(root / "高价值" / "概念" / "同名页.md")
    _write(root / "高价值" / "主题" / "同名页.md")
    _write(root / "高价值" / "概念" / "_template.md")
    _write(root / "高价值" / "主题" / "_template.md")
    _write(root / "高价值" / "画像" / "记忆系统" / "02_scenes" / "general" / "SCENE.md")
    _write(root / "高价值" / "画像" / "记忆系统" / "02_scenes" / "kb-ops" / "SCENE.md")

    snap = analyze(root)

    assert snap["stats"]["duplicates"] == 1
    assert snap["stats"]["structural_duplicates"] == 2
    assert [group["name"] for group in snap["health"]["duplicates"]] == ["同名页"]
    assert {group["name"] for group in snap["health"]["structural_duplicates"]} == {
        "_template",
        "SCENE",
    }
