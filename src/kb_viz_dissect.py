"""Read-only dissection of a DSH plugin package into functional parts.

Walks a plugin directory (installed package or fetched cache), parses its
manifest and reports tools, client slots, HTTP routes and config keys with
evidence lines. Emits only metadata and short evidence snippets, never full
source text. No code is executed and nothing is written.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", "__pycache__", ".pytest_cache",
    "coverage", ".plugin-manager", ".vscode", ".idea",
}
TEXT_EXTENSIONS = {
    ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json", ".yml", ".yaml", ".md", ".py",
}
BINARY_EXTENSIONS = {".node", ".exe", ".dll", ".so", ".dylib"}
MAX_FILES = 600
MAX_FILE_BYTES = 2_000_000
MAX_MODULES = 200
TOOL_WINDOW = 900
SLOT_WINDOW = 700
ROUTE_WINDOW = 400

TOOL_RE = re.compile(r"defineTool\s*\(\s*\{")
TOOL_REGISTER_RE = re.compile(r"tools\.register\s*\(\s*\{")
SLOT_RE = re.compile(r"slots\.register\s*\(\s*\{")
ROUTE_RE = re.compile(r"kind\s*:\s*['\"](?:prefix|exact|regex|router|static)['\"]")
EVENT_RE = re.compile(r"\.on\(\s*['\"]([A-Za-z0-9_.:-]*/[A-Za-z0-9_.:/-]+)['\"]")
PATH_LITERAL_RE = re.compile(r"path\s*:\s*(['\"])([^'\"]+)\1")
PATH_IDENT_RE = re.compile(r"path\s*:\s*([A-Za-z_$][A-Za-z0-9_$]*)")
NAME_LITERAL_RE = re.compile(r"name\s*:\s*(['\"])([^'\"]+)\1")
KEY_LITERAL_RE = re.compile(r"(?:id|key)\s*:\s*(['\"])([^'\"]+)\1")
KEY_IDENT_RE = re.compile(r"(?:id|key)\s*:\s*([A-Za-z_$][A-Za-z0-9_$]*)")
CONFIG_RE = re.compile(r"Schema\.object\s*\(\s*\{")
CONFIG_KEY_RE = re.compile(r"^\s{2,6}([A-Za-z_][A-Za-z0-9_]*)\s*:\s*Schema\.", re.M)
PATCH_ROW_RE = re.compile(r"^\s*-\s*id:\s*([^\s#]+)\s*$", re.M)
PATCH_NAME_RE = re.compile(r"^\s+name:\s*['\"]?([^'\"\s#]+)['\"]?\s*$", re.M)


def _sha_prefix(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _within(root: Path, candidate: Path) -> bool:
    try:
        resolved_root = root.resolve()
        resolved = candidate.resolve()
    except OSError:
        return False
    return resolved == resolved_root or resolved_root in resolved.parents


def _balanced(text: str, start: int, opening: str = "(", closing: str = ")") -> str:
    depth = 0
    for index in range(start, min(len(text), start + 12000)):
        char = text[index]
        if char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return text[start:start + 4000]


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _snippet(text: str, offset: int, length: int = 160) -> str:
    line_start = text.rfind("\n", 0, offset) + 1
    line_end = text.find("\n", offset)
    if line_end == -1:
        line_end = len(text)
    snippet = " ".join(text[line_start:line_end].strip().split())
    return snippet[:length]


def _classify(rel_path: str) -> str:
    lower = rel_path.lower()
    name = Path(lower).name
    suffix = Path(lower).suffix
    if name == "package.json":
        return "manifest"
    if name in {"cordis.patch.yml", "cordis.yml", "cordis.yaml"}:
        return "patch"
    if name == "compatibility.json":
        return "compatibility"
    if suffix == ".py":
        return "python"
    if suffix in {".md"}:
        return "docs"
    if suffix in {".json", ".yml", ".yaml"}:
        return "config"
    if "client" in name:
        return "client"
    if suffix in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"}:
        return "host" if name in {"index.js", "index.mjs", "index.cjs", "index.ts"} else "source"
    if suffix in BINARY_EXTENSIONS:
        return "binary"
    return "other"


def _read_manifest(path: Path) -> tuple[dict, list[str]]:
    risks: list[str] = []
    try:
        pkg = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return {}, ["manifest-invalid"]
    if not isinstance(pkg, dict):
        return {}, ["manifest-invalid"]
    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    risky_scripts = sorted(
        name for name in scripts
        if str(name).lower() in {"preinstall", "install", "postinstall", "prepare", "prepublish"}
    )
    license_name = str(pkg.get("license") or "")
    if not license_name or license_name.upper() == "UNLICENSED":
        risks.append("license-unclear")
    if risky_scripts:
        risks.append("install-script")
    return {
        "name": str(pkg.get("name") or ""),
        "version": str(pkg.get("version") or ""),
        "description": str(pkg.get("description") or ""),
        "license": license_name,
        "main": str(pkg.get("main") or ""),
        "exports": sorted((pkg.get("exports") or {}).keys()) if isinstance(pkg.get("exports"), dict) else [],
        "dependencies": pkg.get("dependencies") or {},
        "peerDependencies": pkg.get("peerDependencies") or {},
        "engines": pkg.get("engines") or {},
        "dsh": pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else None,
        "scripts": sorted(scripts.keys()),
        "risky_scripts": risky_scripts,
        "has_compatibility": False,
    }, risks


def _find_tools(rel: str, text: str) -> list[dict]:
    parts = []
    for pattern in (TOOL_RE, TOOL_REGISTER_RE):
        for match in pattern.finditer(text):
            block = _balanced(text, match.end() - 1)
            name_match = NAME_LITERAL_RE.search(block)
            if not name_match:
                continue
            parts.append({
                "id": "tool:" + name_match.group(2),
                "kind": "tool",
                "name": name_match.group(2),
                "file": rel,
                "line": _line_of(text, match.start()),
                "evidence": _snippet(text, match.start()),
            })
    return parts


def _find_slots(rel: str, text: str) -> list[dict]:
    parts = []
    for match in SLOT_RE.finditer(text):
        block = _balanced(text, match.end() - 1)
        name_match = NAME_LITERAL_RE.search(block)
        if not name_match:
            continue
        key = ""
        literal = KEY_LITERAL_RE.search(block)
        if literal:
            key = literal.group(2)
        else:
            ident = KEY_IDENT_RE.search(block)
            if ident:
                key = ident.group(1)
                decl = re.search(
                    r"(?:const|let|var)\s+" + re.escape(key) + r"\s*=\s*(['\"])([^'\"]+)\1",
                    text,
                )
                if decl:
                    key = decl.group(2)
        label = name_match.group(2) + ((":" + key) if key else "")
        parts.append({
            "id": "slot:" + label,
            "kind": "slot",
            "name": label,
            "file": rel,
            "line": _line_of(text, match.start()),
            "evidence": _snippet(text, match.start()),
        })
    return parts


def _find_routes(rel: str, text: str) -> list[dict]:
    parts = []
    for match in ROUTE_RE.finditer(text):
        window = text[match.start():match.start() + ROUTE_WINDOW]
        literal = PATH_LITERAL_RE.search(window)
        path = ""
        if literal:
            path = literal.group(2)
        else:
            ident = PATH_IDENT_RE.search(window)
            if ident:
                decl = re.search(
                    r"(?:const|let|var)\s+" + re.escape(ident.group(1)) + r"\s*=\s*(['\"])([^'\"]+)\1",
                    text,
                )
                if decl:
                    path = decl.group(2)
        if not path:
            continue
        parts.append({
            "id": "route:" + path,
            "kind": "route",
            "name": path,
            "file": rel,
            "line": _line_of(text, match.start()),
            "evidence": _snippet(text, match.start()),
        })
    return parts


def _find_config(rel: str, text: str) -> list[dict]:
    parts = []
    for match in CONFIG_RE.finditer(text):
        block = _balanced(text, match.end() - 1, "{", "}")
        for key_match in CONFIG_KEY_RE.finditer(block):
            parts.append({
                "id": "config:" + key_match.group(1),
                "kind": "config",
                "name": key_match.group(1),
                "file": rel,
                "line": _line_of(text, match.start()),
                "evidence": _snippet(text, match.start()),
            })
    return parts


def _find_events(rel: str, text: str) -> list[dict]:
    parts = []
    for match in EVENT_RE.finditer(text):
        name = match.group(1)
        parts.append({
            "id": "event:" + name,
            "kind": "event",
            "name": name,
            "file": rel,
            "line": _line_of(text, match.start()),
            "evidence": _snippet(text, match.start()),
        })
    return parts


def dissect_plugin(root: str) -> dict:
    """Return a metadata-only map of a plugin directory."""
    base = Path(root).expanduser()
    if not base.is_dir():
        raise ValueError("plugin directory not found")
    risks: list[str] = []
    modules: list[dict] = []
    parts: list[dict] = []
    seen_parts: set[str] = set()
    scanned = 0
    truncated = False
    fallback = False
    manifest_path = base / "package.json"
    manifest: dict = {}
    if manifest_path.is_file() and _within(base, manifest_path):
        manifest, manifest_risks = _read_manifest(manifest_path)
        risks.extend(manifest_risks)
        manifest["has_compatibility"] = (base / "compatibility.json").is_file()
    else:
        risks.append("manifest-missing")

    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for filename in sorted(filenames):
            file_path = Path(dirpath) / filename
            try:
                rel = file_path.relative_to(base).as_posix()
            except ValueError:
                continue
            if ".git" in rel.split("/"):
                continue
            if not _within(base, file_path):
                risks.append("symlink-outside-source-skipped")
                continue
            if scanned >= MAX_FILES:
                truncated = True
                break
            scanned += 1
            suffix = file_path.suffix.lower()
            if suffix in BINARY_EXTENSIONS:
                risks.append("native-binary")
                modules.append({
                    "path": rel, "kind": "binary",
                    "bytes": int(file_path.stat().st_size) if file_path.exists() else 0,
                })
                continue
            if suffix not in TEXT_EXTENSIONS:
                continue
            try:
                raw = file_path.read_bytes()
            except OSError:
                continue
            if len(raw) > MAX_FILE_BYTES:
                risks.append("large-file-skipped")
                continue
            if len(modules) < MAX_MODULES:
                modules.append({
                    "path": rel,
                    "kind": _classify(rel),
                    "bytes": len(raw),
                    "sha256": _sha_prefix(raw),
                })
            if suffix in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"}:
                text = raw.decode("utf-8", errors="replace")
                found = (
                    _find_tools(rel, text)
                    + _find_slots(rel, text)
                    + _find_routes(rel, text)
                    + _find_config(rel, text)
                    + _find_events(rel, text)
                )
                for part in found:
                    if part["id"] in seen_parts:
                        continue
                    seen_parts.add(part["id"])
                    parts.append(part)
        if truncated:
            break

    if not parts:
        for module in modules:
            if module.get("kind") not in {"host", "source", "client", "python"}:
                continue
            parts.append({
                "id": "module:" + module["path"],
                "kind": "module",
                "name": module["path"],
                "file": module["path"],
                "line": 1,
                "evidence": "file-level part (fallback)",
            })
            if len(parts) >= 30:
                break
        fallback = bool(parts)

    rows = []
    patch_path = base / "cordis.patch.yml"
    if patch_path.is_file() and _within(base, patch_path):
        try:
            patch_text = patch_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            patch_text = ""
        for row_match in PATCH_ROW_RE.finditer(patch_text):
            rows.append({
                "id": row_match.group(1),
                "line": _line_of(patch_text, row_match.start()),
            })
    if not rows and not manifest.get("dsh"):
        risks.append("not-a-dsh-bundle?")

    source_info = None
    source_file = base / "_source.json"
    if source_file.is_file() and _within(base, source_file):
        try:
            source_info = json.loads(source_file.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            source_info = None

    stats = {
        "files": scanned,
        "modules": len(modules),
        "parts": len(parts),
        "tools": sum(1 for part in parts if part["kind"] == "tool"),
        "slots": sum(1 for part in parts if part["kind"] == "slot"),
        "routes": sum(1 for part in parts if part["kind"] == "route"),
        "config": sum(1 for part in parts if part["kind"] == "config"),
        "events": sum(1 for part in parts if part["kind"] == "event"),
        "fallback_modules": fallback,
        "truncated": truncated,
    }
    return {
        "target": str(base),
        "name": manifest.get("name") or base.name,
        "version": manifest.get("version") or "",
        "description": manifest.get("description") or "",
        "license": manifest.get("license") or "",
        "manifest": manifest,
        "rows": rows,
        "source": source_info,
        "parts": parts,
        "modules": modules,
        "stats": stats,
        "risks": sorted(set(risks)),
    }


def select_parts(dissection: dict, selection=None) -> list[dict]:
    """Select parts by exact id/name list or by comma-separated focus terms."""
    parts = dissection.get("parts") or []
    if not selection:
        return []
    if isinstance(selection, str):
        raw_terms = [term.strip().lower() for term in selection.split(",") if term.strip()]
        exact = [part for part in parts if part.get("id", "").lower() in raw_terms]
        if exact and len(exact) == len(raw_terms):
            return exact
        terms = raw_terms
    else:
        raw_terms = [str(term).strip().lower() for term in selection if str(term).strip()]
        if not raw_terms:
            return []
        exact = [part for part in parts if part.get("id", "").lower() in raw_terms]
        if exact and len(exact) == len(raw_terms):
            return exact
        terms = raw_terms
    selected = []
    for part in parts:
        haystack = " ".join([
            str(part.get("id") or ""), str(part.get("name") or ""),
            str(part.get("kind") or ""), str(part.get("file") or ""),
        ]).lower()
        if any(term in haystack for term in terms):
            selected.append(part)
    return selected
