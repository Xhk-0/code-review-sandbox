"""Public-safe helpers for building Obsidian links from relative note paths."""

from __future__ import annotations

import urllib.parse

MAX_REL_PARTS = 16


def obsidian_uri(root: str, rel_path: str) -> str:
    """Build an obsidian://open?path= URI for a Markdown file under root.

    Rejects parent traversal and absolute overrides so a crafted snapshot
    cannot point outside the configured knowledge base.
    """
    if not root or not rel_path:
        raise ValueError("root and rel_path are required")
    normalized = rel_path.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized.split("/")[0]:
        raise ValueError("absolute paths are not allowed")
    parts = [p for p in normalized.split("/") if p]
    if not parts or len(parts) > MAX_REL_PARTS or any(p in {".", ".."} for p in parts):
        raise ValueError("invalid relative path")
    full = "\\".join([root.rstrip("\\/").replace("/", "\\")] + parts)
    return "obsidian://open?path=" + urllib.parse.quote(full, safe="")
