"""Provenance-tagged knowledge ingestion capsules for dsh-kb-viz.

The plugin turns read-only dissection metadata into deterministic Markdown,
manifest and SHA-256 files inside its own data directory. It never writes the
knowledge base. ``kb_viz_ingest.py`` is the separate, explicit WorkBuddy CLI
that verifies a capsule and copies its curated staging note into the KB.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
MAX_EVIDENCE = 320
MAX_PARTS = 80


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clip(value, limit: int) -> str:
    return str(value or "")[:limit]


def _slug(value: str, fallback: str = "source") -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value or "")).strip("-.")
    return text[:48] or fallback


def _canonical(value) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp-" + str(os.getpid()))
    temp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temp, path)


@contextmanager
def _capsule_lock(root: Path, timeout: float = 8.0):
    root.mkdir(parents=True, exist_ok=True)
    lock = root / ".write.lock"
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
            break
        except FileExistsError:
            try:
                stale = time.time() - lock.stat().st_mtime > 120
            except OSError:
                stale = False
            if stale:
                try:
                    lock.unlink()
                except OSError:
                    pass
                continue
            if time.monotonic() >= deadline:
                raise RuntimeError("capsule store is busy; retry shortly")
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def _source_info(dissection: dict) -> dict:
    source = dissection.get("source") if isinstance(dissection.get("source"), dict) else {}
    url = str(source.get("html_url") or "").strip()
    if not url.startswith("https://"):
        url = ""
    return {
        "name": _clip(dissection.get("name") or source.get("name"), 160),
        "version": _clip(dissection.get("version") or source.get("version"), 80),
        "license": _clip(dissection.get("license") or source.get("license"), 120),
        "provider": _clip(source.get("source") or ("local" if dissection.get("target") else ""), 40),
        "full_name": _clip(source.get("full_name"), 200),
        "url": url,
    }


def _normalized_parts(parts: list[dict]) -> list[dict]:
    rows = []
    for part in parts[:MAX_PARTS]:
        if not isinstance(part, dict):
            continue
        rows.append({
            "id": _clip(part.get("id"), 220),
            "kind": _clip(part.get("kind"), 40),
            "name": _clip(part.get("name"), 180),
            "file": _clip(part.get("file"), 260),
            "line": int(part.get("line") or 0),
            "evidence": _clip(part.get("evidence"), MAX_EVIDENCE),
        })
    return sorted(rows, key=lambda row: (row["kind"], row["id"], row["file"], row["line"]))


def _logical_payload(dissection: dict, parts: list[dict]) -> dict:
    source = _source_info(dissection)
    stats = dissection.get("stats") if isinstance(dissection.get("stats"), dict) else {}
    modules = []
    for module in (dissection.get("modules") or [])[:200]:
        if not isinstance(module, dict):
            continue
        modules.append({
            "path": _clip(module.get("path"), 260),
            "kind": _clip(module.get("kind"), 40),
            "bytes": int(module.get("bytes") or 0),
            "sha256": _clip(module.get("sha256"), 64),
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "stats": {
            key: stats.get(key)
            for key in ("files", "modules", "parts", "tools", "slots", "routes", "config", "events")
        },
        "risks": sorted(str(risk) for risk in (dissection.get("risks") or []) if risk),
        "parts": _normalized_parts(parts),
        "modules": sorted(modules, key=lambda row: row["path"]),
    }


def _cell(value, limit: int = 180) -> str:
    text = " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return text.replace("|", "\\|")[:limit]


def _render_markdown(manifest: dict) -> str:
    source = manifest["source"]
    title = source["name"] or "unknown-source"
    tags = ["dsh-kb-viz", "devour-capsule", "staged-ingestion"]
    lines = [
        "---",
        "title: " + json.dumps("吸收胶囊：" + title, ensure_ascii=False),
        "source_name: " + json.dumps(source["name"], ensure_ascii=False),
        "source_version: " + json.dumps(source["version"], ensure_ascii=False),
        "source_url: " + json.dumps(source["url"], ensure_ascii=False),
        "license: " + json.dumps(source["license"], ensure_ascii=False),
        "capsule_id: " + json.dumps(manifest["capsule_id"], ensure_ascii=False),
        "content_sha256: " + json.dumps(manifest["content_sha256"], ensure_ascii=False),
        "status: \"staged\"",
        "tags: [" + ", ".join(json.dumps(tag) for tag in tags) + "]",
        "generated_at: " + json.dumps(manifest["created_at"], ensure_ascii=False),
        "---",
        "",
        "# 吸收胶囊：" + title,
        "",
        "> 这是 dsh-kb-viz 在隔离数据目录生成的待审核知识胶囊，不是正式知识页。"
        "由 WorkBuddy 核验出处、许可证与内容后，才能通过 `kb_viz_ingest.py --apply` 入库。",
        "",
        "## 出处",
        "",
        "- 来源：" + (source["name"] or "未知"),
        "- 版本：" + (source["version"] or "未知"),
        "- 许可证：" + (source["license"] or "未声明"),
        "- 仓库或主页：" + (source["url"] or "本机来源，无公开链接"),
        "- 胶囊 ID：`" + manifest["capsule_id"] + "`",
        "- 内容摘要 SHA-256：`" + manifest["content_sha256"] + "`",
        "",
        "## 可复用结构",
        "",
        "- 文件数：" + str(manifest["stats"].get("files") or 0),
        "- 已识别零件：" + str(manifest["stats"].get("parts") or 0),
        "- 工具 / 槽位 / 路由 / 配置：" + " / ".join(
            str(manifest["stats"].get(key) or 0) for key in ("tools", "slots", "routes", "config")
        ),
        "- 收录证据条目：" + str(len(manifest["parts"])),
        "",
        "### 零件与证据",
        "",
        "| 类型 | 名称 | 位置 | 短证据 |",
        "|---|---|---|---|",
    ]
    for part in manifest["parts"]:
        lines.append("| {} | {} | `{}:{}` | {} |".format(
            _cell(part["kind"], 30), _cell(part["name"]), _cell(part["file"], 120),
            part["line"], _cell(part["evidence"]),
        ))
    if not manifest["parts"]:
        lines.append("| - | 未识别结构化零件 | - | 仅保留来源与文件哈希 |")
    lines += [
        "",
        "## 风险与审核门槛",
        "",
    ]
    risks = manifest.get("risks") or []
    if risks:
        lines.extend("- 风险标记：`" + _cell(risk, 80) + "`" for risk in risks)
    else:
        lines.append("- 自动扫描未标记额外风险；许可证与来源仍需人工复核。")
    lines.extend([
        "- 不得自动执行来源插件代码，也不得因出现证据片段而跳过许可证审核。",
        "- 新零件只保存为 `proposed` 提案；启用与安装仍由审核后的静态目录完成。",
        "- 代码变更必须经过公开审核仓库 pytest、CodeQL 与清理门槛。",
        "",
        "## WorkBuddy 入库步骤",
        "",
        "1. 用 `kb_viz_ingest.py plan <胶囊目录> --kb-root <知识库根目录>` 校验文件、哈希与目标路径。",
        "2. 人工确认 curated note 的内容、来源链接、许可证与标签。",
        "3. 仅在明确批准后运行同名命令并加 `--apply`；重复运行保持幂等。",
        "4. 插件宿主不会调用该写入 CLI，也不会直接写知识库。",
        "",
    ])
    return "\n".join(lines)


def create_capsule(data_dir: str, dissection: dict, selected_parts: list[dict] | None = None) -> dict:
    """Create or reuse a capsule under ``data_dir/capsules``.

    The capsule id is derived from normalized source metadata and dissection
    evidence, so identical material deduplicates across calls and providers.
    """
    if not isinstance(dissection, dict):
        raise ValueError("dissection is required")
    parts = dissection.get("parts") or []
    if selected_parts is not None:
        selected_ids = {
            str(part.get("id")) for part in selected_parts if isinstance(part, dict) and part.get("id")
        }
        parts = [part for part in parts if str(part.get("id")) in selected_ids]
    logical = _logical_payload(dissection, parts)
    digest = hashlib.sha256(_canonical(logical)).hexdigest()
    source = logical["source"]
    capsule_id = _slug(source.get("full_name") or source.get("name")) + "-" + digest[:12]
    root = Path(data_dir).expanduser().resolve() / "capsules"
    with _capsule_lock(root):
        dest = (root / capsule_id).resolve()
        if root != dest.parent:
            raise ValueError("invalid capsule path")
        if dest.exists():
            try:
                manifest = load_verified_capsule(str(dest))
                if manifest.get("content_sha256") != digest:
                    raise ValueError("existing capsule digest mismatch")
                return {
                    "action": "capsule",
                    "capsule_id": capsule_id,
                    "capsule_dir": str(dest),
                    "files": sorted(str(path) for path in dest.iterdir() if path.is_file()),
                    "manifest": manifest,
                    "deduplicated": True,
                }
            except ValueError as exc:
                raise RuntimeError("existing capsule failed verification: " + str(exc)) from exc
        dest.mkdir(parents=True)
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "kind": "dsh-kb-viz/knowledge-ingestion-capsule",
            "capsule_id": capsule_id,
            "status": "staged",
            "created_at": _now(),
            "content_sha256": digest,
            "source": source,
            "stats": logical["stats"],
            "risks": logical["risks"],
            "parts": logical["parts"],
            "modules": logical["modules"],
            "ingestion": {
                "writer": "workbuddy",
                "mode": "explicit-cli-only",
                "default": "dry-run",
                "verified_by": "src/kb_viz_ingest.py",
            },
        }
        markdown = _render_markdown(manifest)
        manifest_path = dest / "manifest.json"
        markdown_path = dest / "capsule.md"
        manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        _atomic_write(markdown_path, markdown)
        _atomic_write(manifest_path, manifest_text)
        checks = []
        for name in ("capsule.md", "manifest.json"):
            raw = (dest / name).read_bytes()
            checks.append(hashlib.sha256(raw).hexdigest() + "  " + name)
        _atomic_write(dest / "checksums.sha256", "\n".join(checks) + "\n")
    return {
        "action": "capsule",
        "capsule_id": capsule_id,
        "capsule_dir": str(dest),
        "files": [str(markdown_path), str(manifest_path), str(dest / "checksums.sha256")],
        "manifest": manifest,
        "deduplicated": False,
    }


def load_verified_capsule(capsule_dir: str) -> dict:
    """Verify allowed files and their SHA-256 checksums; return manifest."""
    root = Path(capsule_dir).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("capsule directory not found")
    checksum_path = root / "checksums.sha256"
    try:
        lines = checksum_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError("capsule checksums are missing") from exc
    expected = {"capsule.md", "manifest.json"}
    seen = set()
    for line in lines:
        match = re.fullmatch(r"([0-9a-f]{64})  (capsule\.md|manifest\.json)", line.strip())
        if not match:
            raise ValueError("invalid capsule checksum line")
        name, digest = match.group(2), match.group(1)
        if name in seen:
            raise ValueError("duplicate capsule checksum entry")
        seen.add(name)
        path = (root / name).resolve()
        if root != path.parent:
            raise ValueError("capsule path traversal detected")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError("capsule checksum mismatch: " + name)
    if seen != expected:
        raise ValueError("capsule must checksum capsule.md and manifest.json")
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("capsule manifest is invalid") from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported capsule manifest")
    if manifest.get("status") != "staged":
        raise ValueError("capsule status must be staged")
    if manifest.get("kind") != "dsh-kb-viz/knowledge-ingestion-capsule":
        raise ValueError("unexpected capsule kind")
    logical = {
        "schema_version": SCHEMA_VERSION,
        "source": manifest.get("source"),
        "stats": manifest.get("stats"),
        "risks": manifest.get("risks"),
        "parts": manifest.get("parts"),
        "modules": manifest.get("modules"),
    }
    if hashlib.sha256(_canonical(logical)).hexdigest() != manifest.get("content_sha256"):
        raise ValueError("capsule content digest mismatch")
    capsule_id = str(manifest.get("capsule_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,96}", capsule_id):
        raise ValueError("invalid capsule id")
    return manifest


def capsule_markdown(capsule_dir: str) -> str:
    manifest = load_verified_capsule(capsule_dir)
    return (Path(capsule_dir).expanduser().resolve() / "capsule.md").read_text(encoding="utf-8")

