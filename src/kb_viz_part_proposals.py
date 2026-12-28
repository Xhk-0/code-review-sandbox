"""Proposed reusable parts extracted from read-only plugin dissections.

Proposals deliberately live outside ``kb_viz_parts.CATALOG``. They preserve
source provenance and remain ``proposed``/non-installable until a reviewed code
change adds an implementation and tests. This makes extracted parts reusable
without mutating source plugins or auto-enabling downloaded code.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

try:
    from .kb_viz_capsule import store_lock
except ImportError:  # flat layout used by the installed plugin
    from kb_viz_capsule import store_lock

SCHEMA_VERSION = 1
MAX_PROPOSALS = 120
PROPOSAL_FILE = "part-proposals.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug(value: str, fallback: str = "part") -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value or "")).strip("-.")
    return text[:42] or fallback


def _clip(value, limit: int) -> str:
    return str(value or "")[:limit]


def _path(data_dir: str) -> Path:
    return Path(data_dir).expanduser().resolve() / PROPOSAL_FILE


def _https_source_url(value) -> str:
    text = str(value or "").strip()
    if not text or any(ord(char) < 33 or ord(char) == 127 for char in text):
        return ""
    try:
        parsed = urllib.parse.urlparse(text)
    except ValueError:
        return ""
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        return ""
    return parsed.geturl()[:500]


def _load(data_dir: str) -> dict:
    path = _path(data_dir)
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "proposals": []}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("part proposals file is invalid") from exc
    if not isinstance(value, dict) or value.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported part proposals file")
    if not isinstance(value.get("proposals"), list):
        raise ValueError("part proposals list is invalid")
    return value


def _save(data_dir: str, value: dict) -> None:
    path = _path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp-" + str(os.getpid()))
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def propose_parts(data_dir: str, dissection: dict, selected_parts: list[dict] | None = None,
                  lock_timeout: float = 8.0) -> dict:
    if not isinstance(dissection, dict):
        raise ValueError("dissection is required")
    parts = selected_parts if selected_parts is not None else (dissection.get("parts") or [])
    source_info = dissection.get("source") if isinstance(dissection.get("source"), dict) else {}
    source = {
        "name": _clip(dissection.get("name") or source_info.get("name"), 160),
        "version": _clip(dissection.get("version") or source_info.get("version"), 80),
        "license": _clip(dissection.get("license") or source_info.get("license"), 120),
        "url": _https_source_url(source_info.get("html_url")),
    }
    # Read-modify-write under the shared store lock so two overlapping runs
    # (for example a daily evolution job and a manual click) cannot clobber
    # each other's proposals.
    with store_lock(Path(data_dir).expanduser().resolve(), timeout=lock_timeout):
        state = _load(data_dir)
        existing = {
            str(item.get("id")): item for item in state["proposals"] if isinstance(item, dict)
        }
        created = []
        reused = []
        skipped_limit = 0
        for part in parts[:80]:
            if not isinstance(part, dict) or not part.get("id"):
                continue
            identity = {
                "source": source,
                "kind": _clip(part.get("kind"), 40),
                "name": _clip(part.get("name") or part.get("id"), 180),
                "file": _clip(part.get("file"), 260),
                "evidence": _clip(part.get("evidence"), 300),
            }
            digest = hashlib.sha256(
                json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"),
            ).hexdigest()
            proposal_id = "proposal-" + _slug(source["name"]) + "-" + digest[:10]
            if proposal_id in existing:
                reused.append(proposal_id)
                continue
            if len(state["proposals"]) >= MAX_PROPOSALS:
                skipped_limit += 1
                continue
            risks = []
            if not source["license"] or source["license"].upper() in {"NOASSERTION", "UNLICENSED"}:
                risks.append("license-unclear")
            proposal = {
                "id": proposal_id,
                "status": "proposed",
                "installable": False,
                "enabled": False,
                "category": "吞噬提案",
                "kind": identity["kind"],
                "name": "复用提案：" + identity["name"],
                "description": "从来源插件只读拆解得到的可复用零件提案；尚未实现、启用或通过审核。",
                "provenance": {
                    "source": source,
                    "file": identity["file"],
                    "line": int(part.get("line") or 0),
                    "evidence": identity["evidence"],
                    "digest": digest,
                },
                "definition": {
                    "kind": identity["kind"],
                    "source_part_id": _clip(part.get("id"), 220),
                    "review_required": True,
                },
                "risks": risks,
                "created_at": _now(),
            }
            state["proposals"].append(proposal)
            existing[proposal_id] = proposal
            created.append(proposal_id)
        _save(data_dir, state)
    return {
        "action": "propose-parts",
        "status": "proposed",
        "created": created,
        "reused": reused,
        "created_count": len(created),
        "reused_count": len(reused),
        "skipped_limit": skipped_limit,
        "limit_reached": skipped_limit > 0,
        "total": len(state["proposals"]),
        "proposals": [existing[item] for item in created],
        "catalog_mutated": False,
        "auto_enabled": False,
    }


def list_proposals(data_dir: str) -> dict:
    state = _load(data_dir)
    rows = [item for item in state["proposals"] if isinstance(item, dict)]
    by_kind: dict[str, int] = {}
    for item in rows:
        kind = str(item.get("kind") or "unknown")
        by_kind[kind] = by_kind.get(kind, 0) + 1
    return {
        "ok": True,
        "action": "proposals",
        "total": len(rows),
        "proposed": sum(1 for item in rows if item.get("status") == "proposed"),
        "installable": 0,
        "catalog_mutated": False,
        "by_kind": by_kind,
        "path": str(_path(data_dir)),
        "proposals": rows,
    }

