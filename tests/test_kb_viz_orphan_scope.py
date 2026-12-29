"""Orphan-health scope aligned with KB Lint exclusions plus output navigation."""

from __future__ import annotations

from pathlib import Path

from src.kb_viz_data import analyze


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_orphan_scope_skips_high_value_exemptions_and_keeps_outputs(tmp_path):
    root = tmp_path / "vault"
    _write(root / "高价值" / "概念" / "孤立概念.md",
           "---\ntitle: 孤立概念\ntype: concept\n---\n没有链接。\n")
    _write(root / "高价值" / "概念" / "_template.md",
           "---\ntitle: 概念模板\ntype: concept\n---\n没有链接。\n")
    _write(root / "高价值" / "主题" / "_template.md",
           "---\ntitle: 主题模板\ntype: topic\n---\n没有链接。\n")
    _write(root / "高价值" / "画像" / "_记忆健康报告.md", "# 记忆健康报告\n")
    _write(root / "高价值" / "画像" / "记忆系统" / "02_scenes" / "general" / "SCENE.md",
           "---\ntitle: 通用\ntype: memory\n---\n没有链接。\n")
    _write(root / "高价值" / "来源" / "孤立来源.md",
           "---\ntitle: 孤立来源\ntype: source\n---\n没有链接。\n")
    _write(root / "高价值" / "健康检查报告.md", "# 健康检查报告\n")
    _write(root / "模板库" / "自动化" / "logs" / "external_sync" / "round_demo.md",
           "---\ntitle: 同步日志\n---\n没有链接。\n")
    _write(root / "输出" / "任务复盘" / "每日自检_2026-01-01.md",
           "---\ntitle: 每日自检\ntype: report\n---\n没有链接。\n")

    snap = analyze(root)

    assert snap["stats"]["orphans"] == 3
    assert set(snap["health"]["orphans"]) == {
        "模板库/自动化/logs/external_sync/round_demo.md",
        "输出/任务复盘/每日自检_2026-01-01.md",
        "高价值/概念/孤立概念.md",
    }
