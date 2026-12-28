"""Part library for dsh-kb-viz devour mode.

Defines single-responsibility parts with unique ids, descriptions, versioned
dependency declarations, conflict rules and install state. Supports catalog
browse / keyword search, dependency-resolving install, enable / disable, and
removal with reverse-dependency checks. State lives in the isolated plugin data
directory (parts.json); removing a part also removes its per-part data dir.

Public-safe and offline: no knowledge-base content, credentials or network.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

STATE_VERSION = 1
STATE_FILE = "parts.json"
VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)")
CONSTRAINT_RE = re.compile(r"^(>=|<=|==|=|>|<|\^|~)?\s*v?(\d+)\.(\d+)\.(\d+)$")

CATALOG = [
    {
        "id": "core",
        "name": "核心快照",
        "category": "内核",
        "version": "1.0.0",
        "description": "只读扫描知识库 Markdown，生成页面、标签、双链与健康项的本地元数据快照；不含笔记正文。",
        "dependencies": [],
        "conflicts": [],
        "default_installed": True,
        "locked": True,
        "entry": "kb_viz_data.py",
    },
    {
        "id": "view-overview",
        "name": "概览视图",
        "category": "可视化视图",
        "version": "1.0.0",
        "description": "展示页面规模、目录 / 类型 / 标签分布与关键健康指标。",
        "dependencies": [{"id": "core", "constraint": ">=1.0.0"}],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "src/client.js#overview",
    },
    {
        "id": "view-graph",
        "name": "关系图视图",
        "category": "可视化视图",
        "version": "1.0.0",
        "description": "绘制知识库双链关系 SVG 图，可点击节点回跳 Obsidian 原笔记。",
        "dependencies": [{"id": "core", "constraint": ">=1.0.0"}],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "src/client.js#graph",
    },
    {
        "id": "view-health",
        "name": "健康体检视图",
        "category": "可视化视图",
        "version": "1.0.0",
        "description": "列出红链、重名页、未进 index.md 与孤儿页，并支持点击打开原笔记。",
        "dependencies": [{"id": "core", "constraint": ">=1.0.0"}],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "src/client.js#health",
    },
    {
        "id": "view-parts",
        "name": "零件库管理视图",
        "category": "可视化视图",
        "version": "1.0.0",
        "description": "按分类浏览与关键词检索零件，显示功能说明与依赖关系，支持安装、启停与移除。",
        "dependencies": [{"id": "core", "constraint": ">=1.0.0"}],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "src/client.js#parts",
    },
    {
        "id": "devour-registry",
        "name": "插件库搜索与抓取",
        "category": "吞噬进化",
        "version": "1.0.0",
        "description": "GitHub（gh 可执行文件 + 进程级代理）与本机插件目录搜索；公开仓库文本抓取到隔离缓存。",
        "dependencies": [],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "kb_viz_registry.py",
    },
    {
        "id": "devour-dissect",
        "name": "插件功能拆解",
        "category": "吞噬进化",
        "version": "1.0.0",
        "description": "只读解析插件清单与源码，识别工具、槽位、路由（prefix/exact/regex/router/static）、配置键与事件订阅。",
        "dependencies": [{"id": "devour-registry", "constraint": ">=1.0.0"}],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "kb_viz_dissect.py",
    },
    {
        "id": "devour-plan",
        "name": "复刻计划与证据摘录",
        "category": "吞噬进化",
        "version": "1.0.0",
        "description": "对选中零件做许可证与兼容性检查，生成隔离 staging 的复刻计划与证据摘录；不自动改代码。",
        "dependencies": [{"id": "devour-dissect", "constraint": ">=1.0.0"}],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "kb_viz_replicate.py",
    },
    {
        "id": "devour-ledger",
        "name": "进化账本",
        "category": "吞噬进化",
        "version": "1.0.0",
        "description": "追加式 JSONL 记录 search/fetch/dissect/plan/record；生成统计、经验 playbook 与知识库草案数据。",
        "dependencies": [],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "kb_viz_evolution.py",
    },
    {
        "id": "devour-kbdraft",
        "name": "知识库草案",
        "category": "吞噬进化",
        "version": "1.0.0",
        "description": "读取账本生成供 WorkBuddy 编译的 Markdown 草案；插件不直接写知识库。",
        "dependencies": [{"id": "devour-ledger", "constraint": ">=1.0.0"}],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "kb_viz_evolution.py#kb_draft",
    },
    {
        "id": "view-devour",
        "name": "吞噬进化视图",
        "category": "可视化视图",
        "version": "1.0.0",
        "description": "吞噬进化工作台界面：插件搜索、拆解、复刻计划、账本与知识库草案。依赖全部 devour 零件。",
        "dependencies": [
            {"id": "core", "constraint": ">=1.0.0"},
            {"id": "devour-registry", "constraint": ">=1.0.0"},
            {"id": "devour-dissect", "constraint": ">=1.0.0"},
            {"id": "devour-plan", "constraint": ">=1.0.0"},
            {"id": "devour-ledger", "constraint": ">=1.0.0"},
            {"id": "devour-kbdraft", "constraint": ">=1.0.0"},
        ],
        "conflicts": [],
        "default_installed": True,
        "locked": False,
        "entry": "src/client.js#devour",
    },
]


def _default_data_dir() -> str:
    return str(Path.home() / ".dsh" / "kb-viz-evolution")


def _by_id(catalog) -> dict:
    return {part["id"]: part for part in catalog}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _fail(action: str, code: str, message: str, **extra) -> dict:
    payload = {"ok": False, "action": action, "error": code, "message": message}
    payload.update(extra)
    return payload


def parse_version(value: str) -> tuple:
    match = VERSION_RE.match(str(value or "").strip())
    if not match:
        raise ValueError("invalid version: " + str(value))
    return tuple(int(match.group(i)) for i in (1, 2, 3))


def satisfies(version: str, constraint: str) -> bool:
    """Check a semantic version against a simple constraint expression."""
    text = str(constraint or "").strip()
    if text in {"", "*"}:
        return True
    current = parse_version(version)
    for token in [item for item in re.split(r"[,\s]+", text) if item]:
        match = CONSTRAINT_RE.match(token)
        if not match:
            raise ValueError("invalid constraint: " + token)
        operator = match.group(1) or "=="
        target = tuple(int(match.group(i)) for i in (2, 3, 4))
        if operator == ">=":
            ok = current >= target
        elif operator == ">":
            ok = current > target
        elif operator == "<=":
            ok = current <= target
        elif operator == "<":
            ok = current < target
        elif operator in {"==", "="}:
            ok = current == target
        elif operator == "^":
            ok = current >= target and current[0] == target[0]
        elif operator == "~":
            ok = current >= target and current[0] == target[0] and current[1] == target[1]
        else:
            ok = False
        if not ok:
            return False
    return True


def _state_path(data_dir: str) -> Path:
    return Path(data_dir).expanduser() / STATE_FILE


def save_state(data_dir: str, state: dict) -> None:
    path = _state_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp-" + str(os.getpid()))
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def load_state(data_dir: str, catalog=None) -> dict:
    """Load state; first run installs default parts; new default parts auto-install."""
    catalog = catalog or CATALOG
    by_id = _by_id(catalog)
    path = _state_path(data_dir)
    changed = False
    if path.is_file():
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("parts state file is invalid: " + str(path) + " (" + str(exc) + ")") from exc
        if not isinstance(state, dict):
            raise ValueError("parts state file has an invalid shape: " + str(path))
    else:
        state = {"version": STATE_VERSION, "installed": {}, "removed": []}
        changed = True
    installed = state.get("installed")
    if not isinstance(installed, dict):
        installed = {}
        changed = True
    removed_list = state.get("removed")
    if not isinstance(removed_list, list):
        removed_list = []
        changed = True
    removed = {str(part_id) for part_id in removed_list}
    for part_id in list(installed.keys()):
        if part_id not in by_id:
            del installed[part_id]
            changed = True
    for part in catalog:
        part_id = part["id"]
        if part_id in installed or part_id in removed:
            continue
        if part.get("default_installed", True):
            installed[part_id] = {
                "version": part["version"], "enabled": True, "installedAt": _now(),
            }
            changed = True
    state["version"] = STATE_VERSION
    state["installed"] = installed
    state["removed"] = sorted(removed)
    if changed:
        save_state(data_dir, state)
    return state


def _state_summary(state: dict) -> dict:
    installed = state.get("installed") or {}
    return {
        "installed": sorted(installed.keys()),
        "enabled": sorted(pid for pid, info in installed.items() if info.get("enabled")),
    }


def _entry(part: dict, state: dict, by_id: dict) -> dict:
    inst = state["installed"].get(part["id"])
    deps = []
    for dep in part.get("dependencies") or []:
        dep_id = str(dep.get("id") or "")
        dep_part = by_id.get(dep_id)
        dep_inst = state["installed"].get(dep_id)
        constraint = str(dep.get("constraint") or "")
        version_satisfied = bool(
            dep_inst and satisfies(str(dep_inst.get("version") or "0.0.0"), constraint)
        )
        deps.append({
            "id": dep_id,
            "name": dep_part["name"] if dep_part else dep_id,
            "constraint": constraint,
            "installed": dep_inst is not None,
            "enabled": bool(dep_inst and dep_inst.get("enabled")),
            "version": dep_inst.get("version") if dep_inst else None,
            "satisfied": version_satisfied,
        })
    return {
        "id": part["id"],
        "name": part["name"],
        "category": part["category"],
        "version": part["version"],
        "description": part["description"],
        "entry": part.get("entry", ""),
        "dependencies": deps,
        "conflicts": part.get("conflicts") or [],
        "default_installed": bool(part.get("default_installed", True)),
        "locked": bool(part.get("locked", False)),
        "installed": inst is not None,
        "enabled": bool(inst and inst.get("enabled")),
        "installed_version": inst.get("version") if inst else None,
        "installed_at": inst.get("installedAt") if inst else None,
    }


def list_parts(data_dir, category: str = "", query: str = "", catalog=None) -> dict:
    catalog = catalog or CATALOG
    by_id = _by_id(catalog)
    state = load_state(data_dir, catalog)
    categories = []
    for part in catalog:
        if part["category"] not in categories:
            categories.append(part["category"])
    terms = [term.lower() for term in str(query or "").split() if term]
    entries = []
    for part in catalog:
        if category and part["category"] != category:
            continue
        if terms:
            haystack = " ".join([
                str(part["id"]), str(part["name"]), str(part["category"]), str(part["description"]),
                " ".join(str(dep.get("id") or "") for dep in part.get("dependencies") or []),
            ]).lower()
            if not all(term in haystack for term in terms):
                continue
        entries.append(_entry(part, state, by_id))
    return {
        "ok": True,
        "action": "list",
        "category": category,
        "query": query,
        "categories": categories,
        "parts": entries,
        "total": len(entries),
        "catalog_count": len(catalog),
        "installed_count": len(state["installed"]),
        "enabled_count": sum(1 for info in state["installed"].values() if info.get("enabled")),
        "state_path": str(_state_path(data_dir)),
        "state": _state_summary(state),
    }


def is_active(data_dir, part_id: str, catalog=None) -> bool:
    state = load_state(data_dir, catalog or CATALOG)
    inst = state["installed"].get(part_id)
    return bool(inst and inst.get("enabled"))


def _dependents(state: dict, part_id: str, by_id: dict, only_enabled: bool = False) -> list:
    result = []
    for pid, info in state["installed"].items():
        if only_enabled and not info.get("enabled"):
            continue
        part = by_id.get(pid)
        if not part:
            continue
        if any(str(dep.get("id") or "") == part_id for dep in part.get("dependencies") or []):
            result.append(pid)
    return sorted(result)


def _dependent_closure(state: dict, root: str, by_id: dict, only_enabled: bool = False) -> list:
    result = []
    seen = {root}
    queue = [root]
    while queue:
        current = queue.pop(0)
        for pid in _dependents(state, current, by_id, only_enabled):
            if pid not in seen:
                seen.add(pid)
                result.append(pid)
                queue.append(pid)
    return result


def _conflict_id(entry) -> str:
    if isinstance(entry, dict):
        return str(entry.get("id") or "")
    return str(entry or "")


def _detect_conflict(to_install: list, state: dict, by_id: dict):
    existing = list(state["installed"].keys())
    for pid in to_install:
        for conflict in by_id[pid].get("conflicts") or []:
            cid = _conflict_id(conflict)
            if not cid or cid == pid:
                continue
            if cid in existing or cid in to_install:
                reason = conflict.get("reason", "") if isinstance(conflict, dict) else ""
                return {
                    "part": pid, "conflicts_with": cid,
                    "message": "冲突：{} 与 {} 不能同时安装{}".format(pid, cid, ("（" + reason + "）") if reason else ""),
                }
        for opid in existing:
            for conflict in by_id.get(opid, {}).get("conflicts") or []:
                if _conflict_id(conflict) == pid:
                    reason = conflict.get("reason", "") if isinstance(conflict, dict) else ""
                    return {
                        "part": pid, "conflicts_with": opid,
                        "message": "冲突：已安装的 {} 与 {} 不能同时存在{}".format(opid, pid, ("（" + reason + "）") if reason else ""),
                    }
        for other in to_install:
            if other == pid:
                continue
            for conflict in by_id[other].get("conflicts") or []:
                if _conflict_id(conflict) == pid:
                    reason = conflict.get("reason", "") if isinstance(conflict, dict) else ""
                    return {
                        "part": pid, "conflicts_with": other,
                        "message": "冲突：{} 与 {} 不能同时安装{}".format(other, pid, ("（" + reason + "）") if reason else ""),
                    }
    return None


def install(data_dir, part_id: str, catalog=None) -> dict:
    catalog = catalog or CATALOG
    by_id = _by_id(catalog)
    state = load_state(data_dir, catalog)
    if part_id not in by_id:
        return _fail("install", "unknown-part", "未知零件：" + str(part_id), part=part_id,
                     suggestion="先执行 list 查看可用零件 id。")
    if part_id in state["installed"]:
        return _fail("install", "already-installed", "零件已安装：" + part_id,
                     part=part_id, installed_version=state["installed"][part_id].get("version"),
                     suggestion="无需重复安装；如需重装请先移除，启停请使用 enable/disable。")
    plan = []
    visiting = set()
    visited = set()

    def ensure(pid: str):
        part = by_id.get(pid)
        if part is None:
            return _fail("install", "missing-dependency", "缺少目录中的依赖零件：" + pid,
                         dependency=pid, suggestion="更新零件目录，或改选不依赖它的零件。")
        if pid in visited:
            return None
        if pid in visiting:
            return _fail("install", "dependency-cycle", "检测到依赖环：" + pid, dependency=pid,
                         suggestion="修复零件目录的依赖声明后再安装。")
        visiting.add(pid)
        for dep in part.get("dependencies") or []:
            dep_id = str(dep.get("id") or "")
            constraint = str(dep.get("constraint") or "")
            dep_part = by_id.get(dep_id)
            if dep_part is None:
                visiting.discard(pid)
                return _fail("install", "missing-dependency",
                             "缺少依赖零件：{}（被 {} 依赖）".format(dep_id, pid),
                             part=part_id, dependency=dep_id, required=constraint,
                             suggestion="先安装或补充目录中的 " + dep_id)
            inst = state["installed"].get(dep_id)
            if inst is not None:
                if not satisfies(str(inst.get("version") or "0.0.0"), constraint):
                    visiting.discard(pid)
                    return _fail("install", "incompatible-version",
                                 "依赖版本不兼容：{} 需要 {} {}，当前已安装 {}".format(pid, dep_id, constraint, inst.get("version")),
                                 part=part_id, dependency=dep_id, required=constraint,
                                 installed=inst.get("version"),
                                 suggestion="升级 {} 到满足 {} 的版本，或移除后安装兼容版本。".format(dep_id, constraint))
                if pid not in state["installed"] and not inst.get("enabled"):
                    visiting.discard(pid)
                    return _fail("install", "dependency-disabled",
                                 "依赖 {} 已安装但已停用（{} 需要它）".format(dep_id, pid),
                                 part=part_id, dependency=dep_id,
                                 suggestion="先启用 " + dep_id + " 再安装。")
            else:
                if not satisfies(str(dep_part.get("version") or "0.0.0"), constraint):
                    visiting.discard(pid)
                    return _fail("install", "incompatible-version",
                                 "依赖版本不兼容：{} 需要 {} {}，目录可用版本 {}".format(pid, dep_id, constraint, dep_part.get("version")),
                                 part=part_id, dependency=dep_id, required=constraint,
                                 available=dep_part.get("version"),
                                 suggestion="选择兼容版本的零件目录，或改选其他零件。")
                error = ensure(dep_id)
                if error:
                    visiting.discard(pid)
                    return error
        visiting.discard(pid)
        visited.add(pid)
        if pid not in state["installed"] and pid not in plan:
            plan.append(pid)
        return None

    error = ensure(part_id)
    if error:
        return error
    conflict = _detect_conflict(plan, state, by_id)
    if conflict:
        return _fail("install", "conflict", conflict["message"], part=part_id,
                     conflicts_with=conflict["conflicts_with"],
                     suggestion="移除冲突的零件，或改选与该零件兼容的模块后再安装。")
    now = _now()
    for pid in plan:
        state["installed"][pid] = {
            "version": by_id[pid]["version"], "enabled": True, "installedAt": now,
        }
    state["removed"] = [pid for pid in state["removed"] if pid not in plan]
    save_state(data_dir, state)
    return {
        "ok": True,
        "action": "install",
        "part": part_id,
        "installed": plan,
        "auto_dependencies": [pid for pid in plan if pid != part_id],
        "state": _state_summary(state),
    }


def enable(data_dir, part_id: str, catalog=None) -> dict:
    catalog = catalog or CATALOG
    by_id = _by_id(catalog)
    state = load_state(data_dir, catalog)
    if part_id not in by_id:
        return _fail("enable", "unknown-part", "未知零件：" + str(part_id), part=part_id)
    inst = state["installed"].get(part_id)
    if inst is None:
        return _fail("enable", "not-installed", "零件未安装：" + part_id, part=part_id,
                     suggestion="先安装该零件。")
    if inst.get("enabled"):
        return {"ok": True, "action": "enable", "part": part_id, "already": True,
                "state": _state_summary(state)}
    for dep in by_id[part_id].get("dependencies") or []:
        dep_id = str(dep.get("id") or "")
        constraint = str(dep.get("constraint") or "")
        dep_inst = state["installed"].get(dep_id)
        if dep_inst is None:
            return _fail("enable", "missing-dependency",
                         "启用失败：缺少依赖 {}（{} 需要）".format(dep_id, part_id),
                         part=part_id, dependency=dep_id, required=constraint,
                         suggestion="先安装 " + dep_id + "。")
        if not dep_inst.get("enabled"):
            return _fail("enable", "dependency-disabled",
                         "启用失败：依赖 {} 已安装但已停用".format(dep_id),
                         part=part_id, dependency=dep_id,
                         suggestion="先启用 " + dep_id + " 再启用本零件。")
        if not satisfies(str(dep_inst.get("version") or "0.0.0"), constraint):
            return _fail("enable", "incompatible-version",
                         "启用失败：{} 需要 {} {}，当前已安装 {}".format(part_id, dep_id, constraint, dep_inst.get("version")),
                         part=part_id, dependency=dep_id, required=constraint,
                         installed=dep_inst.get("version"),
                         suggestion="安装兼容版本的 {}，或移除本零件后重新安装依赖。".format(dep_id))
    inst["enabled"] = True
    save_state(data_dir, state)
    return {"ok": True, "action": "enable", "part": part_id, "already": False,
            "state": _state_summary(state)}


def disable(data_dir, part_id: str, cascade: bool = False, catalog=None) -> dict:
    catalog = catalog or CATALOG
    by_id = _by_id(catalog)
    state = load_state(data_dir, catalog)
    if part_id not in by_id:
        return _fail("disable", "unknown-part", "未知零件：" + str(part_id), part=part_id)
    inst = state["installed"].get(part_id)
    if inst is None:
        return _fail("disable", "not-installed", "零件未安装：" + part_id, part=part_id)
    if by_id[part_id].get("locked"):
        return _fail("disable", "locked", "核心零件不可停用：" + part_id, part=part_id,
                     suggestion="核心快照是其他零件的基础依赖。")
    if not inst.get("enabled"):
        return {"ok": True, "action": "disable", "part": part_id, "disabled": [],
                "already": True, "state": _state_summary(state)}
    dependents = _dependents(state, part_id, by_id, only_enabled=True)
    if dependents and not cascade:
        return _fail("disable", "has-dependents",
                     "{} 被以下已启用零件依赖：{}".format(part_id, "、".join(dependents)),
                     part=part_id, dependents=dependents,
                     suggestion="先停用或移除这些依赖方，或使用 cascade 一并停用。")
    affected = _dependent_closure(state, part_id, by_id, only_enabled=True) if cascade else []
    targets = affected + [part_id]
    for pid in targets:
        if pid in state["installed"]:
            state["installed"][pid]["enabled"] = False
    save_state(data_dir, state)
    return {"ok": True, "action": "disable", "part": part_id, "disabled": targets,
            "cascade": bool(cascade), "state": _state_summary(state)}


def remove(data_dir, part_id: str, cascade: bool = False, catalog=None) -> dict:
    catalog = catalog or CATALOG
    by_id = _by_id(catalog)
    state = load_state(data_dir, catalog)
    if part_id not in by_id:
        return _fail("remove", "unknown-part", "未知零件：" + str(part_id), part=part_id)
    if part_id not in state["installed"]:
        return _fail("remove", "not-installed", "零件未安装：" + str(part_id), part=part_id)
    if by_id[part_id].get("locked"):
        return _fail("remove", "locked", "核心零件不可移除：" + part_id, part=part_id,
                     suggestion="核心快照是其他零件的基础依赖。")
    dependents = _dependents(state, part_id, by_id, only_enabled=False)
    if dependents and not cascade:
        return _fail("remove", "has-dependents",
                     "{} 被以下已安装零件依赖：{}；移除将破坏这些零件".format(part_id, "、".join(dependents)),
                     part=part_id, dependents=dependents,
                     suggestion="先停用或移除这些依赖方，或使用 cascade 级联移除。")
    affected = _dependent_closure(state, part_id, by_id, only_enabled=False) if cascade else []
    targets = affected + [part_id]
    parts_root = (Path(data_dir).expanduser() / "parts").resolve()
    cleaned = []
    for pid in targets:
        state["installed"].pop(pid, None)
        if pid not in state["removed"]:
            state["removed"].append(pid)
        target_dir = (parts_root / pid).resolve()
        if target_dir == parts_root or parts_root not in target_dir.parents:
            continue
        if target_dir.exists():
            shutil.rmtree(target_dir)
            cleaned.append(str(target_dir))
    state["removed"] = sorted(set(state["removed"]))
    save_state(data_dir, state)
    return {"ok": True, "action": "remove", "part": part_id, "removed": targets,
            "cascade": bool(cascade), "cleaned_paths": cleaned, "state": _state_summary(state)}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kb_viz_parts")
    sub = parser.add_subparsers(dest="action", required=True)
    listing = sub.add_parser("list")
    listing.add_argument("--data-dir", default=None)
    listing.add_argument("--category", default="")
    listing.add_argument("--query", default="")
    proposals = sub.add_parser("proposals")
    proposals.add_argument("--data-dir", default=None)
    for name in ("install", "enable", "disable", "remove"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--data-dir", default=None)
        cmd.add_argument("--id", required=True)
        cmd.add_argument("--cascade", action="store_true")
    return parser


def dispatch(args) -> dict:
    data_dir = args.data_dir or _default_data_dir()
    if args.action == "list":
        return list_parts(data_dir, args.category, args.query)
    if args.action == "proposals":
        try:
            from .kb_viz_part_proposals import list_proposals
        except ImportError:
            from kb_viz_part_proposals import list_proposals
        return list_proposals(data_dir)
    if args.action == "install":
        return install(data_dir, args.id)
    if args.action == "enable":
        return enable(data_dir, args.id)
    if args.action == "disable":
        return disable(data_dir, args.id, cascade=bool(args.cascade))
    if args.action == "remove":
        return remove(data_dir, args.id, cascade=bool(args.cascade))
    return _fail(args.action, "unknown-action", "未知动作：" + str(args.action))


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
    args = build_parser().parse_args(argv)
    try:
        payload = dispatch(args)
    except Exception as exc:
        payload = _fail(getattr(args, "action", "unknown"), "internal-error", str(exc))
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
