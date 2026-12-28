"""Tests for Obsidian link helpers and static client contract checks."""

from __future__ import annotations

import urllib.parse
from pathlib import Path

import pytest

from src.kb_viz_links import obsidian_uri

CLIENT = Path(__file__).resolve().parents[1] / "src" / "kb_viz_client.js"
ROOT = r"C:\Users\HONORpro\Desktop\知识库"


def test_obsidian_uri_encodes_windows_path():
    uri = obsidian_uri(ROOT, "高价值/概念/零件库.md")
    assert uri.startswith("obsidian://open?path=")
    decoded = urllib.parse.unquote(uri.split("path=", 1)[1])
    assert decoded == ROOT + "\\高价值\\概念\\零件库.md"


@pytest.mark.parametrize("bad", ["", "../secret.md", "a/../../b.md", "C:/evil.md", "/abs.md"])
def test_obsidian_uri_rejects_unsafe_paths(bad):
    with pytest.raises(ValueError):
        obsidian_uri(ROOT, bad)


def test_client_contains_link_contract_and_no_network():
    src = CLIENT.read_text(encoding="utf-8")
    assert "obsidian://open?path=" in src
    assert "NoteLink" in src
    assert "encodeURIComponent" in src
    assert "fetch(" in src
    assert "http://" not in src and "https://" not in src
