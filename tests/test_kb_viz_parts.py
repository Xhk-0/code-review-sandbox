"""Synthetic-fixture tests for the dsh-kb-viz part library."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src import kb_viz_parts as parts
from src.kb_viz_parts import (
    disable, enable, install, list_parts, load_state, remove, satisfies,
)

REPO = Path(__file__).resolve().parents[1]


def custom_catalog():
    def part(pid, name, category, version, description, deps=None, conflicts=None,
             default=False, locked=False):
        return {
            "id": pid, "name": name, "category": category, "version": version,
            "description": description, "dependencies": deps or [],
            "conflicts": conflicts or [], "default_installed": default, "locked": locked,
        }

    return [
        part("a", "零件A", "基础", "1.0.0", "基础零件 A", default=True),
        part("b", "零件B", "基础", "1.2.0", "依赖 A 的零件 B",
             deps=[{"id": "a", "constraint": ">=1.0.0"}], default=True),
        part("c", "零件C", "进阶", "1.0.0", "需要更高版本 B 的零件 C",
             deps=[{"id": "b", "constraint": ">=2.0.0"}]),
        part("d", "零件D", "进阶", "2.0.0", "可选零件 D"),
        part("e", "零件E", "进阶", "1.0.0", "依赖 D 的零件 E",
             deps=[{"id": "d", "constraint": "^2.0.0"}]),
        part("x", "零件X", "冲突", "1.0.0", "与 Y 互斥的零件 X",
             conflicts=[{"id": "y", "reason": "功能互斥"}]),
        part("y", "零件Y", "冲突", "1.0.0", "与 X 互斥的零件 Y"),
        part("core", "核心", "内核", "1.0.0", "锁定核心", default=True, locked=True),
    ]


def run_cli(module, *args):
    proc = subprocess.run(
        [sys.executable, "-m", module, *args],
        cwd=str(REPO), capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    return proc.returncode, proc.stdout


def test_semver_constraints():
    assert satisfies("1.2.3", ">=1.0.0")
    assert satisfies("1.2.3", "^1.0.0")
    assert not satisfies("2.0.0", "^1.0.0")
    assert satisfies("1.2.3", "~1.2.0")
    assert not satisfies("1.3.0", "~1.2.0")
    assert satisfies("1.2.3", "")
    assert not satisfies("1.2.3", ">=2.0.0")
    with pytest.raises(ValueError):
        satisfies("x", ">=1.0.0")


def test_real_catalog_invariants():
    ids = [part["id"] for part in parts.CATALOG]
    assert len(ids) == len(set(ids))
    by_id = {part["id"]: part for part in parts.CATALOG}
    for part in parts.CATALOG:
        for dep in part.get("dependencies") or []:
            assert dep["id"] in by_id
            assert satisfies(by_id[dep["id"]]["version"], dep["constraint"])
        for conflict in part.get("conflicts") or []:
            assert conflict.get("id") in by_id

    visiting, visited = set(), set()

    def visit(pid):
        assert pid not in visiting, "dependency cycle at " + pid
        if pid in visited:
            return
        visiting.add(pid)
        for dep in by_id[pid].get("dependencies") or []:
            visit(dep["id"])
        visiting.remove(pid)
        visited.add(pid)

    for pid in ids:
        visit(pid)


def test_defaults_list_search_and_filter(tmp_path):
    catalog = custom_catalog()
    data = str(tmp_path / "data")
    listing = list_parts(data, catalog=catalog)
    assert listing["ok"] is True
    installed = {part["id"] for part in listing["parts"] if part["installed"]}
    assert installed == {"a", "b", "core"}
    assert listing["categories"] == ["基础", "进阶", "冲突", "内核"]
    by_id = {part["id"]: part for part in listing["parts"]}
    assert by_id["b"]["dependencies"][0]["id"] == "a"
    assert by_id["b"]["dependencies"][0]["satisfied"] is True
    filtered = list_parts(data, category="基础", catalog=catalog)
    assert {part["id"] for part in filtered["parts"]} == {"a", "b"}
    searched = list_parts(data, query="可选", catalog=catalog)
    assert {part["id"] for part in searched["parts"]} == {"d"}
    searched_dep = list_parts(data, query="更高版本", catalog=catalog)
    assert {part["id"] for part in searched_dep["parts"]} == {"c"}


def test_install_resolves_dependencies_and_blocks_duplicate(tmp_path):
    catalog = custom_catalog()
    data = str(tmp_path / "data")
    load_state(data, catalog)
    failed = install(data, "c", catalog)
    assert failed["ok"] is False
    assert failed["error"] == "incompatible-version"
    assert failed["dependency"] == "b"
    assert failed["installed"] == "1.2.0"
    assert "2.0.0" in failed["required"]
    ok = install(data, "e", catalog)
    assert ok["ok"] is True
    assert ok["installed"] == ["d", "e"]
    assert ok["auto_dependencies"] == ["d"]
    duplicate = install(data, "e", catalog)
    assert duplicate["ok"] is False and duplicate["error"] == "already-installed"
    unknown = install(data, "nope", catalog)
    assert unknown["ok"] is False and unknown["error"] == "unknown-part"


def test_dependency_cycle_and_missing_dependency(tmp_path):
    def make(pid, deps):
        return {
            "id": pid, "name": pid, "category": "x", "version": "1.0.0", "description": pid,
            "dependencies": deps, "conflicts": [], "default_installed": False, "locked": False,
        }

    cycle = [make("p", [{"id": "q", "constraint": ">=1.0.0"}]),
             make("q", [{"id": "p", "constraint": ">=1.0.0"}])]
    result = install(str(tmp_path / "d1"), "p", cycle)
    assert result["ok"] is False and result["error"] == "dependency-cycle"
    missing = [make("p", [{"id": "ghost", "constraint": ">=1.0.0"}])]
    result = install(str(tmp_path / "d2"), "p", missing)
    assert result["ok"] is False and result["error"] == "missing-dependency"
    assert result["dependency"] == "ghost"


def test_conflict_detection(tmp_path):
    catalog = custom_catalog()
    data = str(tmp_path / "data")
    assert install(data, "x", catalog)["ok"] is True
    conflict = install(data, "y", catalog)
    assert conflict["ok"] is False
    assert conflict["error"] == "conflict"
    assert conflict["conflicts_with"] == "x"
    state = load_state(data, catalog)
    assert "y" not in state["installed"]
    data2 = str(tmp_path / "data2")
    assert install(data2, "y", catalog)["ok"] is True
    conflict2 = install(data2, "x", catalog)
    assert conflict2["ok"] is False and conflict2["error"] == "conflict"


def test_enable_disable_dependents_and_cascade(tmp_path):
    catalog = custom_catalog()
    data = str(tmp_path / "data")
    blocked = disable(data, "a", catalog=catalog)
    assert blocked["ok"] is False and blocked["error"] == "has-dependents"
    assert blocked["dependents"] == ["b"]
    cascaded = disable(data, "a", cascade=True, catalog=catalog)
    assert cascaded["ok"] is True
    assert set(cascaded["disabled"]) == {"a", "b"}
    enable_fail = enable(data, "b", catalog)
    assert enable_fail["ok"] is False and enable_fail["error"] == "dependency-disabled"
    assert enable(data, "a", catalog)["ok"] is True
    assert enable(data, "b", catalog)["ok"] is True
    locked = disable(data, "core", catalog=catalog)
    assert locked["ok"] is False and locked["error"] == "locked"
    locked_remove = remove(data, "core", catalog=catalog)
    assert locked_remove["ok"] is False and locked_remove["error"] == "locked"


def test_remove_dependents_cascade_and_cleanup(tmp_path):
    catalog = custom_catalog()
    data = tmp_path / "data"
    assert install(str(data), "d", catalog)["ok"] is True
    assert install(str(data), "e", catalog)["ok"] is True
    (data / "parts" / "d").mkdir(parents=True, exist_ok=True)
    (data / "parts" / "d" / "keep.txt").write_text("x", encoding="utf-8")
    (data / "parts" / "e").mkdir(parents=True, exist_ok=True)
    blocked = remove(str(data), "d", catalog=catalog)
    assert blocked["ok"] is False and blocked["error"] == "has-dependents"
    assert blocked["dependents"] == ["e"]
    removed = remove(str(data), "d", cascade=True, catalog=catalog)
    assert removed["ok"] is True
    assert set(removed["removed"]) == {"d", "e"}
    assert len(removed["cleaned_paths"]) == 2
    assert not (data / "parts" / "d").exists()
    assert not (data / "parts" / "e").exists()
    state = load_state(str(data), catalog)
    assert "d" not in state["installed"] and "e" not in state["installed"]
    again = remove(str(data), "d", catalog=catalog)
    assert again["ok"] is False and again["error"] == "not-installed"


def test_installed_version_mismatch_blocks_new_dependency(tmp_path):
    def part(pid, deps, default=False):
        return {
            "id": pid, "name": pid, "category": "x", "version": "1.0.0", "description": pid,
            "dependencies": deps, "conflicts": [], "default_installed": default, "locked": False,
        }

    catalog = [part("a", [], default=True),
               part("b", [{"id": "a", "constraint": ">=1.0.0"}])]
    data = tmp_path / "data"
    load_state(str(data), catalog)
    state_path = data / "parts.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["installed"]["a"]["version"] = "0.9.0"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    result = install(str(data), "b", catalog)
    assert result["ok"] is False and result["error"] == "incompatible-version"
    assert result["installed"] == "0.9.0"


def test_state_persists_uninstall_and_reinstall(tmp_path):
    catalog = custom_catalog()
    data = str(tmp_path / "data")
    load_state(data, catalog)
    assert remove(data, "b", catalog=catalog)["ok"] is True
    listing = list_parts(data, catalog=catalog)
    by_id = {part["id"]: part for part in listing["parts"]}
    assert by_id["b"]["installed"] is False
    assert install(data, "b", catalog)["ok"] is True
    listing2 = list_parts(data, catalog=catalog)
    by_id2 = {part["id"]: part for part in listing2["parts"]}
    assert by_id2["b"]["installed"] is True and by_id2["b"]["enabled"] is True


def test_cli_list_remove_install_and_devour_gating(tmp_path):
    data = str(tmp_path / "data")
    code, out = run_cli("src.kb_viz_parts", "list", "--data-dir", data)
    listing = json.loads(out)
    assert code == 0 and listing["ok"] is True and listing["total"] >= 10
    code, out = run_cli("src.kb_viz_parts", "remove", "--data-dir", data, "--id", "view-graph")
    assert code == 0 and json.loads(out)["ok"] is True
    code, out = run_cli("src.kb_viz_parts", "install", "--data-dir", data, "--id", "view-graph")
    installed = json.loads(out)
    assert code == 0 and installed["ok"] is True and installed["installed"] == ["view-graph"]
    code, out = run_cli("src.kb_viz_parts", "remove", "--data-dir", data, "--id", "devour-kbdraft",
                        "--cascade")
    removed = json.loads(out)
    assert removed["ok"] is True and "view-devour" in removed["removed"]
    code, out = run_cli("src.kb_viz_devour", "kb-draft", "--data-dir", data)
    assert code == 2 and "part-disabled" in json.loads(out)["error"]
    code, out = run_cli("src.kb_viz_parts", "install", "--data-dir", data, "--id", "devour-kbdraft")
    assert json.loads(out)["ok"] is True
    code, out = run_cli("src.kb_viz_devour", "kb-draft", "--data-dir", data)
    payload = json.loads(out)
    assert code == 0 and "吞噬进化记录" in payload["markdown"]
