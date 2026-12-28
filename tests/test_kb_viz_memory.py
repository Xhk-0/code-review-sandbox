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
    assert updated["todo"]["version"] == 2
    same = memory.todo_update(str(root), todo_id, "in_progress")
    assert same["ok"] is True and same["changed"] is False and same["todo"]["version"] == 2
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


def test_acl_visibility_across_roles(tmp_path):
    root = initialized(tmp_path)
    assert memory.scene_add(str(root), "kb-viz", "插件开发")["ok"] is True
    private = memory.memory_add(str(root), "kb-viz", "WorkBuddy 私有记忆", role="WorkBuddy", acl="private")
    shared = memory.memory_add(str(root), "kb-viz", "面向其他角色的共享记忆", role="WorkBuddy", acl="shared")
    foreign = memory.memory_add(str(root), "kb-viz", "Researcher 自己的私有记忆", role="Researcher", acl="private")
    assert private["ok"] and shared["ok"] and foreign["ok"]
    assert memory.memory_add(str(root), "kb-viz", "bad acl", acl="world")["ok"] is False

    wb_ids = {row["id"] for row in memory.memory_list(str(root), "kb-viz")["entries"]}
    assert private["entry"]["id"] in wb_ids and shared["entry"]["id"] in wb_ids
    assert foreign["entry"]["id"] not in wb_ids
    assert memory.memory_list(str(root), "kb-viz")["count"] == 2

    rs = memory.memory_list(str(root), "kb-viz", reader_role="Researcher")
    rs_ids = {row["id"] for row in rs["entries"]}
    assert rs_ids == {shared["entry"]["id"], foreign["entry"]["id"]}
    assert rs["reader_role"] == "Researcher"
    assert memory.rules_list(str(root), reader_role="Researcher")["count"] >= 1

    assert memory.rule_add(str(root), "R-PRIV", "私有规则", "仅 WorkBuddy 可见", 60, "test",
                           role="WorkBuddy", acl="private")["ok"] is True
    assert not any(rule["id"] == "R-PRIV" for rule in memory.rules_list(str(root), "Researcher")["rules"])
    assert any(rule["id"] == "R-PRIV" for rule in memory.rules_list(str(root), "WorkBuddy")["rules"])
    assert memory.verify_root(str(root))["ok"] is True


def test_supersede_revoke_and_default_active_only(tmp_path):
    root = initialized(tmp_path)
    memory.scene_add(str(root), "kb-viz", "插件开发")
    first = memory.memory_add(str(root), "kb-viz", "旧结论：零件数量为 10", role="WorkBuddy", acl="private")
    assert first["ok"] and first["entry"]["version"] == 1 and first["entry"]["acl"] == "private"
    old_id = first["entry"]["id"]

    noop = memory.memory_add(str(root), "kb-viz", "旧结论：零件数量为 10")
    assert noop["ok"] is True and noop.get("noop") is True and noop["entry"]["id"] == old_id
    assert memory.memory_list(str(root), "kb-viz")["count"] == 1

    new = memory.memory_supersede(str(root), "kb-viz", old_id, "新结论：零件数量为 11",
                                  title="零件数量", source="review", importance="high")
    assert new["ok"] is True, new
    assert new["entry"]["version"] == 2 and new["entry"]["supersedes"] == old_id
    assert new["entry"]["role"] == "WorkBuddy" and new["entry"]["acl"] == "private"
    assert new["entry"]["id"] != old_id
    assert new["superseded"]["status"] == "superseded" and new["superseded"]["superseded_by"] == new["entry"]["id"]
    assert memory.memory_supersede(str(root), "kb-viz", old_id, "对旧节点再分叉")["ok"] is False

    active = memory.memory_list(str(root), "kb-viz")
    assert active["count"] == 1 and active["entries"][0]["id"] == new["entry"]["id"]
    history = memory.memory_list(str(root), "kb-viz", include_history=True)
    assert history["count"] == 2 and history["include_history"] is True
    assert {row["status"] for row in history["entries"]} == {"active", "superseded"}
    superseded = memory.memory_list(str(root), "kb-viz", status_filter="superseded")
    assert superseded["count"] == 1 and superseded["entries"][0]["id"] == old_id
    # ACL still applies to history queries.
    assert memory.memory_list(str(root), "kb-viz", reader_role="Researcher", include_history=True)["count"] == 0

    revoked = memory.memory_revoke(str(root), "kb-viz", new["entry"]["id"], "结论已失效")
    assert revoked["ok"] is True and revoked["entry"]["status"] == "revoked"
    assert revoked["entry"]["revoke_reason"] == "结论已失效" and revoked["entry"].get("revoked_at")
    assert memory.memory_list(str(root), "kb-viz")["count"] == 0
    assert memory.memory_list(str(root), "kb-viz", include_history=True)["count"] == 2
    assert memory.memory_supersede(str(root), "kb-viz", new["entry"]["id"], "再改一次")["ok"] is False
    assert memory.memory_revoke(str(root), "kb-viz", "M-NOPE", "x")["ok"] is False
    assert memory.verify_root(str(root))["ok"] is True


