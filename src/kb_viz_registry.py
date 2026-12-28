"""Plugin registry adapters for dsh-kb-viz devour mode.

Public-safe, read-only metadata search over GitHub (through an injected gh CLI)
and the local profile's installed plugin directory. Fetching a repository for
dissection materializes only small text files into an isolated cache and never
executes downloaded code. No credentials are read, stored, or emitted.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.parse
from pathlib import Path

TEXT_EXTENSIONS = {
    ".js", ".mjs", ".cjs", ".ts", ".tsx", ".json", ".yml", ".yaml", ".md", ".py",
}
SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", "__pycache__", ".pytest_cache", "coverage",
}
MAX_FETCH_FILES = 60
MAX_FETCH_BYTES = 2_000_000
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
ENV_KEYS = (
    "PATH", "SYSTEMROOT", "PATHEXT", "USERPROFILE", "HOME", "APPDATA",
    "LOCALAPPDATA", "TEMP", "TMP", "GH_CONFIG_DIR", "COMSPEC",
)


def _minimal_env() -> dict:
    return {key: os.environ[key] for key in ENV_KEYS if key in os.environ}


TRANSIENT_ERRORS = (
    "eof", "connection reset", "timeout", "timed out", "tls", "502", "503", "connection refused",
)


def run_gh(gh_command: str, args: list[str], timeout: int = 40, proxy: str = "",
           retries: int = 2) -> str:
    """Run the injected gh executable with a fixed argv.

    The proxy (if configured) is injected only into this child process's
    environment, never written to user or system settings. Batch wrappers are
    rejected because cmd.exe re-parses arguments containing &, () and spaces.
    """
    if not gh_command:
        raise ValueError("gh_command is required")
    if str(gh_command).lower().endswith((".cmd", ".bat")):
        raise ValueError("ghCommand must be an executable; configure ghProxy for a process-level proxy")
    env = _minimal_env()
    if proxy:
        env["HTTP_PROXY"] = proxy
        env["HTTPS_PROXY"] = proxy
        env["NO_PROXY"] = "127.0.0.1,localhost,::1"
    last_error = None
    for attempt in range(max(0, retries) + 1):
        proc = subprocess.run(
            [gh_command, *args], capture_output=True, timeout=timeout, env=env, check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8", "replace")
        detail = proc.stderr.decode("utf-8", "replace").strip()[:400]
        last_error = RuntimeError(f"gh exited {proc.returncode}: {detail}")
        if attempt < retries and any(token in detail.lower() for token in TRANSIENT_ERRORS):
            time.sleep(0.8 * (attempt + 1))
            continue
        raise last_error
    raise last_error if last_error else RuntimeError("gh failed")


def normalize_repo(item: dict) -> dict:
    item = item if isinstance(item, dict) else {}
    owner = (item.get("owner") or {}).get("login") or ""
    name = item.get("name") or ""
    full_name = item.get("full_name") or (owner + "/" + name).strip("/")
    license_info = item.get("license") or {}
    license_spdx = license_info.get("spdx_id") or ""
    risks = []
    if item.get("archived"):
        risks.append("archived")
    if not license_spdx or license_spdx == "NOASSERTION":
        risks.append("license-unclear")
    if item.get("fork"):
        risks.append("fork")
    return {
        "source": "github",
        "full_name": full_name,
        "name": name or full_name,
        "description": item.get("description") or "",
        "stars": int(item.get("stargazers_count") or 0),
        "language": item.get("language") or "",
        "license": license_spdx,
        "default_branch": item.get("default_branch") or "main",
        "updated_at": item.get("updated_at") or "",
        "html_url": item.get("html_url") or ("https://github.com/" + full_name),
        "archived": bool(item.get("archived")),
        "fork": bool(item.get("fork")),
        "risks": risks,
    }


def search_github(query: str, gh_command: str = "gh", limit: int = 10, runner=run_gh) -> list[dict]:
    text = str(query or "").strip()
    if not text:
        raise ValueError("query is required")
    limit = max(1, min(int(limit), 25))
    endpoint = "search/repositories?q={}&sort=stars&order=desc&per_page={}".format(
        urllib.parse.quote(text), limit,
    )
    raw = runner(gh_command, ["api", endpoint])
    data = json.loads(raw or "{}")
    items = data.get("items") or []
    return [normalize_repo(item) for item in items[:limit]]


def search_local(plugins_root: str, query: str = "", limit: int = 10) -> list[dict]:
    root = Path(plugins_root).expanduser()
    if not root.is_dir():
        raise ValueError("plugins root not found")
    words = [word.lower() for word in str(query or "").split() if word]
    limit = max(1, min(int(limit), 50))
    results: list[dict] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        pkg_file = child / "package.json"
        if not pkg_file.is_file():
            continue
        try:
            pkg = json.loads(pkg_file.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(pkg, dict):
            continue
        name = str(pkg.get("name") or child.name)
        description = str(pkg.get("description") or "")
        haystack = (name + " " + description).lower()
        if words and not all(word in haystack for word in words):
            continue
        license_name = str(pkg.get("license") or "")
        risks = []
        if not license_name:
            risks.append("license-unclear")
        dsh_info = pkg.get("dsh")
        if not isinstance(dsh_info, dict):
            risks.append("no-dsh-manifest")
        results.append({
            "source": "local",
            "full_name": name,
            "name": name,
            "description": description,
            "version": str(pkg.get("version") or ""),
            "license": license_name,
            "path": str(child),
            "risks": risks,
        })
        if len(results) >= limit:
            break
    return results


def _safe_rel_parts(path: str) -> list[str] | None:
    normalized = str(path or "").replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized.split("/")[0]:
        return None
    parts = [part for part in normalized.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        return None
    if any(part in SKIP_DIRS for part in parts):
        return None
    return parts


def fetch_repo(gh_command: str, full_name: str, cache_root: str, runner=run_gh) -> dict:
    """Materialize selected text files of a public repo into an isolated cache."""
    name = str(full_name or "").strip()
    if not REPO_RE.match(name):
        raise ValueError("repo must be owner/name")
    meta = json.loads(runner(gh_command, ["api", "repos/" + name]) or "{}")
    branch = str(meta.get("default_branch") or "main")
    tree = json.loads(runner(gh_command, [
        "api",
        "repos/{}/git/trees/{}?recursive=1".format(name, urllib.parse.quote(branch, safe="")),
    ]) or "{}")
    entries = [entry for entry in (tree.get("tree") or []) if isinstance(entry, dict)]
    candidates = []
    for entry in entries:
        if entry.get("type") != "blob":
            continue
        path = str(entry.get("path") or "")
        parts = _safe_rel_parts(path)
        if not parts:
            continue
        if Path(path).suffix.lower() not in TEXT_EXTENSIONS:
            continue
        size = int(entry.get("size") or 0)
        if size > MAX_FETCH_BYTES:
            continue
        priority = 1
        if parts[-1] in {"package.json", "cordis.patch.yml", "dsh.plugin.json"}:
            priority = 0
        elif parts[0] in {"src", "lib"}:
            priority = 0
        candidates.append((priority, len(parts), path))
    candidates.sort()
    selected = candidates[:MAX_FETCH_FILES]

    owner, repo = name.split("/", 1)
    dest_root = Path(cache_root).expanduser() / (owner + "__" + repo)
    dest_root.mkdir(parents=True, exist_ok=True)
    written = []
    failed = []
    for _priority, _depth, path in selected:
        parts = _safe_rel_parts(path)
        if not parts:
            continue
        endpoint = "repos/{}/contents/{}?ref={}".format(
            name, urllib.parse.quote(path, safe="/"), urllib.parse.quote(branch, safe=""),
        )
        try:
            raw = runner(gh_command, ["api", "-H", "Accept: application/vnd.github.raw", endpoint])
        except Exception as exc:  # keep going; report the skipped file
            failed.append({"path": path, "error": str(exc)[:200]})
            continue
        dest = dest_root.joinpath(*parts)
        resolved_root = dest_root.resolve()
        try:
            resolved = dest.resolve()
        except OSError:
            continue
        if resolved_root != resolved and resolved_root not in resolved.parents:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(raw, encoding="utf-8", errors="replace")
        written.append(path)
    (dest_root / "_source.json").write_text(
        json.dumps({
            "source": "github",
            "full_name": name,
            "html_url": meta.get("html_url") or ("https://github.com/" + name),
            "license": ((meta.get("license") or {}).get("spdx_id") or ""),
            "default_branch": branch,
            "file_count": len(written),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "root": str(dest_root),
        "files": written,
        "failed": failed,
        "truncated": len(candidates) > MAX_FETCH_FILES,
        "repo": name,
        "branch": branch,
    }
