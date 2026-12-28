"""CLI dispatcher for dsh-kb-viz devour mode.

Actions: search / fetch / dissect / plan / record / ledger / summary / kb-draft.
Every action writes its result to stdout as a single JSON object. Feature
modules are imported lazily only after the corresponding part is installed and
enabled in kb_viz_parts, so disabling a part stops its handler from loading.
Mutating actions only touch the plugin's isolated data directory.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    from . import kb_viz_parts
except ImportError:  # flat layout used by the installed plugin
    import kb_viz_parts


def _default_data_dir() -> str:
    return str(Path.home() / ".dsh" / "kb-viz-evolution")


def _data_dir(args) -> str:
    return str(Path(args.data_dir or _default_data_dir()).expanduser())


def _evolution_module():
    try:
        from . import kb_viz_evolution
    except ImportError:
        import kb_viz_evolution
    return kb_viz_evolution


def _registry_module():
    try:
        from . import kb_viz_registry
    except ImportError:
        import kb_viz_registry
    return kb_viz_registry


def _dissect_module():
    try:
        from . import kb_viz_dissect
    except ImportError:
        import kb_viz_dissect
    return kb_viz_dissect


def _replicate_module():
    try:
        from . import kb_viz_replicate
    except ImportError:
        import kb_viz_replicate
    return kb_viz_replicate


def _require(args, part_id: str) -> None:
    if not kb_viz_parts.is_active(_data_dir(args), part_id):
        raise ValueError(
            "part-disabled: 零件 {} 未安装或已停用；请用 kb_viz_parts 安装/启用".format(part_id)
        )


def _ledger_or_none(args):
    if not kb_viz_parts.is_active(_data_dir(args), "devour-ledger"):
        return None
    return _evolution_module().EvolutionLedger(_data_dir(args))


def _ledger(args):
    _require(args, "devour-ledger")
    return _evolution_module().EvolutionLedger(_data_dir(args))


def _runner(args):
    proxy = getattr(args, "gh_proxy", "") or ""
    registry = _registry_module()
    return lambda command, argv: registry.run_gh(command, argv, proxy=proxy)


def _record(args, ledger, kind: str, subject: str, summary: str, outcome: str = "info",
            lesson: str = "", refs=None) -> None:
    if getattr(args, "no_record", False) or ledger is None:
        return
    ledger.append(kind, subject, summary, outcome, lesson, refs)


def _resolve_target(args, ledger, record: bool = True) -> tuple[Path, dict | None]:
    if getattr(args, "target", None):
        return Path(args.target).expanduser(), None
    repo = getattr(args, "repo", None)
    if not repo:
        raise ValueError("target or repo is required")
    _require(args, "devour-registry")
    registry = _registry_module()
    cache_root = Path(_data_dir(args)) / "cache"
    fetched = registry.fetch_repo(args.gh, repo, str(cache_root), runner=_runner(args))
    if record:
        _record(
            args, ledger, "fetch", repo,
            "files {} failed {} truncated={}".format(
                len(fetched["files"]), len(fetched.get("failed") or []), fetched["truncated"],
            ),
            "success", refs=[fetched["root"]],
        )
    return Path(fetched["root"]), fetched


def _action_search(args, ledger) -> dict:
    _require(args, "devour-registry")
    registry = _registry_module()
    provider = args.provider or "github"
    if provider == "local":
        plugins_root = args.plugins_root or str(
            Path.home() / ".dsh" / "profiles" / "desktop" / "node_modules"
        )
        results = registry.search_local(plugins_root, args.query, args.limit)
    else:
        provider = "github"
        results = registry.search_github(args.query, args.gh, args.limit, runner=_runner(args))
    refs = [item.get("html_url") or item.get("path") for item in results[:5]]
    _record(args, ledger, "search", args.query or provider,
            "{} result(s) via {}".format(len(results), provider), "info", refs=refs)
    return {"action": "search", "provider": provider, "query": args.query,
            "results": results, "count": len(results)}


def _action_fetch(args, ledger) -> dict:
    if not args.repo:
        raise ValueError("repo is required")
    _require(args, "devour-registry")
    registry = _registry_module()
    cache_root = Path(_data_dir(args)) / "cache"
    fetched = registry.fetch_repo(args.gh, args.repo, str(cache_root), runner=_runner(args))
    _record(args, ledger, "fetch", args.repo,
            "files {} failed {} truncated={}".format(
                len(fetched["files"]), len(fetched.get("failed") or []), fetched["truncated"],
            ),
            "success", refs=[fetched["root"]])
    fetched = dict(fetched)
    fetched["action"] = "fetch"
    return fetched


def _action_dissect(args, ledger) -> dict:
    _require(args, "devour-dissect")
    dissect = _dissect_module()
    target, _fetched = _resolve_target(args, ledger)
    dissection = dissect.dissect_plugin(str(target))
    selected = dissect.select_parts(dissection, args.focus) if args.focus else []
    dissection["focus"] = args.focus or ""
    dissection["suggested_selection"] = [part.get("id") for part in selected]
    stats = dissection["stats"]
    _record(args, ledger, "dissect",
            dissection["name"] + (("/" + args.focus) if args.focus else ""),
            "parts={parts} tools={tools} slots={slots} routes={routes} config={config}".format(**stats),
            "info", refs=[dissection["target"]])
    dissection["action"] = "dissect"
    return dissection


def _action_plan(args, ledger) -> dict:
    _require(args, "devour-plan")
    dissect = _dissect_module()
    replicate = _replicate_module()
    target, _fetched = _resolve_target(args, ledger)
    dissection = dissect.dissect_plugin(str(target))
    selection = args.parts.split(",") if args.parts else (args.focus or "")
    plan = replicate.build_plan(dissection, selection, target_root=args.target_root)
    staging_root = args.staging or str(Path(_data_dir(args)) / "staging")
    staging = replicate.write_staging(plan, staging_root)
    ids = [part.get("id") for part in plan["selected"]]
    _record(args, ledger, "plan", plan["source"].get("name") or str(target),
            "selected {} part(s)".format(len(plan["selected"])), "planned",
            refs=[staging["staging_dir"]])
    return {"action": "plan", "plan": plan, "staging": staging, "selected_ids": ids}


def _action_record(args, ledger) -> dict:
    target = _ledger(args)
    event = target.append(
        args.kind, args.subject, args.summary, args.outcome, args.lesson,
        refs=[args.ref] if args.ref else None,
    )
    return {"action": "record", "event": event}


def _action_ledger(args, ledger) -> dict:
    target = _ledger(args)
    return {
        "action": "ledger",
        "summary": target.summary(),
        "events": target.load(args.limit),
    }


def _action_summary(args, ledger) -> dict:
    target = _ledger(args)
    return {
        "action": "summary",
        "summary": target.summary(),
        "playbook": target.playbook(),
    }


def _action_kb_draft(args, ledger) -> dict:
    _require(args, "devour-kbdraft")
    target = _ledger(args)
    return {"action": "kb-draft", "markdown": target.kb_draft(args.limit or 20)}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kb_viz_devour")
    sub = parser.add_subparsers(dest="action", required=True)

    def common(cmd):
        cmd.add_argument("--data-dir", default=None)
        cmd.add_argument("--no-record", action="store_true")

    search = sub.add_parser("search")
    common(search)
    search.add_argument("--provider", default="github", choices=["github", "local"])
    search.add_argument("--query", default="")
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--gh", default="gh")
    search.add_argument("--gh-proxy", default="")
    search.add_argument("--plugins-root", default="")

    fetch = sub.add_parser("fetch")
    common(fetch)
    fetch.add_argument("--repo", required=True)
    fetch.add_argument("--gh", default="gh")
    fetch.add_argument("--gh-proxy", default="")

    for name in ("dissect", "plan"):
        cmd = sub.add_parser(name)
        common(cmd)
        cmd.add_argument("--target", default="")
        cmd.add_argument("--repo", default="")
        cmd.add_argument("--gh", default="gh")
        cmd.add_argument("--gh-proxy", default="")
        cmd.add_argument("--focus", default="")
        cmd.add_argument("--parts", default="")
        if name == "plan":
            cmd.add_argument("--target-root", default=None)
            cmd.add_argument("--staging", default=None)

    record = sub.add_parser("record")
    common(record)
    record.add_argument("--kind", required=True)
    record.add_argument("--subject", required=True)
    record.add_argument("--summary", default="")
    record.add_argument("--outcome", default="info")
    record.add_argument("--lesson", default="")
    record.add_argument("--ref", default="")

    for name in ("ledger", "summary", "kb-draft"):
        cmd = sub.add_parser(name)
        common(cmd)
        cmd.add_argument("--limit", type=int, default=0 if name == "ledger" else 20)
    return parser


def dispatch(args) -> dict:
    ledger = _ledger_or_none(args)
    handlers = {
        "search": _action_search,
        "fetch": _action_fetch,
        "dissect": _action_dissect,
        "plan": _action_plan,
        "record": _action_record,
        "ledger": _action_ledger,
        "summary": _action_summary,
        "kb-draft": _action_kb_draft,
    }
    return handlers[args.action](args, ledger)


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        payload = dispatch(args)
    except Exception as exc:  # surfaced to the host as structured JSON
        payload = {"action": getattr(args, "action", None), "error": str(exc)}
        print(json.dumps(payload, ensure_ascii=False))
        return 2
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