def test_bus_dedup_and_role_filtering(tmp_path):
    root = initialized(tmp_path)
    msg = memory.bus_send(str(root), "WorkBuddy", "Researcher", "memory-updated",
                          node_id="M-1", node_version="1", dedup_key="evt-1")
    assert msg["ok"] is True and msg["deduplicated"] is False
    again = memory.bus_send(str(root), "WorkBuddy", "Researcher", "memory-updated",
                            node_id="M-1", node_version="1", dedup_key="evt-1")
    assert again["ok"] is True and again["deduplicated"] is True
    broadcast = memory.bus_send(str(root), "WorkBuddy", "*", "release-notes", note="all hands")
    assert broadcast["ok"] is True
    assert memory.bus_send(str(root), "", "Researcher", "x")["ok"] is False

    wb = memory.bus_list(str(root), reader_role="WorkBuddy")
    assert wb["count"] == 2
    rs = memory.bus_list(str(root), reader_role="Researcher")
    assert rs["count"] == 2
    other = memory.bus_list(str(root), reader_role="Observer")
    assert other["count"] == 1 and other["messages"][0]["event"] == "release-notes"
    limited = memory.bus_list(str(root), reader_role="Researcher", limit=1)
    assert limited["count"] == 1
    assert memory.verify_root(str(root))["stats"]["bus"] == 2


