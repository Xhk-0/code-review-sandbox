"""Read-only metadata analyzer for a local Markdown knowledge base.

Produces a JSON snapshot containing counts, tag/type distributions, wiki-link
graph nodes and edges, and health items (red links, duplicate names, index
coverage). Never emits note body text, credentials, or private business data.
Public-safe: designed to be reviewed in code-review-sandbox with synthetic
fixtures only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

MAX_FILE_BYTES = 2 * 1024 * 1024
SKIP_DIRS = {"node_modules", "dist", "build", "__pycache__", ".pytest_cache"}
FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.S)
WIKILINK_RE = re.compile(r"\[\[([^\[\]\n|#]+)(?:#[^\[\]\n|]+)?(?:\|[^\[\]\n]+)?\]\]")
FENCE_RE = re.compile(r"```.*?```", re.S)


def parse_frontmatter(text: str) -> dict:
    """Parse the small subset of YAML frontmatter needed for visualization."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}
    result: dict = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if key == "tags" and value.startswith("[") and value.endswith("]"):
            result[key] = [
                item.strip().strip("\"'")
                for item in value[1:-1].split(",")
                if item.strip().strip("\"'")
            ]
        elif key in {"title", "type", "status", "created", "updated"}:
            result[key] = value.strip("\"'")
    return result


def strip_fences(text: str) -> str:
    return FENCE_RE.sub("", text)


def extract_wikilinks(text: str) -> list[str]:
    """Return normalized wiki-link targets from body text (outside code fences)."""
    return [
        target.strip()
        for target in WIKILINK_RE.findall(strip_fences(text))
        if target.strip()
    ]


def is_visible_dir(name: str) -> bool:
    return not name.startswith(".") and name not in SKIP_DIRS


def safe_read_text(path: Path) -> str | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _orphan_candidate(rel_str: str) -> bool:
    """Whether a page participates in the orphan metric.

    High-value pages follow lint_kb.py's orphan scope: templates, the 画像
    layer, source summaries and the generated health report are structural
    pages and exempt. Output/log pages outside 高价值 remain counted because
    they are user-facing navigation targets linked from the run-record MOC.
    """
    if rel_str.startswith("高价值/"):
        if "_template" in rel_str:
            return False
        if rel_str == "高价值/健康检查报告.md":
            return False
        if rel_str.startswith("高价值/画像/") or rel_str.startswith("高价值/来源/"):
            return False
    return True


def _is_structural_duplicate(name: str, paths: list[str]) -> bool:
    """Same-name groups that are intentional structure, not merge candidates.

    ``_template`` files are per-folder page templates and ``SCENE`` files are
    one scene definition per memory-system scene directory. Renaming/merging
    them would break the Obsidian template or memory-system layout.
    """
    if name == "_template":
        return True
    if name == "SCENE" and all(
        path.startswith("高价值/画像/记忆系统/02_scenes/") for path in paths
    ):
        return True
    return False


FOLDER_PRIORITY = {"高价值": 0, "(root)": 1, "原始资料": 2, "模板库": 3, "输出": 4}


