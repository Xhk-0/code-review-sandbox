"""Static contract checks for the reviewed host/client JS of dsh-kb-viz."""

from __future__ import annotations

import re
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


def test_client_ui_cards_star_graph_workbench():
    src = CLIENT.read_text(encoding="utf-8")
    for token in [
        "function Card(", "function CardHeader(", "function KpiCard(", "function MiniStat(",
        "function DistributionCard(", "function OverviewView(", "function HealthView(",
        "function StarGraph(", "function DevourTab(", "function Panel(",
        "readPalette(", "requestAnimationFrame", "ResizeObserver", "MutationObserver",
        "setPointerCapture", "pointerdown", "pointermove", "pointerup", "wheel", "dblclick",
        "FORCE.REPULSION", "FORCE.SPRING", "FORCE.ALPHA_DECAY", "brightness",
        "edgeAlpha", "localDepth", "阶段导航", "当前阶段",
    ]:
        assert token in src, token
    # Theme tokens only: no hex, rgb/rgba or hsl colors inside the client bundle.
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", src)
    # Loading gate: tabs are not registered until the parts state has been read.
    assert "partsList === null\n      ? []" in src


def test_merged_wiki_notes_is_vendored_in_dsh_kb_viz():
    vendor = ROOT / "vendor" / "wiki-notes"
    assert (vendor / "lib" / "index.js").is_file()
    assert (vendor / "LICENSE").is_file()
    host = HOST.read_text(encoding="utf-8")
    assert "vendor/wiki-notes/lib/index.js" in host
    assert "applyWikiNotes(ctx" in host
    for tool in ("wiki_recall", "wiki_context", "wiki_verify", "wiki_observe"):
        assert tool in (vendor / "lib" / "index.js").read_text(encoding="utf-8")
    client = CLIENT.read_text(encoding="utf-8")
    assert "__wikiNotesModule" in client
    assert "WikiPanel" in client
    # Only the dsh-kb-viz sidebar entry remains; the vendored wiki panel is a tab.
    assert client.count("name: 'sidebar.panellist'") == 1