def _strip_v11_fields(root: Path) -> None:
    """Turn a freshly initialized v1.1 root into a v1.0-like legacy snapshot."""
    rules_path = root / "01_rules" / "rules.json"
    rules_data = json.loads(rules_path.read_text(encoding="utf-8"))
    for row in rules_data["rules"]:
        for key in ("role", "acl", "version", "supersedes", "last_hit", "confidence", "tags"):
            row.pop(key, None)
    rules_path.write_text(json.dumps(rules_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for scene_dir in (root / "02_scenes").iterdir():
        if not scene_dir.is_dir():
            continue
        path = scene_dir / "memory.jsonl"
        rows = memory._read_jsonl(path)
        for row in rows:
            for key in ("role", "acl", "version", "supersedes", "last_hit", "confidence", "tags", "title", "updated_at"):
                row.pop(key, None)
        memory._write_jsonl(path, rows)

    todo_path = root / "03_board" / "todos.jsonl"
    todos = memory._read_jsonl(todo_path)
    for row in todos:
        for key in ("role", "acl", "version", "supersedes", "last_hit", "confidence"):
            row.pop(key, None)
    memory._write_jsonl(todo_path, todos)

    doc_path = root / "03_board" / "documents.jsonl"
    docs = memory._read_jsonl(doc_path)
    for row in docs:
        for key in ("role", "acl", "version", "supersedes", "last_hit", "confidence"):
            row.pop(key, None)
        row["version"] = row.pop("doc_version")
    memory._write_jsonl(doc_path, docs)

    health_path = root / "03_board" / "health.jsonl"
    health = memory._read_jsonl(health_path)
    for row in health:
        for key in ("role", "acl", "version", "supersedes", "last_hit", "confidence", "title"):
            row.pop(key, None)
    memory._write_jsonl(health_path, health)

    sessions_path = root / "04_archive" / "sessions.jsonl"
    sessions = memory._read_jsonl(sessions_path)
    for row in sessions:
        for key in ("role", "acl", "version", "supersedes", "last_hit", "confidence"):
            row.pop(key, None)
    memory._write_jsonl(sessions_path, sessions)

    archived = memory._read_jsonl(root / "04_archive" / "archive_memories.jsonl")
    archived.append({"id": "M-LEGACY-1", "ts": "2026-01-01T00:00:00+08:00", "scene_id": "general",
                     "type": "fact", "content": "旧归档记忆", "source": "legacy", "importance": "low",
                     "confidence": "low", "tags": [], "status": "archived", "archived_at": "2026-01-02T00:00:00+08:00"})
    memory._write_jsonl(root / "04_archive" / "archive_memories.jsonl", archived)

    (root / "03_board" / "shared_bus.jsonl").unlink()
    (root / "04_archive" / "audit_log.jsonl").unlink()


def test_migrate_legacy_nodes(tmp_path):
    root = initialized(tmp_path)
    memory.scene_add(str(root), "kb-viz", "插件开发")
    first = memory.memory_add(str(root), "kb-viz", "插件具备 11 个零件")
    memory.todo_add(str(root), "kb-viz", "初始待办")
    memory.doc_add(str(root), "kb-viz", "记忆系统总览", "高价值/画像/记忆系统/记忆系统总览.md",
                   "concept", "2.0", "published")
    memory.health_add(str(root), "knowledge-base", "ok", "lint ok", {"broken_links": 0}, [])
    memory.session_add(str(root), "general", "legacy 会话", "DSH", "摘要", "~/.dsh/sessions/x")
    _strip_v11_fields(root)

    legacy = memory.verify_root(str(root))
    assert legacy["ok"] is True, legacy
    assert any("缺少 v1.1 字段" in item for item in legacy["warnings"])

    dry = memory.migrate_nodes(str(root))
    assert dry["ok"] is True and dry["applied"] is False
    for counter in ("rules_fields", "memory_fields", "todo_fields", "document_fields",
                    "health_fields", "session_fields", "archived_fields"):
        assert dry["changes"][counter] > 0, (counter, dry["changes"])
    assert not (root / "03_board" / "shared_bus.jsonl").exists()
    still_legacy = memory.verify_root(str(root))
    assert any("缺少 v1.1 字段" in item for item in still_legacy["warnings"])

    applied = memory.migrate_nodes(str(root), apply=True)
    assert applied["ok"] is True and applied["applied"] is True
    migrated = memory.verify_root(str(root))
    assert migrated["ok"] is True, migrated
    assert migrated["warnings"] == [], migrated["warnings"]
    assert (root / "03_board" / "shared_bus.jsonl").is_file()
    assert (root / "04_archive" / "audit_log.jsonl").is_file()

    entry = memory.memory_list(str(root), "kb-viz")["entries"][0]
    assert entry["id"] == first["entry"]["id"]
    assert entry["role"] == "WorkBuddy" and entry["acl"] == "private" and entry["version"] == 1
    assert entry["supersedes"] is None and entry["title"]
    doc = memory._read_jsonl(root / "03_board" / "documents.jsonl")[0]
    assert doc["doc_version"] == "2.0" and doc["version"] == 1
    archived = memory._read_jsonl(root / "04_archive" / "archive_memories.jsonl")[0]
    assert archived["id"] == "M-LEGACY-1" and archived["version"] == 1 and archived["title"]
    # Second apply is a no-op: nothing left to migrate.
    assert memory.migrate_nodes(str(root), apply=True)["changes"] == {key: 0 for key in dry["changes"]}


def test_cli_audit_log_and_role_filter(tmp_path):
    root = tmp_path / "memory"
    repo = str(Path(__file__).resolve().parents[1])

    def run(*args):
        return subprocess.run([sys.executable, "-m", "src.kb_viz_memory", *args, "--root", str(root)],
                              cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=60)

    assert run("init").returncode == 0
    added = run("memory-add", "--scene", "general", "--content", "CLI 私有记忆",
                "--role", "Researcher", "--acl", "private", "--actor", "tester")
    assert added.returncode == 0, added.stderr
    assert json.loads(added.stdout)["ok"] is True
    assert run("memory-list", "--scene", "general").returncode == 0
    as_owner = run("memory-list", "--scene", "general", "--role", "Researcher")
    assert as_owner.returncode == 0 and json.loads(as_owner.stdout)["count"] == 1
    failed = run("memory-add", "--scene", "no-such-scene", "--content", "x")
    assert failed.returncode == 2 and json.loads(failed.stdout)["ok"] is False
    assert run("verify").returncode == 0
    assert run("backup", "--note", "audit-test").returncode == 0

    audit_path = root / "04_archive" / "audit_log.jsonl"
    rows = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    actions = [row["action"] for row in rows]
    assert actions[:3] == ["init", "memory-add", "memory-list"]
    assert "verify" in actions and "backup" in actions
    assert any(row["action"] == "memory-add" and row["ok"] is False for row in rows)
    added_row = next(row for row in rows if row["action"] == "memory-add" and row["ok"] is True)
    assert added_row["actor"] == "tester" and added_row["role"] == "Researcher"
    assert added_row["targets"] and added_row["targets"][0].startswith("M-")
    raw_audit = audit_path.read_text(encoding="utf-8")
    assert "CLI 私有记忆" not in raw_audit  # audit never copies node content
    assert run("rotation", "--from-session", "S-1", "--to-session", "S-2", "--note", "context budget").returncode == 0
    last = json.loads(audit_path.read_text(encoding="utf-8").splitlines()[-1])
    assert last["action"] == "rotation" and last["detail"]["from_session"] == "S-1"


def test_restore_keeps_audit_log(tmp_path):
    root = initialized(tmp_path)
    memory.scene_add(str(root), "kb-viz", "插件开发")
    memory.memory_add(str(root), "kb-viz", "初始记忆")
    backup = memory.create_backup(str(root), "audit restore test")
    audit_path = root / "04_archive" / "audit_log.jsonl"
    with audit_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"id": "A-AFTER-BACKUP", "action": "rotation"}, ensure_ascii=False) + "\n")
    restored = memory.restore_backup(str(root), backup["backup_id"], "restore drill")
    assert restored["ok"] is True, restored
    ids = [row["id"] for row in memory._read_jsonl(audit_path)]
    assert "A-AFTER-BACKUP" in ids  # append-only audit survives rollback
