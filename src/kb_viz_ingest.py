"""Explicit WorkBuddy ingestion CLI for verified dsh-kb-viz capsules.

The plugin host never imports or invokes the ``--apply`` path. Operators first
run the default dry-run plan, curate the note if needed, and only then request
``--apply``. Writes are bounded to one verified target under the supplied KB
root and are idempotent for identical content. ``scan`` and ``handoff`` are
read-only views a scheduled WorkBuddy job can consume before any review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

try:
    from .kb_viz_capsule import capsule_markdown, list_capsules, load_verified_capsule
except ImportError:  # flat layout used by the installed plugin
    from kb_viz_capsule import capsule_markdown, list_capsules, load_verified_capsule

MAX_NOTE_BYTES = 512 * 1024
MARKER_RE = re.compile(
    r"<!-- dsh-kb-viz:ingest capsule=([A-Za-z0-9_.-]+) sha256=([0-9a-f]{64}) -->"
)


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass


def _safe_target_dir(value: str) -> Path:
    normalized = str(value or "dsh-kb-viz/ingested").replace("\\", "/").strip("/")
    if not normalized or len(normalized) > 160:
        raise ValueError("invalid target directory")
    if normalized.startswith("/") or ":" in normalized.split("/")[0]:
        raise ValueError("target directory must be relative")
    parts = normalized.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("target directory traversal is not allowed")
    return Path(*parts)


def _read_body(capsule_dir: str, body_file: str = "") -> str:
    if body_file:
        path = Path(body_file).expanduser().resolve()
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise ValueError("curated body file not found") from exc
        if not path.is_file() or size > MAX_NOTE_BYTES:
            raise ValueError("curated body must be a UTF-8 file under 512 KiB")
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise ValueError("curated body must be UTF-8 text") from exc
    else:
        text = capsule_markdown(capsule_dir)
    if not text.strip():
        raise ValueError("note body is empty")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _marker(capsule_id: str, digest: str) -> str:
    return f"<!-- dsh-kb-viz:ingest capsule={capsule_id} sha256={digest} -->"


def _render(body: str, capsule_id: str, digest: str) -> str:
    marker = _marker(capsule_id, digest)
    existing = MARKER_RE.search(body)
    if existing:
        if existing.group(1) != capsule_id or existing.group(2) != digest:
            raise ValueError("body contains a conflicting ingestion marker")
        return body.rstrip() + "\n"
    return body.rstrip() + "\n\n" + marker + "\n"


def _target_has_ingest_marker(target: Path, capsule_id: str) -> bool:
    """A curated ingest keeps the capsule marker but not the default body digest."""
    try:
        if not target.is_file():
            return False
        text = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    match = MARKER_RE.search(text)
    return bool(match and match.group(1) == capsule_id)


def plan_ingest(capsule_dir: str, kb_root: str, target_dir: str = "",
                body_file: str = "") -> dict:
    """Validate a capsule and return a no-write ingestion plan."""
    manifest = load_verified_capsule(capsule_dir)
    root = Path(kb_root).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("knowledge-base root not found")
    relative_dir = _safe_target_dir(target_dir)
    capsule_id = str(manifest["capsule_id"])
    target = (root / relative_dir / (capsule_id + ".md")).resolve()
    if target != root and root not in target.parents:
        raise ValueError("target path escapes knowledge-base root")
    body = _read_body(capsule_dir, body_file)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    content = _render(body, capsule_id, digest)
    marker = _marker(capsule_id, digest)
    conflict = ""
    unchanged = False
    if target.exists():
        if not target.is_file():
            conflict = "target exists and is not a regular file"
        else:
            existing = target.read_text(encoding="utf-8", errors="replace")
            if existing == content:
                unchanged = True
            elif marker in existing:
                conflict = "target already contains this capsule with different curated content"
            else:
                conflict = "target exists without a matching dsh-kb-viz ingestion marker"
    return {
        "ok": not bool(conflict),
        "action": "ingest-plan",
        "capsule_id": capsule_id,
        "source": manifest.get("source") or {},
        "content_sha256": digest,
        "target_path": str(target),
        "dry_run": True,
        "would_write": not unchanged and not conflict,
        "unchanged": unchanged,
        "conflict": conflict,
        "content": content,
    }


def apply_ingest(capsule_dir: str, kb_root: str, target_dir: str = "",
                 body_file: str = "") -> dict:
    """Atomically create the single verified target; never overwrite a conflict."""
    plan = plan_ingest(capsule_dir, kb_root, target_dir, body_file)
    if not plan["ok"]:
        raise ValueError(plan["conflict"])
    result = {key: value for key, value in plan.items() if key != "content"}
    result["action"] = "ingest-apply"
    result["dry_run"] = False
    if plan["unchanged"]:
        result["unchanged"] = True
        result["written"] = False
        return result
    target = Path(plan["target_path"])
    root = Path(kb_root).expanduser().resolve()
    try:
        root_check = target.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError("target path escapes knowledge-base root") from exc
    if not root_check.parts or ".." in root_check.parts:
        raise ValueError("invalid ingestion target")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name("." + target.name + ".tmp-" + str(os.getpid()))
    try:
        with temp.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(plan["content"])
            handle.flush()
            os.fsync(handle.fileno())
        if target.exists():
            try:
                existing = target.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                raise ValueError("target appeared during apply; retry") from exc
            if existing != plan["content"]:
                raise ValueError("target appeared during apply with different content")
            result["unchanged"] = True
            result["written"] = False
            return result
        os.replace(temp, target)
    finally:
        try:
            if temp.exists():
                temp.unlink()
        except OSError:
            pass
    result["unchanged"] = False
    result["written"] = True
    return result


def scan_capsules(capsules_dir: str, kb_root: str, target_dir: str = "") -> dict:
    """Report pending / ingested / conflicting capsules; never writes.

    WorkBuddy's periodic job can call this first, then run ``plan``/``apply``
    for the ``pending`` rows after review.
    """
    root = Path(capsules_dir).expanduser().resolve()
    kb = Path(kb_root).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("capsules directory not found")
    if not kb.is_dir():
        raise ValueError("knowledge-base root not found")
    rows = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        try:
            plan = plan_ingest(str(child), str(kb), target_dir)
        except Exception as exc:
            rows.append({
                "capsule": child.name, "status": "invalid", "path": str(child),
                "error": str(exc)[:200],
            })
            continue
        if not plan["ok"]:
            # WorkBuddy may apply with a curated --body-file, so the marker
            # digest differs from the capsule's default body. Same capsule id
            # still means the capsule was ingested; do not report it as a
            # perpetual conflict.
            status = (
                "ingested"
                if _target_has_ingest_marker(Path(plan["target_path"]), str(plan["capsule_id"]))
                else "conflict"
            )
        elif plan["unchanged"]:
            status = "ingested"
        else:
            status = "pending"
        rows.append({
            "capsule": plan["capsule_id"],
            "status": status,
            "path": str(child),
            "target_path": plan["target_path"],
            "source": plan["source"],
            "conflict": plan["conflict"],
            "error": "",
        })
    counts = {
        status: sum(1 for row in rows if row["status"] == status)
        for status in ("pending", "ingested", "conflict", "invalid")
    }
    return {
        "ok": counts["conflict"] == 0 and counts["invalid"] == 0,
        "action": "ingest-scan",
        "dry_run": True,
        "capsules_dir": str(root),
        "kb_root": str(kb),
        "counts": counts,
        "capsules": rows,
        "apply_hint": "python kb_viz_ingest.py apply <胶囊目录> --kb-root <知识库根目录> --apply",
    }


def _proposal_summary(data_dir: Path) -> dict:
    """Read the local part proposals file defensively for the handoff view."""
    path = data_dir / "part-proposals.json"
    base = {
        "file": str(path), "present": False, "total": 0, "proposed": 0,
        "installable": 0, "by_kind": {}, "items": [], "error": "",
    }
    if not path.is_file():
        return base
    base["present"] = True
    try:
        if path.stat().st_size > 1024 * 1024:
            raise ValueError("part proposals file is too large")
        value = json.loads(path.read_text(encoding="utf-8"))
        rows = value.get("proposals") if isinstance(value, dict) else None
        if not isinstance(rows, list):
            raise ValueError("part proposals list is invalid")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        base["error"] = str(exc)[:200]
        return base
    by_kind: dict[str, int] = {}
    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        kind = str(row.get("kind") or "unknown")[:40]
        by_kind[kind] = by_kind.get(kind, 0) + 1
        if len(items) < 50:
            provenance = row.get("provenance") if isinstance(row.get("provenance"), dict) else {}
            source = provenance.get("source") if isinstance(provenance.get("source"), dict) else {}
            source_url = str(source.get("url") or "")
            items.append({
                "id": str(row.get("id") or "")[:120],
                "name": str(row.get("name") or "")[:180],
                "kind": kind,
                "status": str(row.get("status") or "")[:40],
                "source_name": str(source.get("name") or "")[:160],
                "source_url": source_url[:500] if source_url.startswith("https://") else "",
                "file": str(provenance.get("file") or "")[:260],
            })
    base.update({
        "total": len(rows),
        "proposed": sum(1 for row in rows if isinstance(row, dict) and row.get("status") == "proposed"),
        "installable": sum(1 for row in rows if isinstance(row, dict) and row.get("installable") is True),
        "by_kind": by_kind,
        "items": items,
    })
    return base


def handoff(data_dir: str, kb_root: str = "", target_dir: str = "dsh-kb-viz/ingested") -> dict:
    """Read-only WorkBuddy handoff: capsules, proposals and exact CLI commands."""
    root = Path(data_dir).expanduser().resolve()
    capsules_dir = root / "capsules"
    if not root.is_dir():
        raise ValueError("capsules directory not found under data dir")
    scan = None
    kb = Path(kb_root).expanduser().resolve() if kb_root else None
    if kb is not None:
        if not kb.is_dir():
            raise ValueError("knowledge-base root not found")
        if capsules_dir.is_dir():
            scan = scan_capsules(str(capsules_dir), str(kb), target_dir)
            counts = scan["counts"]
            capsules = scan["capsules"]
            ok = scan["ok"]
        else:
            capsules = []
            counts = {"pending": 0, "ingested": 0, "conflict": 0, "invalid": 0}
            ok = True
    else:
        listed = list_capsules(str(root), 500)
        capsules = [{
            "capsule": row.get("capsule_id") or "",
            "status": "staged" if row.get("verified") else "invalid",
            "path": row.get("path") or "",
            "capsule_type": row.get("capsule_type") or "",
            "source": row.get("source") or {},
            "error": row.get("error") or "",
        } for row in listed["capsules"]]
        counts = {"staged": listed["verified"], "invalid": listed["invalid"]}
        ok = listed["invalid"] == 0
    proposals = _proposal_summary(root)
    if proposals["error"]:
        ok = False
    kb_label = str(kb) if kb is not None else "<知识库根目录>"
    target_label = _safe_target_dir(target_dir).as_posix()
    commands = {
        "scan": 'python src/kb_viz_ingest.py scan --capsules-dir "{}" --kb-root "{}" --target-dir "{}"'.format(
            capsules_dir, kb_label, target_label,
        ),
        "plan": 'python src/kb_viz_ingest.py plan "<胶囊目录>" --kb-root "{}" --target-dir "{}"'.format(
            kb_label, target_label,
        ),
        "apply": 'python src/kb_viz_ingest.py apply "<胶囊目录>" --kb-root "{}" --target-dir "{}" --apply'.format(
            kb_label, target_label,
        ),
    }
    return {
        "ok": ok,
        "action": "handoff",
        "dry_run": True,
        "writer": "workbuddy",
        "plugin_writes_kb": False,
        "data_dir": str(root),
        "capsules_dir": str(capsules_dir),
        "kb_root": str(kb) if kb is not None else "",
        "target_dir": target_label,
        "counts": counts,
        "capsules": capsules,
        "proposals": proposals,
        "commands": commands,
        "review_gate": {
            "status": "proposal-only",
            "auto_applied": False,
            "auto_enabled": False,
            "knowledge_base_writes": False,
        },
        "next_steps": [
            "Review every staged capsule, its provenance, license and links.",
            "Run the dry-run plan command; curate with --body-file if needed.",
            "Only after explicit approval, run apply with --apply (idempotent).",
            "Part proposals stay proposed and non-installable until reviewed code lands.",
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kb_viz_ingest")
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("plan", "apply"):
        command = sub.add_parser(mode)
        command.add_argument("capsule", help="directory containing capsule.md, manifest.json and checksums.sha256")
        command.add_argument("--kb-root", required=True)
        command.add_argument("--target-dir", default="dsh-kb-viz/ingested")
        command.add_argument("--body-file", default="", help="optional WorkBuddy-curated UTF-8 Markdown body")
        if mode == "apply":
            command.add_argument("--apply", action="store_true", help="confirm the otherwise dry-run write")
    scan = sub.add_parser("scan", help="list pending / ingested / conflicting capsules without writing")
    scan.add_argument("--capsules-dir", required=True)
    scan.add_argument("--kb-root", required=True)
    scan.add_argument("--target-dir", default="dsh-kb-viz/ingested")
    hand = sub.add_parser("handoff", help="read-only WorkBuddy handoff of capsules, proposals and commands")
    hand.add_argument("--data-dir", required=True)
    hand.add_argument("--kb-root", default="")
    hand.add_argument("--target-dir", default="dsh-kb-viz/ingested")
    return parser


def main(argv=None) -> int:
    _configure_stdio()
    args = build_parser().parse_args(argv)
    try:
        if args.mode == "handoff":
            payload = handoff(args.data_dir, args.kb_root, args.target_dir)
        elif args.mode == "scan":
            payload = scan_capsules(args.capsules_dir, args.kb_root, args.target_dir)
        elif args.mode == "apply" and args.apply:
            payload = apply_ingest(args.capsule, args.kb_root, args.target_dir, args.body_file)
        else:
            payload = plan_ingest(args.capsule, args.kb_root, args.target_dir, args.body_file)
            if args.mode == "apply":
                payload["notice"] = "dry-run: add --apply to write the verified target"
    except Exception as exc:
        payload = {"ok": False, "mode": args.mode, "error": str(exc)}
        print(json.dumps(payload, ensure_ascii=False))
        return 2
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
