"""Offline coverage for round 3: parallel markets, evolution capsules and WorkBuddy handoff.

Every network transport is injected or mocked; nothing here touches the network.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from src.kb_viz_capsule import (
    create_capsule,
    create_evolution_capsule,
    create_market_capsule,
    list_capsules,
    load_verified_capsule,
)
from src.kb_viz_ingest import apply_ingest, handoff, plan_ingest
from src.kb_viz_part_proposals import propose_parts
from src.kb_viz_registry import JsonCache, MarketError, MarketRegistry, _payload_items, load_market_config

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "src" / "kb_viz_evolution_runtime.mjs"
NODE_CANDIDATES = [
    shutil.which("node"),
    r"C:\workbyddyhuanjing\env\node24\node-v24.22.3-win-x64\node.exe",
]
NODE = next((value for value in NODE_CANDIDATES if value and Path(value).is_file()), None)


def evolution_run(query: str = "dsh plugin search") -> dict:
    return {
        "schema_version": 1,
        "action": "evolution-run",
        "ts": "2026-12-29T01:02:03.000Z",
        "trigger": "daily",
        "query": query,
        "model": {"provider": "openai", "model": "gpt-x"},
        "provider_runs": [
            {"provider": "github", "ok": True, "count": 3},
            {"provider": "gitcode", "ok": False, "count": 0, "error": "rate limit reached"},
        ],
        "candidate_count": 3,
        "summary": "Two relevant candidates, one with an unsafe link.",
        "recommendations": [
            {
                "source": "github", "full_name": "acme/one",
                "html_url": "https://github.com/acme/one", "repo": "acme/one",
                "fetchable": True, "score": 88.7, "reason": "reusable search adapter",
            },
            {
                "source": "gitcode", "full_name": "team/two",
                "html_url": "javascript:alert(1)", "score": 150,
                "reason": "bad link should be stripped",
            },
        ],
        # A stored artifact must never be able to claim it applied anything.
        "review_gate": {
            "status": "applied", "auto_applied": True, "auto_enabled": True,
            "knowledge_base_writes": True,
        },
    }


def make_dissection(root: Path) -> dict:
    return {
        "name": "sample-plugin",
        "version": "1.2.0",
        "license": "MIT",
        "target": str(root),
        "source": {
            "source": "github", "full_name": "owner/sample-plugin",
            "html_url": "https://github.com/owner/sample-plugin", "license": "MIT",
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


def test_ranked_fanout_runs_providers_concurrently_and_keeps_order():
    barrier = threading.Barrier(2)
    calls = []

    def runner(command, args, timeout=40):
        calls.append("github")
        barrier.wait(timeout=2)
        return json.dumps({"items": [{
            "full_name": "acme/dsh-one", "name": "dsh-one", "owner": {"login": "acme"},
            "description": "dsh plugin search", "stargazers_count": 10,
            "license": {"spdx_id": "MIT"}, "html_url": "https://github.com/acme/dsh-one",
            "default_branch": "main",
        }]})

    def fetcher(url, timeout=20):
        calls.append("dshmarket")
        barrier.wait(timeout=2)
        return {"plugins": [{
            "name": "dsh-one", "description": "dsh plugin search",
            "repository": {"url": "https://github.com/acme/dsh-one"},
            "metadata": {"sortKeys": {"github_stars": 5, "downloads_30d": 900}},
            "license": "MIT",
        }]}

    registry = MarketRegistry(runner=runner, fetcher=fetcher)
    registry.config["ranked"]["providers"] = ["github", "dshmarket"]
    registry.config["ranked"]["max_workers"] = 2
    results = registry.search("ranked", "dsh plugin", 10)
    assert sorted(calls) == ["dshmarket", "github"]
    assert registry.last_meta["errors"] == []
    assert registry.last_meta["max_workers"] == 2
    assert registry.last_meta["merged"] == 1
    assert results[0]["source"] == "github" and results[0]["also_in"] == ["dshmarket"]
    assert results[0]["downloads"] == 900


def test_ranked_isolates_errors_with_parallel_workers():
    def runner(command, args, timeout=40):
        raise MarketError("rate limit reached")

    def fetcher(url, timeout=20):
        if "atomgit" in url:
            return {"data": {"list": [{
                "name": "two", "path_with_namespace": "team/two",
                "web_url": "https://atomgit.com/team/two",
                "license": {"key": "MIT"}, "star_count": 4,
            }]}}
        if "jsdelivr" in url:
            return {"plugins": [{
                "name": "one", "description": "dsh notes",
                "repository": {"url": "https://github.com/acme/one"}, "license": "MIT",
            }]}
        if "npmjs" in url:
            return {"objects": [{"package": {
                "name": "dsh-npm", "description": "dsh notes",
                "links": {"npm": "https://www.npmjs.com/package/dsh-npm"},
                "license": "MIT",
            }}]}
        raise AssertionError(url)

    registry = MarketRegistry(runner=runner, fetcher=fetcher)
    registry.config["ranked"]["providers"] = ["github", "gitcode", "dshmarket", "npm"]
    registry.config["ranked"]["max_workers"] = 4
    results = registry.search("ranked", "dsh", 10)
    assert [row["provider"] for row in registry.last_meta["errors"]] == ["github"]
    assert registry.last_meta["providers"] == ["github", "gitcode", "dshmarket", "npm"]
    names = {row["name"] for row in results}
    assert {"one", "dsh-npm", "two"} <= names


def test_market_config_clamps_workers_and_json_cache_is_bounded_and_concurrent(tmp_path):
    config = tmp_path / "markets.json"
    config.write_text(json.dumps({"markets": {"ranked": {
        "max_workers": 99, "per_provider": "bad",
    }}}), encoding="utf-8")
    loaded = load_market_config(str(config))
    assert loaded["ranked"]["max_workers"] == 8
    assert loaded["ranked"]["per_provider"] == 8

    cache = JsonCache(str(tmp_path / "cache"), ttl=3600, max_bytes=64)
    big = {"blob": "x" * 200}
    cache.store("too-big", big)
    assert not list((tmp_path / "cache").glob("*.json"))
    assert cache.load("too-big") == (None, float("inf"))

    def worker(index):
        cache.store("shared", {"index": index, "rows": list(range(5))})
        payload, _age = cache.load("shared")
        return isinstance(payload, dict)

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert all(pool.map(worker, range(12)))
    leftovers = [path.name for path in (tmp_path / "cache").iterdir() if ".tmp-" in path.name]
    assert leftovers == []
    assert _payload_items({"data": {"list": [{"name": "x"}]}}) == [{"name": "x"}]


# --------------------------------------------------------------------------- capsules


def test_evolution_capsule_is_deterministic_verified_and_never_claims_apply(tmp_path):
    data = tmp_path / "data"
    run = evolution_run()
    first = create_evolution_capsule(str(data), run)
    second = create_evolution_capsule(str(data), evolution_run())
    assert first["deduplicated"] is False
    assert second["deduplicated"] is True
    assert second["capsule_id"] == first["capsule_id"]
    assert first["capsule_id"].startswith("evolution-dsh-plugin")

    manifest = load_verified_capsule(first["capsule_dir"])
    assert manifest["capsule_type"] == "evolution"
    assert manifest["source"]["provider"] == "evolution"
    assert manifest["source"]["full_name"] == "openai:gpt-x"
    assert manifest["stats"] == {
        "candidates": 3, "recommendations": 2, "providers": 2,
        "providers_ok": 1, "providers_failed": 1,
    }
    assert manifest["recommendations"][0]["score"] == 89
    assert manifest["recommendations"][0]["url"] == "https://github.com/acme/one"
    assert manifest["recommendations"][1]["url"] == ""
    assert manifest["recommendations"][1]["score"] == 100
    assert "link-unclear" in manifest["risks"]
    assert manifest["evolution"]["review_gate"] == {
        "status": "proposal-only", "auto_applied": False, "auto_enabled": False,
        "knowledge_base_writes": False,
    }
    markdown = (Path(first["capsule_dir"]) / "capsule.md").read_text(encoding="utf-8")
    assert "模型进化胶囊" in markdown and "acme/one" in markdown
    assert "javascript:" not in markdown
    assert "WorkBuddy 入库步骤" in markdown

    listed = list_capsules(str(data))
    assert listed["total"] == 1 and listed["capsules"][0]["capsule_type"] == "evolution"
    assert listed["capsules"][0]["recommendations"] == 2

    target = Path(first["capsule_dir"]) / "capsule.md"
    target.write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        load_verified_capsule(first["capsule_dir"])


def test_evolution_capsule_handles_empty_and_invalid_runs(tmp_path):
    with pytest.raises(ValueError):
        create_evolution_capsule(str(tmp_path), "not-a-dict")
    capsule = create_evolution_capsule(str(tmp_path / "data"), {
        "query": "empty", "recommendations": "bad", "provider_runs": None,
        "candidate_count": "oops", "model": "bad",
    })
    manifest = load_verified_capsule(capsule["capsule_dir"])
    assert manifest["recommendations"] == []
    assert manifest["provider_runs"] == []
    assert manifest["stats"]["candidates"] == 0
    assert "no-recommendations" in manifest["risks"]


# --------------------------------------------------------------------------- CLI / handoff


def test_cli_evolution_capsule_reads_last_run_and_reports_errors(tmp_path):
    data = tmp_path / "data"
    (data / "evolution").mkdir(parents=True)
    (data / "evolution" / "last-run.json").write_text(
        json.dumps(evolution_run(), ensure_ascii=False), encoding="utf-8",
    )

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "src.kb_viz_devour", *args],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60,
        )

    made = run("evolution-capsule", "--data-dir", str(data))
    assert made.returncode == 0, made.stderr
    payload = json.loads(made.stdout)
    assert payload["action"] == "evolution-capsule"
    assert load_verified_capsule(payload["capsule_dir"])["capsule_type"] == "evolution"
    listed = json.loads(run("capsules", "--data-dir", str(data)).stdout)
    assert listed["total"] == 1 and listed["capsules"][0]["capsule_type"] == "evolution"

    missing = run("evolution-capsule", "--data-dir", str(data), "--run", str(tmp_path / "none.json"))
    assert missing.returncode == 2 and "not found" in json.loads(missing.stdout)["error"]

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    invalid = run("evolution-capsule", "--data-dir", str(data), "--run", str(bad))
    assert invalid.returncode == 2 and "not valid JSON" in json.loads(invalid.stdout)["error"]


def test_handoff_is_read_only_and_tracks_pending_and_ingested(tmp_path):
    data = tmp_path / "data"
    kb = tmp_path / "kb"
    kb.mkdir()
    capsule = create_market_capsule(str(data), "dshmarket", "notes", [{
        "provider": "dshmarket", "full_name": "acme/dsh-notes",
        "html_url": "https://github.com/acme/dsh-notes", "license": "MIT",
        "description": "notes", "fetchable": True, "fetch_provider": "github",
    }])
    propose_parts(str(data), make_dissection(tmp_path), None)

    before = handoff(str(data), str(kb))
    assert before["ok"] is True and before["dry_run"] is True
    assert before["plugin_writes_kb"] is False and before["writer"] == "workbuddy"
    assert before["counts"]["pending"] == 1 and before["counts"]["ingested"] == 0
    assert before["proposals"]["total"] == 1
    assert before["proposals"]["proposed"] == 1
    assert before["proposals"]["installable"] == 0
    assert before["proposals"]["by_kind"] == {"tool": 1}
    assert before["proposals"]["items"][0]["source_url"] == "https://github.com/owner/sample-plugin"
    assert "kb_viz_ingest.py" in before["commands"]["plan"]
    assert list(kb.rglob("*.md")) == []

    staged_only = handoff(str(data))
    assert staged_only["ok"] is True and staged_only["counts"]["staged"] == 1

    apply_ingest(capsule["capsule_dir"], str(kb))
    after = handoff(str(data), str(kb))
    assert after["counts"] == {"pending": 0, "ingested": 1, "conflict": 0, "invalid": 0}
    assert after["capsules"][0]["status"] == "ingested"
    assert list(kb.rglob("*.md")) == [Path(plan_ingest(capsule["capsule_dir"], str(kb))["target_path"])]

    (data / "part-proposals.json").write_text("{broken", encoding="utf-8")
    broken = handoff(str(data), str(kb))
    assert broken["ok"] is False and broken["proposals"]["error"]
    with pytest.raises(ValueError):
        handoff(str(tmp_path / "missing"), str(kb))


def test_cli_ingest_handoff_command(tmp_path):
    data = tmp_path / "data"
    kb = tmp_path / "kb"
    kb.mkdir()
    create_capsule(str(data), make_dissection(tmp_path), None)
    proc = subprocess.run(
        [sys.executable, "-m", "src.kb_viz_ingest", "handoff",
         "--data-dir", str(data), "--kb-root", str(kb)],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["action"] == "handoff" and payload["counts"]["pending"] == 1
    assert "kb_viz_ingest.py apply" in payload["commands"]["apply"]
    missing = subprocess.run(
        [sys.executable, "-m", "src.kb_viz_ingest", "handoff", "--data-dir", str(tmp_path / "none")],
        cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert missing.returncode == 2 and "capsules directory not found" in json.loads(missing.stdout)["error"]


# --------------------------------------------------------------------------- host / runtime / UI contracts


@pytest.mark.skipif(NODE is None, reason="Node.js is required for the host runtime contract")
def test_runtime_summarizes_staged_evolution_capsule():
    script = r"""
