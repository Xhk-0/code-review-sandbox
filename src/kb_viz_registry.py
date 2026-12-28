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
import urllib.error
import urllib.parse
import urllib.request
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

MARKET_PROVIDERS = ("github", "gitcode", "dshmarket", "npm", "local")
DEFAULT_MARKET_CONFIG = {
    "gitcode": {
        "enabled": True,
        # GitCode's own search API requires a token; the AtomGit unified search
        # is the documented anonymous route for the same GitCode/AtomGit ecosystem.
        "search_url": "https://api.atomgit.com/api/v5/search",
        "repo_base": "https://atomgit.com",
        "timeout": 20,
    },
    "dshmarket": {
        "enabled": True,
        "index_url": "https://cdn.jsdelivr.net/npm/dsh-plugin-catalog/index.json",
        "repo_base": "https://github.com",
        "timeout": 20,
    },
    "npm": {
        "enabled": True,
        "search_url": "https://registry.npmjs.org/-/v1/search",
        "timeout": 20,
    },
}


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
        if proc.returncode in {401, 403}:
            raise MarketError(f"GitHub authentication/permission error ({proc.returncode}): " + detail)
        last_error = MarketError(f"gh exited {proc.returncode}: {detail}")
        if attempt < retries and any(token in lower for token in TRANSIENT_ERRORS):
            time.sleep(0.8 * (attempt + 1))
            continue
        raise last_error
    raise last_error if last_error else RuntimeError("gh failed")


def _copy_market_config(value: dict | None = None) -> dict:
    result = json.loads(json.dumps(DEFAULT_MARKET_CONFIG))
    if not isinstance(value, dict):
        return result
    for provider, overrides in value.items():
        key = str(provider or "").strip().lower()
        if key not in result or not isinstance(overrides, dict):
            continue
        allowed = {
            "enabled", "search_url", "index_url", "repo_base", "timeout",
        }
        for field in allowed:
            if field in overrides:
                result[key][field] = overrides[field]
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


def fetch_json(url: str, timeout: int = 20, retries: int = 1) -> dict | list:
    """Fetch a bounded public JSON document with small transient retries."""
    parsed = urllib.parse.urlparse(str(url or ""))
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise MarketError("market endpoint must be a plain HTTPS URL")
    endpoint = parsed.geturl()
    request = urllib.request.Request(
        endpoint,
        headers={"Accept": "application/json", "User-Agent": "dsh-kb-viz/0.6"},
        method="GET",
    )
    last_error: Exception | None = None
    for attempt in range(max(0, int(retries)) + 1):
        try:
            with urllib.request.urlopen(request, timeout=max(1, int(timeout))) as response:
                content_type = str(response.headers.get("content-type") or "").lower()
                raw = response.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise MarketError("market response exceeded 16 MiB")
            if content_type and "json" not in content_type and "text/plain" not in content_type:
                raise MarketError("market endpoint did not return JSON")
            try:
                return json.loads(raw.decode("utf-8-sig", "replace"))
            except json.JSONDecodeError as exc:
                raise MarketError("market endpoint returned invalid JSON") from exc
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
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = MarketError("market request failed: " + str(getattr(exc, "reason", exc))[:200])
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_error from exc
        except OSError as exc:
            raise MarketError("market request failed: " + str(exc)[:200]) from exc
    raise last_error if last_error else MarketError("market request failed")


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
    for key in ("items", "results", "objects", "plugins", "packages", "repositories", "data", "content"):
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
    return {
        "source": "github",
        "provider": "github",
        "full_name": full_name,
        "name": name or full_name,
        "description": item.get("description") or "",
        "stars": int(item.get("stargazers_count") or 0),
        "language": item.get("language") or "",
        "license": license_spdx,
        "default_branch": item.get("default_branch") or "main",
        "updated_at": item.get("updated_at") or "",
        "html_url": _https_url(
            item.get("html_url"), "https://github.com/" + full_name,
        ),
        "archived": bool(item.get("archived")),
        "fork": bool(item.get("fork")),
        "risks": risks,
        "fetchable": bool(full_name),
        "fetch_provider": "github" if full_name else "",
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


def _normalize_gitcode(item: dict, limit: int, repo_base: str) -> dict:
    repo_url, full_name, _github_repo = _repository_fields(item, repo_base)
    if not full_name:
        full_name = _first_text(item, "id", "name")
    fallback = (repo_base.rstrip("/") + "/" + full_name) if full_name else repo_base.rstrip("/")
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
        "html_url": _https_url(_first_text(item, "html_url", "web_url", "url"), fallback),
        "risks": risks,
        "fetchable": False,
        "fetch_provider": "",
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
        _normalize_gitcode(item, limit, str(cfg.get("repo_base") or "https://gitcode.com"))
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
                     config: dict | None = None) -> list[dict]:
    text = str(query or "").strip()
    cfg = _copy_market_config({"dshmarket": config or {}})["dshmarket"]
    if cfg.get("enabled") is False:
        raise MarketError("dshmarket provider is disabled")
    limit = max(1, min(int(limit), 25))
    index_url = str(cfg.get("index_url") or "").strip()
    data = fetcher(index_url, timeout=max(1, min(60, int(cfg.get("timeout") or 20))))
    words = [word.lower() for word in text.split() if word]
    results = []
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
        results.append(normalized)
        if len(results) >= limit:
            break
    return results


def _normalize_npm(item: dict) -> dict:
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
        "fetchable": bool(github_repo),
        "fetch_provider": "github" if github_repo else "",
        "repo": github_repo,
    }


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
    return [_normalize_npm(item) for item in _payload_items(data)[:limit]]


class MarketRegistry:
    """Provider registry with injectable transports for offline tests."""

    def __init__(self, config_path: str = "", gh_command: str = "gh", runner=run_gh,
                 fetcher=fetch_json):
        self.config = load_market_config(config_path)
        self.gh_command = gh_command
        self.runner = runner
        self.fetcher = fetcher

    def providers(self) -> list[dict]:
        rows = [
            {"id": "github", "name": "GitHub", "enabled": True},
            {"id": "local", "name": "本机插件", "enabled": True},
        ]
        for provider, cfg in self.config.items():
            rows.append({
                "id": provider,
                "name": {"gitcode": "GitCode/AtomGit", "dshmarket": "DSH Market", "npm": "npm"}.get(provider, provider),
                "enabled": cfg.get("enabled", True) is not False,
            })
        return rows

    def search(self, provider: str, query: str, limit: int = 10,
               plugins_root: str = "") -> list[dict]:
        name = str(provider or "github").strip().lower()
        if name == "github":
            return search_github(query, self.gh_command, limit, runner=self.runner)
        if name == "local":
            return search_local(plugins_root, query, limit)
        if name == "gitcode":
            return search_gitcode(query, limit, fetcher=self.fetcher, config=self.config["gitcode"])
        if name == "dshmarket":
            return search_dshmarket(query, limit, fetcher=self.fetcher, config=self.config["dshmarket"])
        if name == "npm":
            return search_npm(query, limit, fetcher=self.fetcher, config=self.config["npm"])
        raise MarketError("unknown market provider: " + name)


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
            "provider": "local",
            "full_name": name,
            "name": name,
            "description": description,
            "version": str(pkg.get("version") or ""),
            "license": license_name,
            "path": str(child),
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
            "html_url": _https_url(meta.get("html_url"), "https://github.com/" + name),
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
