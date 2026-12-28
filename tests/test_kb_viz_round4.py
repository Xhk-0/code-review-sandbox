"""Round 4: Open VSX market adapter and ranked fan-out deadline.

All transports are injected; no network or model call is performed.
"""

from __future__ import annotations

import sys
import time
import urllib.parse
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kb_viz_registry import (
    MarketError,
    MarketRegistry,
    _normalize_openvsx,
    search_openvsx,
)


def test_normalize_openvsx_builds_canonical_link_and_risks():
    row = _normalize_openvsx({
        "namespace": "acme",
        "name": "dsh-helper",
        "displayName": "DSH Helper",
        "description": "helper extension",
        "version": "1.2.3",
        "timestamp": "2026-01-02T03:04:05Z",
        "verified": False,
        "downloadCount": 4321,
        "license": "MIT",
        "repository": "https://github.com/acme/dsh-helper",
        "homepage": "https://example.invalid/dsh-helper",
        "categories": ["other", "debuggers"],
    })
    assert row["provider"] == "openvsx"
    assert row["full_name"] == "acme/dsh-helper"
    assert row["html_url"] == "https://open-vsx.org/extension/acme/dsh-helper"
    assert row["downloads"] == 4321 and row["stars"] == 0
    assert row["license"] == "MIT" and row["version"] == "1.2.3"
    assert row["repo"] == "acme/dsh-helper"
    assert "publisher-unverified" in row["risks"]
    assert row["fetchable"] is False and row["fetch_provider"] == ""


def test_normalize_openvsx_is_defensive_about_unknown_shapes():
    empty = _normalize_openvsx({})
    assert empty["html_url"] == "" and empty["full_name"] == ""
    assert "license-unclear" in empty["risks"]
    weird = _normalize_openvsx({"namespace": 12, "name": None, "license": {"spdx_id": "Apache-2.0"}})
    assert weird["full_name"] == "12"
    assert weird["license"] == "Apache-2.0"
    assert _normalize_openvsx(None)["provider"] == "openvsx"


def test_search_openvsx_uses_injected_fetcher_and_bounds_limit():
    seen = {}

    def fetcher(url, timeout=20):
        seen["url"] = url
        seen["timeout"] = timeout
        return {"extensions": [
            {"namespace": "acme", "name": "one"},
            {"namespace": "acme", "name": "two"},
            "not-a-dict",
        ]}

    rows = search_openvsx("dsh", 1, fetcher=fetcher)
    assert [row["full_name"] for row in rows] == ["acme/one"]
    parsed = urllib.parse.urlparse(seen["url"])
    assert parsed.hostname == "open-vsx.org" and "query=dsh" in parsed.query
    with pytest.raises(ValueError):
        search_openvsx("   ", 5, fetcher=fetcher)
    with pytest.raises(MarketError):
        search_openvsx("dsh", 5, fetcher=fetcher, config={"enabled": False})


def test_search_openvsx_falls_back_to_generic_payload_items():
    def fetcher(url, timeout=20):
        return {"results": [{"namespace": "acme", "name": "alt"}]}

    rows = search_openvsx("dsh", 5, fetcher=fetcher)
    assert rows[0]["html_url"] == "https://open-vsx.org/extension/acme/alt"


def test_registry_exposes_openvsx_and_keeps_ranked_default_unchanged():
    market = MarketRegistry(runner=lambda *a, **k: "{}", fetcher=lambda url, timeout=20: {})
    ids = [row["id"] for row in market.providers()]
    assert "openvsx" in ids
    assert market.config["ranked"]["providers"] == ["github", "gitcode", "dshmarket", "npm"]
    assert market.config["ranked"]["provider_timeout"] == 45


def test_ranked_reports_a_hanging_provider_without_blocking_forever():
    def runner(command, args, timeout=40):
        return "{}"

    def fetcher(url, timeout=20):
        if "jsdelivr" in url:
            time.sleep(30)
            return {}
        return {"objects": [{
            "package": {"name": "dsh-fast", "description": "fast", "version": "1.0.0"},
        }]}

    market = MarketRegistry(runner=runner, fetcher=fetcher)
    market.config["ranked"]["providers"] = ["dshmarket", "npm"]
    market.config["ranked"]["provider_timeout"] = 5
    started = time.monotonic()
    rows = market.search("ranked", "dsh", 10)
    elapsed = time.monotonic() - started
    assert elapsed < 20
    assert [row["name"] for row in rows] == ["dsh-fast"]
    meta = market.last_meta
    assert meta["provider_timeout"] == 5
    assert [row["provider"] for row in meta["errors"]] == ["dshmarket"]
    assert "timed out" in meta["errors"][0]["error"]


def test_ranked_opt_in_provider_is_accepted_but_unknown_names_are_dropped():
    def runner(command, args, timeout=40):
        return "{}"

    def fetcher(url, timeout=20):
        if "open-vsx" in url:
            return {"extensions": [{"namespace": "acme", "name": "ext"}]}
        return {}

    market = MarketRegistry(runner=runner, fetcher=fetcher)
    market.config["ranked"]["providers"] = ["openvsx", "not-a-market"]
    rows = market.search("ranked", "dsh", 10)
    assert market.last_meta["providers"] == ["openvsx"]
    assert rows[0]["html_url"] == "https://open-vsx.org/extension/acme/ext"
