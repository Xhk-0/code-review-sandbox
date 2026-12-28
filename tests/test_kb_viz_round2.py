"""Offline coverage for ranked markets, non-GitHub fetch, capsules and ingest scan.

Every transport is injected; nothing in this file touches the network.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

from src.kb_viz_capsule import (
    _canonical, create_capsule, create_market_capsule, list_capsules, load_verified_capsule,
)
from src.kb_viz_ingest import apply_ingest, plan_ingest, scan_capsules
from src.kb_viz_part_proposals import propose_parts
from src.kb_viz_registry import (
    JsonCache, MarketError, MarketRegistry, fetch_npm_package, fetch_repo, fetch_repo_v5,
    run_gh, search_dshmarket, search_gitcode, search_npm,
)

ROOT = Path(__file__).resolve().parents[1]


def make_dissection(name: str = "sample-plugin", full_name: str = "owner/sample-plugin") -> dict:
    return {
        "name": name,
        "version": "1.2.0",
        "license": "MIT",
        "target": "/tmp/" + name,
        "source": {
            "source": "github", "full_name": full_name,
            "html_url": "https://github.com/" + full_name, "license": "MIT",
        },
        "stats": {
            "files": 2, "modules": 1, "parts": 1, "tools": 1, "slots": 0,
            "routes": 0, "config": 0, "events": 0,
        },
        "risks": [],
        "parts": [{
            "id": "tool:search", "kind": "tool", "name": "search",
            "file": "src/index.js", "line": 3, "evidence": "name: 'search'",
        }],
        "modules": [{"path": "src/index.js", "kind": "host", "bytes": 42, "sha256": "a" * 16}],
    }


# --------------------------------------------------------------------------- markets


def test_ranked_search_merges_dedupes_ranks_and_isolates_failures():
    def runner(command, args, timeout=40):
        return json.dumps({"items": [
            {
                "full_name": "acme/dsh-one", "name": "dsh-one", "owner": {"login": "acme"},
                "description": "dsh plugin notes", "stargazers_count": 10,
                "license": {"spdx_id": "MIT"}, "html_url": "https://github.com/acme/dsh-one",
                "default_branch": "main",
            },
            {
                "full_name": "acme/three", "name": "three", "owner": {"login": "acme"},
                "description": "dsh plugin misc", "stargazers_count": 50,
                "license": {"spdx_id": "MIT"}, "html_url": "https://github.com/acme/three",
                "default_branch": "main",
            },
        ]})

    def fetcher(url, timeout=20):
        if "atomgit" in url:
            raise MarketError("rate limit reached")
        if "jsdelivr" in url:
            return {"plugins": [
                {
                    "name": "dsh-one", "description": {"en": "dsh plugin notes"},
                    "repository": {"url": "https://github.com/acme/dsh-one"},
                    "metadata": {"sortKeys": {"github_stars": 5, "downloads_30d": 900}},
                    "license": "MIT",
                },
                {
                    # A sibling plugin of the same repository stays separate.
                    "name": "dsh-one-cli", "description": "dsh plugin cli",
                    "repository": {"url": "https://github.com/acme/dsh-one"},
                    "metadata": {"sortKeys": {"github_stars": 5}}, "license": "MIT",
                },
                {
                    "name": "dsh-two", "description": "dsh plugin graph",
                    "repository": {"url": "https://github.com/acme/dsh-two"},
                    "license": "Apache-2.0",
                },
                {
                    # Same repository as the GitHub result above but a different
                    # plugin name, so it is not folded into that repository row.
                    "name": "dsh-three", "description": "dsh plugin misc",
                    "repository": {"url": "https://github.com/acme/three"},
                    "metadata": {"sortKeys": {"github_stars": 1}}, "license": "MIT",
                },
            ]}
        if "npmjs" in url:
            return {"objects": [{"package": {
                "name": "dsh-two", "version": "1.0.0", "description": "dsh plugin graph",
                "links": {
                    "npm": "https://www.npmjs.com/package/dsh-two",
                    "repository": "git+https://github.com/acme/dsh-two.git",
                },
                "license": "MIT",
            }}]}
        raise AssertionError(url)

    market = MarketRegistry(runner=runner, fetcher=fetcher)
    results = market.search("ranked", "dsh plugin", 10)
    meta = market.last_meta
    assert meta["providers"] == ["github", "gitcode", "dshmarket", "npm"]
    assert [row["provider"] for row in meta["errors"]] == ["gitcode"]
    assert meta["merged"] == 5
    assert [row["name"] for row in results] == ["dsh-one", "dsh-one-cli", "dsh-three", "dsh-two", "three"]
    assert results[0]["source"] == "github" and results[0]["also_in"] == ["dshmarket"]
    assert results[0]["downloads"] == 900 and results[0]["stars"] == 10
    assert results[3]["also_in"] == ["npm"] and results[3]["version"] == "1.0.0"
    assert results[4]["source"] == "github" and not results[4].get("also_in")
    assert [row["score"] for row in results] == sorted((row["score"] for row in results), reverse=True)
    assert {row["id"] for row in market.providers()} == {
        "github", "gitcode", "dshmarket", "npm", "openvsx", "ranked", "local",
    }
    with pytest.raises(ValueError):
        market.search("ranked", "   ")


def test_ranked_search_fails_only_when_every_provider_fails():
    def runner(command, args, timeout=40):
        raise MarketError("gh unavailable")

    def fetcher(url, timeout=20):
        raise MarketError("HTTP 503")

    market = MarketRegistry(runner=runner, fetcher=fetcher)
    with pytest.raises(MarketError, match="all ranked providers failed"):
        market.search("ranked", "dsh")


def test_dshmarket_cache_hit_miss_and_stale_fallback(tmp_path):
    calls = []

    def fetcher(url, timeout=20):
        calls.append(url)
        if len(calls) > 1:
            raise MarketError("HTTP 502")
        return {"plugins": [
            {"name": "a", "description": "notes", "homepage": "https://example.com/a"},
        ]}

    cache = JsonCache(str(tmp_path / "cache"), ttl=3600)
    meta: dict = {}
    first = search_dshmarket("notes", fetcher=fetcher, cache=cache, meta=meta)
    assert meta["cache"] == "miss" and len(calls) == 1
    second = search_dshmarket("notes", fetcher=fetcher, cache=cache, meta=meta)
    assert meta["cache"] == "hit" and len(calls) == 1
    assert second[0]["html_url"] == "https://example.com/a"
    cached_file = tmp_path / "cache" / "dshmarket-index.json"
    old = time.time() - 7200
    os.utime(cached_file, (old, old))
    third = search_dshmarket("notes", fetcher=fetcher, cache=cache, meta=meta)
    assert meta["cache"] == "stale" and len(calls) == 2
    assert third[0]["full_name"] == "a"
    with pytest.raises(MarketError):
        search_dshmarket("notes", fetcher=fetcher)
    broken = JsonCache(str(tmp_path / "cache"), ttl=3600)
    cached_file.write_text("{not json", encoding="utf-8")
    assert broken.load("dshmarket-index") == (None, float("inf"))


def test_dshmarket_ranks_and_dedupes_catalog_entries():
    def fetcher(url, timeout=20):
        return {"plugins": [
            {
                "name": "low", "description": "graph tool", "license": "MIT",
                "repository": {"url": "https://github.com/acme/low"},
                "metadata": {"sortKeys": {"github_stars": 1}},
            },
            {
                "name": "high", "description": "graph tool", "license": "MIT",
                "repository": {"url": "https://github.com/acme/high"},
                "metadata": {"sortKeys": {"github_stars": 900}},
            },
            {
                # Same plugin listed twice: merged, the more popular row wins.
                "name": "high", "description": "graph tool", "license": "MIT",
                "repository": {"url": "https://github.com/acme/high"},
                "metadata": {"sortKeys": {"github_stars": 20, "downloads_30d": 5000}},
            },
            {
                # A sibling plugin in the same repository must stay separate.
                "name": "high-cli", "description": "graph tool cli", "license": "MIT",
                "repository": {"url": "https://github.com/acme/high"},
                "metadata": {"sortKeys": {"github_stars": 30}},
            },
        ]}

    results = search_dshmarket("graph", 10, fetcher=fetcher)
    assert [row["name"] for row in results] == ["high", "high-cli", "low"]
    assert results[0]["stars"] == 20 and results[0]["downloads"] == 5000
    assert results[0]["relevance"] > 0 and results[0]["score"] > results[2]["score"]


def test_gitcode_fetch_is_opt_in_and_v5_cache_is_read_only(tmp_path):
    payload = {
        "content": [{
            "name": "demo", "path_with_namespace": "team/demo",
            "description": "DSH search plugin", "star_count": "7",
            "web_url": "https://atomgit.com/team/demo", "license": {"key": "MIT"},
            "default_branches": "main", "main_language": "JavaScript",
        }],
    }
    seen = []

    def fetcher(url, timeout=20):
        seen.append(url)
        if url.endswith("/repos/team/demo"):
            return {"default_branch": "main", "license": "MIT", "html_url": "https://atomgit.com/team/demo"}
        if "/git/trees/main" in url:
            return {"tree": [
                {"path": "package.json", "type": "blob", "size": 20},
                {"path": "src/index.js", "type": "blob", "size": 20},
                {"path": "src", "type": "tree"},
                {"path": "../evil.md", "type": "blob", "size": 1},
                {"path": "node_modules/x/index.js", "type": "blob", "size": 1},
                {"path": "docs/readme.md", "type": "blob", "size": 1},
            ]}
        if "/contents/package.json" in url:
            return {
                "type": "file", "encoding": "base64",
                "content": base64.b64encode(b'{"name":"demo"}').decode("ascii"),
            }
        if "/contents/src/index.js" in url:
            return {"type": "file", "encoding": "none", "content": "export const x = 1;"}
        if "/contents/docs/readme.md" in url:
            return [{"type": "file", "name": "a.md"}]
        raise AssertionError(url)

    indexed = search_gitcode("DSH", 5, fetcher=lambda url, timeout=20: payload)
    assert indexed[0]["fetchable"] is False and indexed[0]["fetch_provider"] == ""
    assert indexed[0]["repo"] == "team/demo"
    enabled = search_gitcode("DSH", 5, fetcher=lambda url, timeout=20: payload, config={"fetch": True})
    assert enabled[0]["fetchable"] is True and enabled[0]["fetch_provider"] == "gitcode"

    result = fetch_repo_v5("team/demo", str(tmp_path / "cache"), fetcher=fetcher)
    root = Path(result["root"])
    assert result["provider"] == "gitcode"
    assert result["files"] == ["package.json", "src/index.js"]
    assert [row["path"] for row in result["failed"]] == ["docs/readme.md"]
    assert (root / "src" / "index.js").read_text(encoding="utf-8") == "export const x = 1;"
    assert (root / "package.json").read_text(encoding="utf-8") == '{"name":"demo"}'
    assert not (tmp_path / "evil.md").exists()
    source = json.loads((root / "_source.json").read_text(encoding="utf-8"))
    assert source["source"] == "gitcode" and source["license"] == "MIT"
    assert all("evil" not in url and "node_modules" not in url for url in seen)
    with pytest.raises(ValueError):
        fetch_repo_v5("not a repo", str(tmp_path / "cache"), fetcher=fetcher)

    market = MarketRegistry(fetcher=fetcher)
    with pytest.raises(MarketError, match="gitcode fetch is disabled"):
        market.fetch("team/demo", str(tmp_path / "cache2"), "gitcode")


def test_gitcode_v5_falls_back_to_branch_sha(tmp_path):
    def fetcher(url, timeout=20):
        if url.endswith("/repos/team/demo"):
            return {"default_branch": "main"}
        if "/branches/main" in url:
            return {"name": "main", "commit": {"sha": "abc123"}}
        if "/git/trees/abc123" in url:
            return {"tree": [{"path": "package.json", "type": "blob", "size": 20}]}
        if "/contents/package.json" in url:
            return {"type": "file", "content": '{"name":"demo"}'}
        raise MarketError("HTTP 404")

    result = fetch_repo_v5("team/demo", str(tmp_path / "cache"), fetcher=fetcher)
    assert result["files"] == ["package.json"]


def _npm_tarball() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        def add(name: str, data: bytes) -> None:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(data))

        add("package/package.json", b'{"name":"dsh-two","version":"1.0.0","license":"MIT"}')
        add("package/src/index.js", b"export const x = 1;")
        add("package/node_modules/dep/index.js", b"module.exports = 1;")
        add("package/bin/run.exe", b"\x00\x01")
        add("package/../evil.md", b"evil")
        link = tarfile.TarInfo("package/link.js")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        archive.addfile(link)
    return buffer.getvalue()


def test_npm_tarball_fetch_is_bounded_verified_and_never_extracts_unsafe_paths(tmp_path):
    raw = _npm_tarball()
    tarball_url = "https://registry.npmjs.org/dsh-two/-/dsh-two-1.0.0.tgz"
    meta = {
        "version": "1.0.0", "license": "MIT", "homepage": "https://www.npmjs.com/package/dsh-two",
        "dist": {"tarball": tarball_url, "shasum": hashlib.sha1(raw).hexdigest()},
    }

    def fetcher(url, timeout=20):
        assert url == "https://registry.npmjs.org/dsh-two"
        return meta

    def downloader(url, timeout=30, max_bytes=0):
        assert url == tarball_url
        return raw

    result = fetch_npm_package("dsh-two", str(tmp_path / "cache"), fetcher=fetcher, downloader=downloader)
    root = Path(result["root"])
    assert root.name.startswith("dsh-two-") and result["provider"] == "npm"
    assert result["files"] == ["package.json", "src/index.js"]
    assert (root / "src" / "index.js").read_text(encoding="utf-8") == "export const x = 1;"
    assert not (root / "node_modules").exists() and not (root / "bin").exists()
    assert not (root / "link.js").exists() and not (tmp_path / "evil.md").exists()
    source = json.loads((root / "_source.json").read_text(encoding="utf-8"))
    assert source["source"] == "npm" and source["version"] == "1.0.0"

    meta["dist"]["shasum"] = "0" * 40
    with pytest.raises(MarketError, match="checksum"):
        fetch_npm_package("dsh-two", str(tmp_path / "cache2"), fetcher=fetcher, downloader=downloader)
    meta["dist"]["shasum"] = hashlib.sha1(raw).hexdigest()
    meta["dist"]["tarball"] = "https://evil.example.com/dsh-two.tgz"
    with pytest.raises(MarketError, match="host is not allowed"):
        fetch_npm_package("dsh-two", str(tmp_path / "cache3"), fetcher=fetcher, downloader=downloader)
    with pytest.raises(ValueError):
        fetch_npm_package("../etc/passwd", str(tmp_path / "cache4"), fetcher=fetcher, downloader=downloader)
    meta["dist"]["tarball"] = tarball_url
    meta["dist"].pop("shasum")
    with pytest.raises(MarketError, match="gzip"):
        fetch_npm_package(
            "dsh-two", str(tmp_path / "cache5"), fetcher=fetcher,
            downloader=lambda url, timeout=30, max_bytes=0: b"not a tarball",
        )

    # A crafted archive with a huge header list is cut off, not walked to the end.
    meta["dist"]["shasum"] = hashlib.sha1(raw).hexdigest()
    import src.kb_viz_registry as registry_module
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(registry_module, "MAX_TARBALL_MEMBERS", 3)
    try:
        capped = fetch_npm_package(
            "dsh-two", str(tmp_path / "cache6"), fetcher=fetcher, downloader=downloader,
        )
    finally:
        monkeypatch.undo()
    assert capped["truncated"] is True
    assert capped["files"] == ["package.json", "src/index.js"]


def test_npm_tarball_fetch_resolves_dist_tags_from_full_registry_document(tmp_path):
    raw = _npm_tarball()
    tarball_url = "https://registry.npmjs.org/dsh-two/-/dsh-two-1.0.0.tgz"
    meta = {
        "name": "dsh-two",
        "dist-tags": {"latest": "1.0.0"},
        "versions": {"1.0.0": {
            "version": "1.0.0", "license": "MIT",
            "dist": {"tarball": tarball_url, "shasum": hashlib.sha1(raw).hexdigest()},
        }},
    }
    result = fetch_npm_package(
        "dsh-two", str(tmp_path / "cache"),
        fetcher=lambda url, timeout=20: meta,
        downloader=lambda url, timeout=30, max_bytes=0: raw,
    )
    assert result["provider"] == "npm"
    source = json.loads((Path(result["root"]) / "_source.json").read_text(encoding="utf-8"))
    assert source["version"] == "1.0.0" and source["tarball"] == tarball_url


def test_npm_search_marks_tarball_fetchable_only_when_enabled():
    payload = {"objects": [{"package": {
        "name": "dsh-two", "version": "1.0.0", "description": "graph",
        "links": {"npm": "https://www.npmjs.com/package/dsh-two"}, "license": "ISC",
    }}]}
    rows = search_npm("graph", fetcher=lambda url, timeout=20: payload)
    assert rows[0]["fetchable"] is True and rows[0]["fetch_provider"] == "npm"
    assert rows[0]["repo"] == "dsh-two"
    off = search_npm("graph", fetcher=lambda url, timeout=20: payload, config={"fetch": False})
    assert off[0]["fetchable"] is False and off[0]["fetch_provider"] == ""


def test_github_fetch_runs_in_parallel_and_keeps_selection_order(tmp_path):
    started = threading.Semaphore(0)
    release = threading.Event()

    def fake_runner(command, args, timeout=40):
        endpoint = args[-1]
        if endpoint == "repos/o/r":
            return json.dumps({"default_branch": "main"})
        if endpoint.startswith("repos/o/r/git/trees/"):
            return json.dumps({"tree": [
                {"path": "src/f{}.js".format(index), "type": "blob", "size": 10}
                for index in range(6)
            ]})
        started.release()
        if not release.wait(10):
            raise RuntimeError("not released")
        return "export const x = 1;"

    box: dict = {}

    def worker() -> None:
        box["result"] = fetch_repo(
            "gh", "o/r", str(tmp_path / "cache"), runner=fake_runner, max_workers=4,
        )

    thread = threading.Thread(target=worker)
    thread.start()
    try:
        # Two content calls must be in flight at once; a sequential fetch
        # could never reach the second acquire.
        assert started.acquire(timeout=10)
        assert started.acquire(timeout=10)
    finally:
        release.set()
    thread.join(20)
    assert not thread.is_alive()
    result = box["result"]
    assert result["files"] == ["src/f{}.js".format(index) for index in range(6)]
    assert result["skipped"] == [] and result["failed"] == []


def test_github_fetch_budget_stops_waiting(tmp_path):
    release = threading.Event()

    def fake_runner(command, args, timeout=40):
        endpoint = args[-1]
        if endpoint == "repos/o/r":
            return json.dumps({"default_branch": "main"})
        if endpoint.startswith("repos/o/r/git/trees/"):
            return json.dumps({"tree": [
                {"path": "src/f{}.js".format(index), "type": "blob", "size": 10}
                for index in range(4)
            ]})
        # Never completes on its own: only the fetch budget can end the wait.
        if not release.wait(30):
            raise RuntimeError("not released")
        return "export const x = 1;"

    try:
        result = fetch_repo(
            "gh", "o/r", str(tmp_path / "cache"), runner=fake_runner, budget=1, max_workers=2,
        )
    finally:
        release.set()
    assert result["files"] == []
    assert len(result["skipped"]) == 4
    assert all(row["reason"] == "budget-exceeded" for row in result["skipped"])


def test_run_gh_reports_permission_errors_without_retrying(monkeypatch):
    class _Proc:
        returncode = 1
        stdout = b""
        stderr = b"HTTP 403: Resource not accessible by integration"

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return _Proc()

    monkeypatch.setattr("src.kb_viz_registry.subprocess.run", fake_run)
    with pytest.raises(MarketError, match="authentication/permission"):
        run_gh("gh", ["api", "repos/o/r"])
    assert len(calls) == 1


def test_search_local_includes_scoped_packages(tmp_path):
    scoped = tmp_path / "@acme" / "dsh-plugin"
    scoped.mkdir(parents=True)
    (scoped / "package.json").write_text(json.dumps({
        "name": "@acme/dsh-plugin", "description": "scoped demo", "license": "MIT",
        "keywords": ["graph"], "dsh": {},
    }), encoding="utf-8")
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "package.json").write_text(json.dumps({
        "name": "plain", "description": "plain demo", "license": "MIT",
    }), encoding="utf-8")
    market = MarketRegistry()
    rows = market.search("local", "demo", 10, plugins_root=str(tmp_path))
    assert {row["full_name"] for row in rows} == {"@acme/dsh-plugin", "plain"}
    assert market.search("local", "graph", 10, plugins_root=str(tmp_path))[0]["full_name"] == "@acme/dsh-plugin"


# --------------------------------------------------------------------------- capsules


def test_market_capsule_is_deterministic_verified_and_listed(tmp_path):
    data = tmp_path / "data"
    results = [
        {
            "provider": "npm", "full_name": "dsh-two", "name": "dsh-two",
            "description": "graph", "html_url": "https://www.npmjs.com/package/dsh-two",
            "stars": 0, "license": "MIT", "risks": [], "fetchable": True,
            "fetch_provider": "npm",
        },
        {
            "provider": "gitcode", "full_name": "team/demo", "name": "demo",
            "description": "untrusted | pipe", "html_url": "javascript:alert(1)",
            "risks": ["license-unclear"],
        },
    ]
    first = create_market_capsule(str(data), "ranked", "dsh plugin", results)
    second = create_market_capsule(str(data), "ranked", "dsh plugin", list(results))
    assert first["deduplicated"] is False and second["deduplicated"] is True
    assert second["capsule_id"] == first["capsule_id"]
    manifest = load_verified_capsule(first["capsule_dir"])
    assert manifest["capsule_type"] == "market-scan"
    assert manifest["stats"] == {"results": 2, "fetchable": 1}
    assert manifest["entries"][1]["url"] == ""
    assert "link-unclear" in manifest["entries"][1]["risks"]
    assert "license-unclear" in manifest["risks"] and "link-unclear" in manifest["risks"]
    markdown = (Path(first["capsule_dir"]) / "capsule.md").read_text(encoding="utf-8")
    assert "市场扫描胶囊" in markdown and "dsh-two" in markdown
    assert "javascript:alert(1)" not in markdown
    assert "untrusted \\| pipe" in markdown

    listing = list_capsules(str(data))
    assert listing["total"] == 1 and listing["verified"] == 1 and listing["invalid"] == 0
    assert listing["capsules"][0]["capsule_type"] == "market-scan"
    assert listing["plugin_writes_kb"] is False
    (Path(first["capsule_dir"]) / "capsule.md").write_text("tampered", encoding="utf-8")
    broken = list_capsules(str(data))
    assert broken["verified"] == 0 and broken["invalid"] == 1
    assert broken["capsules"][0]["status"] == "invalid"
    with pytest.raises(ValueError):
        create_market_capsule(str(data), "", "dsh", results)
    with pytest.raises(ValueError):
        create_market_capsule(str(data), "npm", "  ", results)
    with pytest.raises(ValueError):
        create_market_capsule(str(data), "npm", "dsh", {"not": "a list"})
    assert list_capsules(str(tmp_path / "missing"))["total"] == 0


def test_legacy_capsule_without_type_stays_verifiable(tmp_path):
    dissection = make_dissection()
    logical = {
        "schema_version": 1,
        "source": {
            "name": "sample-plugin", "version": "1.2.0", "license": "MIT",
            "provider": "github", "full_name": "owner/sample-plugin",
            "url": "https://github.com/owner/sample-plugin",
        },
        "stats": dissection["stats"],
        "risks": [],
        "parts": [{
            "id": "tool:search", "kind": "tool", "name": "search", "file": "src/index.js",
            "line": 3, "evidence": "name: 'search'",
        }],
        "modules": [{"path": "src/index.js", "kind": "host", "bytes": 42, "sha256": "a" * 16}],
    }
    digest = hashlib.sha256(_canonical(logical)).hexdigest()
    manifest = dict(logical)
    manifest.update({
        "kind": "dsh-kb-viz/knowledge-ingestion-capsule",
        "capsule_id": "legacy-" + digest[:12],
        "status": "staged",
        "created_at": "2026-01-01T00:00:00+00:00",
        "content_sha256": digest,
    })
    capsule_dir = tmp_path / "legacy"
    capsule_dir.mkdir()
    (capsule_dir / "capsule.md").write_text("# legacy\n", encoding="utf-8")
    (capsule_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    checks = []
    for name in ("capsule.md", "manifest.json"):
        checks.append(hashlib.sha256((capsule_dir / name).read_bytes()).hexdigest() + "  " + name)
    (capsule_dir / "checksums.sha256").write_text("\n".join(checks) + "\n", encoding="utf-8")
    loaded = load_verified_capsule(str(capsule_dir))
    assert loaded["capsule_id"] == manifest["capsule_id"]
    assert "capsule_type" not in loaded
    (capsule_dir / "manifest.json").unlink()
    with pytest.raises(ValueError, match="missing"):
        load_verified_capsule(str(capsule_dir))


# --------------------------------------------------------------------------- ingest / proposals


def test_ingest_scan_reports_pending_ingested_and_conflict(tmp_path):
    data = tmp_path / "data"
    kb = tmp_path / "kb"
    kb.mkdir()
    first = create_capsule(str(data), make_dissection("one", "owner/one"), None)
    second = create_capsule(str(data), make_dissection("two", "owner/two"), None)
    capsules_dir = str(data / "capsules")

    scan = scan_capsules(capsules_dir, str(kb))
    assert scan["dry_run"] is True and scan["ok"] is True
    assert scan["counts"] == {"pending": 2, "ingested": 0, "conflict": 0, "invalid": 0}
    assert list(kb.rglob("*.md")) == []

    applied = apply_ingest(first["capsule_dir"], str(kb))
    assert applied["written"] is True
    target = Path(plan_ingest(second["capsule_dir"], str(kb))["target_path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# 人工页面，没有入库标记\n", encoding="utf-8")

    after = scan_capsules(capsules_dir, str(kb))
    assert after["counts"] == {"pending": 0, "ingested": 1, "conflict": 1, "invalid": 0}
    assert after["ok"] is False
    statuses = {row["capsule"]: row["status"] for row in after["capsules"]}
    assert statuses[first["capsule_id"]] == "ingested"
    assert statuses[second["capsule_id"]] == "conflict"
    assert Path(after["capsules"][0]["path"]).is_dir()

    (data / "capsules" / "broken").mkdir()
    with_invalid = scan_capsules(capsules_dir, str(kb))
    assert with_invalid["counts"]["invalid"] == 1

    proc = subprocess.run(
        [sys.executable, "-m", "src.kb_viz_ingest", "scan", "--capsules-dir", capsules_dir,
         "--kb-root", str(kb)],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 2
    payload = json.loads(proc.stdout)
    assert payload["action"] == "ingest-scan" and payload["counts"]["ingested"] == 1
    assert set(kb.rglob("*.md")) == {Path(applied["target_path"]), target}


def test_part_proposals_respect_the_store_lock(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    lock = data / ".write.lock"
    lock.write_text("1", encoding="utf-8")
    with pytest.raises(RuntimeError, match="busy"):
        propose_parts(str(data), make_dissection(), None, lock_timeout=0.2)
    assert lock.exists()
    assert not (data / "part-proposals.json").exists()
    lock.unlink()
    result = propose_parts(str(data), make_dissection(), None, lock_timeout=0.2)
    assert result["created_count"] == 1 and result["auto_enabled"] is False
    assert not lock.exists()


def test_cli_providers_capsules_and_local_market_capsule(tmp_path):
    plugin = tmp_path / "cli-plugin"
    (plugin / "src").mkdir(parents=True)
    (plugin / "package.json").write_text(json.dumps({
        "name": "cli-plugin", "version": "0.2.0", "license": "MIT", "dsh": {"bundle": {}},
    }), encoding="utf-8")
    (plugin / "src" / "index.js").write_text(
        "export function apply(ctx) {\n"
        "  ctx.tools.register({ name: 'cli_tool', description: 'demo' });\n"
        "}\n",
        encoding="utf-8",
    )
    data = tmp_path / "data"

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "src.kb_viz_devour", *args],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60,
        )

    listed = run("providers", "--data-dir", str(data))
    assert listed.returncode == 0, listed.stderr
    ids = {row["id"] for row in json.loads(listed.stdout)["providers"]}
    assert {"github", "gitcode", "dshmarket", "npm", "ranked", "local"} <= ids

    empty = run("capsules", "--data-dir", str(data))
    assert empty.returncode == 0 and json.loads(empty.stdout)["total"] == 0

    made = run(
        "market-capsule", "--provider", "local", "--query", "cli", "--limit", "5",
        "--plugins-root", str(tmp_path), "--data-dir", str(data),
    )
    assert made.returncode == 0, made.stderr
    capsule = json.loads(made.stdout)
    assert capsule["result_count"] == 1 and capsule["deduplicated"] is False
    assert capsule["manifest"]["capsule_type"] == "market-scan"
    assert capsule["manifest"]["entries"][0]["full_name"] == "cli-plugin"

    listed = run("capsules", "--data-dir", str(data))
    payload = json.loads(listed.stdout)
    assert payload["total"] == 1 and payload["capsules"][0]["verified"] is True

    missing = run("market-capsule", "--provider", "local", "--query", "  ", "--data-dir", str(data))
    assert missing.returncode == 2 and "query is required" in json.loads(missing.stdout)["error"]


# --------------------------------------------------------------------------- host / client contracts

NODE_CANDIDATES = [
    shutil.which("node"),
    r"C:\workbyddyhuanjing\env\node24\node-v24.22.3-win-x64\node.exe",
]
NODE = next((value for value in NODE_CANDIDATES if value and Path(value).is_file()), None)
RUNTIME = ROOT / "src" / "kb_viz_evolution_runtime.mjs"


def test_host_hardens_write_routes_and_exposes_new_actions():
    host = (ROOT / "src" / "kb_viz_host.js").read_text(encoding="utf-8")
    for token in [
        "DEVOUR_READ_ACTIONS", "PARTS_READ_ACTIONS", "jsonContentType",
        "content-type must be application/json", "'market-capsule'", "'capsules'", "'providers'",
        "unknown fetch provider", "marketProxy", "summarizeLastRun", "lastRun",
        "writeJsonAtomic", "pruneEvolutionRuns", "MAX_EVOLUTION_RUNS", "FETCH_PROVIDERS",
    ]:
        assert token in host, token
    assert "shell: true" not in host and "eval(" not in host
    assert "ghp_" not in host and "github_pat_" not in host
    # Every mutating devour action must be absent from the GET allow-list.
    read_actions = host.split("const DEVOUR_READ_ACTIONS = new Set([", 1)[1].split("]);", 1)[0]
    for action in ("fetch", "dissect", "plan", "capsule", "market-capsule", "propose-parts", "record"):
        assert "'" + action + "'" not in read_actions, action
    parts_read = host.split("const PARTS_READ_ACTIONS = new Set([", 1)[1].split("]);", 1)[0]
    for action in ("install", "enable", "disable", "remove"):
        assert "'" + action + "'" not in parts_read, action

    client = (ROOT / "src" / "kb_viz_client.js").read_text(encoding="utf-8")
    for token in [
        "action=providers", "action=capsules", "action: 'market-capsule'", "marketCapsule",
        "CapsuleNotice", "lastRun", "聚合排序", "重试搜索", "fetch_provider", "生成市场扫描胶囊",
        "GitCode", "DSH Market", "npm registry", "打开来源", "吸收胶囊",
    ]:
        assert token in client, token
    assert "http://" not in client and "https://" not in client
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", client)
    # The client must send its writes as JSON POSTs, never as GETs.
    assert "action: 'dissect'" in client and "action: 'record'" in client
    for read_call in ("action=search", "action=ledger", "action=kb-draft", "action=providers", "action=capsules"):
        assert "devourGet('" + read_call in client, read_call


@pytest.mark.skipif(NODE is None, reason="Node.js is required for the host runtime contract")
def test_evolution_runtime_ranked_market_and_last_run_summary():
    script = r"""
