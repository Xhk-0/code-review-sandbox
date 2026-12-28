"""Replication planning for selected plugin parts.

Turns a dissection result into a staged, review-gated replication plan. It
never edits the target plugin or any production path: it writes only a plan
and draft under the isolated staging directory, and the completed integration
must still pass code-review-sandbox CI + CodeQL before manual sync.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

try:
    from .kb_viz_dissect import select_parts
except ImportError:  # flat layout used by the installed plugin
    from kb_viz_dissect import select_parts

PERMISSIVE_LICENSES = {
    "MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "0BSD",
    "Unlicense", "CC0-1.0",
}
REVIEW_LICENSES = {"MPL-2.0", "LGPL-2.1", "LGPL-3.0", "GPL-2.0", "GPL-3.0", "AGPL-3.0"}

STEPS = [
    {"id": "license", "title": "确认授权与归属", "detail": "核对源插件许可证与复刻用途；不兼容或许可证不明时停手，只做思路借鉴不复制代码。"},
    {"id": "extract", "title": "摘录所选零件到隔离区", "detail": "仅把选中的功能模块与证据行写入 staging，不直接改动生产代码或 profile。"},
    {"id": "tests", "title": "编写合成样例测试", "detail": "在 code-review-sandbox 为复刻模块补 pytest 用例，fixture 只含合成数据，不引入知识库正文与经营数据。"},
    {"id": "review", "title": "过审核门禁", "detail": "提交 PR，等 CI（pytest）与 CodeQL 全 pass 后合并，删除临时分支并触发 cleanup.yml 清理。"},
    {"id": "sync", "title": "同步并核哈希", "detail": "把已审核文件同步到本机插件目录，逐文件比对 SHA256；分析器与审核仓库版本必须一致。"},
    {"id": "verify", "title": "宿主内实测", "detail": "刷新/重启插件后核验入口、工具注册、HTTP 路由与同源请求；未验证项写入待确认。"},
    {"id": "ledger", "title": "记录与知识库回流", "detail": "将结果、失败点与经验写入进化账本，生成知识库草案交 WorkBuddy 增量编译（插件不直接写知识库）。"},
]

CHECKS = [
    "工具名、路由前缀、slot id 与现有 dsh-kb-viz 不冲突，已有修复保留",
    "peerDependencies 与实际宿主版本兼容（当前宿主 0.4.0-rc.1）",
    "许可证兼容；不复制 license-unclear 或 copyleft 代码",
    "不在运行时执行、加载或安装外部插件代码，只读解析",
    "最小增量，可回滚：改前备份配置与插件目录",
    "公开审核仓库不含知识库正文、经营数据、客户隐私与密钥",
]


def _excerpt(dissection: dict, part: dict, max_chars: int = 2400) -> str:
    target = Path(str(dissection.get("target") or ""))
    rel = str(part.get("file") or "")
    if not rel:
        return ""
    candidate = (target / rel).resolve()
    root = target.resolve()
    if root != candidate and root not in candidate.parents:
        return ""
    try:
        lines = candidate.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    line = max(1, int(part.get("line") or 1))
    start = max(0, line - 4)
    end = min(len(lines), line + 24)
    text = "\n".join(lines[start:end])
    return text[:max_chars]


def build_plan(dissection: dict, selection, target_root: str | None = None) -> dict:
    parts = select_parts(dissection, selection)
    if not parts:
        raise ValueError("no parts selected")
    license_name = str(dissection.get("license") or "")
    warnings: list[str] = []
    if not license_name or license_name.upper() in {"NOASSERTION", "UNLICENSED"}:
        warnings.append("license-unclear：许可证不明，先人工确认授权，不得直接复制代码")
    elif license_name in REVIEW_LICENSES:
        warnings.append("license-review：" + license_name + " 属 copyleft/弱 copyleft，需确认与复刻用途兼容")
    elif license_name not in PERMISSIVE_LICENSES:
        warnings.append("license-check：" + license_name + " 不在宽松许可证清单内，需人工确认")
    for risk in dissection.get("risks") or []:
        if risk in {"install-script", "native-binary"}:
            warnings.append("source-risk：" + risk + "，不得在宿主内执行来源代码")

    selected = []
    for part in parts:
        selected.append({
            "id": part.get("id"),
            "kind": part.get("kind"),
            "name": part.get("name"),
            "file": part.get("file"),
            "line": part.get("line"),
            "evidence": part.get("evidence"),
            "excerpt": _excerpt(dissection, part),
            "suggested_test": "合成样例覆盖 " + str(part.get("name") or part.get("id")),
        })

    source = dissection.get("source") or {}
    return {
        "source": {
            "name": dissection.get("name"),
            "version": dissection.get("version"),
            "license": license_name,
            "target": dissection.get("target"),
            "repo": source.get("full_name") if isinstance(source, dict) else None,
            "html_url": source.get("html_url") if isinstance(source, dict) else None,
        },
        "target_root": target_root,
        "selected": selected,
        "warnings": warnings,
        "steps": STEPS,
        "checks": CHECKS,
        "review_gate": {
            "repo": "https://github.com/Xhk-0/code-review-sandbox",
            "require": ["CI pytest pass", "CodeQL pass", "cleanup done"],
            "note": "合并前不得同步到生产路径；运行时插件不自动改自身代码",
        },
        "applied": False,
    }


def _safe_slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")[:60] or "plan"


def write_staging(plan: dict, staging_root: str) -> dict:
    """Write plan.json and DRAFT.md under staging_root/<slug>; nothing else."""
    root = Path(staging_root).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    identity = json.dumps({
        "target": plan.get("source", {}).get("target"),
        "ids": [part.get("id") for part in plan.get("selected") or []],
    }, sort_keys=True, ensure_ascii=False)
    slug = _safe_slug(str(plan.get("source", {}).get("name") or "source")) + "-" + hashlib.sha1(
        identity.encode("utf-8"),
    ).hexdigest()[:8]
    dest = (root / slug).resolve()
    resolved_root = root.resolve()
    if resolved_root != dest and resolved_root not in dest.parents:
        raise ValueError("invalid staging path")
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    lines = [
        "# 复刻计划草案（待人工与 WorkBuddy 审核）",
        "",
        "- 来源：" + str(plan.get("source", {}).get("name") or ""),
        "- 版本：" + str(plan.get("source", {}).get("version") or ""),
        "- 许可证：" + str(plan.get("source", {}).get("license") or "(无)"),
        "- 目标插件：dsh-kb-viz",
        "- 状态：仅计划，未改生产代码",
        "",
        "## 选中零件",
    ]
    for part in plan.get("selected") or []:
        lines.append("- [{}] {} — `{}:{}`".format(
            part.get("kind"), part.get("name"), part.get("file"), part.get("line"),
        ))
    if plan.get("warnings"):
        lines += ["", "## 风险与待确认"]
        lines += ["- " + warning for warning in plan["warnings"]]
    lines += ["", "## 步骤"]
    for index, step in enumerate(plan.get("steps") or [], 1):
        lines.append("{}. {}：{}".format(index, step.get("title"), step.get("detail")))
    lines += ["", "## 兼容性检查"]
    lines += ["- " + check for check in plan.get("checks") or []]
    (dest / "DRAFT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "staging_dir": str(dest),
        "files": [str(dest / "plan.json"), str(dest / "DRAFT.md")],
    }
