"""Synthetic-fixture tests for the four-layer memory system."""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from src import kb_viz_memory as memory


def initialized(tmp_path: Path) -> Path:
    root = tmp_path / "memory"
    assert memory.init_root(str(root))["ok"] is True
    return root


def test_init_verify_and_status(tmp_path):
    root = initialized(tmp_path)
    for rel in ("01_rules/rules.json", "02_scenes/scenes.json", "03_board/todos.jsonl",
                "03_board/BOARD.md", "04_archive/sessions.jsonl", "04_archive/backups/index.jsonl"):
        assert (root / rel).is_file(), rel
    assert (root / "02_scenes" / "general" / "SCENE.md").is_file()
    verified = memory.verify_root(str(root))
    assert verified["ok"] is True, verified
    stats = memory.status(str(root))
    assert stats["ok"] is True
    assert stats["rules"] >= 1 and stats["scenes"] >= 1


def test_scene_isolation_and_archive(tmp_path):
    root = initialized(tmp_path)
    assert memory.scene_add(str(root), "kb-viz", "插件开发")["ok"] is True
    assert memory.scene_add(str(root), "kb-ops", "知识库运维")["ok"] is True
    assert memory.scene_add(str(root), "kb-viz", "重复")["ok"] is False
    first = memory.memory_add(str(root), "kb-viz", "插件具备 11 个零件", "fact", source="review", tags="plugin,ui")
    second = memory.memory_add(str(root), "kb-ops", "知识库 Lint 必跑", "decision", source="AGENTS")
    assert first["ok"] and second["ok"]
    assert first["entry"]["id"] != second["entry"]["id"]
    only_viz = memory.memory_list(str(root), "kb-viz")
    assert only_viz["count"] == 1 and only_viz["entries"][0]["scene_id"] == "kb-viz"
    assert memory.memory_list(str(root), "kb-ops")["count"] == 1
    unknown = memory.memory_add(str(root), "no-such-scene", "x")
    assert unknown["ok"] is False and unknown["error"] == "unknown-scene"

    archived = memory.memory_archive(str(root), "kb-viz", first["entry"]["id"], "任务完成，转入归档")
    assert archived["ok"] is True
    assert memory.memory_list(str(root), "kb-viz")["count"] == 0
    archived_rows = memory._read_jsonl(root / "04_archive" / "archive_memories.jsonl")
    assert archived_rows[0]["scene_id"] == "kb-viz" and archived_rows[0]["status"] == "archived"

    # Deliberately corrupt isolation: a kb-ops file containing kb-viz's scene_id.
    with (root / "02_scenes" / "kb-ops" / "memory.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"id": "M-BAD-1", "scene_id": "kb-viz", "type": "fact",
                                 "content": "cross scene", "status": "active"}, ensure_ascii=False) + "\n")
    broken = memory.verify_root(str(root))
    assert broken["ok"] is False
    assert any("场景隔离破坏" in item for item in broken["errors"])


def test_board_collaboration_and_render(tmp_path):
    root = initialized(tmp_path)
    memory.scene_add(str(root), "kb-viz", "插件开发")
    todo = memory.todo_add(str(root), "kb-viz", "验证记忆备份闭环", owner="WorkBuddy", priority="high")
    assert todo["ok"] is True
    todo_id = todo["todo"]["id"]
    updated = memory.todo_update(str(root), todo_id, "in_progress")
    assert updated["ok"] is True and updated["todo"]["status"] == "in_progress"
    doc = memory.doc_add(str(root), "kb-viz", "记忆系统总览", "高价值/画像/记忆系统/记忆系统总览.md", "concept", "1.0", "published")
    assert doc["ok"] is True
    health = memory.health_add(str(root), "knowledge-base", "ok", "lint 7 项全 0", {"broken_links": 0}, [])
    assert health["ok"] is True
    board = memory.board(str(root))
    assert board["counts"] == {"todos": 1, "documents": 1, "health": 1}
    rendered = (root / "03_board" / "BOARD.md").read_text(encoding="utf-8")
    assert "验证记忆备份闭环" in rendered and "记忆系统总览" in rendered
    assert memory.todo_add(str(root), "missing-scene", "x")["ok"] is False
    assert memory.todo_update(str(root), todo_id, "bad-status")["ok"] is False
    assert memory.verify_root(str(root))["ok"] is True


