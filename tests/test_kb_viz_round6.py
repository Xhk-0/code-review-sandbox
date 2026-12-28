"""Round 6 (Antigravity): regression tests for host evolution guard, model string
selection, ResultMerger metadata preservation, GitCode v5 token forwarding and UI polish.

All transports are injected; no network or model call is performed.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from src.kb_viz_registry import _ResultMerger, fetch_repo_v5

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "src" / "kb_viz_evolution_runtime.mjs"
NODE_CANDIDATES = [
    shutil.which("node"),
    r"C:\workbyddyhuanjing\env\node24\node-v24.22.3-win-x64\node.exe",
]
NODE = next((value for value in NODE_CANDIDATES if value and Path(value).is_file()), None)


def test_result_merger_preserves_metadata_when_prefer_popular_replaces():
    merger = _ResultMerger()
    first = {
        "source": "dshmarket",
        "name": "kb-helper",
        "full_name": "acme/kb-helper",
        "html_url": "https://github.com/acme/kb-helper",
        "stars": 5,
        "description": "Original catalog description",
        "license": "MIT",
        "fetchable": True,
        "fetch_provider": "github",
        "repo": "acme/kb-helper",
    }
    second = {
        "source": "dshmarket",
        "name": "kb-helper",
        "full_name": "acme/kb-helper",
        "html_url": "https://github.com/acme/kb-helper",
        "stars": 42,
        "description": "",
        "license": "",
        "fetchable": True,
        "fetch_provider": "github",
        "repo": "acme/kb-helper",
    }
    assert merger.add(first, prefer_popular=True) is True
    assert merger.add(second, prefer_popular=True) is False
    assert len(merger.rows) == 1
    row = merger.rows[0]
    assert row["stars"] == 42
    assert row["description"] == "Original catalog description"
    assert row["license"] == "MIT"
    assert row["fetchable"] is True
    assert row["fetch_provider"] == "github"


def test_fetch_repo_v5_forwards_gitcode_token_only_for_non_atomgit(tmp_path, monkeypatch):
    seen_urls: list[str] = []

    def fetcher(url, timeout=20):
        seen_urls.append(url)
        if url.endswith("/repos/team/demo") or "/repos/team/demo?" in url:
            return {"default_branch": "main", "license": {"spdx_id": "MIT"}}
        if "/git/trees/" in url:
            return {"tree": [{"path": "package.json", "type": "blob", "size": 20}]}
        return {"type": "file", "encoding": "none", "content": '{"name":"demo"}'}

    monkeypatch.setenv("DSH_KB_VIZ_GITCODE_TOKEN", "secret-token-xyz")
    fetch_repo_v5(
        "team/demo", str(tmp_path / "c1"),
        api_base="https://gitcode.com/api/v5", fetcher=fetcher,
    )
    assert seen_urls and all("access_token=secret-token-xyz" in url for url in seen_urls)

    seen_urls.clear()
    fetch_repo_v5(
        "team/demo", str(tmp_path / "c2"),
        api_base="https://api.atomgit.com/api/v5", fetcher=fetcher,
    )
    assert seen_urls and all("access_token=" not in url for url in seen_urls)


def test_runtime_pick_model_selection_parses_delimited_strings():
    if not NODE:
        pytest.skip("node not found")
    script = """
const r = await import(process.argv[1]);
console.log(JSON.stringify({
  slash: r.pickModelSelection('deepseek/deepseek-chat'),
  colon: r.pickModelSelection('openai:gpt-4o'),
  garbage: r.pickModelSelection('garbage'),
  override: r.pickModelSelection('deepseek/deepseek-chat', 'custom', ''),
}));
"""
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", script, RUNTIME.as_uri()],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["slash"] == {"provider": "deepseek", "model": "deepseek-chat"}
    assert result["colon"] == {"provider": "openai", "model": "gpt-4o"}
    assert result["garbage"] == {"provider": "", "model": ""}
    assert result["override"] == {"provider": "custom", "model": "deepseek-chat"}


def test_host_and_client_round6_contracts():
    host = (ROOT / "src" / "kb_viz_host.js").read_text(encoding="utf-8")
    assert "evolutionInflight" in host
    assert "evolution run already in progress" in host
    assert "write(409," in host
    assert "typeof input.providers === 'string'" in host

    client = (ROOT / "src" / "kb_viz_client.js").read_text(encoding="utf-8")
    assert "target !== 'local' && target !== 'dshmarket'" in client
    assert "默认检索词" in client
    assert "applyFilter(category, query)" in client
    assert "http://" not in client and "https://" not in client
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", client)
