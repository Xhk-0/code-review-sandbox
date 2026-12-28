"""Round 5: hardening for market links, bounded proposals, handoff and evolution context.

All transports are injected; no network or model call is performed.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from src import kb_viz_devour, kb_viz_part_proposals
from src.kb_viz_capsule import create_market_capsule, load_verified_capsule
from src.kb_viz_evolution import EvolutionLedger
from src.kb_viz_part_proposals import propose_parts
from src.kb_viz_registry import _normalize_gitcode, _normalize_openvsx, normalize_repo

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "src" / "kb_viz_evolution_runtime.mjs"
NODE_CANDIDATES = [
    shutil.which("node"),
    r"C:\workbyddyhuanjing\env\node24\node-v24.22.3-win-x64\node.exe",
]
NODE = next((value for value in NODE_CANDIDATES if value and Path(value).is_file()), None)


def make_dissection(parts=None) -> dict:
    return {
        "name": "sample-plugin",
        "version": "1.2.0",
        "license": "MIT",
        "target": "sample",
        "source": {
            "source": "github",
            "full_name": "owner/sample-plugin",
            "html_url": "https://github.com/owner/sample-plugin",
            "license": "MIT",
        },
        "stats": {
            "files": 1, "modules": 1, "parts": len(parts or []), "tools": 0, "slots": 0,
            "routes": 0, "config": 0, "events": 0,
        },
        "risks": [],
        "parts": parts if parts is not None else [{
            "id": "tool:search", "kind": "tool", "name": "search",
            "file": "src/index.js", "line": 3, "evidence": "name: 'search'",
        }],
        "modules": [],
    }


def test_gitcode_and_github_links_never_point_to_api_or_foreign_hosts():
    api_only = _normalize_gitcode(
        {"name": "demo", "path_with_namespace": "team/demo",
         "web_url": "https://api.atomgit.com/api/v5/repos/team/demo"},
        5, "https://atomgit.com",
    )
    assert api_only["html_url"] == "https://atomgit.com/team/demo"
    assert "link-unclear" not in api_only["risks"]

    foreign = _normalize_gitcode(
        {"name": "x", "web_url": "https://evil.example/x"}, 5, "https://atomgit.com",
    )
    assert foreign["html_url"] == "" and "link-unclear" in foreign["risks"]
    assert foreign["fetchable"] is False

    id_only = _normalize_gitcode({"id": "12345", "name": "weird"}, 5, "https://atomgit.com")
    assert id_only["html_url"] == "" and "link-unclear" in id_only["risks"]
    assert id_only["fetchable"] is False

    github = normalize_repo({
        "full_name": "owner/repo", "name": "repo", "html_url": "https://evil.example/owner/repo",
        "license": {"spdx_id": "MIT"}, "default_branch": "main",
    })
    assert github["html_url"] == "https://github.com/owner/repo"
    assert "link-unclear" not in github["risks"]
    no_link = normalize_repo({"full_name": "bad name", "html_url": "javascript:alert(1)"})
    assert no_link["html_url"] == "" and "link-unclear" in no_link["risks"]

    assert "link-unclear" in _normalize_openvsx({})["risks"]


def test_market_capsule_entry_numbers_and_urls_are_defensive(tmp_path):
    capsule = create_market_capsule(str(tmp_path / "data"), "npm", "dsh", [{
        "provider": "npm", "full_name": "pkg", "stars": "7.0", "downloads": True,
        "html_url": "https://user:pass@example.com/pkg", "risks": "not-a-list",
        "license": "MIT",
    }, {
        "provider": "npm", "full_name": "pkg2", "stars": -3, "downloads": "bad",
        "html_url": "https://www.npmjs.com/package/pkg2",
    }])
    manifest = load_verified_capsule(capsule["capsule_dir"])
    first, second = manifest["entries"]
    assert first["stars"] == 7 and first["downloads"] == 0
    assert first["url"] == "" and "link-unclear" in first["risks"]
    assert second["stars"] == 0 and second["downloads"] == 0
    assert second["url"] == "https://www.npmjs.com/package/pkg2"


def test_part_proposals_are_bounded_and_validate_source_urls(tmp_path, monkeypatch):
    monkeypatch.setattr(kb_viz_part_proposals, "MAX_PROPOSALS", 2)
    data = tmp_path / "data"
    parts = [
        {"id": "tool:a", "kind": "tool", "name": "a", "file": "src/a.js", "line": 1, "evidence": "a"},
        {"id": "tool:b", "kind": "tool", "name": "b", "file": "src/b.js", "line": 2, "evidence": "b"},
        {"id": "tool:c", "kind": "tool", "name": "c", "file": "src/c.js", "line": 3, "evidence": "c"},
    ]
    dissection = make_dissection(parts)
    dissection["source"]["html_url"] = "https://user:pass@example.com/x"
    first = propose_parts(str(data), dissection, None)
    assert first["created_count"] == 2 and first["skipped_limit"] == 1
    assert first["limit_reached"] is True and first["total"] == 2
    assert first["proposals"][0]["provenance"]["source"]["url"] == ""
    assert all(row["status"] == "proposed" and row["installable"] is False for row in first["proposals"])
    second = propose_parts(str(data), dissection, None)
    assert second["created_count"] == 0 and second["reused_count"] == 2
    assert second["skipped_limit"] == 1 and second["total"] == 2
    state = json.loads((data / "part-proposals.json").read_text(encoding="utf-8"))
    assert len(state["proposals"]) == 2


def test_devour_handoff_is_read_only_and_lists_pending(tmp_path):
    data = tmp_path / "data"
    kb = tmp_path / "kb"
    kb.mkdir()
    create_market_capsule(str(data), "npm", "dsh", [{
        "provider": "npm", "full_name": "dsh-two", "html_url": "https://www.npmjs.com/package/dsh-two",
        "license": "MIT", "description": "graph", "fetchable": True, "fetch_provider": "npm",
    }])
    propose_parts(str(data), make_dissection(), None)
    args = kb_viz_devour.build_parser().parse_args([
        "handoff", "--data-dir", str(data), "--kb-root", str(kb),
    ])
    payload = kb_viz_devour.dispatch(args)
    assert payload["action"] == "handoff" and payload["ok"] is True
    assert payload["plugin_writes_kb"] is False and payload["counts"]["pending"] == 1
    assert payload["proposals"]["total"] == 1 and payload["proposals"]["installable"] == 0
    assert "kb_viz_ingest.py plan" in payload["commands"]["plan"]
    assert list(kb.rglob("*.md")) == []
    missing = kb_viz_devour.build_parser().parse_args([
        "handoff", "--data-dir", str(tmp_path / "missing"),
    ])
    empty = kb_viz_devour.dispatch(missing)
    assert empty["action"] == "handoff" and empty["capsules"] == []
    assert empty["counts"] == {"staged": 0, "invalid": 0}


def test_evolution_capsule_uses_its_own_ledger_kind(tmp_path):
    data = tmp_path / "data"
    (data / "evolution").mkdir(parents=True)
    (data / "evolution" / "last-run.json").write_text(json.dumps({
        "ts": "2026-01-01T00:00:00Z", "trigger": "daily", "query": "dsh",
        "model": {"provider": "p", "model": "m"}, "candidate_count": 1,
        "summary": "ok", "recommendations": [{
            "source": "github", "full_name": "acme/one",
            "html_url": "https://github.com/acme/one", "score": 80, "reason": "x",
        }],
        "provider_runs": [{"provider": "github", "ok": True, "count": 1}],
    }), encoding="utf-8")
    args = kb_viz_devour.build_parser().parse_args([
        "evolution-capsule", "--data-dir", str(data),
    ])
    payload = kb_viz_devour.dispatch(args)
    assert payload["action"] == "evolution-capsule"
    events = EvolutionLedger(str(data)).load()
    assert events[-1]["kind"] == "evolution-capsule"


@pytest.mark.skipif(NODE is None, reason="Node.js is required for the host runtime contract")
def test_runtime_openvsx_history_selection_and_stream_shapes():
    script = r"""
