"""Plugin registry adapters for dsh-kb-viz devour mode.

Public-safe, read-only metadata search over GitHub (through an injected gh CLI),
GitCode/AtomGit, the DSH plugin catalog, npm and the local profile's installed
plugin directory, plus a ``ranked`` view that merges and orders them. Fetching
an entry for dissection materializes only small text files into an isolated
cache and never executes downloaded code. No credentials are read, stored, or
emitted.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import io
import itertools
import json
import math
import os
import re
import subprocess
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

TEXT_EXTENSIONS = {
    ".js", ".mjs", ".cjs", ".ts", ".tsx", ".json", ".yml", ".yaml", ".md", ".py",
}
SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", "__pycache__", ".pytest_cache", "coverage",
}
MAX_FETCH_FILES = 60
MAX_FETCH_BYTES = 2_000_000
MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_TARBALL_BYTES = 12 * 1024 * 1024
MAX_TARBALL_TEXT_BYTES = 6 * 1024 * 1024
MAX_TARBALL_MEMBERS = 20000
MANIFEST_FILES = {"package.json", "cordis.patch.yml", "dsh.plugin.json"}
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
NPM_NAME_RE = re.compile(r"^(?:@[a-z0-9-~][a-z0-9-._~]*/)?[a-z0-9-~][a-z0-9-._~]*$")
DEFAULT_TARBALL_HOSTS = ("registry.npmjs.org", "registry.npmmirror.com", "registry.yarnpkg.com")
ENV_KEYS = (
    "PATH", "SYSTEMROOT", "PATHEXT", "USERPROFILE", "HOME", "APPDATA",
    "LOCALAPPDATA", "TEMP", "TMP", "GH_CONFIG_DIR", "COMSPEC",
)


def _minimal_env() -> dict:
    return {key: os.environ[key] for key in ENV_KEYS if key in os.environ}


TRANSIENT_ERRORS = (
    "eof", "connection reset", "timeout", "timed out", "tls", "502", "503", "connection refused",
)
AUTH_ERRORS = (
    "bad credentials", "authentication failed", "requires authentication",
    "http 401", "http 403", "resource not accessible",
)

MARKET_PROVIDERS = ("github", "gitcode", "dshmarket", "npm", "openvsx", "ranked", "local")
REMOTE_PROVIDERS = ("github", "gitcode", "dshmarket", "npm")
# Providers that are selectable directly and can be opted into ``ranked``
# through config, but stay out of the default ranked fan-out until an operator
# has verified them against the live endpoint.
OPTIONAL_PROVIDERS = ("openvsx",)
PROVIDER_NAMES = {
    "github": "GitHub",
    "gitcode": "GitCode/AtomGit",
    "dshmarket": "DSH Market",
    "npm": "npm",
    "openvsx": "Open VSX",
    "ranked": "聚合排序",
    "local": "本机插件",
}
DEFAULT_MARKET_CONFIG = {
    "gitcode": {
        "enabled": True,
        # GitCode's own search API requires a token; the AtomGit unified search
        # is the documented anonymous route for the same GitCode/AtomGit ecosystem.
        "search_url": "https://api.atomgit.com/api/v5/search",
        "repo_base": "https://atomgit.com",
        "timeout": 20,
        # Reading file contents through the Gitee-compatible v5 API stays opt-in
        # until it has been verified against the live endpoint.
        "fetch": False,
        "api_base": "https://api.atomgit.com/api/v5",
    },
    "dshmarket": {
        "enabled": True,
        "index_url": "https://cdn.jsdelivr.net/npm/dsh-plugin-catalog/index.json",
        "repo_base": "https://github.com",
        "timeout": 20,
        "cache_ttl": 21600,
    },
    "npm": {
        "enabled": True,
        "search_url": "https://registry.npmjs.org/-/v1/search",
        "timeout": 20,
        "fetch": True,
        "registry_url": "https://registry.npmjs.org",
        "tarball_hosts": list(DEFAULT_TARBALL_HOSTS),
    },
    "openvsx": {
        "enabled": True,
        # Anonymous public search API; results always link to a real
        # open-vsx.org extension page. Metadata only: nothing is fetched or
        # dissected from this market.
        "search_url": "https://open-vsx.org/api/-/search",
        "base_url": "https://open-vsx.org",
        "timeout": 20,
    },
    "ranked": {
        "enabled": True,
        "providers": list(REMOTE_PROVIDERS),
        "per_provider": 8,
        "max_workers": 4,
        # Wall-clock budget for the whole fan-out; one hanging provider must
        # never block the merged result.
        "provider_timeout": 45,
    },
}
_CACHE_SEQ = itertools.count()


class MarketError(RuntimeError):
    """A public, user-facing market adapter failure."""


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
        try:
            proc = subprocess.run(
                [gh_command, *args], capture_output=True, timeout=timeout, env=env, check=False,
            )
        except subprocess.TimeoutExpired:
            last_error = RuntimeError(f"gh timed out after {timeout}s")
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_error
        except OSError as exc:
            raise MarketError("gh unavailable: " + str(exc)[:300]) from exc
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8", "replace")
        detail = proc.stderr.decode("utf-8", "replace").strip()[:400]
        lower = detail.lower()
        if "rate limit" in lower or "too many requests" in lower:
            raise MarketError("GitHub rate limit reached; retry later or authenticate gh: " + detail)
        if proc.returncode in {401, 403} or any(token in lower for token in AUTH_ERRORS):
            raise MarketError(f"GitHub authentication/permission error ({proc.returncode}): " + detail)
        last_error = MarketError(f"gh exited {proc.returncode}: {detail}")
        if attempt < retries and any(token in lower for token in TRANSIENT_ERRORS):
            time.sleep(0.8 * (attempt + 1))
            continue
        raise last_error
    raise last_error if last_error else RuntimeError("gh failed")


def _string_list(value, limit: int = 8) -> list[str]:
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",")]
    if not isinstance(value, list):
        return []
    rows = []
    for item in value:
        text = str(item or "").strip().lower()
        if text and text not in rows:
            rows.append(text)
    return rows[:limit]


def _bounded_int(value, low: int, high: int, fallback: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return fallback


def _as_bool(value, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() not in {"false", "0", "no", "off", ""}
    if isinstance(value, (int, float)):
        return bool(value)
    return default


def _copy_market_config(value: dict | None = None) -> dict:
    result = json.loads(json.dumps(DEFAULT_MARKET_CONFIG))
    if not isinstance(value, dict):
        return result
    for provider, overrides in value.items():
        key = str(provider or "").strip().lower()
        if key not in result or not isinstance(overrides, dict):
            continue
        allowed = {
            "enabled", "search_url", "index_url", "repo_base", "timeout", "fetch",
            "api_base", "cache_ttl", "registry_url", "tarball_hosts", "providers",
            "per_provider", "max_workers", "base_url", "provider_timeout",
        }
        for field in allowed:
            if field not in overrides:
                continue
            item = overrides[field]
            if field in {"enabled", "fetch"}:
                result[key][field] = _as_bool(item)
            elif field == "max_workers":
                result[key][field] = _bounded_int(item, 1, 8, result[key].get(field, 4))
            elif field in {"timeout", "per_provider"}:
                result[key][field] = _bounded_int(item, 1, 60, result[key][field])
            elif field == "provider_timeout":
                result[key][field] = _bounded_int(item, 5, 180, result[key].get(field, 45))
            elif field == "cache_ttl":
                result[key][field] = _bounded_int(item, 0, 7 * 24 * 3600, result[key][field])
            elif field in {"tarball_hosts", "providers"}:
                rows = _string_list(item)
                if rows:
                    result[key][field] = rows
            elif isinstance(item, str) and item.strip():
                result[key][field] = item.strip()
    return result


def load_market_config(path: str = "") -> dict:
    """Load optional provider overrides without storing credentials.

    The file is operator-controlled plugin configuration. Unknown providers are
    ignored; URLs are validated by the adapter before use.
    """
    if not path:
        return _copy_market_config()
    config_path = Path(path).expanduser().resolve()
    try:
        stat = config_path.stat()
    except OSError as exc:
        raise MarketError("market config not found: " + str(config_path)) from exc
    if not config_path.is_file() or stat.st_size > 256 * 1024:
        raise MarketError("market config must be a JSON file smaller than 256 KiB")
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MarketError("market config is not valid JSON: " + str(exc)[:200]) from exc
    if not isinstance(data, dict):
        raise MarketError("market config must be a JSON object")
    # "market"/"markets" objects keep the config explicit and versionable.
    section = data.get("markets") if isinstance(data.get("markets"), dict) else data.get("market")
    return _copy_market_config(section if isinstance(section, dict) else data)


def _https_url(value: str, fallback: str) -> str:
    candidate = str(value or "").strip()
    if not candidate:
        return fallback
    parsed = urllib.parse.urlparse(candidate)
    if parsed.scheme != "https" or not parsed.netloc:
        return fallback
    return candidate


class JsonCache:
    """Small TTL cache for large public indexes, stored under the plugin data dir."""

    def __init__(self, root: str, ttl: int = 21600, max_bytes: int = MAX_JSON_BYTES):
        self.root = Path(root).expanduser()
        self.ttl = max(0, int(ttl))
        self.max_bytes = int(max_bytes)
        self._lock = threading.RLock()

    def _path(self, key: str) -> Path:
        name = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(key or "index")).strip("._") or "index"
        return self.root / (name[:80] + ".json")

    def load(self, key: str) -> tuple[object | None, float]:
        """Return ``(payload, age_seconds)``; ``(None, inf)`` when unavailable."""
        with self._lock:
            path = self._path(key)
            for attempt in range(3):
                try:
                    stat = path.stat()
                    if not path.is_file() or stat.st_size > self.max_bytes:
                        return None, float("inf")
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    return payload, max(0.0, time.time() - stat.st_mtime)
                except (json.JSONDecodeError, ValueError):
                    return None, float("inf")
                except OSError:
                    # A concurrent os.replace from another process can make a
                    # Windows reader hit a transient sharing violation.
                    if attempt == 2:
                        return None, float("inf")
                    time.sleep(0.02)
        return None, float("inf")

    def store(self, key: str, payload) -> None:
        with self._lock:
            path = self._path(key)
            temp = None
            try:
                text = json.dumps(payload, ensure_ascii=False)
                # Oversized indexes are skipped before writing rather than being
                # written and rejected on the next load.
                if len(text.encode("utf-8")) > self.max_bytes:
                    return
                path.parent.mkdir(parents=True, exist_ok=True)
                unique = "{}-{}-{}".format(os.getpid(), threading.get_ident(), next(_CACHE_SEQ))
                temp = path.with_name(path.name + ".tmp-" + unique)
                temp.write_text(text, encoding="utf-8")
                os.replace(temp, path)
            except (OSError, TypeError, ValueError):
                if temp is not None:
                    try:
                        temp.unlink()
                    except OSError:
                        pass
                # A cache miss must never fail the search itself.


def _https_endpoint(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or ""))
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise MarketError("market endpoint must be a plain HTTPS URL")
    return parsed.geturl()


def _http_get(url: str, timeout: int = 20, retries: int = 1, proxy: str = "",
              max_bytes: int = MAX_JSON_BYTES, accept: str = "application/json") -> tuple[bytes, str]:
    """GET a bounded HTTPS resource; returns ``(body, content-type)``.

    The optional proxy is applied to this request only and is never written to
    user or system settings. Redirects that leave HTTPS are rejected.
    """
    endpoint = _https_endpoint(url)
    request = urllib.request.Request(
        endpoint,
        headers={"Accept": accept, "User-Agent": "dsh-kb-viz/0.6"},
        method="GET",
    )
    opener = None
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}),
        )
    last_error: Exception | None = None
    for attempt in range(max(0, int(retries)) + 1):
        try:
            open_url = opener.open if opener is not None else urllib.request.urlopen
            with open_url(request, timeout=max(1, int(timeout))) as response:
                if urllib.parse.urlparse(str(response.geturl() or endpoint)).scheme != "https":
                    raise MarketError("market endpoint redirected outside HTTPS")
                content_type = str(response.headers.get("content-type") or "").lower()
                raw = response.read(int(max_bytes) + 1)
            if len(raw) > int(max_bytes):
                raise MarketError("market response exceeded {} bytes".format(int(max_bytes)))
            return raw, content_type
        except urllib.error.HTTPError as exc:
            if exc.code in {429}:
                detail = "rate limit reached"
            elif exc.code in {401, 403}:
                detail = "authentication or permission required"
            else:
                detail = f"HTTP {exc.code}"
            last_error = MarketError(detail)
            if exc.code in {429, 502, 503, 504} and attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_error from exc
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException) as exc:
            last_error = MarketError("market request failed: " + str(getattr(exc, "reason", exc))[:200])
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_error from exc
        except OSError as exc:
            raise MarketError("market request failed: " + str(exc)[:200]) from exc
    raise last_error if last_error else MarketError("market request failed")


def fetch_json(url: str, timeout: int = 20, retries: int = 1, proxy: str = "") -> dict | list:
    """Fetch a bounded public JSON document with small transient retries."""
    raw, content_type = _http_get(url, timeout=timeout, retries=retries, proxy=proxy)
    if content_type and "json" not in content_type and "text/plain" not in content_type:
        raise MarketError("market endpoint did not return JSON")
    try:
        return json.loads(raw.decode("utf-8-sig", "replace"))
    except json.JSONDecodeError as exc:
        raise MarketError("market endpoint returned invalid JSON") from exc


def fetch_bytes(url: str, timeout: int = 30, retries: int = 1, proxy: str = "",
                max_bytes: int = MAX_TARBALL_BYTES) -> bytes:
    """Fetch a bounded public binary resource (for example an npm tarball)."""
    raw, _content_type = _http_get(
        url, timeout=timeout, retries=retries, proxy=proxy, max_bytes=max_bytes,
        accept="application/octet-stream",
    )
    return raw


def _endpoint(base: str, params: dict) -> str:
    parsed = urllib.parse.urlparse(str(base or ""))
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise MarketError("market endpoint must be a plain HTTPS URL")
    query = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    query.extend((key, str(value)) for key, value in params.items())
    return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(query)))


def _payload_items(payload) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []
    for key in (
        "items", "results", "objects", "plugins", "packages", "repositories",
        "data", "content", "list",
    ):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = _payload_items(value)
            if nested:
                return nested
    mapping = [
        dict(item, name=item.get("name") or key)
        for key, item in payload.items()
        if isinstance(item, dict)
    ]
    return mapping


def _first_text(item: dict, *paths) -> str:
    for path in paths:
        value = item
        for key in path.split("."):
            value = value.get(key) if isinstance(value, dict) else None
        if isinstance(value, (str, int, float)) and str(value).strip():
            return str(value).strip()
    return ""


def _localized(value) -> str:
    """Flatten a plain string or a localised {zh, en} catalog field for search."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        parts = []
        for key in ("zh", "en"):
            text = value.get(key)
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
        if not parts:
            parts = [text.strip() for text in value.values() if isinstance(text, str) and text.strip()]
        return " ".join(parts)
    return ""


