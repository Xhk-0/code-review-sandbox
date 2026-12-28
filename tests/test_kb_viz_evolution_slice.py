"""Offline coverage for markets, staged evolution artifacts and model runtime."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from src import kb_viz_parts
from src.kb_viz_capsule import create_capsule, load_verified_capsule
from src.kb_viz_ingest import apply_ingest, plan_ingest
from src.kb_viz_part_proposals import list_proposals, propose_parts
from src.kb_viz_registry import (
    MarketError, MarketRegistry, fetch_json, load_market_config, search_dshmarket,
    search_gitcode, search_npm,
)

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "src" / "kb_viz_evolution_runtime.mjs"
NODE_CANDIDATES = [
    shutil.which("node"),
    r"C:\workbyddyhuanjing\env\node24\node-v24.22.3-win-x64\node.exe",
]
NODE = next((value for value in NODE_CANDIDATES if value and Path(value).is_file()), None)


def make_dissection(root: Path) -> dict:
    return {
        "name": "sample-plugin",
        "version": "1.2.0",
        "license": "MIT",
        "target": str(root),
        "source": {
            "source": "github",
            "full_name": "owner/sample-plugin",
            "html_url": "https://github.com/owner/sample-plugin",
            "license": "MIT",
        },
        "stats": {
            "files": 2, "modules": 1, "parts": 2, "tools": 1, "slots": 1,
            "routes": 0, "config": 0, "events": 0,
        },
        "risks": ["license-review"],
        "parts": [
            {
                "id": "tool:search", "kind": "tool", "name": "search",
                "file": "src/index.js", "line": 3, "evidence": "name: 'search'",
            },
            {
                "id": "slot:panel", "kind": "slot", "name": "panel",
                "file": "src/client.js", "line": 7, "evidence": "path: '/sample'",
            },
        ],
        "modules": [{
            "path": "src/index.js", "kind": "host", "bytes": 42,
            "sha256": "a" * 16,
        }],
    }


def test_gitcode_adapter_uses_anonymous_atomgit_shape_and_encodes_query():
    seen = []

    def fetcher(url, timeout=20):
        seen.append((url, timeout))
        return {"content": [{
            "name": "demo", "path_with_namespace": "team/demo",
            "description": "DSH search plugin", "star_count": "7",
            "web_url": "https://atomgit.com/team/demo",
            "license": {"key": "MIT"}, "default_branches": "main",
            "main_language": "JavaScript",
        }]}

    results = search_gitcode("DSH 搜索", 5, fetcher=fetcher)
    assert len(results) == 1
    assert results[0]["source"] == "gitcode"
    assert results[0]["html_url"] == "https://atomgit.com/team/demo"
    assert results[0]["stars"] == 7 and results[0]["fetchable"] is False
    assert results[0]["default_branch"] == "main"
    assert "type=repo" in seen[0][0] and "pp=5" in seen[0][0]
    assert "q=DSH+%E6%90%9C%E7%B4%A2" in seen[0][0]


def test_dshmarket_catalog_filters_and_recovers_github_fetch():
    def fetcher(url, timeout=20):
        assert url == "https://cdn.jsdelivr.net/npm/dsh-plugin-catalog/index.json"
        return {"plugins": [
            {
                "name": "dsh-notes", "title": "acme/dsh-notes",
                "description": {"en": "Knowledge notes with recall", "zh": "知识笔记"},
                "repository": {"url": "https://github.com/acme/dsh-notes"},
                "homepage": "https://awesome-dsh-plugin.com/p/acme/dsh-notes/",
                "metadata": {
                    "category": "memory", "keywords": ["notes"],
                    "sortKeys": {"github_stars": 42, "downloads_30d": 1234},
                },
                "versions": [{"version": "1.2.3"}],
                "license": "MIT",
            },
            {
                "name": "unrelated", "description": "calendar",
                "homepage": "javascript:alert(1)",
            },
        ]}

    results = search_dshmarket("knowledge notes", fetcher=fetcher)
    assert len(results) == 1
    assert results[0]["source"] == "dshmarket"
    assert results[0]["html_url"] == "https://github.com/acme/dsh-notes"
    assert results[0]["homepage"] == "https://awesome-dsh-plugin.com/p/acme/dsh-notes/"
    assert results[0]["repo"] == "acme/dsh-notes"
    assert results[0]["fetchable"] is True
    assert results[0]["stars"] == 42 and results[0]["downloads"] == 1234
    assert results[0]["version"] == "1.2.3" and "知识笔记" in results[0]["description"]


def test_npm_adapter_and_registry_config_errors(tmp_path):
    def fetcher(url, timeout=20):
        return {"objects": [{"package": {
            "name": "dsh-graph", "version": "2.0.0", "description": "graph",
            "links": {"npm": "https://www.npmjs.com/package/dsh-graph"},
            "license": "ISC",
        }, "score": {"final": 0.8}}]}

    official_shape = search_npm("graph", fetcher=fetcher)
    assert official_shape[0]["name"] == "dsh-graph"
    assert official_shape[0]["html_url"] == "https://www.npmjs.com/package/dsh-graph"
    valid = search_npm("graph", fetcher=lambda url, timeout=20: {"items": [{
        "package": {
            "name": "dsh-graph", "version": "2.0.0", "description": "graph",
            "links": {"npm": "https://www.npmjs.com/package/dsh-graph"},
            "license": "ISC",
        },
    }]})
    assert valid[0]["html_url"] == "https://www.npmjs.com/package/dsh-graph"
    config = tmp_path / "markets.json"
    config.write_text(json.dumps({"markets": {"npm": {"enabled": False}}}), encoding="utf-8")
    loaded = load_market_config(str(config))
    assert loaded["npm"]["enabled"] is False
    registry = MarketRegistry(str(config), fetcher=lambda url, timeout=20: {})
    assert next(row for row in registry.providers() if row["id"] == "npm")["enabled"] is False
    with pytest.raises(MarketError):
        registry.search("unknown", "x")
    bad = tmp_path / "bad.json"
    bad.write_text("[]", encoding="utf-8")
    with pytest.raises(MarketError):
        load_market_config(str(bad))
    with pytest.raises(MarketError):
        fetch_json("http://example.invalid/not-allowed")


def test_capsule_is_deterministic_verified_and_tamper_evident(tmp_path):
    data = tmp_path / "data"
    dissection = make_dissection(tmp_path)
    first = create_capsule(str(data), dissection, dissection["parts"][:1])
    second = create_capsule(str(data), dissection, dissection["parts"][:1])
    assert first["deduplicated"] is False
    assert second["deduplicated"] is True
    assert second["capsule_id"] == first["capsule_id"]
    manifest = load_verified_capsule(first["capsule_dir"])
    assert manifest["status"] == "staged"
    assert manifest["source"]["url"] == "https://github.com/owner/sample-plugin"
    assert len(manifest["parts"]) == 1
    assert manifest["parts"][0]["id"] == "tool:search"
    assert "tool:search" in (
        json.dumps(manifest, ensure_ascii=False)
    )
    assert "search" in (Path(first["capsule_dir"]) / "capsule.md").read_text(encoding="utf-8")
    assert all(Path(name).is_file() for name in first["files"])
    (Path(first["capsule_dir"]) / "capsule.md").write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        load_verified_capsule(first["capsule_dir"])


def test_ingest_plan_dry_run_apply_idempotency_and_conflicts(tmp_path):
    data = tmp_path / "data"
    kb = tmp_path / "kb"
    kb.mkdir()
    capsule = create_capsule(str(data), make_dissection(tmp_path), None)
    plan = plan_ingest(capsule["capsule_dir"], str(kb))
    target = Path(plan["target_path"])
    assert plan["dry_run"] is True and plan["would_write"] is True
    assert not target.exists()
    applied = apply_ingest(capsule["capsule_dir"], str(kb))
    assert applied["written"] is True and target.is_file()
    again = apply_ingest(capsule["capsule_dir"], str(kb))
    assert again["unchanged"] is True and again["written"] is False
    curated = tmp_path / "curated.md"
    curated.write_text("# Curated\n\nWorkBuddy approved note.\n", encoding="utf-8")
    curated_plan = plan_ingest(capsule["capsule_dir"], str(kb), body_file=str(curated))
    assert curated_plan["ok"] is False and curated_plan["conflict"]
    with pytest.raises(ValueError):
        plan_ingest(capsule["capsule_dir"], str(kb), target_dir="../escape")
    with pytest.raises(ValueError):
        plan_ingest(capsule["capsule_dir"], str(tmp_path / "missing"))


def test_parts_proposals_are_provenanced_idempotent_and_never_enabled(tmp_path):
    data = tmp_path / "data"
    before_ids = [part["id"] for part in kb_viz_parts.CATALOG]
    first = propose_parts(str(data), make_dissection(tmp_path), None)
    second = propose_parts(str(data), make_dissection(tmp_path), None)
    assert first["created_count"] == 2 and first["auto_enabled"] is False
    assert second["created_count"] == 0 and second["reused_count"] == 2
    listing = list_proposals(str(data))
    assert listing["total"] == 2 and all(row["status"] == "proposed" for row in listing["proposals"])
    assert all(row["installable"] is False and row["enabled"] is False for row in listing["proposals"])
    assert listing["proposals"][0]["provenance"]["source"]["url"].startswith("https://")
    assert [part["id"] for part in kb_viz_parts.CATALOG] == before_ids
    assert kb_viz_parts.install(str(data), first["created"][0])["error"] == "unknown-part"


def test_cli_capsule_proposals_and_dry_run_ingest_contract(tmp_path):
    plugin = tmp_path / "cli-plugin"
    (plugin / "src").mkdir(parents=True)
    (plugin / "package.json").write_text(json.dumps({
        "name": "cli-plugin", "version": "0.2.0", "license": "MIT",
        "dsh": {"bundle": {}},
    }), encoding="utf-8")
    (plugin / "src" / "index.js").write_text(
        "export function apply(ctx) {\n"
        "  ctx.tools.register({ name: 'cli_tool', description: 'demo' });\n"
        "}\n",
        encoding="utf-8",
    )
    data = tmp_path / "data"
    kb = tmp_path / "kb"
    kb.mkdir()

    def run(module, *args):
        return subprocess.run(
            [sys.executable, "-m", module, *args],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60,
        )

    made = run(
        "src.kb_viz_devour", "capsule", "--target", str(plugin),
        "--focus", "tool:cli_tool", "--data-dir", str(data),
    )
    assert made.returncode == 0, made.stderr
    capsule = json.loads(made.stdout)
    assert capsule["action"] == "capsule" and Path(capsule["capsule_dir"]).is_dir()
    proposed = run(
        "src.kb_viz_devour", "propose-parts", "--target", str(plugin),
        "--focus", "tool:cli_tool", "--data-dir", str(data),
    )
    assert proposed.returncode == 0 and json.loads(proposed.stdout)["created_count"] == 1
    listed = run("src.kb_viz_parts", "proposals", "--data-dir", str(data))
    assert listed.returncode == 0 and json.loads(listed.stdout)["total"] == 1
    planned = run(
        "src.kb_viz_ingest", "plan", capsule["capsule_dir"], "--kb-root", str(kb),
    )
    plan = json.loads(planned.stdout)
    assert planned.returncode == 0 and plan["dry_run"] is True
    assert not Path(plan["target_path"]).exists()
    assert list(kb.rglob("*.md")) == []


@pytest.mark.skipif(NODE is None, reason="Node.js is required for the host runtime contract")
def test_evolution_runtime_stream_parsing_and_model_injection_guard():
    script = r"""