const r = await import(process.argv[1]);
const last = r.summarizeLastRun({
  ts: '2026-12-29T00:00:00.000Z', trigger: 'daily', query: 'DSH plugin',
  staged_capsule: { capsule_id: 'evolution-x', capsule_dir: 'C:/x/capsules/evolution-x', deduplicated: true },
  capsule_error: 'x'.repeat(400),
  recommendations: [],
});
const badCapsule = r.summarizeLastRun({ staged_capsule: 'not-an-object' });
const okCapsule = r.summarizeLastRun({ staged_capsule: { capsule_id: 123, capsule_dir: null } });
console.log(JSON.stringify({ last, badCapsule, okCapsule }));
"""
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", script, RUNTIME.as_uri()],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    capsule = result["last"]["staged_capsule"]
    assert capsule["capsule_id"] == "evolution-x"
    assert capsule["deduplicated"] is True
    assert len(result["last"]["capsule_error"]) == 300
    assert result["badCapsule"]["staged_capsule"] is None
    assert result["okCapsule"]["staged_capsule"]["capsule_id"] == "123"
    assert result["okCapsule"]["staged_capsule"]["capsule_dir"] == ""


def test_host_and_ui_contracts_for_evolution_capsule_and_polish():
    host = (ROOT / "src" / "kb_viz_host.js").read_text(encoding="utf-8")
    for token in [
        "'evolution-capsule'", "evolutionStageCapsule", "staged_capsule",
        "capsule_error", "writeEvolutionRun", "evolution-capsule",
    ]:
        assert token in host, token
    read_actions = host.split("const DEVOUR_READ_ACTIONS = new Set([", 1)[1].split("]);", 1)[0]
    assert "'evolution-capsule'" not in read_actions
    assert "shell: true" not in host

    client = (ROOT / "src" / "kb_viz_client.js").read_text(encoding="utf-8")
    for token in [
        "CopyTextButton", "KBV_CSS", "kbv-card", "kbv-link", "kbv-btn", "kbv-row",
        "evolutionCapsule", "action: 'evolution-capsule'", "生成进化胶囊",
        "metaProviders", "正在检索市场候选", "复制 plan 命令", "handoff",
        "staged_capsule", "capsule_error", "safeExternalUrl",
    ]:
        assert token in client, token
    assert "http://" not in client and "https://" not in client
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", client)

    doc = (ROOT / "docs" / "EVOLUTION-PIPELINE.md").read_text(encoding="utf-8")
    for token in ["handoff", "evolution-capsule", "max_workers", "dailyEvolution", "WorkBuddy"]:
        assert token in doc, token
