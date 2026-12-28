"""Static contract checks for the reviewed host/client JS of dsh-kb-viz."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "src" / "kb_viz_host.js"
CLIENT = ROOT / "src" / "kb_viz_client.js"


def test_host_devour_contract():
    src = HOST.read_text(encoding="utf-8")
    for token in [
        "kb_viz_devour", "devourCli", "DEVOUR_ACTIONS", "blockedOrigin", "readBody",
        "ghCommand", "ghProxy", "--gh-proxy", "pythonEnv", "--data-dir", "defineTool", "/devour",
        "cross-origin request rejected", "windowsHide: true", "execFile",
        "kb_viz_parts", "partsCli", "PARTS_ACTIONS", "partsArgs", "/parts",
        "kb_viz_memory.py", "memoryCli", "memoryRoot", "MEMORY_ACTIONS", "kb_memory",
        "bus-list", "include_history", "--include-history", "--limit",
    ]:
        assert token in src, token
    assert "shell: true" not in src
    assert "eval(" not in src
    assert "ghp_" not in src and "github_pat_" not in src


def test_client_devour_contract():
    src = CLIENT.read_text(encoding="utf-8")
    for token in [
        "吞噬进化", "DevourTab", "/plugins/dsh-kb-viz/devour", "action=search",
        "action: 'dissect'", "action: 'plan'", "action: 'record'", "action=ledger", "action=kb-draft",
        "devourPost", "devourGet", "obsidian://open?path=",
        "PartsTab", "/plugins/dsh-kb-viz/parts", "partsGet", "partsPost",
        "availableViews", "view-overview", "view-graph", "view-health", "view-devour", "view-parts",
        "cascade", "按需加载", "依赖：",
    ]:
        assert token in src, token
    assert "http://" not in src and "https://" not in src
