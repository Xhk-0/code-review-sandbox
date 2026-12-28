"""Evolution ledger for dsh-kb-viz devour mode.

Appends structured events (search / fetch / dissect / plan / record) to a
local JSONL file under the user's DSH home, deriving a small playbook from
past outcomes. Also renders a Markdown draft for WorkBuddy to compile into
the knowledge base; the plugin itself never writes into the knowledge base.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

BASE_PLAYBOOK = [
    "先查许可证与依赖归属，明确哪些能复制、哪些只能借鉴思路。",
    "一次只拆一个最小功能模块，先读证据行与调用面，再谈复刻。",
    "复刻前先在 code-review-sandbox 写合成样例测试，CI + CodeQL 全过才可落地。",
    "复刻产出一律先在隔离 staging 生成计划，不直接覆盖生产插件与 profile 配置。",
    "每次拆解/复刻结束都记录结果与失败点；成功模式优先复用，失败模式先补检查项。",
]
MAX_FIELD = 4000


def _clip(value, limit: int = MAX_FIELD) -> str:
    return str(value or "")[:limit]


def _pipe_safe(value) -> str:
    return _clip(value, 600).replace("|", "\\|").replace("\n", " ")


class EvolutionLedger:
    def __init__(self, data_dir: str):
        self.data_dir = Path(data_dir).expanduser()
        self.path = self.data_dir / "ledger.jsonl"

    def append(self, kind: str, subject: str, summary: str = "", outcome: str = "info",
               lesson: str = "", refs=None) -> dict:
        kind = _clip(kind, 40).strip()
        subject = _clip(subject, 300).strip()
        if not kind:
            raise ValueError("kind is required")
        if not subject:
            raise ValueError("subject is required")
        event = {
            "id": uuid.uuid4().hex[:12],
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "kind": kind,
            "subject": subject,
            "summary": _clip(summary, 1200),
            "outcome": _clip(outcome, 40).strip() or "info",
            "lesson": _clip(lesson, 1200),
            "refs": [str(ref)[:300] for ref in (refs or [])][:10],
        }
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def load(self, limit: int = 0) -> list[dict]:
        if not self.path.is_file():
            return []
        events: list[dict] = []
        try:
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        for line in lines:
            text = line.strip()
            if not text:
                continue
            try:
                event = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("kind"):
                events.append(event)
        if limit and limit > 0:
            return events[-limit:]
        return events

    def summary(self) -> dict:
        events = self.load()
        by_kind: dict[str, int] = {}
        by_outcome: dict[str, int] = {}
        for event in events:
            kind = str(event.get("kind") or "")
            outcome = str(event.get("outcome") or "info")
            by_kind[kind] = by_kind.get(kind, 0) + 1
            by_outcome[outcome] = by_outcome.get(outcome, 0) + 1
        return {
            "total": len(events),
            "by_kind": by_kind,
            "by_outcome": by_outcome,
            "first_ts": events[0].get("ts") if events else None,
            "last_ts": events[-1].get("ts") if events else None,
            "ledger_path": str(self.path),
        }

    def playbook(self, limit: int = 8) -> list[str]:
        events = self.load()
        items = list(BASE_PLAYBOOK)
        failures: dict[str, int] = {}
        for event in events:
            if str(event.get("outcome") or "").lower() in {"failed", "fail", "error"}:
                kind = str(event.get("kind") or "unknown")
                failures[kind] = failures.get(kind, 0) + 1
        if failures:
            worst = sorted(failures.items(), key=lambda item: (-item[1], item[0]))[0]
            items.append("历史失败最多的是 {}（{} 次），下一步先复核它的检查项与输入证据。".format(
                worst[0], worst[1],
            ))
        lessons = []
        seen = set()
        for event in reversed(events):
            lesson = str(event.get("lesson") or "").strip()
            if not lesson or lesson in seen:
                continue
            seen.add(lesson)
            lessons.append(lesson)
            if len(lessons) >= max(1, min(int(limit), 20)):
                break
        items.extend("经验：" + lesson for lesson in reversed(lessons))
        return items

    def kb_draft(self, limit: int = 20) -> str:
        events = self.load(limit)
        stats = self.summary()
        today = datetime.now().astimezone().strftime("%Y-%m-%d")
        lines = [
            "# dsh-kb-viz 吞噬进化记录（" + today + "）",
            "",
            "> 由插件的本地进化账本自动生成，待 WorkBuddy 按 AGENTS.md 增量编译入库。",
            "> 账本位置：`" + str(self.path) + "`，仅含操作元数据，不含笔记正文、经营数据或凭据。",
            "",
            "## 概览",
            "",
            "- 事件总数：" + str(stats["total"]),
            "- 按类型：" + "、".join(
                "{} {}".format(kind, count) for kind, count in sorted(stats["by_kind"].items())
            ),
            "- 按结果：" + "、".join(
                "{} {}".format(outcome, count) for outcome, count in sorted(stats["by_outcome"].items())
            ),
            "",
            "## 最近事件",
            "",
            "| 时间 | 类型 | 对象 | 结果 | 摘要 | 经验 |",
            "|---|---|---|---|---|---|",
        ]
        for event in events:
            lines.append("| {} | {} | {} | {} | {} | {} |".format(
                _pipe_safe(event.get("ts")), _pipe_safe(event.get("kind")),
                _pipe_safe(event.get("subject")), _pipe_safe(event.get("outcome")),
                _pipe_safe(event.get("summary")), _pipe_safe(event.get("lesson")),
            ))
        lines += [
            "",
            "## 可复用的进化经验",
            "",
        ]
        lines += ["- " + item for item in self.playbook()[:12]]
        lines += [
            "",
            "## 待确认",
            "",
            "- 来源插件的许可证与复刻授权需人工确认。",
            "- 任何复刻代码未经 code-review-sandbox 的 CI + CodeQL 与清理，不得同步到生产路径。",
            "- 本草案只作入库候选，正式页面需按本库 7 字段与 TL;DR 标准由 WorkBuddy 编译。",
        ]
        return "\n".join(lines) + "\n"