const r = await import(process.argv[1]);
const prompt = r.evolutionPrompt(
  'dsh',
  [{source:'github', full_name:'acme/one', html_url:'https://github.com/acme/one'}],
  [
    {kind:'evolution', subject:'previous scan', outcome:'planned', lesson:'prefer MIT', summary:'1 rec'},
    {kind:'noise'},
    'not-an-object',
  ],
);
const sync = await r.collectStreamText([
  '{"a":',
  {choices:[{delta:{content:'1}'}}]},
]);
let errored = false;
try {
  await r.collectStreamText((async function* () {
    yield {type:'text-delta', text:'x'};
    yield {type:'finish', reason:{kind:'error', failure:{message:'boom'}}};
  })());
} catch (error) {
  errored = String(error.message).includes('boom');
}
console.log(JSON.stringify({
  openvsx: r.MARKET_IDS.has('openvsx'),
  providers: r.normalizeEvolutionProviders('openvsx,ranked,npm,local,openvsx'),
  hasHistory: prompt.includes('Prior local ledger context') && prompt.includes('prefer MIT'),
  excludesNoise: !prompt.includes('not-an-object') && !prompt.includes('noise'),
  sync,
  errored,
  sel1: r.pickModelSelection({provider:{id:'dsh'}, model:{id:'m-1'}}),
  sel2: r.pickModelSelection({selection:{providerId:'p2', modelId:'m2'}}),
  sel3: r.pickModelSelection(null, 'override', 'model-x'),
  sel4: r.pickModelSelection('garbage'),
  history: r.normalizeEvolutionHistory({not: 'an array'}),
}));
"""
    proc = subprocess.run(
        [NODE, "--input-type=module", "-e", script, RUNTIME.as_uri()],
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["openvsx"] is True
    assert result["providers"] == ["openvsx", "ranked", "npm"]
    assert result["hasHistory"] is True and result["excludesNoise"] is True
    assert result["sync"] == '{"a":1}' and result["errored"] is True
    assert result["sel1"] == {"provider": "dsh", "model": "m-1"}
    assert result["sel2"] == {"provider": "p2", "model": "m2"}
    assert result["sel3"] == {"provider": "override", "model": "model-x"}
    assert result["sel4"] == {"provider": "", "model": ""}
    assert result["history"] == []


def test_host_and_client_contracts_for_handoff_and_openvsx():
    host = (ROOT / "src" / "kb_viz_host.js").read_text(encoding="utf-8")
    for token in [
        "pickModelSelection", "normalizeEvolutionHistory", "history_events",
        "atomicWriteSeq", "'handoff'", "openvsx", "evolutionPrompt(query, limited, history)",
    ]:
        assert token in host, token
    assert "shell: true" not in host and "eval(" not in host
    actions = host.split("const DEVOUR_ACTIONS = new Set([", 1)[1].split("]);", 1)[0]
    read_actions = host.split("const DEVOUR_READ_ACTIONS = new Set([", 1)[1].split("]);", 1)[0]
    assert "'handoff'" in actions and "'handoff'" in read_actions
    for action in ("fetch", "dissect", "plan", "capsule", "market-capsule", "propose-parts", "record"):
        assert "'" + action + "'" not in read_actions, action

    client = (ROOT / "src" / "kb_viz_client.js").read_text(encoding="utf-8")
    for token in [
        "Open VSX", "openvsx: 'Open VSX'", "doHandoff", "action=handoff",
        "WorkBuddy 交接", "WorkBuddy 只读交接包", "history_events",
    ]:
        assert token in client, token
    assert "http://" not in client and "https://" not in client
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", client)
    for read_call in ("action=search", "action=ledger", "action=kb-draft", "action=providers",
                      "action=capsules", "action=handoff"):
        assert "devourGet('" + read_call in client, read_call

    doc = (ROOT / "docs" / "EVOLUTION-PIPELINE.md").read_text(encoding="utf-8")
    for token in ["kb_viz_devour.py handoff", "openvsx", "history_events", "WorkBuddy 周期任务",
                  "apply --apply"]:
        assert token in doc, token