def _select_visible_nodes(
    prioritized: list[str],
    pages: dict[str, dict],
    out_links: dict[str, list[str]],
    in_links: dict[str, list[str]],
    max_nodes: int,
    *,
    include_all_folders: bool = False,
) -> list[dict]:
    """Select visible graph nodes with folder quotas and connectivity priority.

    Prevents lexicographically earlier folders (e.g. 模板库/输出) from crowding
    out 高价值 pages when the vault exceeds max_nodes. When
    ``include_all_folders`` is True (used by the internal neuro bridge), every
    scanned folder participates up to ``max_nodes``.
    """
    if max_nodes <= 0 or not prioritized:
        return []

    degrees: dict[str, tuple[int, int, int]] = {}
    for rel_str in prioritized:
        out_count = len(set(out_links.get(rel_str, [])))
        in_count = len(set(in_links.get(rel_str, [])))
        degrees[rel_str] = (out_count + in_count, in_count, out_count)

    if include_all_folders:
        if len(prioritized) <= max_nodes:
            selected = list(prioritized)
        else:
            ordered = sorted(
                prioritized,
                key=lambda rel: (
                    FOLDER_PRIORITY.get(pages[rel]["folder"], 9),
                    1 if rel.startswith("高价值/来源/") else 0,
                    -degrees[rel][0],
                    -degrees[rel][1],
                    rel,
                ),
            )
            selected = ordered[:max_nodes]
        selected.sort(
            key=lambda rel: (
                -degrees[rel][0],
                FOLDER_PRIORITY.get(pages[rel]["folder"], 9),
                rel,
            )
        )
        return [
            {
                **pages[rel_str],
                "out": degrees[rel_str][2],
                "in": degrees[rel_str][1],
            }
            for rel_str in selected
        ]

    buckets: dict[str, list[str]] = {"高价值": [], "模板库": [], "输出": []}
    for rel_str in prioritized:
        folder = pages[rel_str]["folder"]
        buckets.setdefault(folder, []).append(rel_str)

    buckets["高价值"].sort(
        key=lambda rel: (
            1 if rel.startswith("高价值/来源/") else 0,
            -degrees[rel][0],
            -degrees[rel][1],
            rel,
        )
    )
    for folder in ("模板库", "输出"):
        buckets[folder].sort(
            key=lambda rel: (-degrees[rel][0], -degrees[rel][1], rel)
        )

    hv_quota = min(max_nodes, max(1, int(max_nodes * 0.70)))
    tpl_quota = min(max_nodes - hv_quota, max(1, int(max_nodes * 0.15))) if max_nodes > 1 else 0
    out_quota = max(0, max_nodes - hv_quota - tpl_quota)
    quotas = {"高价值": hv_quota, "模板库": tpl_quota, "输出": out_quota}

    selected: list[str] = []
    selected_set: set[str] = set()
    for folder in ("高价值", "模板库", "输出"):
        take = buckets[folder][: quotas[folder]]
        selected.extend(take)
        selected_set.update(take)

    if len(selected) < max_nodes:
        leftovers = [rel for rel in prioritized if rel not in selected_set]
        leftovers.sort(
            key=lambda rel: (
                FOLDER_PRIORITY.get(pages[rel]["folder"], 9),
                1 if rel.startswith("高价值/来源/") else 0,
                -degrees[rel][0],
                -degrees[rel][1],
                rel,
            )
        )
        selected.extend(leftovers[: max_nodes - len(selected)])

    selected.sort(
        key=lambda rel: (
            -degrees[rel][0],
            FOLDER_PRIORITY.get(pages[rel]["folder"], 9),
            rel,
        )
    )

    nodes: list[dict] = []
    for rel_str in selected:
        page = pages[rel_str]
        _, in_count, out_count = degrees[rel_str]
        nodes.append({
            **page,
            "out": out_count,
            "in": in_count,
        })
    return nodes


