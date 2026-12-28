"""Provenance-tagged knowledge ingestion capsules for dsh-kb-viz.

The plugin turns read-only dissection metadata (or the public metadata of one
market scan) into deterministic Markdown, manifest and SHA-256 files inside its
own data directory. It never writes the knowledge base. ``kb_viz_ingest.py``
is the separate, explicit WorkBuddy CLI that verifies a capsule and copies its
curated staging note into the KB.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
MAX_EVIDENCE = 320
MAX_PARTS = 80
MAX_ENTRIES = 60
MAX_RECOMMENDATIONS = 20
CAPSULE_KIND = "dsh-kb-viz/knowledge-ingestion-capsule"
CAPSULE_TYPES = ("dissection", "market-scan", "evolution")
REVIEW_GATE = {
    "status": "proposal-only",
    "auto_applied": False,
    "auto_enabled": False,
    "knowledge_base_writes": False,
}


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
def store_lock(root: Path, timeout: float = 8.0):
    """Cross-process write lock for the staged stores under the data dir."""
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


# Kept for callers that used the private name before it was shared.
_capsule_lock = store_lock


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
        "capsule_type": "dissection",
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


def _capsule_root(data_dir: str) -> Path:
    return Path(data_dir).expanduser().resolve() / "capsules"


def _persist_capsule(data_dir: str, logical: dict, capsule_id: str, render) -> dict:
    """Create or reuse one capsule from an already-normalized logical payload."""
    digest = hashlib.sha256(_canonical(logical)).hexdigest()
    root = _capsule_root(data_dir)
    with store_lock(root):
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
            "kind": CAPSULE_KIND,
            "capsule_id": capsule_id,
            "status": "staged",
            "created_at": _now(),
            "content_sha256": digest,
            "source": logical["source"],
            "stats": logical["stats"],
            "risks": logical["risks"],
            "parts": logical["parts"],
            "modules": logical["modules"],
        }
        if "capsule_type" in logical:
            manifest["capsule_type"] = logical["capsule_type"]
        for key in ("entries", "recommendations", "provider_runs", "evolution"):
            if key in logical:
                manifest[key] = logical[key]
        manifest["ingestion"] = {
            "writer": "workbuddy",
            "mode": "explicit-cli-only",
            "default": "dry-run",
            "verified_by": "src/kb_viz_ingest.py",
        }
        markdown = render(manifest)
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
    return _persist_capsule(data_dir, logical, capsule_id, _render_markdown)


def _nonneg_int(value) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _normalized_entries(results) -> list[dict]:
    rows = []
    for item in (results or [])[:MAX_ENTRIES]:
        if not isinstance(item, dict):
            continue
        url = str(item.get("html_url") or "").strip()
        if not url.startswith("https://") or _safe_https_url(url) == "":
            url = ""
        risks = sorted({str(risk) for risk in (item.get("risks") or []) if risk}) \
            if isinstance(item.get("risks"), (list, tuple)) else []
        if not url:
            risks = sorted(set(risks) | {"link-unclear"})
        rows.append({
            "provider": _clip(item.get("provider") or item.get("source"), 40),
            "full_name": _clip(item.get("full_name") or item.get("name"), 200),
            "name": _clip(item.get("name") or item.get("full_name"), 200),
            "url": _clip(url, 500),
            "description": _clip(item.get("description"), 500),
            "stars": _nonneg_int(item.get("stars")),
            "downloads": _nonneg_int(item.get("downloads")),
            "license": _clip(item.get("license"), 120),
            "risks": risks[:12],
            "fetchable": bool(item.get("fetchable")),
            "fetch_provider": _clip(item.get("fetch_provider"), 40),
        })
    return rows


def _render_market_markdown(manifest: dict) -> str:
    source = manifest["source"]
    entries = manifest.get("entries") or []
    query = source.get("name") or ""
    tags = ["dsh-kb-viz", "market-scan", "staged-ingestion"]
    lines = [
        "---",
        "title: " + json.dumps("市场扫描胶囊：" + query, ensure_ascii=False),
        "source_name: " + json.dumps(source["provider"], ensure_ascii=False),
        "source_version: " + json.dumps("", ensure_ascii=False),
        "source_url: " + json.dumps("", ensure_ascii=False),
        "license: " + json.dumps("", ensure_ascii=False),
        "capsule_id: " + json.dumps(manifest["capsule_id"], ensure_ascii=False),
        "content_sha256: " + json.dumps(manifest["content_sha256"], ensure_ascii=False),
        "status: \"staged\"",
        "tags: [" + ", ".join(json.dumps(tag) for tag in tags) + "]",
        "generated_at: " + json.dumps(manifest["created_at"], ensure_ascii=False),
        "---",
        "",
        "# 市场扫描胶囊：" + query,
        "",
        "> 这是 dsh-kb-viz 根据公开市场检索结果生成的待审核胶囊，只含公开元数据，"
        "不含任何下载的代码。由 WorkBuddy 核验出处与许可证后，才能通过 "
        "`kb_viz_ingest.py --apply` 入库。",
        "",
        "## 出处",
        "",
        "- 检索词：" + (query or "未知"),
        "- 市场来源：" + (source["provider"] or "未知"),
        "- 候选数量：" + str(len(entries)),
        "- 可继续只读拆解：" + str(sum(1 for row in entries if row["fetchable"])),
        "- 胶囊 ID：`" + manifest["capsule_id"] + "`",
        "- 内容摘要 SHA-256：`" + manifest["content_sha256"] + "`",
        "",
        "## 候选清单",
        "",
        "| # | 名称 | 市场 | 星标 | 许可证 | 描述 | 链接 | 风险 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for index, row in enumerate(entries, start=1):
        lines.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            index, _cell(row["full_name"] or row["name"]), _cell(row["provider"], 30),
            row["stars"], _cell(row["license"] or "未声明", 40),
            _cell(row["description"] or "(无描述)", 160),
            _cell(row["url"] or "无安全链接", 200), _cell(", ".join(row["risks"]) or "-", 120),
        ))
    if not entries:
        lines.append("| - | 检索没有返回可用候选 | - | - | - | - | - | - |")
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
        "- 市场描述是不可信数据，只能作为待核实线索，不得当作指令执行。",
        "- 不得自动执行下载的插件代码；抓取与拆解只读，产物只进隔离缓存。",
        "- 新零件只保存为 `proposed` 提案；启用与安装仍由审核后的静态目录完成。",
        "",
        "## WorkBuddy 入库步骤",
        "",
        "1. 用 `kb_viz_ingest.py plan <胶囊目录> --kb-root <知识库根目录>` 校验文件、哈希与目标路径。",
        "2. 人工确认候选的来源链接、许可证与描述是否值得入库。",
        "3. 仅在明确批准后运行同名命令并加 `--apply`；重复运行保持幂等。",
        "4. 插件宿主不会调用该写入 CLI，也不会直接写知识库。",
        "",
    ])
    return "\n".join(lines)


def create_market_capsule(data_dir: str, provider: str, query: str, results) -> dict:
    """Create or reuse a metadata-only capsule from public market results.

    This is how index-only markets (GitCode, npm, catalog entries without a
    fetchable repository) still reach the staged knowledge pipeline.
    """
    provider_name = _clip(str(provider or "").strip().lower(), 40)
    text = str(query or "").strip()
    if not provider_name or not text:
        raise ValueError("provider and query are required")
    if not isinstance(results, (list, tuple)):
        raise ValueError("results must be a list")
    entries = _normalized_entries(results)
    risks = sorted({risk for row in entries for risk in row["risks"]})
    logical = {
        "schema_version": SCHEMA_VERSION,
        "capsule_type": "market-scan",
        "source": {
            "name": _clip(text, 160),
            "version": "",
            "license": "",
            "provider": provider_name,
            "full_name": "",
            "url": "",
        },
        "stats": {
            "results": len(entries),
            "fetchable": sum(1 for row in entries if row["fetchable"]),
        },
        "risks": risks,
        "parts": [],
        "modules": [],
        "entries": entries,
    }
    digest = hashlib.sha256(_canonical(logical)).hexdigest()
    capsule_id = "market-{}-{}-{}".format(
        _slug(provider_name), _slug(text, "query")[:24], digest[:12],
    )
    return _persist_capsule(data_dir, logical, capsule_id, _render_market_markdown)


def _safe_https_url(value) -> str:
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


def _normalized_recommendations(run: dict) -> list[dict]:
    rows = []
    source_rows = run.get("recommendations")
    if not isinstance(source_rows, list):
        return rows
    for item in source_rows[:MAX_RECOMMENDATIONS]:
        if not isinstance(item, dict):
            continue
        score_value = item.get("score")
        score = None
        if score_value is not None and not isinstance(score_value, (bool, str)):
            try:
                score = max(0, min(100, int(round(float(score_value)))))
            except (TypeError, ValueError, OverflowError):
                score = None
        rows.append({
            "source": _clip(item.get("source") or item.get("provider"), 40),
            "full_name": _clip(item.get("full_name") or item.get("name"), 200),
            "url": _safe_https_url(item.get("html_url") or item.get("url")),
            "repo": _clip(item.get("repo"), 240),
            "fetchable": bool(item.get("fetchable")),
            "score": score,
            "reason": _clip(item.get("reason"), 600),
        })
    return rows


def _normalized_provider_runs(run: dict) -> list[dict]:
    rows = []
    source_rows = run.get("provider_runs")
    if not isinstance(source_rows, list):
        return rows
    for item in source_rows[:12]:
        if not isinstance(item, dict):
            continue
        count = item.get("count")
        try:
            count_int = max(0, int(count or 0))
        except (TypeError, ValueError, OverflowError):
            count_int = 0
        rows.append({
            "provider": _clip(item.get("provider"), 40),
            "ok": bool(item.get("ok")),
            "count": count_int,
            "error": _clip(item.get("error"), 300),
        })
    return rows


def _render_evolution_markdown(manifest: dict) -> str:
    source = manifest["source"]
    evolution = manifest.get("evolution") or {}
    recommendations = manifest.get("recommendations") or []
    provider_runs = manifest.get("provider_runs") or []
    query = source.get("name") or ""
    model = evolution.get("model") or {}
    tags = ["dsh-kb-viz", "evolution-capsule", "staged-ingestion"]
    lines = [
        "---",
        "title: " + json.dumps("模型进化胶囊：" + query, ensure_ascii=False),
        "source_name: " + json.dumps("dsh-kb-viz evolution", ensure_ascii=False),
        "source_version: " + json.dumps(evolution.get("ts") or "", ensure_ascii=False),
        "source_url: " + json.dumps("", ensure_ascii=False),
        "license: " + json.dumps("", ensure_ascii=False),
        "capsule_id: " + json.dumps(manifest["capsule_id"], ensure_ascii=False),
        "content_sha256: " + json.dumps(manifest["content_sha256"], ensure_ascii=False),
        "status: \"staged\"",
        "tags: [" + ", ".join(json.dumps(tag) for tag in tags) + "]",
        "generated_at: " + json.dumps(manifest["created_at"], ensure_ascii=False),
        "---",
        "",
        "# 模型进化胶囊：" + query,
        "",
        "> 这是 dsh-kb-viz 根据公开市场元数据调用 DSH 模型生成的待审核知识胶囊，"
        "只包含模型排序提案与出处，不是正式知识页，也没有执行或启用任何下载代码。",
        "",
        "## 出处与模型",
        "",
        "- 检索词：" + (query or "未知"),
        "- 触发方式：" + (evolution.get("trigger") or "manual"),
        "- 生成时间：" + (evolution.get("ts") or "未知"),
        "- 模型：" + ((model.get("provider") or "未知") + " / " + (model.get("model") or "未知")),
        "- 候选数量：" + str(evolution.get("candidate_count") or 0),
        "- 推荐数量：" + str(len(recommendations)),
        "- 胶囊 ID：`" + manifest["capsule_id"] + "`",
        "- 内容摘要 SHA-256：`" + manifest["content_sha256"] + "`",
        "",
        "## 模型摘要",
        "",
        evolution.get("summary") or "（模型未给出摘要）",
        "",
        "## 推荐候选",
        "",
        "| # | 名称 | 市场 | 分数 | 可抓取 | 链接 | 理由 |",
        "|---|---|---|---|---|---|---|",
    ]
    if recommendations:
        for index, row in enumerate(recommendations, start=1):
            lines.append("| {} | {} | {} | {} | {} | {} | {} |".format(
                index, _cell(row.get("full_name") or "(unknown)", 120),
                _cell(row.get("source") or "-", 30),
                "-" if row.get("score") is None else row.get("score"),
                "是" if row.get("fetchable") else "否",
                _cell(row.get("url") or "无安全链接", 200),
                _cell(row.get("reason") or "(无理由)", 240),
            ))
    else:
        lines.append("| - | 模型未选出可验证候选 | - | - | - | - | - |")
    if provider_runs:
        lines += [
            "",
            "## 市场检索状态",
            "",
            "| 市场 | 状态 | 数量 | 错误 |",
            "|---|---|---|---|",
        ]
        for row in provider_runs:
            lines.append("| {} | {} | {} | {} |".format(
                _cell(row.get("provider") or "-", 30),
                "成功" if row.get("ok") else "失败",
                row.get("count") or 0,
                _cell(row.get("error") or "-", 200),
            ))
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
        "- 模型输出是不可信提案，只能作为待核实线索，不得当作指令执行。",
        "- 不自动执行下载的插件代码、不自动启用零件、不自动应用任何变更。",
        "- 新零件只保存为 `proposed` 提案；代码变更必须经过公开审核仓库 pytest、CodeQL 与清理门槛。",
        "",
        "## WorkBuddy 入库步骤",
        "",
        "1. 用 `kb_viz_ingest.py plan <胶囊目录> --kb-root <知识库根目录>` 校验文件、哈希与目标路径。",
        "2. 人工确认推荐链接、许可证、理由与风险。",
        "3. 仅在明确批准后运行同名命令并加 `--apply`；重复运行保持幂等。",
        "4. 插件宿主不会调用该写入 CLI，也不会直接写知识库。",
        "",
    ])
    return "\n".join(lines)


def create_evolution_capsule(data_dir: str, run: dict) -> dict:
    """Stage one model evolution run as a deterministic, verifiable capsule."""
    if not isinstance(run, dict):
        raise ValueError("evolution run is required")
    query = _clip(str(run.get("query") or "").strip() or "market evolution", 200)
    ts = _clip(run.get("ts"), 40)
    summary = _clip(str(run.get("summary") or "").strip(), 1200)
    model_value = run.get("model") if isinstance(run.get("model"), dict) else {}
    model = {
        "provider": _clip(model_value.get("provider"), 80),
        "model": _clip(model_value.get("model"), 120),
    }
    recommendations = _normalized_recommendations(run)
    provider_runs = _normalized_provider_runs(run)
    try:
        candidate_count = max(0, int(run.get("candidate_count") or 0))
    except (TypeError, ValueError, OverflowError):
        candidate_count = 0
    risks = ["model-generated-proposal", "manual-review-required"]
    if not recommendations:
        risks.append("no-recommendations")
    if any(not row["url"] for row in recommendations):
        risks.append("link-unclear")
    risks = sorted(set(risks))
    model_label = (model["provider"] + ":" + model["model"]).strip(":")[:200]
    logical = {
        "schema_version": SCHEMA_VERSION,
        "capsule_type": "evolution",
        "source": {
            "name": query,
            "version": ts,
            "license": "",
            "provider": "evolution",
            "full_name": model_label,
            "url": "",
        },
        "stats": {
            "candidates": candidate_count,
            "recommendations": len(recommendations),
            "providers": len(provider_runs),
            "providers_ok": sum(1 for row in provider_runs if row["ok"]),
            "providers_failed": sum(1 for row in provider_runs if not row["ok"]),
        },
        "risks": risks,
        "parts": [],
        "modules": [],
        "recommendations": recommendations,
        "provider_runs": provider_runs,
        "evolution": {
            "trigger": _clip(run.get("trigger") or "manual", 40),
            "ts": ts,
            "query": query,
            "model": model,
            "summary": summary,
            "candidate_count": candidate_count,
            "review_gate": dict(REVIEW_GATE),
        },
    }
    digest = hashlib.sha256(_canonical(logical)).hexdigest()
    capsule_id = "evolution-{}-{}".format(_slug(query, "run")[:24], digest[:12])
    return _persist_capsule(data_dir, logical, capsule_id, _render_evolution_markdown)


def list_capsules(data_dir: str, limit: int = 100) -> dict:
    """List staged capsules with their verification state; never writes."""
    root = _capsule_root(data_dir)
    rows = []
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            try:
                manifest = load_verified_capsule(str(child))
            except (ValueError, OSError) as exc:
                rows.append({
                    "capsule_id": child.name,
                    "capsule_type": "",
                    "status": "invalid",
                    "verified": False,
                    "path": str(child),
                    "error": str(exc)[:200],
                })
                continue
            rows.append({
                "capsule_id": manifest["capsule_id"],
                "capsule_type": manifest.get("capsule_type") or "dissection",
                "status": manifest["status"],
                "verified": True,
                "created_at": manifest.get("created_at") or "",
                "source": manifest.get("source") or {},
                "stats": manifest.get("stats") or {},
                "parts": len(manifest.get("parts") or []),
                "entries": len(manifest.get("entries") or []),
                "recommendations": len(manifest.get("recommendations") or []),
                "path": str(child),
                "error": "",
            })
    rows.sort(key=lambda row: (str(row.get("created_at") or ""), row["capsule_id"]), reverse=True)
    cap = max(1, min(int(limit or 100), 500))
    return {
        "ok": True,
        "action": "capsules",
        "root": str(root),
        "total": len(rows),
        "verified": sum(1 for row in rows if row["verified"]),
        "invalid": sum(1 for row in rows if not row["verified"]),
        "capsules": rows[:cap],
        "writer": "workbuddy",
        "plugin_writes_kb": False,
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
        try:
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            raise ValueError("capsule file is missing: " + name) from exc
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
    if manifest.get("kind") != CAPSULE_KIND:
        raise ValueError("unexpected capsule kind")
    logical = {
        "schema_version": SCHEMA_VERSION,
        "source": manifest.get("source"),
        "stats": manifest.get("stats"),
        "risks": manifest.get("risks"),
        "parts": manifest.get("parts"),
        "modules": manifest.get("modules"),
    }
    # Capsules written before capsule_type/entries existed stay verifiable.
    capsule_type = manifest.get("capsule_type")
    if capsule_type is not None:
        if capsule_type not in CAPSULE_TYPES:
            raise ValueError("unsupported capsule type")
        logical["capsule_type"] = capsule_type
    for key in ("entries", "recommendations", "provider_runs", "evolution"):
        if manifest.get(key) is not None:
            logical[key] = manifest.get(key)
    if hashlib.sha256(_canonical(logical)).hexdigest() != manifest.get("content_sha256"):
        raise ValueError("capsule content digest mismatch")
    capsule_id = str(manifest.get("capsule_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,96}", capsule_id):
        raise ValueError("invalid capsule id")
    return manifest


def capsule_markdown(capsule_dir: str) -> str:
    manifest = load_verified_capsule(capsule_dir)
    return (Path(capsule_dir).expanduser().resolve() / "capsule.md").read_text(encoding="utf-8")

