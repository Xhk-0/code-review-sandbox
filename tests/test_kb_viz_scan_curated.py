"""scan must recognise a WorkBuddy curated ingest as already ingested."""

from __future__ import annotations

from pathlib import Path

from src.kb_viz_capsule import create_capsule
from src.kb_viz_ingest import apply_ingest, scan_capsules


def _dissection(root: Path) -> dict:
    return {
        "name": "scan-demo", "version": "1.0.0", "license": "MIT", "target": str(root),
        "source": {
            "source": "github", "full_name": "owner/scan-demo",
            "html_url": "https://github.com/owner/scan-demo", "license": "MIT",
        },
        "stats": {
            "files": 1, "modules": 1, "parts": 1, "tools": 1, "slots": 0,
            "routes": 0, "config": 0, "events": 0,
        },
        "risks": [],
        "parts": [{
            "id": "tool:demo", "kind": "tool", "name": "demo",
            "file": "src/index.js", "line": 1, "evidence": "name: 'demo'",
        }],
        "modules": [{
            "path": "src/index.js", "kind": "host", "bytes": 32, "sha256": "b" * 16,
        }],
    }


def test_scan_reports_curated_body_apply_as_ingested(tmp_path):
    data = tmp_path / "data"
    kb = tmp_path / "kb"
    kb.mkdir()
    capsule = create_capsule(str(data), _dissection(tmp_path), None)
    curated = tmp_path / "curated.md"
    curated.write_text("# Curated\n\nWorkBuddy body.\n", encoding="utf-8")
    applied = apply_ingest(
        capsule["capsule_dir"], str(kb), "高价值/来源", str(curated),
    )
    assert applied["written"] is True
    assert applied["content_sha256"] != "f" * 64

    scan = scan_capsules(str(Path(data) / "capsules"), str(kb), "高价值/来源")
    assert scan["counts"] == {"pending": 0, "ingested": 1, "conflict": 0, "invalid": 0}
    assert scan["ok"] is True
    assert scan["capsules"][0]["status"] == "ingested"