def _nonnegative_int(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


RISK_PENALTIES = {
    "archived": 4.0, "license-unclear": 2.0, "link-unclear": 3.0, "fork": 1.0,
}


def _popularity(item: dict) -> int:
    return _nonnegative_int(item.get("stars")) + _nonnegative_int(item.get("downloads"))


def rank_results(results: list[dict], query: str = "") -> list[dict]:
    """Deterministic local ranking over already-normalized market results.

    The score combines query relevance (name / keywords / description hits),
    log-scaled popularity, a small bonus for fetchable entries and a penalty
    for risk flags. Ties keep the original provider order.
    """
    words = [word.lower() for word in str(query or "").split() if word]
    scored = []
    for index, item in enumerate(results):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").lower()
        full_name = str(item.get("full_name") or "").lower()
        description = str(item.get("description") or "").lower()
        keywords = (str(item.get("keywords") or "") + " " + str(item.get("category") or "")).lower()
        relevance = 0.0
        for word in words:
            if word in name or word in full_name:
                relevance += 3
            if word in keywords:
                relevance += 2
            if word in description:
                relevance += 1
        popularity = (
            4.0 * math.log10(1 + _nonnegative_int(item.get("stars")))
            + 2.0 * math.log10(1 + _nonnegative_int(item.get("downloads")))
        )
        risks = sum(
            RISK_PENALTIES.get(str(risk), 0.5) for risk in (item.get("risks") or [])
        )
        total = round(
            10.0 * relevance + popularity + (1.5 if item.get("fetchable") else 0.0) - risks, 2,
        )
        row = dict(item)
        row["score"] = total
        row["relevance"] = relevance
        scored.append((-total, index, row))
    scored.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in scored]