def test_rules_and_session_archive(tmp_path):
    root = initialized(tmp_path)
    added = memory.rule_add(str(root), "R-002", "场景隔离", "场景只能写自己的 memory.jsonl", 90, "AGENTS.md")
    assert added["ok"] is True
    assert memory.rule_add(str(root), "R-002", "重复", "x")["ok"] is False
    rules = memory.rules_list(str(root))
    assert any(rule["id"] == "R-002" for rule in rules["rules"])
    changelog = (root / "01_rules" / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "R-002" in changelog

    session = memory.session_add(str(root), "general", "记忆机制设计", "DSH session", "四层记忆机制", "~/.dsh/sessions/example")
    assert session["ok"] is True
    sid = session["session"]["id"]
    assert (root / "04_archive" / "sessions" / (sid + ".md")).is_file()
    assert memory.session_add(str(root), "missing-scene", "x")["ok"] is False
    assert memory.verify_root(str(root))["ok"] is True


def test_backup_restore_cycle(tmp_path):
    root = initialized(tmp_path)
    memory.scene_add(str(root), "kb-viz", "插件开发")
    memory.memory_add(str(root), "kb-viz", "初始记忆", "fact")
    todo = memory.todo_add(str(root), "kb-viz", "初始待办")
    backup = memory.create_backup(str(root), "first snapshot")
    assert backup["ok"] is True
    bid = backup["backup_id"]
    assert Path(backup["zip_path"]).is_file()
    assert memory.verify_backup(str(root), bid)["ok"] is True

    memory.memory_add(str(root), "kb-viz", "备份后新增记忆", "fact")
    memory.todo_update(str(root), todo["todo"]["id"], "done")
    assert memory.memory_list(str(root), "kb-viz")["count"] == 2

    restored = memory.restore_backup(str(root), bid, "rollback test")
    assert restored["ok"] is True, restored
    assert restored["verify"]["ok"] is True
    assert memory.memory_list(str(root), "kb-viz")["count"] == 1
    todos = memory.board(str(root))["todos"]
    assert todos[0]["status"] == "open"
    backups = memory.list_backups(str(root))["backups"]
    assert len(backups) >= 2
    assert restored["pre_restore_backup"] and any(row["id"] == restored["pre_restore_backup"] for row in backups)
    assert memory.verify_backup(str(root), restored["pre_restore_backup"])["ok"] is True
    assert memory.verify_root(str(root))["ok"] is True


def test_corrupt_backup_is_rejected(tmp_path):
    root = initialized(tmp_path)
    backup = memory.create_backup(str(root), "corruption test")
    bid = backup["backup_id"]
    zip_path = Path(backup["zip_path"])
    zip_path.write_bytes(zip_path.read_bytes() + b"corrupted")
    checked = memory.verify_backup(str(root), bid)
    assert checked["ok"] is False
    restored = memory.restore_backup(str(root), bid)
    assert restored["ok"] is False and restored["error"] == "zip-sha-mismatch"


def test_zip_member_path_safety():
    assert memory._normalize_zip_name("01_rules\\rules.json") == "01_rules/rules.json"
    for bad in ("../evil.txt", "/abs.txt", "C:/evil.txt", "a/../../b.txt"):
        with pytest.raises(ValueError):
            memory._normalize_zip_name(bad)


def test_cli_smoke(tmp_path):
    root = tmp_path / "memory"
    proc = subprocess.run(
        [sys.executable, "-m", "src.kb_viz_memory", "init", "--root", str(root)],
        cwd=str(Path(__file__).resolve().parents[1]), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["ok"] is True
    proc = subprocess.run(
        [sys.executable, "-m", "src.kb_viz_memory", "verify", "--root", str(root)],
        cwd=str(Path(__file__).resolve().parents[1]), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["ok"] is True