def analyze(
    root: Path,
    max_nodes: int = 120,
    max_edges: int = 400,
    *,
    include_all_folders: bool = False,
) -> dict:
    """Scan Markdown files under root and build an aggregate metadata snapshot."""
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError("root is not a directory")

    pages: dict[str, dict] = {}
    by_path: dict[str, str] = {}
    basenames: dict[str, list[str]] = defaultdict(list)
    folder_counts: Counter = Counter()
    type_counts: Counter = Counter()
    tag_counts: Counter = Counter()
    out_links: dict[str, list[str]] = {}
    in_links: dict[str, list[str]] = defaultdict(list)

    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if not all(is_visible_dir(part) for part in rel.parts[:-1]):
            continue
        text = safe_read_text(path)
        if text is None:
            continue
        rel_str = rel.as_posix()
        stem = path.stem
        fm = parse_frontmatter(text)
        folder = rel.parts[0] if len(rel.parts) > 1 else "(root)"
        pages[rel_str] = {
            "path": rel_str,
            "name": stem,
            "title": fm.get("title", stem),
            "type": fm.get("type", "(untyped)"),
            "folder": folder,
            "tags": fm.get("tags", []),
            "updated": fm.get("updated", ""),
        }
        by_path[rel_str] = stem
        basenames[stem].append(rel_str)
        folder_counts[folder] += 1
        type_counts[fm.get("type", "(untyped)")] += 1
        for tag in fm.get("tags", []):
            tag_counts[tag] += 1
        out_links[rel_str] = extract_wikilinks(text)

    # Resolve wiki-link targets by basename (last occurrence wins, mirroring dsh-wiki-notes).
    target_to_page: dict[str, str] = {}
    for rel_str, page in pages.items():
        target_to_page[page["name"]] = rel_str

    edges: list[dict] = []
    red_links: list[dict] = []
    for src, targets in out_links.items():
        seen: set[str] = set()
        for target in targets:
            if target in seen:
                continue
            seen.add(target)
            dst = target_to_page.get(target)
            if dst is None:
                red_links.append({"from": src, "target": target})
            elif src != dst:
                edges.append({"from": src, "to": dst})
                in_links[dst].append(src)

    index_text = safe_read_text(root / "index.md") or ""
    indexed = set(extract_wikilinks(index_text))
    index_covered = sum(1 for rel_str in pages if pages[rel_str]["name"] in indexed)
    index_missing = [
        rel_str for rel_str in pages if pages[rel_str]["name"] not in indexed
    ]

    duplicate_groups = [
        {"name": name, "paths": paths}
        for name, paths in basenames.items()
        if len(paths) > 1
    ]
    structural_duplicates = [
        group for group in duplicate_groups
        if _is_structural_duplicate(group["name"], group["paths"])
    ]
    duplicates = [
        group for group in duplicate_groups
        if not _is_structural_duplicate(group["name"], group["paths"])
    ]

    prioritized = [
        rel_str for rel_str in pages if pages[rel_str]["folder"] in {"高价值", "模板库", "输出"}
    ]
    node_pool = list(pages.keys()) if include_all_folders else prioritized
    nodes = _select_visible_nodes(
        node_pool,
        pages,
        out_links,
        in_links,
        max_nodes,
        include_all_folders=include_all_folders,
    )
    node_paths = {node["path"] for node in nodes}

    visible_edges = [
        edge for edge in edges
        if edge["from"] in node_paths
        and edge["to"] in node_paths
    ][:max_edges]

    orphans = [
        rel_str for rel_str in prioritized
        if _orphan_candidate(rel_str)
        and not set(out_links.get(rel_str, []))
        and not set(in_links.get(rel_str, []))
    ]

    return {
        "root": str(root),
        "stats": {
            "pages": len(pages),
            "folders": dict(folder_counts.most_common()),
            "types": dict(type_counts.most_common()),
            "tags": dict(tag_counts.most_common(20)),
            "edges": len(edges),
            "red_links": len(red_links),
            "duplicates": len(duplicates),
            "structural_duplicates": len(structural_duplicates),
            "index_covered": index_covered,
            "index_missing": len(index_missing),
            "orphans": len(orphans),
        },
        "nodes": nodes,
        "edges": visible_edges,
        "health": {
            "red_links": red_links[:100],
            "duplicates": duplicates[:50],
            "structural_duplicates": structural_duplicates[:50],
            "index_missing": index_missing[:50],
            "orphans": orphans[:50],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Knowledge-base visualization snapshot")
    parser.add_argument("--root", required=True, help="Markdown root directory")
    parser.add_argument("--max-nodes", type=int, default=120)
    parser.add_argument("--max-edges", type=int, default=400)
    args = parser.parse_args(argv)
    try:
        snapshot = analyze(Path(args.root), args.max_nodes, args.max_edges)
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    json.dump(snapshot, sys.stdout, ensure_ascii=False, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