class _ResultMerger:
    """Dedupe normalized market rows without collapsing distinct plugins.

    Identity is ``(GitHub repository, plugin name)`` for repository-backed
    rows, the public URL otherwise and ``(source, name)`` as a last resort.
    Two plugins that share one repository (a monorepo) therefore stay
    separate, while the same plugin seen in several markets merges.
    """

    MERGE_FIELDS = (
        "stars", "downloads", "description", "license", "keywords", "category",
        "version", "homepage", "updated_at",
    )

    def __init__(self) -> None:
        self.rows: list[dict] = []
        self._index: dict[tuple, int] = {}

    @staticmethod
    def _parts(row: dict) -> tuple[str, str, str]:
        repo = str(row.get("repo") or "").strip().lower() if row.get("fetch_provider") == "github" else ""
        # ``name`` is the plugin/package name; ``full_name`` of a catalog entry
        # is only its repository, which several plugins may share.
        name = str(row.get("name") or row.get("full_name") or "").strip().lower()
        url = str(row.get("html_url") or "").strip().lower().rstrip("/")
        return repo, name, url

    def _key(self, row: dict) -> tuple:
        repo, name, url = self._parts(row)
        if repo:
            return ("repo", repo, name)
        if url:
            return ("url", url)
        return ("name", str(row.get("source") or ""), name)

    def add(self, row, prefer_popular: bool = False) -> bool:
        """Add one row; returns True when it became a new entry."""
        if not isinstance(row, dict):
            return False
        key = self._key(row)
        position = self._index.get(key)
        if position is None:
            self._index[key] = len(self.rows)
            self.rows.append(dict(row))
            return True
        existing = self.rows[position]
        if prefer_popular and _popularity(row) > _popularity(existing):
            winner = dict(row)
            for field in self.MERGE_FIELDS:
                if not winner.get(field) and existing.get(field):
                    winner[field] = existing[field]
            also = (
                set(existing.get("also_in") or [])
                | set(winner.get("also_in") or [])
                | {str(existing.get("source") or "")}
            )
            winner["also_in"] = sorted(
                value for value in also if value and value != winner.get("source")
            )
            if not winner.get("fetchable") and existing.get("fetchable"):
                winner["fetchable"] = True
                winner["fetch_provider"] = existing.get("fetch_provider") or ""
                winner["repo"] = existing.get("repo") or winner.get("repo") or ""
            self.rows[position] = winner
            return False
        for field in self.MERGE_FIELDS:
            if not existing.get(field) and row.get(field):
                existing[field] = row[field]
        also = set(existing.get("also_in") or []) | {str(row.get("source") or "")}
        existing["also_in"] = sorted(
            value for value in also if value and value != existing.get("source")
        )
        if not existing.get("fetchable") and row.get("fetchable"):
            existing["fetchable"] = True
            existing["fetch_provider"] = row.get("fetch_provider") or ""
            existing["repo"] = row.get("repo") or existing.get("repo") or ""
        return False


def _github_repo_from_url(value: str) -> str:
    match = re.search(
        r"(?:github\.com[:/])([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:[#/?]|$)",
        str(value or ""),
        re.I,
    )
    if not match:
        return ""
    return match.group(1) + "/" + match.group(2)


