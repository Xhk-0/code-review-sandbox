"""Four-layer memory system for dsh-kb-viz and the local knowledge base.

Layout under a caller-supplied root:
  01_rules/    global rules, machine-readable rule list and change log
  02_scenes/   scene registry + one isolated directory per scene
  03_board/    cross-scene board: todos, document ledger, health + BOARD.md
  04_archive/  memory archive, historical sessions, full backups

The engine is stdlib-only and offline. Writes are intended for WorkBuddy (the
knowledge base's only AI writer); the plugin exposes read-only views. Scene
isolation is enforced structurally (per-scene directories) and on verify
(every entry's scene_id must equal its directory).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 1
LAYERS = ("01_rules", "02_scenes", "03_board", "04_archive")
MEMORY_TYPES = ("fact", "decision", "preference", "task", "lesson", "context")
MEMORY_STATUSES = ("active", "stale", "superseded", "revoked", "archived")
ACL_LEVELS = ("private", "shared", "public")
IMPORTANCE_LEVELS = ("high", "medium", "low")
CONFIDENCE_LEVELS = ("high", "medium", "low")
TODO_STATUSES = ("open", "in_progress", "blocked", "done", "archived")
PRIORITIES = ("high", "medium", "low")
SCENE_STATUSES = ("active", "paused", "archived")
DOC_TYPES = ("note", "concept", "report", "template", "source", "ledger", "other")
DOC_STATUSES = ("draft", "review", "published", "archived")
HEALTH_STATUSES = ("ok", "warn", "error")
SCENE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
BACKUP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


def _root(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def _ok(action: str, **data) -> dict:
    payload = {"ok": True, "action": action}
    payload.update(data)
    return payload


def _fail(action: str, code: str, message: str, **extra) -> dict:
    payload = {"ok": False, "action": action, "error": code, "message": message}
    payload.update(extra)
    return payload


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex[:8])
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    temp.replace(path)


def _append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _read_json(path: Path):
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError("cannot read {}: {}".format(path, exc)) from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("invalid JSON in {}: {}".format(path, exc)) from exc


def _read_jsonl(path: Path) -> list:
    if not path.is_file():
        return []
    rows = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        raise ValueError("cannot read {}: {}".format(path, exc)) from exc
    for number, line in enumerate(lines, 1):
        text = line.strip()
        if not text:
            continue
        try:
            row = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError("invalid JSONL in {} line {}: {}".format(path, number, exc)) from exc
        if not isinstance(row, dict):
            raise ValueError("JSONL row is not an object in {} line {}".format(path, number))
        rows.append(row)
    return rows


def _write_jsonl(path: Path, rows: list) -> None:
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    _write_text_atomic(path, text)


def _ensure_jsonl(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("", encoding="utf-8")


def _unique_id(prefix: str, existing) -> str:
    existing = set(existing or [])
    day = datetime.now().astimezone().strftime("%Y%m%d")
    for _ in range(50):
        candidate = "{}-{}-{}".format(prefix, day, uuid.uuid4().hex[:4].upper())
        if candidate not in existing:
            return candidate
    raise RuntimeError("could not allocate a unique id")


def _visible_row(row: dict, reader_role: str) -> bool:
    """ACL filter: private only for the owning role; shared/public for others."""
    acl = str(row.get("acl") or "shared")
    if acl in ("shared", "public"):
        return True
    if acl == "private":
        return str(row.get("role") or "WorkBuddy") == str(reader_role or "WorkBuddy")
    return False


def _node_envelope(role: str, acl: str, confidence: str = "high") -> dict:
    if str(role or "").strip() == "":
        raise ValueError("role is required")
    if acl not in ACL_LEVELS:
        raise ValueError("acl must be one of private/shared/public: " + str(acl))
    if confidence not in CONFIDENCE_LEVELS:
        raise ValueError("confidence must be high/medium/low: " + str(confidence))
    return {
        "role": str(role).strip(), "acl": acl, "version": 1,
        "supersedes": None, "last_hit": _today(), "confidence": confidence,
    }


def _derive_title(content: str, limit: int = 36) -> str:
    text = " ".join(str(content or "").split())
    return text if len(text) <= limit else text[:limit] + "…"


def _cell(value) -> str:
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")


# ---------------------------------------------------------------- initialization


def _default_rules(now: str) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "version": "1.0.0",
        "updated_at": now,
        "rules": [
            {
                "id": "R-001",
                "title": "知识库契约优先",
                "statement": "本记忆系统服从知识库 AGENTS.md 与既有决策边界；补充规则不得覆盖上层契约。",
                "scope": "global",
                "priority": 100,
                "status": "active",
                "source": "AGENTS.md",
                "created_at": now,
                "updated_at": now,
                "role": "WorkBuddy",
                "acl": "public",
                "version": 1,
                "supersedes": None,
                "last_hit": _today(),
                "confidence": "high",
                "tags": ["rule"],
            }
        ],
    }


def _default_scene(now: str) -> dict:
    return {
        "id": "general",
        "name": "通用",
        "description": "默认场景：未归属到特定工作场景的记忆。",
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }


def _scene_markdown(scene: dict) -> str:
    now = _today()
    title = json.dumps(str(scene.get("name") or scene["id"]), ensure_ascii=False)
    description = " ".join(str(scene.get("description") or "").split()) or "（未填写场景说明）"
    return (
        "---\n"
        "title: {}\n"
        "type: memory\n"
        "aliases: [{}]\n"
        "tags: [系统/记忆]\n"
        "created: {}\n"
        "updated: {}\n"
        "---\n\n"
        "# {}\n\n"
        "> [!abstract] 场景边界\n"
        "> {}\n\n"
        "- 场景 id：`{}`\n"
        "- 状态：`{}`\n"
        "- 记忆文件：同目录 `memory.jsonl`；条目必须满足 `scene_id == {}`。\n"
        "- 读取纪律：默认只读本场景；跨场景协作只通过 `03_board/`，不直接读取其他场景记忆。\n"
    ).format(title, json.dumps(scene["id"], ensure_ascii=False), now, now, scene["name"], description, scene["id"], scene.get("status", "active"), scene["id"])


def _ensure_scene_files(root: Path, scene: dict) -> None:
    directory = root / "02_scenes" / scene["id"]
    directory.mkdir(parents=True, exist_ok=True)
    scene_md = directory / "SCENE.md"
    if not scene_md.exists():
        _write_text_atomic(scene_md, _scene_markdown(scene))
    _ensure_jsonl(directory / "memory.jsonl")


def _scenes_path(root: Path) -> Path:
    return root / "02_scenes" / "scenes.json"


def _load_scenes(root: Path) -> dict:
    data = _read_json(_scenes_path(root))
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
        raise ValueError("scenes.json has an invalid shape")
    return data


def init_root(root: str) -> dict:
    base = _root(root)
    existed = base.exists() and any(base.iterdir())
    for directory in (
        base / "01_rules",
        base / "02_scenes",
        base / "03_board",
        base / "04_archive" / "sessions",
        base / "04_archive" / "backups",
        base / "schemas",
    ):
        directory.mkdir(parents=True, exist_ok=True)
    now = _now_iso()
    rules_file = base / "01_rules" / "rules.json"
    if not rules_file.exists():
        _write_text_atomic(rules_file, json.dumps(_default_rules(now), ensure_ascii=False, indent=2) + "\n")
    changelog = base / "01_rules" / "CHANGELOG.md"
    if not changelog.exists():
        _write_text_atomic(changelog, "# 规则变更日志\n\n")
    scenes_file = _scenes_path(base)
    if not scenes_file.exists():
        _write_text_atomic(scenes_file, json.dumps({
            "schema_version": SCHEMA_VERSION, "updated_at": now, "scenes": [_default_scene(now)],
        }, ensure_ascii=False, indent=2) + "\n")
    scenes = _load_scenes(base)
    for scene in scenes["scenes"]:
        if isinstance(scene, dict) and isinstance(scene.get("id"), str):
            _ensure_scene_files(base, scene)
    for name in ("todos.jsonl", "documents.jsonl", "health.jsonl", "shared_bus.jsonl"):
        _ensure_jsonl(base / "03_board" / name)
    for name in ("sessions.jsonl", "archive_memories.jsonl", "archive_log.jsonl", "audit_log.jsonl", "backups/index.jsonl"):
        _ensure_jsonl(base / "04_archive" / name)
    if not (base / "03_board" / "BOARD.md").exists():
        render_board(base)
    return _ok("init", root=str(base), created=not existed)


def status(root: str) -> dict:
    base = _root(root)
    if not base.is_dir() or not (base / "01_rules").is_dir():
        return _fail("status", "not-initialized", "记忆根目录未初始化：" + str(base))
    try:
        rules = _load_rules(base)
        scenes = _load_scenes(base)["scenes"]
        todos = _read_jsonl(base / "03_board" / "todos.jsonl")
        documents = _read_jsonl(base / "03_board" / "documents.jsonl")
        health = _read_jsonl(base / "03_board" / "health.jsonl")
        sessions = _read_jsonl(base / "04_archive" / "sessions.jsonl")
        archived_memories = _read_jsonl(base / "04_archive" / "archive_memories.jsonl")
        backups = _list_backup_records(base)
        memory_count = 0
        scene_rows = []
        for scene in scenes:
            sid = str(scene.get("id") or "")
            rows = _read_jsonl(base / "02_scenes" / sid / "memory.jsonl")
            memory_count += len(rows)
            scene_rows.append({
                "id": sid, "name": scene.get("name", sid), "status": scene.get("status", "active"),
                "memory_count": len(rows), "active_count": sum(1 for row in rows if row.get("status") == "active"),
            })
    except ValueError as exc:
        return _fail("status", "invalid-state", str(exc))
    latest = backups[-1] if backups else None
    return _ok(
        "status", root=str(base), rules=len(rules.get("rules") or []), scenes=len(scene_rows),
        scene_rows=scene_rows,
        memories=memory_count, todos=len(todos),
        open_todos=sum(1 for row in todos if row.get("status") in {"open", "in_progress", "blocked"}),
        documents=len(documents), health=len(health),
        latest_health=health[-1] if health else None,
        sessions=len(sessions), archived_memories=len(archived_memories),
        backups=len(backups), latest_backup=latest,
    )


# ---------------------------------------------------------------- rules


def _rules_path(root: Path) -> Path:
    return root / "01_rules" / "rules.json"


def _load_rules(root: Path) -> dict:
    data = _read_json(_rules_path(root))
    if not isinstance(data, dict) or not isinstance(data.get("rules"), list):
        raise ValueError("rules.json has an invalid shape")
    return data


def rules_list(root: str, reader_role: str = "WorkBuddy") -> dict:
    base = _root(root)
    try:
        data = _load_rules(base)
    except ValueError as exc:
        return _fail("rules-list", "invalid-state", str(exc))
    rules = [row for row in data["rules"] if _visible_row(row, reader_role)]
    return _ok("rules-list", version=data.get("version"), updated_at=data.get("updated_at"),
               rules=rules, count=len(rules), reader_role=reader_role)


def rule_add(root: str, rule_id: str, title: str, statement: str, priority: int = 50, source: str = "",
             role: str = "WorkBuddy", acl: str = "public", confidence: str = "high") -> dict:
    base = _root(root)
    rule_id = str(rule_id or "").strip()
    title = str(title or "").strip()
    statement = str(statement or "").strip()
    if not rule_id or not title or not statement:
        return _fail("rule-add", "invalid-argument", "rule id / title / statement are required")
    try:
        data = _load_rules(base)
    except ValueError as exc:
        return _fail("rule-add", "invalid-state", str(exc))
    if any(str(row.get("id")) == rule_id for row in data["rules"]):
        return _fail("rule-add", "already-exists", "规则已存在：" + rule_id)
    now = _now_iso()
    try:
        envelope = _node_envelope(role, acl, confidence)
    except ValueError as exc:
        return _fail("rule-add", "invalid-envelope", str(exc))
    entry = {
        "id": rule_id, "title": title, "statement": statement, "scope": "global",
        "priority": int(priority), "status": "active", "source": str(source or ""),
        "created_at": now, "updated_at": now,
        **envelope, "tags": ["rule"],
    }
    data["rules"].append(entry)
    data["updated_at"] = now
    _write_text_atomic(_rules_path(base), json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    _append_text = "- {} | {} | {} | {}\n".format(now, rule_id, title, source or "-")
    with (base / "01_rules" / "CHANGELOG.md").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(_append_text)
    return _ok("rule-add", rule=entry)


# ---------------------------------------------------------------- scenes and memory


def scene_list(root: str) -> dict:
    base = _root(root)
    try:
        scenes = _load_scenes(base)["scenes"]
    except ValueError as exc:
        return _fail("scene-list", "invalid-state", str(exc))
    rows = []
    for scene in scenes:
        sid = str(scene.get("id") or "")
        try:
            memories = _read_jsonl(base / "02_scenes" / sid / "memory.jsonl")
        except ValueError:
            memories = []
        rows.append(dict(scene, memory_count=len(memories)))
    return _ok("scene-list", scenes=rows)


def scene_add(root: str, scene_id: str, name: str, description: str = "", scene_status: str = "active") -> dict:
    base = _root(root)
    scene_id = str(scene_id or "").strip()
    name = str(name or "").strip()
    if not SCENE_ID_RE.match(scene_id):
        return _fail("scene-add", "invalid-id", "场景 id 需为小写字母 / 数字 / 连字符（2-32 字符）：" + scene_id)
    if not name:
        return _fail("scene-add", "invalid-argument", "场景名称必填")
    if scene_status not in SCENE_STATUSES:
        return _fail("scene-add", "invalid-status", "未知场景状态：" + str(scene_status))
    try:
        data = _load_scenes(base)
    except ValueError as exc:
        return _fail("scene-add", "invalid-state", str(exc))
    if any(str(row.get("id")) == scene_id for row in data["scenes"]):
        return _fail("scene-add", "already-exists", "场景已存在：" + scene_id)
    now = _now_iso()
    scene = {
        "id": scene_id, "name": name, "description": " ".join(str(description or "").split()),
        "status": scene_status, "created_at": now, "updated_at": now,
    }
    data["scenes"].append(scene)
    data["updated_at"] = now
    _write_text_atomic(_scenes_path(base), json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    _ensure_scene_files(base, scene)
    return _ok("scene-add", scene=scene)


def _require_scene(base: Path, scene_id: str) -> dict:
    data = _load_scenes(base)
    for scene in data["scenes"]:
        if str(scene.get("id")) == scene_id:
            return scene
    raise ValueError("unknown scene: " + str(scene_id))


def _scene_memory_path(base: Path, scene_id: str) -> Path:
    return base / "02_scenes" / scene_id / "memory.jsonl"


def _all_memory_ids(base: Path) -> set:
    ids = set()
    try:
        scenes = _load_scenes(base)["scenes"]
    except ValueError:
        return ids
    for scene in scenes:
        sid = str(scene.get("id") or "")
        try:
            rows = _read_jsonl(base / "02_scenes" / sid / "memory.jsonl")
        except ValueError:
            continue
        ids.update(str(row.get("id")) for row in rows if row.get("id"))
    return ids


def _parse_tags(value) -> list:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


def memory_add(root: str, scene_id: str, content: str, mem_type: str = "fact", source: str = "",
               importance: str = "medium", confidence: str = "medium", tags=None,
               title: str = "", role: str = "WorkBuddy", acl: str = "private") -> dict:
    base = _root(root)
    content = str(content or "").strip()
    if not content:
        return _fail("memory-add", "invalid-argument", "content is required")
    if mem_type not in MEMORY_TYPES:
        return _fail("memory-add", "invalid-type", "未知记忆类型：" + str(mem_type))
    if importance not in IMPORTANCE_LEVELS:
        return _fail("memory-add", "invalid-importance", "未知重要度：" + str(importance))
    if confidence not in CONFIDENCE_LEVELS:
        return _fail("memory-add", "invalid-confidence", "未知置信度：" + str(confidence))
    try:
        _require_scene(base, scene_id)
    except ValueError as exc:
        return _fail("memory-add", "unknown-scene", str(exc))
    try:
        envelope = _node_envelope(role, acl, confidence)
    except ValueError as exc:
        return _fail("memory-add", "invalid-envelope", str(exc))
    try:
        rows = _read_jsonl(_scene_memory_path(base, scene_id))
    except ValueError as exc:
        return _fail("memory-add", "invalid-state", str(exc))
    normalized = " ".join(content.split())
    for row in rows:
        if row.get("status") == "active" and " ".join(str(row.get("content") or "").split()) == normalized:
            return _ok("memory-add", entry=row, noop=True, reason="duplicate-active-memory")
    existing = _all_memory_ids(base)
    now = _now_iso()
    entry = {
        "id": _unique_id("M", existing), "ts": now, "title": (str(title or "").strip() or _derive_title(content)),
        "scene_id": scene_id, "type": mem_type, "content": content, "source": str(source or ""),
        "importance": importance, "confidence": confidence, "tags": _parse_tags(tags),
        "status": "active", **envelope, "updated_at": now,
    }
    _append_jsonl(_scene_memory_path(base, scene_id), entry)
    return _ok("memory-add", entry=entry)


def memory_list(root: str, scene_id: str, status_filter: str = "", reader_role: str = "WorkBuddy",
                include_history: bool = False) -> dict:
    base = _root(root)
    try:
        _require_scene(base, scene_id)
        rows = _read_jsonl(_scene_memory_path(base, scene_id))
    except ValueError as exc:
        return _fail("memory-list", "invalid-state", str(exc))
    rows = [row for row in rows if _visible_row(row, reader_role)]
    if include_history:
        if status_filter:
            rows = [row for row in rows if row.get("status") == status_filter]
    elif status_filter:
        rows = [row for row in rows if row.get("status") == status_filter]
    else:
        rows = [row for row in rows if row.get("status") == "active"]
    return _ok("memory-list", scene_id=scene_id, entries=rows, count=len(rows),
               reader_role=reader_role, include_history=bool(include_history))


def memory_archive(root: str, scene_id: str, memory_id: str, reason: str) -> dict:
    base = _root(root)
    reason = str(reason or "").strip()
    if not reason:
        return _fail("memory-archive", "invalid-argument", "reason is required")
    try:
        _require_scene(base, scene_id)
        rows = _read_jsonl(_scene_memory_path(base, scene_id))
    except ValueError as exc:
        return _fail("memory-archive", "invalid-state", str(exc))
    target = None
    remaining = []
    for row in rows:
        if str(row.get("id")) == memory_id:
            target = row
        else:
            remaining.append(row)
    if target is None:
        return _fail("memory-archive", "not-found", "本场景中未找到记忆：" + memory_id)
    archived = dict(target)
    archived["status"] = "archived"
    archived["archived_at"] = _now_iso()
    archived["archive_reason"] = reason
    _append_jsonl(base / "04_archive" / "archive_memories.jsonl", archived)
    _write_jsonl(_scene_memory_path(base, scene_id), remaining)
    _append_jsonl(base / "04_archive" / "archive_log.jsonl", {
        "id": "A-" + uuid.uuid4().hex[:10], "action": "memory-archive", "ts": _now_iso(),
        "scene_id": scene_id, "memory_id": memory_id, "reason": reason,
    })
    return _ok("memory-archive", archived=archived, remaining=len(remaining))


def memory_supersede(root: str, scene_id: str, old_id: str, content: str, title: str = "",
                     mem_type: str = "", source: str = "", importance: str = "",
                     confidence: str = "", tags=None, acl: str = "", role: str = "") -> dict:
    base = _root(root)
    content = str(content or "").strip()
    if not content:
        return _fail("memory-supersede", "invalid-argument", "content is required")
    try:
        _require_scene(base, scene_id)
        rows = _read_jsonl(_scene_memory_path(base, scene_id))
    except ValueError as exc:
        return _fail("memory-supersede", "invalid-state", str(exc))
    old = None
    for row in rows:
        if str(row.get("id")) == old_id:
            old = row
            break
    if old is None:
        return _fail("memory-supersede", "not-found", "本场景中未找到记忆：" + str(old_id))
    if old.get("status") in {"revoked", "archived"}:
        return _fail("memory-supersede", "invalid-state", "已撤销或已归档记忆不能直接 supersede：" + str(old_id))
    if old.get("status") == "superseded":
        return _fail("memory-supersede", "invalid-state",
                     "该记忆已被替代，请对当前 active 节点操作：" + str(old_id))
    new_role = role or str(old.get("role") or "WorkBuddy")
    new_acl = acl or str(old.get("acl") or "private")
    new_confidence = confidence or str(old.get("confidence") or "medium")
    try:
        envelope = _node_envelope(new_role, new_acl, new_confidence)
    except ValueError as exc:
        return _fail("memory-supersede", "invalid-envelope", str(exc))
    existing = _all_memory_ids(base)
    now = _now_iso()
    entry = {
        "id": _unique_id("M", existing), "ts": now,
        "title": (str(title or "").strip() or str(old.get("title") or "") or _derive_title(content)),
        "scene_id": scene_id, "type": mem_type or str(old.get("type") or "fact"),
        "content": content, "source": source or str(old.get("source") or ""),
        "importance": importance or str(old.get("importance") or "medium"),
        "confidence": new_confidence, "tags": _parse_tags(tags) if tags is not None else (old.get("tags") or []),
        "status": "active", **envelope, "version": int(old.get("version") or 1) + 1,
        "supersedes": old_id, "updated_at": now,
    }
    old["status"] = "superseded"
    old["superseded_by"] = entry["id"]
    old["updated_at"] = now
    rows.append(entry)
    _write_jsonl(_scene_memory_path(base, scene_id), rows)
    return _ok("memory-supersede", entry=entry, superseded=old)


def memory_revoke(root: str, scene_id: str, memory_id: str, reason: str) -> dict:
    base = _root(root)
    reason = str(reason or "").strip()
    if not reason:
        return _fail("memory-revoke", "invalid-argument", "reason is required")
    try:
        _require_scene(base, scene_id)
        rows = _read_jsonl(_scene_memory_path(base, scene_id))
    except ValueError as exc:
        return _fail("memory-revoke", "invalid-state", str(exc))
    target = None
    for row in rows:
        if str(row.get("id")) == memory_id:
            target = row
            break
    if target is None:
        return _fail("memory-revoke", "not-found", "本场景中未找到记忆：" + str(memory_id))
    target["status"] = "revoked"
    target["revoked_at"] = _now_iso()
    target["revoke_reason"] = reason
    target["updated_at"] = _now_iso()
    _write_jsonl(_scene_memory_path(base, scene_id), rows)
    return _ok("memory-revoke", entry=target)


# ---------------------------------------------------------------- shared board


def _board_path(base: Path, name: str) -> Path:
    return base / "03_board" / name


def _scene_ref_ok(base: Path, scene_id: str) -> bool:
    if scene_id == "global":
        return True
    try:
        _require_scene(base, scene_id)
        return True
    except ValueError:
        return False


def _todo_ids(base: Path) -> set:
    return {str(row.get("id")) for row in _read_jsonl(_board_path(base, "todos.jsonl")) if row.get("id")}


def _doc_ids(base: Path) -> set:
    return {str(row.get("id")) for row in _read_jsonl(_board_path(base, "documents.jsonl")) if row.get("id")}


def _health_ids(base: Path) -> set:
    return {str(row.get("id")) for row in _read_jsonl(_board_path(base, "health.jsonl")) if row.get("id")}


def todo_add(root: str, scene_id: str, title: str, owner: str = "", priority: str = "medium",
             due: str = "", notes: str = "", source: str = "",
             role: str = "WorkBuddy", acl: str = "shared", confidence: str = "high") -> dict:
    base = _root(root)
    title = str(title or "").strip()
    if not title:
        return _fail("todo-add", "invalid-argument", "title is required")
    if not _scene_ref_ok(base, scene_id):
        return _fail("todo-add", "unknown-scene", "场景不存在：" + str(scene_id))
    if priority not in PRIORITIES:
        return _fail("todo-add", "invalid-priority", "未知优先级：" + str(priority))
    try:
        envelope = _node_envelope(role, acl, confidence)
    except ValueError as exc:
        return _fail("todo-add", "invalid-envelope", str(exc))
    now = _now_iso()
    entry = {
        "id": _unique_id("T", _todo_ids(base)), "title": title, "scene_id": scene_id,
        "owner": str(owner or ""), "status": "open", "priority": priority,
        "due": str(due or ""), "notes": str(notes or ""), "source": str(source or ""),
        "created_at": now, "updated_at": now, **envelope,
    }
    _append_jsonl(_board_path(base, "todos.jsonl"), entry)
    render_board(base)
    return _ok("todo-add", todo=entry)


def todo_update(root: str, todo_id: str, todo_status: str | None = None, owner: str | None = None,
                priority: str | None = None, due: str | None = None, notes: str | None = None) -> dict:
    base = _root(root)
    if todo_status is not None and todo_status not in TODO_STATUSES:
        return _fail("todo-update", "invalid-status", "未知待办状态：" + str(todo_status))
    if priority is not None and priority not in PRIORITIES:
        return _fail("todo-update", "invalid-priority", "未知优先级：" + str(priority))
    path = _board_path(base, "todos.jsonl")
    try:
        rows = _read_jsonl(path)
    except ValueError as exc:
        return _fail("todo-update", "invalid-state", str(exc))
    target = None
    for row in rows:
        if str(row.get("id")) == todo_id:
            target = row
            break
    if target is None:
        return _fail("todo-update", "not-found", "待办不存在：" + str(todo_id))
    changed = False
    for key, value in (("status", todo_status), ("owner", owner), ("priority", priority),
                       ("due", due), ("notes", notes)):
        if value is not None and str(value) != str(target.get(key) if target.get(key) is not None else ""):
            target[key] = str(value)
            changed = True
    if changed:
        target["updated_at"] = _now_iso()
        target["version"] = int(target.get("version") or 1) + 1
        target["last_hit"] = _today()
        _write_jsonl(path, rows)
        render_board(base)
    return _ok("todo-update", todo=target, changed=changed)


def _kb_root(base: Path):
    for parent in base.parents:
        if (parent / "AGENTS.md").is_file() and (parent / "index.md").exists():
            return parent
    return None


def doc_add(root: str, scene_id: str, title: str, path: str, doc_type: str = "note",
            doc_version: str = "1.0", doc_status: str = "draft", notes: str = "", source: str = "",
            checksum: str | None = None, role: str = "WorkBuddy", acl: str = "shared",
            confidence: str = "high") -> dict:
    base = _root(root)
    title = str(title or "").strip()
    path = str(path or "").strip()
    if not title or not path:
        return _fail("doc-add", "invalid-argument", "title and path are required")
    if not _scene_ref_ok(base, scene_id):
        return _fail("doc-add", "unknown-scene", "场景不存在：" + str(scene_id))
    if doc_type not in DOC_TYPES:
        return _fail("doc-add", "invalid-type", "未知文档类型：" + str(doc_type))
    if doc_status not in DOC_STATUSES:
        return _fail("doc-add", "invalid-status", "未知文档状态：" + str(doc_status))
    try:
        envelope = _node_envelope(role, acl, confidence)
    except ValueError as exc:
        return _fail("doc-add", "invalid-envelope", str(exc))
    digest = checksum
    if digest is None:
        digest = ""
        kb = _kb_root(base)
        rel = Path(path.replace("\\", "/"))
        if kb is not None and not rel.is_absolute() and ".." not in rel.parts:
            candidate = (kb / rel).resolve()
            if kb == candidate or kb in candidate.parents:
                if candidate.is_file():
                    digest = _sha256_file(candidate)
    now = _now_iso()
    entry = {
        "id": _unique_id("D", _doc_ids(base)), "title": title, "scene_id": scene_id,
        "path": path, "type": doc_type, "doc_version": str(doc_version or ""), "status": doc_status,
        "checksum": str(digest or ""), "notes": str(notes or ""), "source": str(source or ""),
        "created_at": now, "updated_at": now, **envelope,
    }
    _append_jsonl(_board_path(base, "documents.jsonl"), entry)
    render_board(base)
    return _ok("doc-add", document=entry)


def health_add(root: str, scope: str, health_status: str, summary: str, metrics=None, issues=None,
               source: str = "", title: str = "", role: str = "WorkBuddy", acl: str = "shared",
               confidence: str = "high") -> dict:
    base = _root(root)
    if health_status not in HEALTH_STATUSES:
        return _fail("health-add", "invalid-status", "未知体检状态：" + str(health_status))
    summary = str(summary or "").strip()
    if not summary:
        return _fail("health-add", "invalid-argument", "summary is required")
    if metrics is None:
        metrics = {}
    if issues is None:
        issues = []
    if not isinstance(metrics, dict):
        return _fail("health-add", "invalid-metrics", "metrics must be an object")
    if not isinstance(issues, list):
        return _fail("health-add", "invalid-issues", "issues must be a list")
    try:
        envelope = _node_envelope(role, acl, confidence)
    except ValueError as exc:
        return _fail("health-add", "invalid-envelope", str(exc))
    entry = {
        "id": _unique_id("H", _health_ids(base)), "ts": _now_iso(), "scope": str(scope or "knowledge-base"),
        "title": (str(title or "").strip() or "体检：" + str(scope or "knowledge-base")),
        "status": health_status, "summary": summary, "metrics": metrics, "issues": issues,
        "source": str(source or ""), **envelope,
    }
    _append_jsonl(_board_path(base, "health.jsonl"), entry)
    render_board(base)
    return _ok("health-add", health=entry)


def board(root: str, render: bool = False, reader_role: str = "WorkBuddy") -> dict:
    base = _root(root)
    try:
        todos = _read_jsonl(_board_path(base, "todos.jsonl"))
        documents = _read_jsonl(_board_path(base, "documents.jsonl"))
        health = _read_jsonl(_board_path(base, "health.jsonl"))
    except ValueError as exc:
        return _fail("board", "invalid-state", str(exc))
    if render:
        render_board(base)
    todos = [row for row in todos if _visible_row(row, reader_role)]
    documents = [row for row in documents if _visible_row(row, reader_role)]
    health = [row for row in health if _visible_row(row, reader_role)]
    return _ok("board", todos=todos, documents=documents, health=health,
               counts={"todos": len(todos), "documents": len(documents), "health": len(health)},
               reader_role=reader_role)


def render_board(root: str) -> None:
    base = _root(root)
    def shared(rows):
        return [row for row in rows if str(row.get("acl") or "shared") in ("shared", "public")]
    todos = shared(_read_jsonl(_board_path(base, "todos.jsonl")))
    documents = shared(_read_jsonl(_board_path(base, "documents.jsonl")))
    health = shared(_read_jsonl(_board_path(base, "health.jsonl")))
    today = _today()
    lines = [
        "---", "title: 共享看板", "type: memory", "aliases: [共享看板, BOARD]", "tags: [系统/记忆]",
        "created: " + today, "updated: " + today, "---", "",
        "# 共享看板", "",
        "> [!abstract] 用途",
        "> 跨场景协作的唯一共享面：待办总索引、文档台账、体检结果。只保存跨场景所需的最小字段；"
        "场景内细节留在 `02_scenes/<scene>/memory.jsonl`，不在此处复制。", "",
        "## 待办总索引（%d）" % len(todos), "",
        "| id | 场景 | 标题 | 负责人 | 状态 | 优先级 | 截止 |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in todos:
        lines.append("| {} | {} | {} | {} | {} | {} | {} |".format(
            _cell(row.get("id")), _cell(row.get("scene_id")), _cell(row.get("title")),
            _cell(row.get("owner")), _cell(row.get("status")), _cell(row.get("priority")), _cell(row.get("due")),
        ))
    if not todos:
        lines.append("| — | — | 暂无待办 | — | — | — | — |")
    lines += [
        "", "## 文档台账（%d）" % len(documents), "",
        "| id | 场景 | 标题 | 路径 | 类型 | 文档版本 | 状态 | 校验和 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in documents:
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            _cell(row.get("id")), _cell(row.get("scene_id")), _cell(row.get("title")),
            _cell(row.get("path")), _cell(row.get("type")), _cell(row.get("doc_version")),
            _cell(row.get("status")), _cell(str(row.get("checksum") or "")[:12]),
        ))
    if not documents:
        lines.append("| — | — | 暂无文档 | — | — | — | — | — |")
    lines += [
        "", "## 体检结果（%d）" % len(health), "",
        "| 时间 | 范围 | 状态 | 摘要 |",
        "|---|---|---|---|",
    ]
    for row in health[-10:]:
        lines.append("| {} | {} | {} | {} |".format(
            _cell(row.get("ts")), _cell(row.get("scope")), _cell(row.get("status")), _cell(row.get("summary")),
        ))
    if not health:
        lines.append("| — | — | — | 暂无体检记录 |")
    lines += [
        "", "---", "",
        "> 本页由 `kb_viz_memory.py render_board` 生成；修改数据请使用看板命令，不要手改本页。", "",
    ]
    _write_text_atomic(_board_path(base, "BOARD.md"), "\n".join(lines))


# ---------------------------------------------------------------- shared bus

def _bus_path(base: Path) -> Path:
    return base / "03_board" / "shared_bus.jsonl"


def bus_send(root: str, sender_role: str, receiver_role: str, event: str, node_id: str = "",
             node_version: str = "", dedup_key: str = "", note: str = "") -> dict:
    base = _root(root)
    sender_role = str(sender_role or "").strip()
    receiver_role = str(receiver_role or "").strip()
    event = str(event or "").strip()
    if not sender_role or not receiver_role or not event:
        return _fail("bus-send", "invalid-argument", "sender_role, receiver_role and event are required")
    try:
        rows = _read_jsonl(_bus_path(base))
    except ValueError as exc:
        return _fail("bus-send", "invalid-state", str(exc))
    if dedup_key:
        for row in rows:
            if str(row.get("dedup_key") or "") == str(dedup_key):
                return _ok("bus-send", deduplicated=True, message=row)
    message = {
        "id": _unique_id("B", {str(row.get("id")) for row in rows if row.get("id")}),
        "ts": _now_iso(), "sender_role": sender_role, "receiver_role": receiver_role,
        "event": event, "node_id": str(node_id or ""), "node_version": str(node_version or ""),
        "dedup_key": str(dedup_key or ""), "note": str(note or ""), "status": "queued",
    }
    _append_jsonl(_bus_path(base), message)
    return _ok("bus-send", message=message, deduplicated=False)


def bus_list(root: str, reader_role: str = "WorkBuddy", limit: int = 0) -> dict:
    base = _root(root)
    reader_role = str(reader_role or "").strip()
    try:
        rows = _read_jsonl(_bus_path(base))
    except ValueError as exc:
        return _fail("bus-list", "invalid-state", str(exc))
    visible = [
        row for row in rows
        if str(row.get("sender_role") or "") == reader_role
        or str(row.get("receiver_role") or "") in ("*", reader_role)
    ]
    if limit and limit > 0:
        visible = visible[-limit:]
    return _ok("bus-list", messages=visible, count=len(visible), reader_role=reader_role)


# ---------------------------------------------------------------- archive sessions


def session_add(root: str, scene_id: str, title: str, source: str = "", summary: str = "",
                source_path: str = "", role: str = "WorkBuddy", acl: str = "private",
                confidence: str = "high") -> dict:
    base = _root(root)
    title = str(title or "").strip()
    if not title:
        return _fail("session-add", "invalid-argument", "title is required")
    try:
        _require_scene(base, scene_id)
    except ValueError as exc:
        return _fail("session-add", "unknown-scene", str(exc))
    try:
        envelope = _node_envelope(role, acl, confidence)
    except ValueError as exc:
        return _fail("session-add", "invalid-envelope", str(exc))
    existing = {str(row.get("id")) for row in _read_jsonl(base / "04_archive" / "sessions.jsonl") if row.get("id")}
    sid = _unique_id("S", existing)
    now = _now_iso()
    entry = {
        "id": sid, "ts": now, "scene_id": scene_id, "title": title, "source": str(source or ""),
        "summary": str(summary or ""), "source_path": str(source_path or ""), "status": "archived",
        **envelope,
    }
    _append_jsonl(base / "04_archive" / "sessions.jsonl", entry)
    today = _today()
    md = (
        "---\n"
        "title: {}\n"
        "type: memory\n"
        "aliases: [{}]\n"
        "tags: [系统/记忆]\n"
        "created: {}\n"
        "updated: {}\n"
        "---\n\n"
        "# 会话归档 · {}\n\n"
        "> [!abstract] 会话摘要\n"
        "> {}\n\n"
        "- 会话 id：`{}`\n"
        "- 场景：`{}`\n"
        "- 来源：`{}`\n"
        "- 原始会话路径 / 引用：`{}`\n"
    ).format(
        json.dumps(title, ensure_ascii=False), json.dumps(sid, ensure_ascii=False), today, today, title,
        " ".join(str(summary or "（未填写摘要）").split()), sid, scene_id, source or "-", source_path or "-",
    )
    _write_text_atomic(base / "04_archive" / "sessions" / (sid + ".md"), md)
    return _ok("session-add", session=entry, markdown=str(base / "04_archive" / "sessions" / (sid + ".md")))


# ---------------------------------------------------------------- backups


def _iter_backup_files(base: Path):
    files = []
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(base).as_posix()
        if rel.startswith("04_archive/backups/"):
            continue
        if "__pycache__" in path.parts:
            continue
        if ".tmp-" in path.name:
            continue
        files.append((rel, path))
    files.sort(key=lambda item: item[0])
    return files


def _backup_id(base: Path) -> str:
    base_id = "bk-" + datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    candidate = base_id
    counter = 1
    while (base / "04_archive" / "backups" / candidate).exists():
        counter += 1
        candidate = "{}-{:02d}".format(base_id, counter)
    return candidate


def create_backup(root: str, note: str = "") -> dict:
    base = _root(root)
    if not (base / "01_rules").is_dir():
        raise ValueError("memory root is not initialized: " + str(base))
    bid = _backup_id(base)
    backup_dir = base / "04_archive" / "backups" / bid
    backup_dir.mkdir(parents=True, exist_ok=False)
    zip_path = backup_dir / "backup.zip"
    entries = []
    try:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for rel, path in _iter_backup_files(base):
                data = path.read_bytes()
                archive.writestr(rel, data)
                entries.append({"path": rel, "size": len(data), "sha256": _sha256_bytes(data)})
        zip_sha = _sha256_file(zip_path)
        created = _now_iso()
        manifest = {
            "schema_version": SCHEMA_VERSION, "backup_id": bid, "created_at": created,
            "note": str(note or ""), "root": str(base), "scope": "all_layers",
            "excludes": ["04_archive/backups/**", "*.tmp-*", "__pycache__/**"],
            "files": entries, "file_count": len(entries), "zip_sha256": zip_sha,
        }
        manifest_path = backup_dir / "manifest.json"
        _write_text_atomic(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        record = {
            "id": bid, "created_at": created, "note": str(note or ""),
            "zip_path": "04_archive/backups/{}/backup.zip".format(bid),
            "manifest_path": "04_archive/backups/{}/manifest.json".format(bid),
            "zip_sha256": zip_sha, "file_count": len(entries),
        }
        _append_jsonl(base / "04_archive" / "backups" / "index.jsonl", record)
        _append_jsonl(base / "04_archive" / "archive_log.jsonl", {
            "id": "A-" + uuid.uuid4().hex[:10], "action": "backup", "ts": created,
            "backup_id": bid, "file_count": len(entries), "zip_sha256": zip_sha,
        })
    except Exception:
        shutil.rmtree(backup_dir, ignore_errors=True)
        raise
    return _ok("backup", backup_id=bid, zip_path=str(zip_path), manifest_path=str(manifest_path),
               file_count=len(entries), zip_sha256=zip_sha)


def _list_backup_records(base: Path) -> list:
    return _read_jsonl(base / "04_archive" / "backups" / "index.jsonl")


def list_backups(root: str) -> dict:
    base = _root(root)
    try:
        records = _list_backup_records(base)
    except ValueError as exc:
        return _fail("backups", "invalid-state", str(exc))
    return _ok("backups", backups=records, count=len(records))


def _require_backup_id(backup_id: str) -> str:
    backup_id = str(backup_id or "").strip()
    if not BACKUP_ID_RE.match(backup_id) or ".." in backup_id:
        raise ValueError("invalid backup id: " + backup_id)
    return backup_id


def verify_backup(root: str, backup_id: str) -> dict:
    base = _root(root)
    try:
        backup_id = _require_backup_id(backup_id)
    except ValueError as exc:
        return _fail("verify-backup", "invalid-argument", str(exc))
    backup_dir = base / "04_archive" / "backups" / backup_id
    zip_path = backup_dir / "backup.zip"
    manifest_path = backup_dir / "manifest.json"
    errors = []
    if not manifest_path.is_file():
        return _fail("verify-backup", "backup-not-found", "找不到备份清单：" + backup_id)
    try:
        manifest = _read_json(manifest_path)
    except ValueError as exc:
        return _fail("verify-backup", "invalid-manifest", str(exc))
    if not zip_path.is_file():
        return _fail("verify-backup", "zip-missing", "找不到备份文件：" + str(zip_path))
    if manifest.get("zip_sha256") and _sha256_file(zip_path) != manifest["zip_sha256"]:
        errors.append("backup.zip 的 SHA256 与清单不一致")
    files = manifest.get("files") if isinstance(manifest.get("files"), list) else []
    expected = {str(item.get("path")): item for item in files if isinstance(item, dict) and item.get("path")}
    try:
        with zipfile.ZipFile(zip_path) as archive:
            actual = {}
            for info in archive.infolist():
                if info.is_dir():
                    continue
                try:
                    safe = _normalize_zip_name(info.filename)
                except ValueError as exc:
                    errors.append(str(exc))
                    continue
                if safe is not None:
                    actual[safe] = info
            if set(actual) != set(expected):
                missing = sorted(set(expected) - set(actual))
                extra = sorted(set(actual) - set(expected))
                if missing:
                    errors.append("zip 中缺少清单文件：" + ", ".join(missing[:5]))
                if extra:
                    errors.append("zip 中存在清单外文件：" + ", ".join(extra[:5]))
            for name in sorted(set(actual) & set(expected)):
                with archive.open(actual[name]) as handle:
                    data = handle.read()
                spec = expected[name]
                if len(data) != int(spec.get("size", -1)):
                    errors.append("文件大小不一致：" + name)
                if _sha256_bytes(data) != spec.get("sha256"):
                    errors.append("文件 SHA256 不一致：" + name)
    except zipfile.BadZipFile as exc:
        errors.append("备份 zip 无法解析：" + str(exc))
    return _ok("verify-backup", backup_id=backup_id, valid=not errors, errors=errors,
               file_count=len(expected)) if not errors else _fail(
        "verify-backup", "invalid-backup", "; ".join(errors), backup_id=backup_id, errors=errors)


def _normalize_zip_name(name: str):
    normalized = str(name or "").replace("\\", "/")
    if normalized.endswith("/"):
        return None
    if normalized.startswith("/") or ":" in normalized.split("/")[0]:
        raise ValueError("zip 中包含绝对路径：" + normalized)
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ValueError("zip 中包含越界路径：" + normalized)
    return "/".join(parts)


def restore_backup(root: str, backup_id: str, note: str = "") -> dict:
    base = _root(root)
    try:
        backup_id = _require_backup_id(backup_id)
    except ValueError as exc:
        return _fail("restore", "invalid-argument", str(exc))
    backup_dir = base / "04_archive" / "backups" / backup_id
    zip_path = backup_dir / "backup.zip"
    manifest_path = backup_dir / "manifest.json"
    if not zip_path.is_file() or not manifest_path.is_file():
        return _fail("restore", "backup-not-found", "找不到备份：" + backup_id)
    try:
        manifest = _read_json(manifest_path)
    except ValueError as exc:
        return _fail("restore", "invalid-manifest", str(exc))
    if manifest.get("zip_sha256") and _sha256_file(zip_path) != manifest["zip_sha256"]:
        return _fail("restore", "zip-sha-mismatch", "备份 zip 的 SHA256 与清单不一致，拒绝恢复")
    expected = {}
    for item in manifest.get("files") or []:
        if isinstance(item, dict) and item.get("path"):
            expected[str(item["path"])] = item
    if not expected:
        return _fail("restore", "invalid-manifest", "备份清单为空")
    pre_restore = None
    try:
        with tempfile.TemporaryDirectory(prefix="kb-memory-restore-") as temp_dir:
            temp_root = Path(temp_dir)
            actual = {}
            with zipfile.ZipFile(zip_path) as archive:
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    name = _normalize_zip_name(info.filename)
                    if name is None:
                        continue
                    if name.startswith("04_archive/backups/"):
                        raise ValueError("备份不能包含备份仓库：" + name)
                    actual[name] = info
                if set(actual) != set(expected):
                    raise ValueError("备份 zip 的文件集合与清单不一致")
                for name, info in actual.items():
                    dest = (temp_root / name).resolve()
                    if temp_root != dest and temp_root not in dest.parents:
                        raise ValueError("非法恢复路径：" + name)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info) as source_handle, dest.open("wb") as target_handle:
                        shutil.copyfileobj(source_handle, target_handle)
                    data = dest.read_bytes()
                    spec = expected[name]
                    if len(data) != int(spec.get("size", -1)) or _sha256_bytes(data) != spec.get("sha256"):
                        raise ValueError("恢复内容校验失败：" + name)
            snapshot_check = verify_root(str(temp_root))
            if not snapshot_check.get("ok"):
                return _fail("restore", "snapshot-invalid", "备份内容未通过一致性校验",
                             backup_id=backup_id, verify=snapshot_check)
            if (base / "01_rules").is_dir():
                pre_restore = create_backup(base, note="pre-restore " + backup_id)["backup_id"]
            for rel in ("01_rules", "02_scenes", "03_board", "schemas", "04_archive/sessions"):
                target = base / rel
                if target.exists():
                    shutil.rmtree(target)
            for rel in ("04_archive/archive_memories.jsonl", "04_archive/archive_log.jsonl"):
                target = base / rel
                if target.exists():
                    target.unlink()
            for name in sorted(actual):
                if name == "04_archive/audit_log.jsonl":
                    continue  # audit log is append-only and must not roll back on restore
                dest = base / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2((temp_root / name), dest)
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        return _fail("restore", "restore-failed", str(exc), backup_id=backup_id,
                     pre_restore_backup=pre_restore)
    _append_jsonl(base / "04_archive" / "archive_log.jsonl", {
        "id": "A-" + uuid.uuid4().hex[:10], "action": "restore", "ts": _now_iso(),
        "backup_id": backup_id, "pre_restore_backup": pre_restore, "note": str(note or ""),
    })
    post = verify_root(str(base))
    return _ok("restore", backup_id=backup_id, pre_restore_backup=pre_restore,
               verify=post) if post.get("ok") else _fail(
        "restore", "post-verify-failed", "恢复后一致性校验未通过",
        backup_id=backup_id, pre_restore_backup=pre_restore, verify=post)


# ---------------------------------------------------------------- verification


def _check_envelope(label: str, row: dict, errors: list, warnings: list, require_title: bool = False,
                    legacy_doc_version: bool = False) -> None:
    for field in ("role", "acl", "version", "supersedes", "last_hit", "confidence"):
        if field not in row:
            warnings.append("{} 缺少 v1.1 字段 {}（legacy）".format(label, field))
    if "acl" in row and row.get("acl") not in ACL_LEVELS:
        errors.append("{} 的 acl 不合规：{}".format(label, row.get("acl")))
    if "version" in row and not isinstance(row.get("version"), int):
        if legacy_doc_version and "doc_version" not in row and isinstance(row.get("version"), str):
            warnings.append("{} 的 version 为 legacy 文档版本字符串（migrate 后转为 doc_version）".format(label))
        else:
            errors.append("{} 的 version 必须为整数".format(label))
    if "confidence" in row and row.get("confidence") not in CONFIDENCE_LEVELS:
        errors.append("{} 的 confidence 不合规：{}".format(label, row.get("confidence")))
    if "supersedes" in row and row.get("supersedes") is not None and not isinstance(row.get("supersedes"), str):
        errors.append("{} 的 supersedes 必须为字符串或 null".format(label))
    if require_title and not str(row.get("title") or "").strip():
        errors.append("{} 缺少 title".format(label))


def verify_root(root: str) -> dict:
    base = _root(root)
    errors = []
    warnings = []
    stats = {"rules": 0, "scenes": 0, "memories": 0, "todos": 0, "documents": 0,
             "health": 0, "sessions": 0, "archived_memories": 0, "backups": 0,
             "bus": 0, "audit": 0}

    def bad(message: str) -> None:
        errors.append(message)

    for rel in ("01_rules", "02_scenes", "03_board", "04_archive"):
        if not (base / rel).is_dir():
            bad("缺少目录：" + rel)
    for rel in ("01_rules/rules.json", "02_scenes/scenes.json", "03_board/todos.jsonl",
                "03_board/documents.jsonl", "03_board/health.jsonl", "04_archive/sessions.jsonl",
                "04_archive/archive_memories.jsonl", "04_archive/archive_log.jsonl"):
        if not (base / rel).is_file():
            bad("缺少文件：" + rel)
    if not (base / "03_board" / "BOARD.md").is_file():
        warnings.append("缺少看板渲染文件：03_board/BOARD.md（可运行 board --render 重建）")
    for rel in ("03_board/shared_bus.jsonl", "04_archive/audit_log.jsonl"):
        if not (base / rel).is_file():
            warnings.append("缺少可选新文件（legacy）：" + rel)

    rule_ids = set()
    rules_data = None
    rules_path = base / "01_rules" / "rules.json"
    if rules_path.is_file():
        try:
            rules_data = _read_json(rules_path)
        except ValueError as exc:
            bad(str(exc))
        if rules_data is not None:
            rows = rules_data.get("rules") if isinstance(rules_data, dict) else None
            if not isinstance(rows, list) or not rows:
                bad("rules.json 缺少非空 rules 数组")
            else:
                for row in rows:
                    if not isinstance(row, dict) or not row.get("id") or not row.get("statement"):
                        bad("规则条目缺少 id 或 statement")
                        continue
                    rid = str(row.get("id"))
                    if rid in rule_ids:
                        bad("规则 id 重复：" + rid)
                    rule_ids.add(rid)
                    _check_envelope("rule " + rid, row, errors, warnings, require_title=True)
                stats["rules"] = len(rows)

    scene_ids = set()
    memory_ids = set()
    scenes_data = None
    scenes_path = base / "02_scenes" / "scenes.json"
    if scenes_path.is_file():
        try:
            scenes_data = _load_scenes(base)
        except ValueError as exc:
            bad(str(exc))
        if scenes_data is not None:
            if not isinstance(scenes_data.get("scenes"), list) or not scenes_data["scenes"]:
                bad("scenes.json 缺少非空 scenes 数组")
            else:
                for scene in scenes_data["scenes"]:
                    if not isinstance(scene, dict) or not isinstance(scene.get("id"), str):
                        bad("场景登记项格式错误")
                        continue
                    sid = scene["id"]
                    if sid in scene_ids:
                        bad("场景 id 重复：" + sid)
                    scene_ids.add(sid)
                    if not SCENE_ID_RE.match(sid):
                        bad("场景 id 不合规：" + sid)
                    sdir = base / "02_scenes" / sid
                    if not sdir.is_dir():
                        bad("场景目录不存在：" + sid)
                        continue
                    if not (sdir / "SCENE.md").is_file():
                        bad("场景缺少 SCENE.md：" + sid)
                    try:
                        memories = _read_jsonl(sdir / "memory.jsonl")
                    except ValueError as exc:
                        bad(str(exc))
                        continue
                    for row in memories:
                        mid = str(row.get("id") or "")
                        if not mid:
                            bad("场景 {} 存在缺少 id 的记忆".format(sid))
                        elif mid in memory_ids:
                            bad("记忆 id 重复：" + mid)
                        memory_ids.add(mid)
                        _check_envelope("memory " + (mid or "?"), row, errors, warnings)
                        if str(row.get("scene_id") or "") != sid:
                            bad("场景隔离破坏：{} 中的记忆 {}，scene_id={}".format(sid, mid, row.get("scene_id")))
                        if row.get("status") not in MEMORY_STATUSES:
                            bad("记忆 {} 的状态不合规：{}".format(mid, row.get("status")))
                        if row.get("type") not in MEMORY_TYPES:
                            bad("记忆 {} 的类型不合规：{}".format(mid, row.get("type")))
                        if not str(row.get("content") or "").strip():
                            bad("记忆 {} 内容为空".format(mid))
                        stats["memories"] += 1
                stats["scenes"] = len(scene_ids)

    try:
        todos = _read_jsonl(base / "03_board" / "todos.jsonl")
        documents = _read_jsonl(base / "03_board" / "documents.jsonl")
        health = _read_jsonl(base / "03_board" / "health.jsonl")
    except ValueError as exc:
        bad(str(exc))
        todos, documents, health = [], [], []
    for kind, rows, statuses in (("todo", todos, TODO_STATUSES), ("document", documents, DOC_STATUSES),
                                 ("health", health, HEALTH_STATUSES)):
        ids = set()
        for row in rows:
            rid = str(row.get("id") or "")
            if not rid:
                bad("{} 存在缺少 id 的条目".format(kind))
            elif rid in ids:
                bad("{} id 重复：{}".format(kind, rid))
            ids.add(rid)
            if kind in ("todo", "document") and row.get("scene_id") not in ("global", None):
                if row.get("scene_id") not in scene_ids:
                    bad("{} {} 引用了未知场景：{}".format(kind, rid, row.get("scene_id")))
            if row.get("status") not in statuses:
                bad("{} {} 状态不合规：{}".format(kind, rid, row.get("status")))
            _check_envelope("{} {}".format(kind, rid), row, errors, warnings,
                            require_title=kind in ("todo", "document"),
                            legacy_doc_version=(kind == "document"))
            if kind == "todo" and not str(row.get("title") or "").strip():
                bad("todo {} 缺少 title".format(rid))
            if kind == "document" and (not str(row.get("title") or "").strip() or not str(row.get("path") or "").strip()):
                bad("document {} 缺少 title 或 path".format(rid))
            if kind == "health" and not str(row.get("summary") or "").strip():
                bad("health {} 缺少 summary".format(rid))
    stats["todos"], stats["documents"], stats["health"] = len(todos), len(documents), len(health)

    try:
        sessions = _read_jsonl(base / "04_archive" / "sessions.jsonl")
        archived = _read_jsonl(base / "04_archive" / "archive_memories.jsonl")
        _read_jsonl(base / "04_archive" / "archive_log.jsonl")
        backups = _list_backup_records(base) if (base / "04_archive" / "backups" / "index.jsonl").is_file() else []
    except ValueError as exc:
        bad(str(exc))
        sessions, archived, backups = [], [], []
    for row in sessions:
        if str(row.get("scene_id") or "") not in scene_ids and row.get("scene_id") != "global":
            bad("历史会话 {} 引用了未知场景：{}".format(row.get("id"), row.get("scene_id")))
        if not str(row.get("title") or "").strip():
            bad("历史会话 {} 缺少 title".format(row.get("id")))
        _check_envelope("session " + str(row.get("id") or "?"), row, errors, warnings)
    for row in archived:
        if str(row.get("scene_id") or "") not in scene_ids:
            bad("归档记忆 {} 引用了未知场景：{}".format(row.get("id"), row.get("scene_id")))
        _check_envelope("archived-memory " + str(row.get("id") or "?"), row, errors, warnings)
    stats["sessions"], stats["archived_memories"], stats["backups"] = len(sessions), len(archived), len(backups)

    try:
        bus = _read_jsonl(base / "03_board" / "shared_bus.jsonl") if (base / "03_board" / "shared_bus.jsonl").is_file() else []
        audit = _read_jsonl(base / "04_archive" / "audit_log.jsonl") if (base / "04_archive" / "audit_log.jsonl").is_file() else []
    except ValueError as exc:
        bad(str(exc))
        bus, audit = [], []
    for row in bus:
        if not row.get("id") or not row.get("sender_role") or not row.get("receiver_role") or not row.get("event"):
            bad("共享总线消息缺少 id / sender_role / receiver_role / event")
    stats["bus"], stats["audit"] = len(bus), len(audit)

    if not errors:
        return _ok("verify", root=str(base), errors=[], warnings=warnings, stats=stats)
    return _fail("verify", "verification-failed", "记忆系统一致性检查未通过", root=str(base),
                 errors=errors, warnings=warnings, stats=stats)


# ---------------------------------------------------------------- migration and audit


def migrate_nodes(root: str, apply: bool = False) -> dict:
    base = _root(root)
    today = _today()
    changes = {"rules_fields": 0, "memory_fields": 0, "todo_fields": 0,
               "document_fields": 0, "health_fields": 0, "session_fields": 0,
               "archived_fields": 0}

    def add_defaults(row: dict, defaults: dict, counter: str) -> bool:
        changed = False
        for key, value in defaults.items():
            if key not in row:
                row[key] = value
                changes[counter] += 1
                changed = True
        return changed

    rules_path = base / "01_rules" / "rules.json"
    rules = _read_json(rules_path)
    if not isinstance(rules.get("rules"), list):
        raise ValueError("rules.json has an invalid shape")
    rules_changed = False
    for row in rules["rules"]:
        if isinstance(row, dict):
            rules_changed = add_defaults(row, {
                "role": "WorkBuddy", "acl": "public", "version": 1, "supersedes": None,
                "last_hit": today, "confidence": "high", "tags": ["rule"],
            }, "rules_fields") or rules_changed
    if apply and rules_changed:
        _write_text_atomic(rules_path, json.dumps(rules, ensure_ascii=False, indent=2) + "\n")

    scenes = _load_scenes(base)["scenes"]
    for scene in scenes:
        sid = str(scene.get("id") or "")
        if not sid:
            continue
        path = _scene_memory_path(base, sid)
        rows = _read_jsonl(path)
        changed = False
        for row in rows:
            if not str(row.get("title") or "").strip():
                row["title"] = _derive_title(row.get("content") or row.get("id") or "记忆")
                changes["memory_fields"] += 1
                changed = True
            changed = add_defaults(row, {
                "role": "WorkBuddy", "acl": "private", "version": 1, "supersedes": None,
                "updated_at": row.get("ts") or _now_iso(), "last_hit": today,
                "confidence": "medium", "tags": [],
            }, "memory_fields") or changed
        if apply and changed:
            _write_jsonl(path, rows)

    todo_path = base / "03_board" / "todos.jsonl"
    todos = _read_jsonl(todo_path)
    todo_changed = False
    for row in todos:
        todo_changed = add_defaults(row, {
            "role": "WorkBuddy", "acl": "shared", "version": 1, "supersedes": None,
            "last_hit": today, "confidence": "high",
        }, "todo_fields") or todo_changed
    if apply and todo_changed:
        _write_jsonl(todo_path, todos)

    doc_path = base / "03_board" / "documents.jsonl"
    docs = _read_jsonl(doc_path)
    doc_changed = False
    for row in docs:
        if "doc_version" not in row:
            old_version = row.get("version")
            row["doc_version"] = str(old_version if old_version is not None else "")
            changes["document_fields"] += 1
            doc_changed = True
        if not isinstance(row.get("version"), int):
            row["version"] = 1
            changes["document_fields"] += 1
            doc_changed = True
        doc_changed = add_defaults(row, {
            "role": "WorkBuddy", "acl": "shared", "supersedes": None,
            "last_hit": today, "confidence": "high",
        }, "document_fields") or doc_changed
    if apply and doc_changed:
        _write_jsonl(doc_path, docs)

    health_path = base / "03_board" / "health.jsonl"
    health = _read_jsonl(health_path)
    health_changed = False
    for row in health:
        if not str(row.get("title") or "").strip():
            row["title"] = "体检：" + str(row.get("scope") or "knowledge-base")
            changes["health_fields"] += 1
            health_changed = True
        health_changed = add_defaults(row, {
            "role": "WorkBuddy", "acl": "shared", "version": 1, "supersedes": None,
            "last_hit": today, "confidence": "high",
        }, "health_fields") or health_changed
    if apply and health_changed:
        _write_jsonl(health_path, health)

    sessions_path = base / "04_archive" / "sessions.jsonl"
    sessions = _read_jsonl(sessions_path)
    session_changed = False
    for row in sessions:
        session_changed = add_defaults(row, {
            "role": "WorkBuddy", "acl": "private", "version": 1, "supersedes": None,
            "last_hit": today, "confidence": "high",
        }, "session_fields") or session_changed
    if apply and session_changed:
        _write_jsonl(sessions_path, sessions)

    archive_path = base / "04_archive" / "archive_memories.jsonl"
    archived = _read_jsonl(archive_path)
    archived_changed = False
    for row in archived:
        if not str(row.get("title") or "").strip():
            row["title"] = _derive_title(row.get("content") or row.get("id") or "记忆")
            changes["archived_fields"] += 1
            archived_changed = True
        archived_changed = add_defaults(row, {
            "role": "WorkBuddy", "acl": "private", "version": 1, "supersedes": None,
            "last_hit": today, "confidence": "medium", "tags": [],
        }, "archived_fields") or archived_changed
    if apply and archived_changed:
        _write_jsonl(archive_path, archived)

    if apply:
        _ensure_jsonl(base / "03_board" / "shared_bus.jsonl")
        _ensure_jsonl(base / "04_archive" / "audit_log.jsonl")
    return _ok("migrate", applied=bool(apply), changes=changes)


def append_audit(args, payload: dict) -> None:
    base = _root(str(getattr(args, "root", "")))
    if not (base / "04_archive").is_dir():
        return
    targets = []
    for key in ("entry", "rule", "todo", "document", "health", "session", "message", "archived"):
        obj = payload.get(key)
        if isinstance(obj, dict) and obj.get("id"):
            targets.append(str(obj["id"]))
    if payload.get("backup_id"):
        targets.append(str(payload["backup_id"]))
    detail = {"ok": bool(payload.get("ok")), "error": payload.get("error")}
    for key in ("count", "stats", "noop", "deduplicated", "pre_restore_backup", "changes"):
        if key in payload:
            detail[key] = payload[key]
    for attr in ("scene", "id", "status", "include_history", "from_session", "to_session",
                 "note", "sender_role", "receiver_role", "event", "apply"):
        value = getattr(args, attr, None)
        if value is not None:
            detail[attr] = value
    record = {
        "id": "A-" + datetime.now().astimezone().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6],
        "ts": _now_iso(),
        "actor": str(getattr(args, "actor", "WorkBuddy") or "WorkBuddy"),
        "role": str(getattr(args, "role", "WorkBuddy") or "WorkBuddy"),
        "action": str(getattr(args, "action", "unknown")),
        "ok": bool(payload.get("ok")),
        "targets": targets[:20],
        "detail": detail,
    }
    _append_jsonl(base / "04_archive" / "audit_log.jsonl", record)


# ---------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kb_viz_memory")
    sub = parser.add_subparsers(dest="action", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", required=True, help="memory root directory")
    common.add_argument("--actor", default="WorkBuddy", help="audit actor name")
    common.add_argument("--role", default="WorkBuddy", help="caller / owning role for ACL")

    for name in ("init", "status", "verify", "rules-list", "scene-list", "backups"):
        sub.add_parser(name, parents=[common])

    rules_add = sub.add_parser("rule-add", parents=[common])
    rules_add.add_argument("--id", required=True)
    rules_add.add_argument("--title", required=True)
    rules_add.add_argument("--statement", required=True)
    rules_add.add_argument("--priority", type=int, default=50)
    rules_add.add_argument("--source", default="")
    rules_add.add_argument("--acl", default="public")

    scene_add_p = sub.add_parser("scene-add", parents=[common])
    scene_add_p.add_argument("--id", required=True)
    scene_add_p.add_argument("--name", required=True)
    scene_add_p.add_argument("--description", default="")
    scene_add_p.add_argument("--scene-status", default="active")

    memory_add_p = sub.add_parser("memory-add", parents=[common])
    memory_add_p.add_argument("--scene", required=True)
    memory_add_p.add_argument("--content", required=True)
    memory_add_p.add_argument("--type", dest="mem_type", default="fact")
    memory_add_p.add_argument("--source", default="")
    memory_add_p.add_argument("--importance", default="medium")
    memory_add_p.add_argument("--confidence", default="medium")
    memory_add_p.add_argument("--tags", default="")
    memory_add_p.add_argument("--title", default="")
    memory_add_p.add_argument("--acl", default="private")

    memory_list_p = sub.add_parser("memory-list", parents=[common])
    memory_list_p.add_argument("--scene", required=True)
    memory_list_p.add_argument("--status", default="")
    memory_list_p.add_argument("--include-history", action="store_true")

    memory_archive_p = sub.add_parser("memory-archive", parents=[common])
    memory_archive_p.add_argument("--scene", required=True)
    memory_archive_p.add_argument("--id", required=True)
    memory_archive_p.add_argument("--reason", required=True)

    memory_supersede_p = sub.add_parser("memory-supersede", parents=[common])
    memory_supersede_p.add_argument("--scene", required=True)
    memory_supersede_p.add_argument("--id", required=True)
    memory_supersede_p.add_argument("--content", required=True)
    memory_supersede_p.add_argument("--title", default="")
    memory_supersede_p.add_argument("--type", dest="mem_type", default="")
    memory_supersede_p.add_argument("--source", default="")
    memory_supersede_p.add_argument("--importance", default="")
    memory_supersede_p.add_argument("--confidence", default="")
    memory_supersede_p.add_argument("--tags", default=None)
    memory_supersede_p.add_argument("--acl", default="")

    memory_revoke_p = sub.add_parser("memory-revoke", parents=[common])
    memory_revoke_p.add_argument("--scene", required=True)
    memory_revoke_p.add_argument("--id", required=True)
    memory_revoke_p.add_argument("--reason", required=True)

    todo_add_p = sub.add_parser("todo-add", parents=[common])
    todo_add_p.add_argument("--scene", required=True)
    todo_add_p.add_argument("--title", required=True)
    todo_add_p.add_argument("--owner", default="")
    todo_add_p.add_argument("--priority", default="medium")
    todo_add_p.add_argument("--due", default="")
    todo_add_p.add_argument("--notes", default="")
    todo_add_p.add_argument("--source", default="")
    todo_add_p.add_argument("--acl", default="shared")

    todo_update_p = sub.add_parser("todo-update", parents=[common])
    todo_update_p.add_argument("--id", required=True)
    todo_update_p.add_argument("--status", default=None)
    todo_update_p.add_argument("--owner", default=None)
    todo_update_p.add_argument("--priority", default=None)
    todo_update_p.add_argument("--due", default=None)
    todo_update_p.add_argument("--notes", default=None)

    doc_add_p = sub.add_parser("doc-add", parents=[common])
    doc_add_p.add_argument("--scene", required=True)
    doc_add_p.add_argument("--title", required=True)
    doc_add_p.add_argument("--path", required=True)
    doc_add_p.add_argument("--type", dest="doc_type", default="note")
    doc_add_p.add_argument("--version", default="1.0")
    doc_add_p.add_argument("--status", dest="doc_status", default="draft")
    doc_add_p.add_argument("--notes", default="")
    doc_add_p.add_argument("--source", default="")
    doc_add_p.add_argument("--checksum", default=None)
    doc_add_p.add_argument("--acl", default="shared")

    health_add_p = sub.add_parser("health-add", parents=[common])
    health_add_p.add_argument("--scope", default="knowledge-base")
    health_add_p.add_argument("--status", dest="health_status", default="ok")
    health_add_p.add_argument("--summary", required=True)
    health_add_p.add_argument("--metrics", default="")
    health_add_p.add_argument("--issues", default="")
    health_add_p.add_argument("--source", default="")
    health_add_p.add_argument("--title", default="")
    health_add_p.add_argument("--acl", default="shared")

    session_add_p = sub.add_parser("session-add", parents=[common])
    session_add_p.add_argument("--scene", required=True)
    session_add_p.add_argument("--title", required=True)
    session_add_p.add_argument("--source", default="")
    session_add_p.add_argument("--summary", default="")
    session_add_p.add_argument("--path", default="")
    session_add_p.add_argument("--acl", default="private")

    board_p = sub.add_parser("board", parents=[common])
    board_p.add_argument("--render", action="store_true")

    bus_send_p = sub.add_parser("bus-send", parents=[common])
    bus_send_p.add_argument("--sender-role", default="WorkBuddy")
    bus_send_p.add_argument("--receiver-role", required=True)
    bus_send_p.add_argument("--event", required=True)
    bus_send_p.add_argument("--node-id", default="")
    bus_send_p.add_argument("--node-version", default="")
    bus_send_p.add_argument("--dedup-key", default="")
    bus_send_p.add_argument("--note", default="")

    bus_list_p = sub.add_parser("bus-list", parents=[common])
    bus_list_p.add_argument("--limit", type=int, default=0)

    backup_p = sub.add_parser("backup", parents=[common])
    backup_p.add_argument("--note", default="")

    restore_p = sub.add_parser("restore", parents=[common])
    restore_p.add_argument("--backup-id", required=True)
    restore_p.add_argument("--note", default="")

    verify_backup_p = sub.add_parser("verify-backup", parents=[common])
    verify_backup_p.add_argument("--backup-id", required=True)

    migrate_p = sub.add_parser("migrate", parents=[common])
    migrate_p.add_argument("--apply", action="store_true")

    rotation_p = sub.add_parser("rotation", parents=[common])
    rotation_p.add_argument("--from-session", default="")
    rotation_p.add_argument("--to-session", default="")
    rotation_p.add_argument("--note", default="")
    return parser


def dispatch(args) -> dict:
    a = args
    role = getattr(a, "role", "WorkBuddy") or "WorkBuddy"
    if a.action == "init":
        return init_root(a.root)
    if a.action == "status":
        return status(a.root)
    if a.action == "verify":
        return verify_root(a.root)
    if a.action == "rules-list":
        return rules_list(a.root, role)
    if a.action == "rule-add":
        return rule_add(a.root, a.id, a.title, a.statement, a.priority, a.source, role=role, acl=a.acl)
    if a.action == "scene-list":
        return scene_list(a.root)
    if a.action == "scene-add":
        return scene_add(a.root, a.id, a.name, a.description, a.scene_status)
    if a.action == "memory-add":
        return memory_add(a.root, a.scene, a.content, a.mem_type, a.source, a.importance,
                          a.confidence, a.tags, title=a.title, role=role, acl=a.acl)
    if a.action == "memory-list":
        return memory_list(a.root, a.scene, a.status, role, a.include_history)
    if a.action == "memory-archive":
        return memory_archive(a.root, a.scene, a.id, a.reason)
    if a.action == "memory-supersede":
        return memory_supersede(a.root, a.scene, a.id, a.content, a.title, a.mem_type, a.source,
                                a.importance, a.confidence, a.tags, a.acl, role="")
    if a.action == "memory-revoke":
        return memory_revoke(a.root, a.scene, a.id, a.reason)
    if a.action == "todo-add":
        return todo_add(a.root, a.scene, a.title, a.owner, a.priority, a.due, a.notes, a.source,
                        role=role, acl=a.acl)
    if a.action == "todo-update":
        return todo_update(a.root, a.id, a.status, a.owner, a.priority, a.due, a.notes)
    if a.action == "doc-add":
        return doc_add(a.root, a.scene, a.title, a.path, a.doc_type, doc_version=a.version,
                       doc_status=a.doc_status, notes=a.notes, source=a.source, checksum=a.checksum,
                       role=role, acl=a.acl)
    if a.action == "health-add":
        metrics = json.loads(a.metrics) if a.metrics else {}
        issues = json.loads(a.issues) if a.issues else []
        return health_add(a.root, a.scope, a.health_status, a.summary, metrics, issues, a.source,
                          title=a.title, role=role, acl=a.acl)
    if a.action == "session-add":
        return session_add(a.root, a.scene, a.title, a.source, a.summary, a.path,
                           role=role, acl=a.acl)
    if a.action == "board":
        return board(a.root, render=a.render, reader_role=role)
    if a.action == "bus-send":
        return bus_send(a.root, a.sender_role, a.receiver_role, a.event, a.node_id,
                        a.node_version, a.dedup_key, a.note)
    if a.action == "bus-list":
        return bus_list(a.root, role, a.limit)
    if a.action == "migrate":
        return migrate_nodes(a.root, apply=a.apply)
    if a.action == "rotation":
        return _ok("rotation", from_session=a.from_session, to_session=a.to_session, note=a.note)
    if a.action == "backup":
        return create_backup(a.root, a.note)
    if a.action == "backups":
        return list_backups(a.root)
    if a.action == "restore":
        return restore_backup(a.root, a.backup_id, a.note)
    if a.action == "verify-backup":
        return verify_backup(a.root, a.backup_id)
    return _fail(str(a.action), "unknown-action", "未知动作：" + str(a.action))


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
    args = build_parser().parse_args(argv)
    try:
        payload = dispatch(args)
    except Exception as exc:  # surfaced as structured JSON
        payload = {"ok": False, "action": getattr(args, "action", None), "error": "internal-error", "message": str(exc)}
    try:
        append_audit(args, payload)
    except Exception:
        pass  # auditing must never change the action result
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
