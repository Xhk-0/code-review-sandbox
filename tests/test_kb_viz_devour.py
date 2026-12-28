"""Synthetic-fixture tests for the devour (dissect / replicate / evolve) modules."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from src.kb_viz_dissect import dissect_plugin, select_parts
from src.kb_viz_evolution import EvolutionLedger
from src.kb_viz_registry import fetch_repo, run_gh, search_github, search_local
from src.kb_viz_replicate import build_plan, write_staging

REPO = Path(__file__).resolve().parents[1]


def make_plugin(base: Path) -> Path:
    root = base / "fake-plugin"
    (root / "src").mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({
        "name": "fake-plugin",
        "version": "1.2.3",
        "description": "demo DSH plugin",
        "license": "MIT",
        "main": "src/index.js",
        "exports": {".": "./src/index.js", "./client": "./src/client.js"},
        "peerDependencies": {"@deepseek-ai/cordis": "^4.0.0"},
        "dsh": {"bundle": {"patch": "./cordis.patch.yml"}, "client": {"platform": "web"}},
        "scripts": {"postinstall": "echo hi"},
    }, ensure_ascii=False), encoding="utf-8")
    (root / "cordis.patch.yml").write_text(
        "- insert:\n    - id: fake-plugin\n      name: fake-plugin\n", encoding="utf-8",
    )
    (root / "src" / "index.js").write_text(
        "import Schema from '@deepseek-ai/schemastery';\n"
        "import { defineTool } from '@deepseek-ai/dsh-tools';\n"
        "const ROUTE = '/plugins/fake';\n"
        "export const Config = Schema.object({\n"
        "  root: Schema.string().default('x'),\n"
        "  cacheMs: Schema.number().default(1),\n"
        "});\n"
        "export function apply(ctx) {\n"
        "  ctx.tools.register(defineTool({\n"
        "    name: 'fake_tool',\n"
        "    description: 'demo',\n"
        "    parameters: {},\n"
        "    execute: async () => 'ok',\n"
        "  }));\n"
        "  ctx.webServer.register({ kind: 'prefix', path: ROUTE, handler: async () => true });\n"
        "}\n",
        encoding="utf-8",
    )
    (root / "src" / "client.js").write_text(
        "const PANEL_ID = 'fake-panel';\n"
        "export function apply(ctx) {\n"
        "  ctx.slots.register({ name: 'sidebar.panellist', id: PANEL_ID, order: 3 }, () => null);\n"
        "  ctx.slots.register({ name: 'main', key: PANEL_ID }, () => null);\n"
        "}\n",
        encoding="utf-8",
    )
    return root


def test_dissect_plugin_parts_and_risks(tmp_path):
    root = make_plugin(tmp_path)
    result = dissect_plugin(str(root))
    assert result["name"] == "fake-plugin"
    assert result["license"] == "MIT"
    assert result["rows"][0]["id"] == "fake-plugin"
    stats = result["stats"]
    assert stats["tools"] == 1
    assert stats["slots"] == 2
    assert stats["routes"] == 1
    assert stats["config"] == 2
    ids = {part["id"] for part in result["parts"]}
    assert {"tool:fake_tool", "route:/plugins/fake", "config:root", "config:cacheMs"} <= ids
    assert any(part["kind"] == "slot" and part["name"].startswith("main:") for part in result["parts"])
    assert "install-script" in result["risks"]
    assert result["modules"]
    assert all("sha256" in module or module["kind"] == "binary" for module in result["modules"])


def test_select_parts_exact_and_focus(tmp_path):
    result = dissect_plugin(str(make_plugin(tmp_path)))
    exact = select_parts(result, ["tool:fake_tool"])
    assert [part["id"] for part in exact] == ["tool:fake_tool"]
    route = select_parts(result, "route")
    assert route and all(part["kind"] == "route" for part in route)
    assert select_parts(result, "") == []


def test_dissect_register_form_tools_and_const_slots(tmp_path):
    root = tmp_path / "reg-plugin"
    (root / "lib").mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({
        "name": "reg-plugin", "version": "0.1.0", "license": "MIT", "dsh": {"bundle": {}},
    }), encoding="utf-8")
    (root / "lib" / "index.js").write_text(
        "function apply(ctx) {\n  ctx.tools.register({ name: 'plain_tool', description: 'x' });\n}\n",
        encoding="utf-8",
    )
    (root / "lib" / "client.js").write_text(
        "const PANEL_ID = 'real-panel';\nctx.slots.register({ name: 'main', key: PANEL_ID }, () => null);\n",
        encoding="utf-8",
    )
    result = dissect_plugin(str(root))
    ids = {part["id"] for part in result["parts"]}
    assert "tool:plain_tool" in ids
    assert "slot:main:real-panel" in ids


def test_dissect_exact_routes_and_events(tmp_path):
    root = tmp_path / "exotic-plugin"
    (root / "lib").mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({
        "name": "exotic-plugin", "version": "0.0.1", "license": "MIT", "dsh": {"bundle": {}},
    }), encoding="utf-8")
    (root / "lib" / "index.js").write_text(
        "export default { apply(root) {\n"
        "  root.on('webserver/index-inject', () => {});\n"
        "  registerRoute({ kind: 'exact', path: '/dsh-exotic/image.png', handler: () => {} });\n"
        "} };\n",
        encoding="utf-8",
    )
    result = dissect_plugin(str(root))
    ids = {part["id"] for part in result["parts"]}
    assert "route:/dsh-exotic/image.png" in ids
    assert "event:webserver/index-inject" in ids
    assert result["stats"]["fallback_modules"] is False


def test_dissect_falls_back_to_module_parts(tmp_path):
    root = tmp_path / "opaque-plugin"
    (root / "lib").mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({
        "name": "opaque-plugin", "version": "0.0.1", "license": "MIT", "dsh": {"bundle": {}},
    }), encoding="utf-8")
    (root / "lib" / "index.js").write_text("export default { apply() { return 1 } };\n", encoding="utf-8")
    result = dissect_plugin(str(root))
    assert result["stats"]["parts"] >= 1
    assert result["stats"]["fallback_modules"] is True
    assert any(part["id"] == "module:lib/index.js" for part in result["parts"])


def test_run_gh_rejects_batch_wrapper():
    with pytest.raises(ValueError):
        run_gh("C:/tools/gh-proxy.cmd", ["api", "user"])


class _Proc:
    def __init__(self, code, out, err):
        self.returncode = code
        self.stdout = out
        self.stderr = err


def test_run_gh_retries_transient_failure(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if len(calls) < 3:
            return _Proc(1, b"", b"Get https://api.github.com/x: EOF")
        return _Proc(0, b'{"ok": true}', b"")

    monkeypatch.setattr("src.kb_viz_registry.subprocess.run", fake_run)
    monkeypatch.setattr("src.kb_viz_registry.time.sleep", lambda seconds: None)
    assert run_gh("gh", ["api", "user"]) == '{"ok": true}'
    assert len(calls) == 3


def test_run_gh_does_not_retry_auth_failure(monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return _Proc(1, b"", b"HTTP 401: Bad credentials")

    monkeypatch.setattr("src.kb_viz_registry.subprocess.run", fake_run)
    with pytest.raises(RuntimeError):
        run_gh("gh", ["api", "user"])
    assert len(calls) == 1


def test_fetch_repo_records_file_failure_and_continues(tmp_path):
    def fake_runner(command, args, timeout=40):
        endpoint = args[-1]
        if endpoint == "repos/o/r":
            return json.dumps({"default_branch": "main", "license": {"spdx_id": "MIT"}})
        if endpoint.startswith("repos/o/r/git/trees/"):
            return json.dumps({"tree": [
                {"path": "package.json", "type": "blob", "size": 20},
                {"path": "src/index.js", "type": "blob", "size": 20},
            ]})
        if "/contents/package.json" in endpoint:
            return '{"name": "r"}'
        if "/contents/src/index.js" in endpoint:
            raise RuntimeError("EOF")
        return ""

    result = fetch_repo("gh", "o/r", str(tmp_path / "cache"), runner=fake_runner)
    assert result["files"] == ["package.json"]
    assert result["failed"][0]["path"] == "src/index.js"
    assert (Path(result["root"]) / "package.json").is_file()


def test_search_github_normalizes_and_flags():
    calls = []

    def fake_runner(command, args, timeout=40):
        calls.append((command, args))
        return json.dumps({"items": [{
            "full_name": "owner/repo", "name": "repo", "owner": {"login": "owner"},
            "description": "dsh plugin", "stargazers_count": 12,
            "license": {"spdx_id": "MIT"}, "archived": True, "fork": False,
            "html_url": "https://github.com/owner/repo", "default_branch": "main",
        }]})

    results = search_github("dsh plugin", "gh", 5, runner=fake_runner)
    assert results[0]["full_name"] == "owner/repo"
    assert results[0]["stars"] == 12
    assert "archived" in results[0]["risks"]
    endpoint = calls[0][1][1]
    assert endpoint.startswith("search/repositories?q=dsh%20plugin")
    with pytest.raises(ValueError):
        search_github("  ", "gh", 5, runner=fake_runner)


def test_search_local(tmp_path):
    make_plugin(tmp_path)
    results = search_local(str(tmp_path), "demo")
    assert len(results) == 1
    assert results[0]["source"] == "local"
    assert results[0]["path"].endswith("fake-plugin")
    assert search_local(str(tmp_path), "nonexistent-xyz") == []
    with pytest.raises(ValueError):
        search_local(str(tmp_path / "missing"), "demo")


def test_fetch_repo_skips_unsafe_and_binary(tmp_path):
    seen = []

    def fake_runner(command, args, timeout=40):
        endpoint = args[-1]
        seen.append(endpoint)
        if endpoint == "repos/o/r":
            return json.dumps({
                "default_branch": "main", "html_url": "https://github.com/o/r",
                "license": {"spdx_id": "MIT"},
            })
        if endpoint.startswith("repos/o/r/git/trees/"):
            return json.dumps({"tree": [
                {"path": "package.json", "type": "blob", "size": 20},
                {"path": "src/index.js", "type": "blob", "size": 20},
                {"path": "lib/big.js", "type": "blob", "size": 500000},
                {"path": "node_modules/x/index.js", "type": "blob", "size": 10},
                {"path": "../evil.txt.md", "type": "blob", "size": 10},
                {"path": "addon/native.node", "type": "blob", "size": 10},
                {"path": "huge.js", "type": "blob", "size": 5000000},
                {"path": "src", "type": "tree"},
            ]})
        if "/contents/package.json" in endpoint:
            return '{"name": "r", "license": "MIT"}'
        if "/contents/src/index.js" in endpoint:
            return "export const x = 1;"
        if "/contents/lib/big.js" in endpoint:
            return "export const big = 1;"
        return ""

    result = fetch_repo("gh", "o/r", str(tmp_path / "cache"), runner=fake_runner)
    assert result["files"] == ["package.json", "lib/big.js", "src/index.js"]
    root = Path(result["root"])
    assert (root / "package.json").is_file()
    assert (root / "src" / "index.js").read_text(encoding="utf-8") == "export const x = 1;"
    assert (root / "lib" / "big.js").read_text(encoding="utf-8") == "export const big = 1;"
    assert not (root.parent / "evil.txt.md").exists()
    assert (root / "_source.json").is_file()
    assert all("evil" not in endpoint for endpoint in seen)
    with pytest.raises(ValueError):
        fetch_repo("gh", "not a repo", str(tmp_path / "cache"), runner=fake_runner)


def test_build_plan_and_staging(tmp_path):
    root = make_plugin(tmp_path)
    dissection = dissect_plugin(str(root))
    plan = build_plan(dissection, ["tool:fake_tool"], target_root="dsh-kb-viz")
    assert plan["applied"] is False
    assert [part["id"] for part in plan["selected"]] == ["tool:fake_tool"]
    assert len(plan["steps"]) == 7
    assert "defineTool" in plan["selected"][0]["excerpt"]
    assert any("source-risk" in warning for warning in plan["warnings"])
    assert not any("license-unclear" in warning for warning in plan["warnings"])
    staging = write_staging(plan, str(tmp_path / "staging"))
    dest = Path(staging["staging_dir"])
    assert (dest / "plan.json").is_file()
    draft = (dest / "DRAFT.md").read_text(encoding="utf-8")
    assert "复刻计划草案" in draft and "fake_tool" in draft
    with pytest.raises(ValueError):
        build_plan(dissection, [])


def test_evolution_ledger_summary_and_draft(tmp_path):
    ledger = EvolutionLedger(str(tmp_path / "data"))
    ledger.append("search", "dsh plugin", "2 results", "info")
    ledger.append("dissect", "fake-plugin", "parts=4", "info")
    ledger.append("plan", "fake-plugin", "selected 1", "failed", "路由冲突导致复刻失败")
    summary = ledger.summary()
    assert summary["total"] == 3
    assert summary["by_kind"]["plan"] == 1
    assert summary["by_outcome"]["failed"] == 1
    assert len(ledger.load(limit=1)) == 1
    playbook = ledger.playbook()
    assert any("路由冲突" in item for item in playbook)
    assert any("失败最多" in item for item in playbook)
    draft = ledger.kb_draft()
    assert "dsh-kb-viz 吞噬进化记录" in draft
    assert datetime.now().astimezone().strftime("%Y-%m-%d") in draft
    assert "fake-plugin" in draft
    assert "待确认" in draft
    with ledger.path.open("a", encoding="utf-8") as handle:
        handle.write("not json\n")
    assert ledger.summary()["total"] == 3


def run_cli(*args):
    proc = subprocess.run(
        [sys.executable, "-m", "src.kb_viz_devour", *args],
        cwd=str(REPO), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    return proc.returncode, proc.stdout


def test_cli_search_dissect_plan_ledger(tmp_path):
    make_plugin(tmp_path)
    data_dir = str(tmp_path / "data")
    code, out = run_cli("search", "--provider", "local", "--query", "demo",
                        "--plugins-root", str(tmp_path), "--data-dir", data_dir)
    assert code == 0 and json.loads(out)["count"] == 1
    code, out = run_cli("dissect", "--target", str(tmp_path / "fake-plugin"),
                        "--focus", "tool", "--data-dir", data_dir)
    payload = json.loads(out)
    assert code == 0 and payload["action"] == "dissect"
    assert payload["stats"]["tools"] == 1
    code, out = run_cli("plan", "--target", str(tmp_path / "fake-plugin"),
                        "--focus", "tool:fake_tool", "--data-dir", data_dir)
    plan_payload = json.loads(out)
    assert code == 0 and plan_payload["selected_ids"] == ["tool:fake_tool"]
    code, out = run_cli("record", "--kind", "apply", "--subject", "fake-plugin",
                        "--outcome", "success", "--lesson", "拆分后再合并更稳",
                        "--data-dir", data_dir)
    assert code == 0 and json.loads(out)["event"]["kind"] == "apply"
    code, out = run_cli("ledger", "--data-dir", data_dir, "--limit", "10")
    ledger_payload = json.loads(out)
    assert code == 0 and ledger_payload["summary"]["total"] == 4
    code, out = run_cli("summary", "--data-dir", data_dir)
    assert code == 0 and json.loads(out)["playbook"]
    code, out = run_cli("kb-draft", "--data-dir", data_dir)
    assert code == 0 and "吞噬进化记录" in json.loads(out)["markdown"]
    code, out = run_cli("dissect", "--target", str(tmp_path / "missing"), "--data-dir", data_dir)
    assert code == 2 and "error" in json.loads(out)