const r = await import(process.argv[1]);
const last = r.summarizeLastRun({
  ts: '2026-01-01T00:00:00.000Z', trigger: 'daily', query: 'DSH plugin', candidate_count: 12,
  summary: 'ok',
  recommendations: [
    { full_name: 'acme/one', html_url: 'https://github.com/acme/one', score: 80, reason: 'x', fetchable: true },
    { full_name: 'bad', html_url: 'javascript:alert(1)', score: null },
  ],
  provider_runs: [
    { provider: 'github', ok: true, count: 5 },
    { provider: 'gitcode', ok: false, error: 'rate limit' },
  ],
  artifact: { latest: 'C:/x/last-run.json' },
  review_gate: { auto_applied: true, knowledge_base_writes: true },
});
console.log(JSON.stringify({
  ids: [...r.MARKET_IDS],
  fetch: [...r.FETCH_PROVIDERS],
  providers: r.normalizeEvolutionProviders('ranked, local, npm, ranked'),
  last,
  none: r.summarizeLastRun(null),
  garbage: r.summarizeLastRun('x'),
}));
"""
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", script, RUNTIME.as_uri()],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert set(result["ids"]) == {"github", "gitcode", "dshmarket", "npm", "openvsx", "ranked", "local"}
    assert result["fetch"] == ["github", "gitcode", "npm"]
    assert result["providers"] == ["ranked", "npm"]
    last = result["last"]
    assert last["trigger"] == "daily" and last["candidate_count"] == 12
    assert last["recommendations"][0]["html_url"] == "https://github.com/acme/one"
    assert last["recommendations"][1]["html_url"] == "" and last["recommendations"][1]["score"] is None
    assert last["provider_runs"][1]["ok"] is False
    # A stored artifact can never claim that something was applied or written.
    assert last["review_gate"] == {
        "status": "proposal-only", "auto_applied": False, "auto_enabled": False,
        "knowledge_base_writes": False,
    }
    assert result["none"] is None and result["garbage"] is None


def test_cli_dissect_routes_npm_fetch_without_network(tmp_path, monkeypatch):
    from src import kb_viz_devour

    calls = []

    def fake_fetch(name, cache_root, registry_url="", fetcher=None, downloader=None,
                   tarball_hosts=(), **kwargs):
        calls.append((name, cache_root, registry_url, tuple(tarball_hosts)))
        root = Path(cache_root) / "dsh-two"
        (root / "src").mkdir(parents=True)
        (root / "package.json").write_text(json.dumps({
            "name": "dsh-two", "version": "1.0.0", "license": "MIT", "dsh": {"bundle": {}},
        }), encoding="utf-8")
        (root / "src" / "index.js").write_text(
            "export function apply(ctx) {\n"
            "  ctx.tools.register({ name: 'two_tool', description: 'demo' });\n"
            "}\n",
            encoding="utf-8",
        )
        (root / "_source.json").write_text(json.dumps({
            "source": "npm", "full_name": "dsh-two",
            "html_url": "https://www.npmjs.com/package/dsh-two", "license": "MIT",
        }), encoding="utf-8")
        return {
            "root": str(root), "files": ["package.json", "src/index.js"], "failed": [],
            "skipped": [], "truncated": False, "repo": name, "branch": "", "provider": "npm",
        }

    monkeypatch.setattr("src.kb_viz_registry.fetch_npm_package", fake_fetch)
    data = tmp_path / "data"
    args = kb_viz_devour.build_parser().parse_args([
        "dissect", "--repo", "dsh-two", "--provider", "npm", "--data-dir", str(data),
    ])
    payload = kb_viz_devour.dispatch(args)
    assert payload["action"] == "dissect"
    assert payload["stats"]["tools"] == 1 and payload["name"] == "dsh-two"
    assert payload["source"]["source"] == "npm"
    assert calls[0][0] == "dsh-two"
    assert calls[0][1] == str(data / "cache")
    assert calls[0][2] == "https://registry.npmjs.org"
    assert calls[0][3] == ("registry.npmjs.org", "registry.npmmirror.com", "registry.yarnpkg.com")

    blocked = kb_viz_devour.build_parser().parse_args([
        "fetch", "--repo", "team/demo", "--provider", "gitcode", "--data-dir", str(data),
    ])
    with pytest.raises(MarketError, match="gitcode fetch is disabled"):
        kb_viz_devour.dispatch(blocked)