const r = await import(process.argv[1]);
const candidates = [
  {source:'github', full_name:'acme/one', html_url:'https://github.com/acme/one', fetchable:true},
  {source:'gitcode', full_name:'team/two', html_url:'https://gitcode.com/team/two', fetchable:false},
];
const stream = (async function* () {
  yield {type:'reasoning-delta', text:'ignore'};
  yield {type:'text-delta', delta:{text:'{"summary":"good",'}};
  yield {type:'text-delta', delta:{text:'"recommendations":[{"full_name":"acme/one","url":"https://evil.invalid","reason":"x"},'}};
  yield {type:'text-delta', delta:{text:'{"full_name":"team/two","score":120,"reason":"reuse"}]}'}};
})();
const text = await r.collectStreamText(stream);
const parsed = r.parseEvolutionResponse(text, candidates);
let invalid = false;
try { r.parseEvolutionResponse('not json', candidates); } catch { invalid = true; }
console.log(JSON.stringify({
  providers: r.normalizeEvolutionProviders(' github, LOCAL,gitcode,github,bad '),
  safe: [r.safeHttpsUrl('https://example.com/a'), r.safeHttpsUrl('javascript:alert(1)')],
  parsed, invalid,
}));
"""
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", script, RUNTIME.as_uri()],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["providers"] == ["github", "gitcode"]
    assert result["safe"] == ["https://example.com/a", ""]
    assert result["parsed"]["summary"] == "good"
    assert result["parsed"]["ignored_candidates"] == 1
    assert len(result["parsed"]["recommendations"]) == 1
    assert result["parsed"]["recommendations"][0]["full_name"] == "team/two"
    assert result["parsed"]["recommendations"][0]["score"] == 100
    assert result["invalid"] is True


def test_host_model_schedule_and_ui_contracts():
    host = (ROOT / "src" / "kb_viz_host.js").read_text(encoding="utf-8")
    client = (ROOT / "src" / "kb_viz_client.js").read_text(encoding="utf-8")
    for token in [
        "ctx.get?.('llm')", "agentDefaultModel", "currentSelection", "llm.stream",
        "schedule.create", "dailyEvolutionTime", "dailyEvolutionTimeZone",
        "kb_viz_evolution", "/evolution", "review_gate", "keysStoredByPlugin: false",
        "MARKET_IDS", "propose-parts", "capsule", "evolutionProviders",
    ]:
        if token in {"ctx.get?.('llm')", "llm.stream"}:
            assert "service('llm')" in host or "llm.stream" in host
        else:
            assert token in host, token
    for token in [
        "GitCode", "DSH Market", "npm registry", "safeExternalUrl", "打开来源",
        "evolutionGet", "evolutionPost", "每日市场扫描", "吸收胶囊", "PartProposalList",
    ]:
        assert token in client, token