def _repository_fields(item: dict, repo_base: str = "") -> tuple[str, str, str]:
    repo_value = item.get("repository")
    repo_url = ""
    repo_name = ""
    if isinstance(repo_value, dict):
        repo_url = _first_text(
            repo_value, "html_url", "url", "web_url", "repo_url",
        )
        repo_name = _first_text(repo_value, "full_name", "path_with_namespace", "name")
    else:
        repo_url = str(repo_value or "").strip()
    repo_url = repo_url or _first_text(
        item, "repository_url", "repo_url", "repo.url", "repo",
    )
    full_name = _first_text(
        item, "full_name", "path_with_namespace", "repo.full_name", "repository.full_name",
    ) or repo_name
    if repo_url and re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo_url):
        full_name = full_name or repo_url
        repo_url = (repo_base.rstrip("/") + "/" + repo_url) if repo_base else ""
    elif not repo_url and full_name and repo_base:
        repo_url = repo_base.rstrip("/") + "/" + full_name
    github_repo = _github_repo_from_url(repo_url)
    if github_repo:
        full_name = full_name or github_repo
        repo_url = "https://github.com/" + github_repo
    return repo_url, full_name, github_repo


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
    repo_link = ("https://github.com/" + full_name) if (full_name and REPO_RE.match(full_name)) else ""
    html_url = _https_url(item.get("html_url"), repo_link)
    if html_url and not _github_repo_from_url(html_url):
        html_url = repo_link
    if not html_url:
        risks.append("link-unclear")
    return {
        "source": "github",
        "provider": "github",
        "full_name": full_name,
        "name": name or full_name,
        "description": item.get("description") or "",
        "stars": _nonnegative_int(item.get("stargazers_count")),
        "language": item.get("language") or "",
        "license": license_spdx,
        "default_branch": item.get("default_branch") or "main",
        "updated_at": item.get("updated_at") or "",
        "html_url": html_url,
        "archived": bool(item.get("archived")),
        "fork": bool(item.get("fork")),
        "risks": risks,
        "fetchable": bool(full_name),
        "fetch_provider": "github" if full_name else "",
        "repo": full_name,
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
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise MarketError("GitHub search returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise MarketError("GitHub search returned an unexpected payload")
    items = [item for item in (data.get("items") or []) if isinstance(item, dict)]
    return [normalize_repo(item) for item in items[:limit]]


def _gitcode_host(value: str) -> bool:
    host = urllib.parse.urlparse(str(value or "")).netloc.lower()
    return any(
        host == domain or host.endswith("." + domain)
        for domain in ("gitcode.com", "atomgit.com")
    )


def _gitcode_public_link(item: dict, full_name: str, repo_base: str) -> str:
    """Return a user-facing GitCode/AtomGit page, never an API endpoint."""
    base = str(repo_base or "https://atomgit.com").rstrip("/")
    candidate = _first_text(item, "html_url", "web_url", "url")
    host = urllib.parse.urlparse(candidate).netloc.lower()
    if (
        candidate
        and not host.startswith("api.")
        and _gitcode_host(candidate)
        and _https_url(candidate, "")
    ):
        return candidate
    if full_name and REPO_RE.match(full_name) and _gitcode_host(base):
        return _https_url(base + "/" + full_name, "")
    return ""


def _normalize_gitcode(item: dict, limit: int, repo_base: str, fetchable: bool = False) -> dict:
    repo_url, full_name, _github_repo = _repository_fields(item, repo_base)
    if not full_name:
        full_name = _first_text(item, "id", "name")
    license_value = item.get("license")
    if isinstance(license_value, dict):
        license_name = _first_text(license_value, "spdx_id", "key", "name")
    else:
        license_name = str(license_value or "").strip()
    risks = []
    if not license_name:
        risks.append("license-unclear")
    if item.get("archived"):
        risks.append("archived")
    stars = item.get("stargazers_count", item.get("star_count", item.get("stars", 0)))
    stars = _nonnegative_int(stars)
    html_url = _gitcode_public_link(item, full_name, repo_base)
    if not html_url:
        risks.append("link-unclear")
    # A repository is only routed to the v5 content API when its public page
    # really lives on GitCode/AtomGit and the operator enabled that fetch path.
    repo = full_name if (full_name and REPO_RE.match(full_name) and _gitcode_host(html_url)) else ""
    can_fetch = bool(repo and fetchable)
    return {
        "source": "gitcode",
        "provider": "gitcode",
        "full_name": full_name,
        "name": _first_text(item, "name") or full_name,
        "description": _first_text(item, "description", "desc"),
        "stars": stars,
        "language": _first_text(item, "language", "main_language"),
        "license": license_name,
        "default_branch": _first_text(item, "default_branch", "default_branches") or "main",
        "updated_at": _first_text(
            item, "updated_at", "last_repository_updated_at", "last_activity_at",
        ),
        "html_url": html_url,
        "risks": risks,
        "fetchable": can_fetch,
        "fetch_provider": "gitcode" if can_fetch else "",
        "repo": repo,
    }


def search_gitcode(query: str, limit: int = 10, fetcher=fetch_json,
                   config: dict | None = None) -> list[dict]:
    text = str(query or "").strip()
    if not text:
        raise ValueError("query is required")
    cfg = _copy_market_config({"gitcode": config or {}})["gitcode"]
    if cfg.get("enabled") is False:
        raise MarketError("gitcode provider is disabled")
    limit = max(1, min(int(limit), 25))
    search_url = str(cfg.get("search_url") or "")
    host = urllib.parse.urlparse(search_url).netloc.lower()
    if "atomgit" in host:
        # AtomGit unified search: anonymous, unified pagination, type=repo.
        params = {"type": "repo", "q": text, "s": "star", "o": "desc", "p": 1, "pp": limit}
    else:
        # GitCode v5 search requires a personal access token. It may be supplied
        # only through the process environment, never stored by the plugin.
        params = {
            "q": text, "page": 1, "per_page": limit, "sort": "stars_count", "order": "desc",
        }
        token = str(os.environ.get("DSH_KB_VIZ_GITCODE_TOKEN") or "").strip()
        if token:
            params["access_token"] = token
    url = _endpoint(search_url, params)
    data = fetcher(url, timeout=max(1, min(60, int(cfg.get("timeout") or 20))))
    results = [
        _normalize_gitcode(
            item, limit, str(cfg.get("repo_base") or "https://gitcode.com"),
            fetchable=bool(cfg.get("fetch")),
        )
        for item in _payload_items(data)
    ]
    return results[:limit]


def _normalize_catalog_item(item: dict, repo_base: str) -> dict:
    name = _first_text(item, "name", "package", "id", "slug", "plugin")
    title = _localized(item.get("title"))
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    sort_keys = metadata.get("sortKeys") if isinstance(metadata.get("sortKeys"), dict) else {}
    repo_url, full_name, github_repo = _repository_fields(item, repo_base)
    homepage = _localized(item.get("homepage")) or _first_text(
        item, "links.homepage", "html_url", "url",
    )
    # Never fabricate a repository URL from a catalog name; only a real,
    # validated repository/homepage may become the visible link.
    fallback = repo_url
    if github_repo:
        fallback = "https://github.com/" + github_repo
    risks = []
    license_value = item.get("license")
    license_name = (
        _first_text(license_value, "spdx_id", "name", "key")
        if isinstance(license_value, dict) else str(license_value or "").strip()
    )
    if not license_name:
        risks.append("license-unclear")
    keywords = item.get("keywords")
    if not isinstance(keywords, list):
        keywords = metadata.get("keywords") if isinstance(metadata.get("keywords"), list) else []
    tag_text = ", ".join(str(value) for value in keywords if str(value).strip())
    category = _first_text(metadata, "category") or _first_text(item, "category")
    description = _localized(item.get("description")) or _first_text(item, "summary")
    stars = _nonnegative_int(
        sort_keys.get("github_stars", item.get("stargazers_count", item.get("stars", 0)))
    )
    downloads = _nonnegative_int(sort_keys.get("downloads_30d", item.get("downloads", 0)))
    version = _first_text(item, "version")
    versions = item.get("versions") if isinstance(item.get("versions"), list) else []
    if not version and versions and isinstance(versions[0], dict):
        version = _first_text(versions[0], "version")
    link = homepage if homepage else repo_url
    if github_repo:
        link = "https://github.com/" + github_repo
    return {
        "source": "dshmarket",
        "provider": "dshmarket",
        "full_name": full_name or name,
        "name": name or full_name,
        "title": title,
        "description": description,
        "stars": stars,
        "downloads": downloads,
        "language": _first_text(item, "language") or "JavaScript",
        "license": license_name,
        "version": version,
        "keywords": tag_text,
        "category": category,
        "homepage": _https_url(homepage, ""),
        "updated_at": _first_text(item, "updated_at", "modified", "publishTimestamp"),
        "html_url": _https_url(link, fallback),
        "risks": risks,
        "fetchable": bool(github_repo),
        "fetch_provider": "github" if github_repo else "",
        "repo": github_repo,
    }


def search_dshmarket(query: str, limit: int = 10, fetcher=fetch_json,
                     config: dict | None = None, cache: JsonCache | None = None,
                     meta: dict | None = None) -> list[dict]:
    text = str(query or "").strip()
    cfg = _copy_market_config({"dshmarket": config or {}})["dshmarket"]
    if cfg.get("enabled") is False:
        raise MarketError("dshmarket provider is disabled")
    limit = max(1, min(int(limit), 25))
    index_url = str(cfg.get("index_url") or "").strip()
    ttl = cache.ttl if cache is not None else int(cfg.get("cache_ttl") or 0)
    use_cache = cache is not None and ttl > 0
    data = None
    note = "miss"
    if use_cache:
        cached, age = cache.load("dshmarket-index")
        if cached is not None and age <= ttl:
            data, note = cached, "hit"
    if data is None:
        try:
            data = fetcher(index_url, timeout=max(1, min(60, int(cfg.get("timeout") or 20))))
        except MarketError:
            if not use_cache:
                raise
            cached, _age = cache.load("dshmarket-index")
            if cached is None:
                raise
            # A stale index still answers the query when the CDN is unreachable.
            data, note = cached, "stale"
        else:
            if use_cache:
                cache.store("dshmarket-index", data)
    if isinstance(meta, dict):
        meta["cache"] = note
    words = [word.lower() for word in text.split() if word]
    merger = _ResultMerger()
    for item in _payload_items(data):
        normalized = _normalize_catalog_item(item, str(cfg.get("repo_base") or "https://github.com"))
        haystack = " ".join([
            normalized.get("full_name", ""), normalized.get("name", ""), normalized.get("title", ""),
            normalized.get("description", ""), normalized.get("keywords", ""),
            normalized.get("category", ""),
        ]).lower()
        if words and not all(word in haystack for word in words):
            continue
        if not normalized.get("html_url"):
            normalized["risks"].append("link-unclear")
        merger.add(normalized, prefer_popular=True)
    return rank_results(merger.rows, text)[:limit]


def _normalize_npm(item: dict, fetch_enabled: bool = True) -> dict:
    package = item.get("package") if isinstance(item.get("package"), dict) else item
    name = _first_text(package, "name")
    links = package.get("links") if isinstance(package.get("links"), dict) else {}
    repository = _first_text(links, "repository", "repository.url") or _first_text(
        package, "repository.url", "repository", "repo",
    )
    github_repo = _github_repo_from_url(repository)
    npm_url = _first_text(links, "npm") or (("https://www.npmjs.com/package/" + name) if name else "")
    html_url = npm_url or repository
    license_value = package.get("license")
    license_name = (
        _first_text(license_value, "type") if isinstance(license_value, dict) else str(license_value or "")
    )
    score = item.get("score") if isinstance(item.get("score"), dict) else {}
    try:
        stars = int(item.get("stars") or 0)
    except (TypeError, ValueError):
        stars = 0
    # Without a GitHub mirror the registry tarball is the canonical, read-only
    # source; only well-formed package names may take that route.
    tarball_ok = bool(fetch_enabled and name and len(name) <= 214 and NPM_NAME_RE.match(name))
    fetch_provider = "github" if github_repo else ("npm" if tarball_ok else "")
    return {
        "source": "npm",
        "provider": "npm",
        "full_name": name,
        "name": name,
        "description": _first_text(package, "description") or _first_text(item, "description"),
        "stars": stars,
        "language": "JavaScript",
        "license": license_name,
        "version": _first_text(package, "version"),
        "updated_at": _first_text(item, "updated", "package.date"),
        "html_url": _https_url(html_url, ("https://www.npmjs.com/package/" + name) if name else ""),
        "risks": [] if license_name else ["license-unclear"],
        "score": score.get("final") if isinstance(score, dict) else None,
        "fetchable": bool(fetch_provider),
        "fetch_provider": fetch_provider,
        "repo": github_repo or (name if tarball_ok else ""),
    }


def _normalize_openvsx(item: dict, base_url: str = "https://open-vsx.org") -> dict:
    """Normalize one Open VSX extension row into the shared market shape.

    The canonical extension page always exists for a namespace/name pair, so
    every row keeps a clickable https link. This market is metadata only:
    nothing is fetched, downloaded or dissected from it.
    """
    item = item if isinstance(item, dict) else {}
    namespace = _first_text(item, "namespace")
    name = _first_text(item, "name")
    full_name = (namespace + "/" + name).strip("/")
    base = str(base_url or "https://open-vsx.org").rstrip("/") or "https://open-vsx.org"
    page = (base + "/extension/" + full_name) if full_name else ""
    homepage = _https_url(_first_text(item, "homepage", "url", "website"), "")
    repository = _first_text(item, "repository", "source", "bugs.url")
    github_repo = _github_repo_from_url(repository)
    license_value = item.get("license")
    license_name = (
        _first_text(license_value, "spdx_id", "name", "key")
        if isinstance(license_value, dict) else str(license_value or "").strip()
    )
    risks = []
    if not license_name:
        risks.append("license-unclear")
    if item.get("verified") is False:
        risks.append("publisher-unverified")
    files = item.get("files") if isinstance(item.get("files"), dict) else {}
    page_url = _https_url(page, "")
    if not page_url:
        risks.append("link-unclear")
    return {
        "source": "openvsx",
        "provider": "openvsx",
        "full_name": full_name,
        "name": _first_text(item, "displayName", "name") or full_name,
        "description": _first_text(item, "description", "shortDescription"),
        "stars": 0,
        "downloads": _nonnegative_int(item.get("downloadCount", item.get("downloads", 0))),
        "language": "TypeScript",
        "license": license_name,
        "version": _first_text(item, "version"),
        "keywords": ", ".join(
            str(value) for value in (item.get("categories") or []) if str(value).strip()
        )[:200],
        "category": _first_text(item, "category"),
        "homepage": homepage,
        "updated_at": _first_text(item, "timestamp", "lastUpdated"),
        "html_url": page_url,
        "risks": risks,
        "fetchable": False,
        "fetch_provider": "",
        "repo": github_repo,
    }


def search_openvsx(query: str, limit: int = 10, fetcher=fetch_json,
                   config: dict | None = None) -> list[dict]:
    """Anonymous Open VSX extension search (metadata only, no downloads)."""
    text = str(query or "").strip()
    if not text:
        raise ValueError("query is required")
    cfg = _copy_market_config({"openvsx": config or {}})["openvsx"]
    if cfg.get("enabled") is False:
        raise MarketError("openvsx provider is disabled")
    limit = max(1, min(int(limit), 25))
    url = _endpoint(
        cfg.get("search_url"), {"query": text, "size": limit, "sortBy": "relevance"},
    )
    data = fetcher(url, timeout=max(1, min(60, int(cfg.get("timeout") or 20))))
    rows = []
    if isinstance(data, dict) and isinstance(data.get("extensions"), list):
        rows = [item for item in data["extensions"] if isinstance(item, dict)]
    else:
        rows = _payload_items(data)
    base = str(cfg.get("base_url") or "https://open-vsx.org")
    return [_normalize_openvsx(item, base) for item in rows[:limit]]


def search_npm(query: str, limit: int = 10, fetcher=fetch_json,
               config: dict | None = None) -> list[dict]:
    text = str(query or "").strip()
    if not text:
        raise ValueError("query is required")
    cfg = _copy_market_config({"npm": config or {}})["npm"]
    if cfg.get("enabled") is False:
        raise MarketError("npm provider is disabled")
    limit = max(1, min(int(limit), 25))
    url = _endpoint(cfg.get("search_url"), {"text": text, "size": limit})
    data = fetcher(url, timeout=max(1, min(60, int(cfg.get("timeout") or 20))))
    return [_normalize_npm(item, bool(cfg.get("fetch", True))) for item in _payload_items(data)[:limit]]


class MarketRegistry:
    """Provider registry with injectable transports for offline tests."""

    def __init__(self, config_path: str = "", gh_command: str = "gh", runner=run_gh,
                 fetcher=fetch_json, cache_dir: str = "", downloader=fetch_bytes,
                 proxy: str = "", content_runner=None):
        self.config = load_market_config(config_path)
        self.gh_command = gh_command
        self.runner = runner
        self.content_runner = content_runner
        self.proxy = str(proxy or "")
        self.fetcher = (
            (lambda url, timeout=20: fetcher(url, timeout=timeout, proxy=self.proxy))
            if self.proxy else fetcher
        )
        self.downloader = (
            (lambda url, timeout=30, max_bytes=MAX_TARBALL_BYTES: downloader(
                url, timeout=timeout, max_bytes=max_bytes, proxy=self.proxy,
            ))
            if self.proxy else downloader
        )
        self.cache_dir = str(cache_dir or "")
        self.last_meta: dict = {}

    def providers(self) -> list[dict]:
        rows = []
        for provider in ("github", "gitcode", "dshmarket", "npm", "openvsx", "ranked"):
            cfg = self.config.get(provider, {})
            rows.append({
                "id": provider,
                "name": PROVIDER_NAMES[provider],
                "enabled": cfg.get("enabled", True) is not False,
                "remote": True,
            })
        rows.append({"id": "local", "name": PROVIDER_NAMES["local"], "enabled": True, "remote": False})
        return rows

    def _enabled(self, provider: str) -> bool:
        return self.config.get(provider, {}).get("enabled", True) is not False

    def _cache(self, provider: str) -> JsonCache | None:
        ttl = int(self.config.get(provider, {}).get("cache_ttl") or 0)
        if not self.cache_dir or ttl <= 0:
            return None
        return JsonCache(str(Path(self.cache_dir) / "markets"), ttl=ttl)

    def _search_direct(self, name: str, query: str, limit: int,
                       plugins_root: str) -> tuple[list[dict], dict]:
        """Run one provider and return ``(rows, meta)`` without shared state."""
        meta: dict = {}
        if name == "github":
            rows = search_github(query, self.gh_command, limit, runner=self.runner)
        elif name == "local":
            rows = search_local(plugins_root, query, limit)
        elif name == "gitcode":
            rows = search_gitcode(query, limit, fetcher=self.fetcher, config=self.config["gitcode"])
        elif name == "dshmarket":
            rows = search_dshmarket(
                query, limit, fetcher=self.fetcher, config=self.config["dshmarket"],
                cache=self._cache("dshmarket"), meta=meta,
            )
        elif name == "npm":
            rows = search_npm(query, limit, fetcher=self.fetcher, config=self.config["npm"])
        elif name == "openvsx":
            rows = search_openvsx(
                query, limit, fetcher=self.fetcher, config=self.config["openvsx"],
            )
        else:
            raise MarketError("unknown market provider: " + name)
        return rows, meta

    def search(self, provider: str, query: str, limit: int = 10,
               plugins_root: str = "") -> list[dict]:
        name = str(provider or "github").strip().lower()
        self.last_meta = {}
        if name == "ranked":
            return self.search_ranked(query, limit, plugins_root)
        rows, meta = self._search_direct(name, query, limit, plugins_root)
        self.last_meta = meta
        return rows

    def search_ranked(self, query: str, limit: int = 10, plugins_root: str = "") -> list[dict]:
        """Fan out over the enabled remote providers, merge, dedupe and rank.

        Providers run in a small bounded thread pool, but rows are merged in
        the configured provider order so the result is deterministic. One
        failing provider never hides the others; its error is reported in
        ``last_meta`` so the UI and ledger can show it.
        """
        text = str(query or "").strip()
        if not text:
            raise ValueError("query is required")
        cfg = self.config.get("ranked", {})
        if cfg.get("enabled") is False:
            raise MarketError("ranked provider is disabled")
        limit = max(1, min(int(limit), 25))
        allowed = set(REMOTE_PROVIDERS) | set(OPTIONAL_PROVIDERS)
        names = [
            provider for provider in cfg.get("providers", REMOTE_PROVIDERS)
            if provider in allowed and self._enabled(provider)
        ]
        deadline = _bounded_int(cfg.get("provider_timeout"), 5, 180, 45)
        per_provider = max(1, min(int(cfg.get("per_provider") or 8), 25))
        workers = _bounded_int(cfg.get("max_workers"), 1, 8, 4)
        merger = _ResultMerger()
        errors = []
        provider_meta: dict[str, dict] = {}
        results_by_provider: dict[str, list[dict]] = {}
        if names:
            if workers <= 1 or len(names) == 1:
                outcomes = []
                for provider in names:
                    try:
                        outcomes.append((provider, self._search_direct(
                            provider, text, per_provider, plugins_root,
                        ), None))
                    except Exception as exc:  # isolated: keep the other providers' results
                        outcomes.append((provider, None, exc))
            else:
                outcomes = []
                pool = ThreadPoolExecutor(max_workers=min(workers, len(names)))
                try:
                    futures = {
                        provider: pool.submit(
                            self._search_direct, provider, text, per_provider, plugins_root,
                        )
                        for provider in names
                    }
                    # A provider that never answers must not hold the merged
                    # result hostage: wait once for the whole fan-out and
                    # report unfinished providers as errors.
                    _done, pending = wait(list(futures.values()), timeout=deadline)
                    for provider in names:
                        future = futures[provider]
                        if future in pending:
                            future.cancel()
                            outcomes.append((
                                provider, None,
                                MarketError(
                                    "provider timed out after {}s".format(deadline)
                                ),
                            ))
                            continue
                        try:
                            outcomes.append((provider, future.result(), None))
                        except Exception as exc:
                            outcomes.append((provider, None, exc))
                finally:
                    pool.shutdown(wait=False, cancel_futures=True)
            for provider, outcome, error in outcomes:
                if error is not None:
                    errors.append({"provider": provider, "error": str(error)[:300]})
                    continue
                rows, meta = outcome
                if meta:
                    provider_meta[provider] = dict(meta)
                results_by_provider[provider] = rows
        # Merge in configured provider order so ties and field precedence do
        # not depend on which network call finished first.
        for provider in names:
            for row in results_by_provider.get(provider, []):
                merger.add(row)
        merged = merger.rows
        self.last_meta = {
            "providers": names, "errors": errors, "merged": len(merged),
            "provider_meta": provider_meta, "max_workers": workers,
            "provider_timeout": deadline,
        }
        if not merged:
            if errors:
                detail = "; ".join("{}: {}".format(row["provider"], row["error"]) for row in errors)
                raise MarketError("all ranked providers failed: " + detail)
            if not names:
                raise MarketError("no enabled remote providers")
            raise MarketError("ranked search returned no results")
        return rank_results(merged, text)[:limit]

    def fetch(self, full_name: str, cache_root: str, provider: str = "github") -> dict:
        """Materialize a read-only text cache for one market entry."""
        name = str(provider or "github").strip().lower()
        if name == "github":
            return fetch_repo(
                self.gh_command, full_name, cache_root, runner=self.runner,
                content_runner=self.content_runner,
            )
        if name == "gitcode":
            cfg = self.config["gitcode"]
            if cfg.get("fetch") is not True:
                raise MarketError("gitcode fetch is disabled; enable markets.gitcode.fetch first")
            return fetch_repo_v5(
                full_name, cache_root, api_base=str(cfg.get("api_base") or ""),
                fetcher=self.fetcher, repo_base=str(cfg.get("repo_base") or "https://atomgit.com"),
            )
        if name == "npm":
            cfg = self.config["npm"]
            if cfg.get("fetch") is not True:
                raise MarketError("npm fetch is disabled; enable markets.npm.fetch first")
            return fetch_npm_package(
                full_name, cache_root, registry_url=str(cfg.get("registry_url") or ""),
                fetcher=self.fetcher, downloader=self.downloader,
                tarball_hosts=cfg.get("tarball_hosts") or (),
            )
        raise MarketError("unknown fetch provider: " + name)


def _local_plugin_dirs(root: Path) -> list[Path]:
    rows: list[Path] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith(".") or child.name in SKIP_DIRS:
            continue
        if child.name.startswith("@"):
            for scoped in sorted(child.iterdir()):
                if scoped.is_dir() and not scoped.name.startswith("."):
                    rows.append(scoped)
            continue
        rows.append(child)
    return rows


def search_local(plugins_root: str, query: str = "", limit: int = 10) -> list[dict]:
    root = Path(plugins_root).expanduser()
    if not root.is_dir():
        raise ValueError("plugins root not found")
    words = [word.lower() for word in str(query or "").split() if word]
    limit = max(1, min(int(limit), 50))
    results: list[dict] = []
    for child in _local_plugin_dirs(root):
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
        keywords = pkg.get("keywords")
        keyword_text = " ".join(str(value) for value in keywords) if isinstance(keywords, list) else ""
        haystack = (name + " " + description + " " + keyword_text).lower()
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
            "provider": "local",
            "full_name": name,
            "name": name,
            "description": description,
            "version": str(pkg.get("version") or ""),
            "license": license_name,
            "keywords": keyword_text,
            "path": str(child),
            "html_url": "",
            "risks": risks,
            "fetchable": True,
            "fetch_provider": "local",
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


def _select_files(entries) -> tuple[list[str], bool]:
    """Pick up to ``MAX_FETCH_FILES`` small text files, manifests first."""
    candidates = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "blob":
            continue
        path = str(entry.get("path") or "")
        parts = _safe_rel_parts(path)
        if not parts:
            continue
        if Path(path).suffix.lower() not in TEXT_EXTENSIONS:
            continue
        if _nonnegative_int(entry.get("size")) > MAX_FETCH_BYTES:
            continue
        priority = 1
        if parts[-1] in MANIFEST_FILES:
            priority = 0
        elif parts[0] in {"src", "lib"}:
            priority = 0
        candidates.append((priority, len(parts), path))
    candidates.sort()
    return [row[2] for row in candidates[:MAX_FETCH_FILES]], len(candidates) > MAX_FETCH_FILES


def _write_cache_file(dest_root: Path, path: str, text: str) -> bool:
    parts = _safe_rel_parts(path)
    if not parts:
        return False
    dest = dest_root.joinpath(*parts)
    try:
        resolved_root = dest_root.resolve()
        resolved = dest.resolve()
    except OSError:
        return False
    if resolved_root != resolved and resolved_root not in resolved.parents:
        return False
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8", errors="replace")
    except OSError:
        # Unwritable names (reserved device names, long paths) skip one file
        # instead of failing the whole fetch.
        return False
    return True


def _repo_cache_dir(cache_root: str, full_name: str) -> Path:
    """Collision-free, filesystem-safe cache directory for ``owner/name``."""
    owner, repo = full_name.split("/", 1)
    digest = hashlib.sha256(full_name.encode("utf-8")).hexdigest()[:10]
    return Path(cache_root).expanduser() / "{}__{}-{}".format(owner[:60], repo[:120], digest)


def _write_source(dest_root: Path, info: dict) -> None:
    (dest_root / "_source.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8",
    )


def _parse_json(raw: str, label: str):
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise MarketError(label + " returned invalid JSON") from exc


def _collect(paths: list[str], fetch_one, budget: float, max_workers: int):
    """Run bounded, optionally parallel fetches.

    Returns ``(texts, failed, skipped)``. Nothing is waited on past ``budget``;
    unfinished work is cancelled and reported, so a slow provider can never
    hang the whole devour action.
    """
    deadline = time.monotonic() + max(1.0, float(budget))
    texts: dict[str, str] = {}
    failed: list[dict] = []
    skipped: list[dict] = []
    if max_workers <= 1 or len(paths) <= 1:
        for path in paths:
            if time.monotonic() >= deadline:
                skipped.append({"path": path, "reason": "budget-exceeded"})
                continue
            try:
                texts[path] = fetch_one(path)
            except Exception as exc:  # keep going; report the skipped file
                failed.append({"path": path, "error": str(exc)[:200]})
        return texts, failed, skipped
    pool = ThreadPoolExecutor(max_workers=max_workers)
    try:
        futures = {}
        for path in paths:
            if time.monotonic() >= deadline:
                skipped.append({"path": path, "reason": "budget-exceeded"})
                continue
            futures[path] = pool.submit(fetch_one, path)
        remaining = max(0.0, deadline - time.monotonic())
        done, _pending = wait(list(futures.values()), timeout=remaining)
        done_ids = {id(item) for item in done}
        for path in paths:
            future = futures.get(path)
            if future is None:
                continue
            if id(future) not in done_ids:
                future.cancel()
                skipped.append({"path": path, "reason": "budget-exceeded"})
                continue
            try:
                texts[path] = future.result()
            except Exception as exc:
                failed.append({"path": path, "error": str(exc)[:200]})
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return texts, failed, skipped


def _store_texts(dest_root: Path, selected: list[str], texts: dict[str, str],
                 failed: list[dict], skipped: list[dict]) -> list[str]:
    written = []
    for path in selected:
        if path not in texts:
            continue
        if _write_cache_file(dest_root, path, texts[path]):
            written.append(path)
        else:
            skipped.append({"path": path, "reason": "unsafe-path"})
    return written


def fetch_repo(gh_command: str, full_name: str, cache_root: str, runner=run_gh,
               content_runner=None, budget: float = 120.0, max_workers: int = 4) -> dict:
    """Materialize selected text files of a public repo into an isolated cache."""
    name = str(full_name or "").strip()
    if not REPO_RE.match(name):
        raise ValueError("repo must be owner/name")
    meta = _parse_json(runner(gh_command, ["api", "repos/" + name]), "GitHub repository metadata")
    if not isinstance(meta, dict):
        raise MarketError("GitHub repository metadata is not an object")
    branch = str(meta.get("default_branch") or "main")
    tree = _parse_json(runner(gh_command, [
        "api",
        "repos/{}/git/trees/{}?recursive=1".format(name, urllib.parse.quote(branch, safe="")),
    ]), "GitHub repository tree")
    entries = tree.get("tree") if isinstance(tree, dict) else None
    if not isinstance(entries, list):
        raise MarketError("GitHub repository tree is not a list")
    selected, truncated = _select_files(entries)

    dest_root = _repo_cache_dir(cache_root, name)
    dest_root.mkdir(parents=True, exist_ok=True)
    content = content_runner or runner

    def fetch_one(path: str) -> str:
        endpoint = "repos/{}/contents/{}?ref={}".format(
            name, urllib.parse.quote(path, safe="/"), urllib.parse.quote(branch, safe=""),
        )
        return content(gh_command, ["api", "-H", "Accept: application/vnd.github.raw", endpoint])

    texts, failed, skipped = _collect(selected, fetch_one, budget, max_workers)
    written = _store_texts(dest_root, selected, texts, failed, skipped)
    _write_source(dest_root, {
        "source": "github",
        "full_name": name,
        "html_url": _https_url(meta.get("html_url"), "https://github.com/" + name),
        "license": ((meta.get("license") or {}).get("spdx_id") or ""),
        "default_branch": branch,
        "file_count": len(written),
    })
    return {
        "root": str(dest_root),
        "files": written,
        "failed": failed,
        "skipped": skipped,
        "truncated": truncated,
        "repo": name,
        "branch": branch,
        "provider": "github",
    }


def _v5_text(payload) -> str:
    """Decode one Gitee-compatible v5 ``contents`` response into text."""
    if isinstance(payload, list):
        raise ValueError("path is a directory")
    if not isinstance(payload, dict):
        raise ValueError("unexpected content payload")
    if str(payload.get("type") or "file").lower() != "file":
        raise ValueError("path is not a regular file")
    content = payload.get("content")
    if not isinstance(content, str):
        raise ValueError("content payload has no text")
    encoding = str(payload.get("encoding") or "").lower()
    if encoding == "base64":
        try:
            return base64.b64decode(content, validate=False).decode("utf-8", "replace")
        except ValueError as exc:
            raise ValueError("content is not valid base64") from exc
    if not content:
        # ``encoding: none`` means the API only exposes a download URL; the
        # plugin never follows it, so the file is reported as not readable.
        raise ValueError("content is not inline")
    return content


def fetch_repo_v5(full_name: str, cache_root: str,
                  api_base: str = "https://api.atomgit.com/api/v5", fetcher=fetch_json,
                  source: str = "gitcode", repo_base: str = "https://atomgit.com",
                  timeout: int = 20, budget: float = 120.0, max_workers: int = 4) -> dict:
    """Read-only text cache through a Gitee-compatible v5 API (GitCode/AtomGit).

    Only small text files are materialized; nothing is executed. The shape is
    handled defensively because the endpoint cannot be probed offline.
    """
    name = str(full_name or "").strip()
    if not REPO_RE.match(name):
        raise ValueError("repo must be owner/name")
    base = str(api_base or "").rstrip("/")
    if not base:
        raise MarketError("v5 api base is required")
    auth_params: dict[str, str] = {}
    if "atomgit" not in urllib.parse.urlparse(base).netloc.lower():
        token = str(os.environ.get("DSH_KB_VIZ_GITCODE_TOKEN") or "").strip()
        if token:
            auth_params["access_token"] = token
    meta = fetcher(_endpoint(base + "/repos/" + name, auth_params), timeout=timeout)
    if not isinstance(meta, dict):
        raise MarketError("repository metadata is not an object")
    branch = str(meta.get("default_branch") or "main")

    def tree_url(ref: str) -> str:
        params = dict(auth_params, recursive=1)
        return _endpoint(
            base + "/repos/" + name + "/git/trees/" + urllib.parse.quote(ref, safe=""),
            params,
        )

    try:
        tree = fetcher(tree_url(branch), timeout=timeout)
    except MarketError:
        sha = ""
        try:
            info = fetcher(_endpoint(
                base + "/repos/" + name + "/branches/" + urllib.parse.quote(branch, safe=""), auth_params,
            ), timeout=timeout)
            commit = info.get("commit") if isinstance(info, dict) else None
            sha = str(commit.get("sha") or "") if isinstance(commit, dict) else ""
        except MarketError:
            sha = ""
        if not sha or sha == branch:
            raise
        tree = fetcher(tree_url(sha), timeout=timeout)
    entries = tree.get("tree") if isinstance(tree, dict) else tree
    if not isinstance(entries, list):
        raise MarketError("repository tree is not a list")
    selected, truncated = _select_files(entries)

    dest_root = _repo_cache_dir(cache_root, name)
    dest_root.mkdir(parents=True, exist_ok=True)

    def fetch_one(path: str) -> str:
        params = dict(auth_params, ref=branch)
        url = _endpoint(
            base + "/repos/" + name + "/contents/" + urllib.parse.quote(path, safe="/"),
            params,
        )
        return _v5_text(fetcher(url, timeout=timeout))

    texts, failed, skipped = _collect(selected, fetch_one, budget, max_workers)
    written = _store_texts(dest_root, selected, texts, failed, skipped)
    license_value = meta.get("license")
    if isinstance(license_value, dict):
        license_name = _first_text(license_value, "spdx_id", "key", "name")
    else:
        license_name = str(license_value or "").strip()
    _write_source(dest_root, {
        "source": source,
        "full_name": name,
        "html_url": _https_url(meta.get("html_url"), repo_base.rstrip("/") + "/" + name),
        "license": license_name,
        "default_branch": branch,
        "file_count": len(written),
        "api_base": base,
    })
    return {
        "root": str(dest_root),
        "files": written,
        "failed": failed,
        "skipped": skipped,
        "truncated": truncated,
        "repo": name,
        "branch": branch,
        "provider": source,
    }


def _cache_dir_name(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "__", str(value or "").lstrip("@")).strip("._")
    digest = hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()[:10]
    return (text[:120] or "package") + "-" + digest


def _tar_prefix(names: list[str]) -> str:
    """Return the shared top-level directory of an npm tarball (``package/``)."""
    prefixes = {name.split("/", 1)[0] for name in names if "/" in name}
    if len(prefixes) != 1:
        return ""
    prefix = next(iter(prefixes)) + "/"
    if not all(name.startswith(prefix) for name in names):
        return ""
    head = prefix[:-1]
    return "" if head in SKIP_DIRS or head.startswith(".") else prefix


def fetch_npm_package(name: str, cache_root: str, registry_url: str = "https://registry.npmjs.org",
                      fetcher=fetch_json, downloader=fetch_bytes, tarball_hosts=(),
                      timeout: int = 20, budget: float = 120.0) -> dict:
    """Read-only text cache of one npm package, straight from its tarball.

    The tarball URL must be HTTPS on the configured registry host (or an
    explicit allow-list); ``dist.shasum`` / ``dist.integrity`` are verified
    before anything is read, only text members are copied and nothing is run.
    """
    package = str(name or "").strip()
    if len(package) > 214 or not NPM_NAME_RE.match(package):
        raise ValueError("invalid npm package name")
    base = str(registry_url or "").rstrip("/")
    registry_host = urllib.parse.urlparse(base).netloc.lower()
    if not registry_host:
        raise MarketError("npm registry URL is required")
    meta = fetcher(
        _endpoint(base + "/" + urllib.parse.quote(package, safe=""), {}), timeout=timeout,
    )
    if not isinstance(meta, dict):
        raise MarketError("npm package metadata is not an object")
    version = str(meta.get("version") or "")
    if not version:
        # The registry's full package document omits a top-level version and
        # points at the latest release through dist-tags.
        tags = meta.get("dist-tags") if isinstance(meta.get("dist-tags"), dict) else {}
        version = str(tags.get("latest") or "")
        if not version:
            versions = meta.get("versions") if isinstance(meta.get("versions"), dict) else {}
            if versions:
                version = str(next(iter(versions)))
    dist = meta.get("dist") if isinstance(meta.get("dist"), dict) else {}
    if not dist:
        versions = meta.get("versions")
        candidate = versions.get(version) if isinstance(versions, dict) else None
        if isinstance(candidate, dict) and isinstance(candidate.get("dist"), dict):
            dist = candidate["dist"]
    tarball = str(dist.get("tarball") or "")
    parsed = urllib.parse.urlparse(tarball)
    allowed = {registry_host} | {str(host).strip().lower() for host in (tarball_hosts or ())}
    if (parsed.scheme != "https" or parsed.netloc.lower() not in allowed
            or parsed.username or parsed.password):
        raise MarketError("npm tarball host is not allowed: " + (parsed.netloc or tarball[:80]))
    raw = downloader(tarball, timeout=30, max_bytes=MAX_TARBALL_BYTES)
    if not isinstance(raw, (bytes, bytearray)):
        raise MarketError("npm tarball download returned no bytes")
    raw = bytes(raw)
    shasum = str(dist.get("shasum") or "").strip().lower()
    if shasum and hashlib.sha1(raw).hexdigest() != shasum:
        raise MarketError("npm tarball checksum mismatch")
    integrity = str(dist.get("integrity") or "").strip()
    if integrity.startswith("sha512-"):
        digest = base64.b64encode(hashlib.sha512(raw).digest()).decode("ascii")
        if digest != integrity[len("sha512-"):].strip():
            raise MarketError("npm tarball integrity mismatch")

    dest_root = Path(cache_root).expanduser() / _cache_dir_name(package)
    dest_root.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    failed: list[dict] = []
    skipped: list[dict] = []
    truncated = False
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
            deadline = time.monotonic() + max(1.0, float(budget))
            by_path: dict[str, tarfile.TarInfo] = {}
            seen_members = 0
            # Iterate instead of getmembers(): a crafted archive with a huge
            # number of headers must not be walked to the end.
            for member in archive:
                seen_members += 1
                if seen_members > MAX_TARBALL_MEMBERS or time.monotonic() >= deadline:
                    truncated = True
                    break
                if member.isfile():
                    by_path.setdefault(member.name, member)
            prefix = _tar_prefix(list(by_path))
            entries = []
            members: dict[str, tarfile.TarInfo] = {}
            for full_name, member in by_path.items():
                path = full_name[len(prefix):] if prefix and full_name.startswith(prefix) else full_name
                members.setdefault(path, member)
            for path, member in members.items():
                entries.append({"path": path, "type": "blob", "size": member.size})
            selected, selected_truncated = _select_files(entries)
            truncated = truncated or selected_truncated
            total = 0
            for path in selected:
                if time.monotonic() >= deadline:
                    skipped.append({"path": path, "reason": "budget-exceeded"})
                    continue
                member = members[path]
                if total + member.size > MAX_TARBALL_TEXT_BYTES:
                    skipped.append({"path": path, "reason": "text-budget-exceeded"})
                    continue
                handle = archive.extractfile(member)
                if handle is None:
                    failed.append({"path": path, "error": "member is not readable"})
                    continue
                data = handle.read(member.size + 1)
                if len(data) > member.size:
                    raise MarketError("npm tarball member size mismatch")
                total += len(data)
                if _write_cache_file(dest_root, path, data.decode("utf-8", "replace")):
                    written.append(path)
                else:
                    skipped.append({"path": path, "reason": "unsafe-path"})
    except (tarfile.TarError, EOFError, zlib.error) as exc:
        raise MarketError("npm tarball is not a readable gzip archive") from exc

    license_value = meta.get("license")
    if isinstance(license_value, dict):
        license_name = _first_text(license_value, "spdx_id", "type", "name")
    else:
        license_name = str(license_value or "").strip()
    _write_source(dest_root, {
        "source": "npm",
        "full_name": package,
        "html_url": _https_url(meta.get("homepage"), "https://www.npmjs.com/package/" + package),
        "license": license_name,
        "default_branch": "",
        "file_count": len(written),
        "version": version,
        "tarball": tarball,
        "integrity": integrity or shasum,
    })
    return {
        "root": str(dest_root),
        "files": written,
        "failed": failed,
        "skipped": skipped,
        "truncated": truncated,
        "repo": package,
        "branch": "",
        "provider": "npm",
    }
