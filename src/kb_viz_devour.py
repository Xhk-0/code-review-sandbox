"""CLI dispatcher for dsh-kb-viz devour mode.

Actions: search / providers / fetch / dissect / plan / capsule / market-capsule /
capsules / evolution-capsule / propose-parts / proposals / ingest-plan / record /
ledger / summary / kb-draft.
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


def _capsule_module():
    try:
        from . import kb_viz_capsule
    except ImportError:
        import kb_viz_capsule
    return kb_viz_capsule


def _proposal_module():
    try:
        from . import kb_viz_part_proposals
    except ImportError:
        import kb_viz_part_proposals
    return kb_viz_part_proposals


def _ingest_module():
    try:
        from . import kb_viz_ingest
    except ImportError:
        import kb_viz_ingest
    return kb_viz_ingest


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


def _content_runner(args):
    """Shorter, non-retrying gh calls for individual file contents."""
    proxy = getattr(args, "gh_proxy", "") or ""
    registry = _registry_module()
    return lambda command, argv: registry.run_gh(
        command, argv, timeout=15, retries=1, proxy=proxy,
    )


def _market(args):
    registry = _registry_module()
    return registry.MarketRegistry(
        config_path=getattr(args, "markets_config", ""),
        gh_command=getattr(args, "gh", "gh"),
        runner=_runner(args),
        content_runner=_content_runner(args),
        cache_dir=str(Path(_data_dir(args)) / "cache"),
        proxy=getattr(args, "market_proxy", "") or "",
    )


def _record(args, ledger, kind: str, subject: str, summary: str, outcome: str = "info",
            lesson: str = "", refs=None) -> None:
    if getattr(args, "no_record", False) or ledger is None:
        return
    ledger.append(kind, subject, summary, outcome, lesson, refs)


def _fetch_repo(args, repo: str) -> dict:
    provider = (getattr(args, "provider", "") or "github").lower()
    cache_root = str(Path(_data_dir(args)) / "cache")
    return _market(args).fetch(repo, cache_root, provider)


def _fetch_summary(fetched: dict) -> str:
    return "files {} failed {} skipped {} truncated={}".format(
        len(fetched["files"]), len(fetched.get("failed") or []),
        len(fetched.get("skipped") or []), fetched["truncated"],
    )


def _resolve_target(args, ledger, record: bool = True) -> tuple[Path, dict | None]:
    if getattr(args, "target", None):
        return Path(args.target).expanduser(), None
    repo = getattr(args, "repo", None)
    if not repo:
        raise ValueError("target or repo is required")
    _require(args, "devour-registry")
    fetched = _fetch_repo(args, repo)
    if record:
        _record(
            args, ledger, "fetch", repo, _fetch_summary(fetched),
            "success", refs=[fetched["root"]],
        )
    return Path(fetched["root"]), fetched


def _action_search(args, ledger) -> dict:
    _require(args, "devour-registry")
    provider = args.provider or "github"
    plugins_root = args.plugins_root or str(
        Path.home() / ".dsh" / "profiles" / "desktop" / "node_modules"
    )
    market = _market(args)
    results = market.search(provider, args.query, args.limit, plugins_root=plugins_root)
    refs = [item.get("html_url") or item.get("path") for item in results[:5]]
    _record(args, ledger, "search", args.query or provider,
            "{} result(s) via {}".format(len(results), provider), "info", refs=refs)
    return {"action": "search", "provider": provider, "query": args.query,
            "results": results, "count": len(results), "providers": market.providers(),
            "meta": market.last_meta}


def _action_providers(args, ledger) -> dict:
    _require(args, "devour-registry")
    return {"action": "providers", "providers": _market(args).providers()}


def _action_fetch(args, ledger) -> dict:
    if not args.repo:
        raise ValueError("repo is required")
    _require(args, "devour-registry")
    fetched = _fetch_repo(args, args.repo)
    _record(args, ledger, "fetch", args.repo, _fetch_summary(fetched),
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


def _selected_parts(args, dissection: dict) -> list[dict]:
    dissect = _dissect_module()
    selection = getattr(args, "parts", "") or getattr(args, "focus", "")
    if not selection:
        return dissection.get("parts") or []
    selected = dissect.select_parts(dissection, selection)
    if not selected:
        raise ValueError("no parts selected")
    return selected


def _action_capsule(args, ledger) -> dict:
    _require(args, "devour-kbdraft")
    dissect = _dissect_module()
    target, _fetched = _resolve_target(args, ledger)
    dissection = dissect.dissect_plugin(str(target))
    selected = _selected_parts(args, dissection)
    capsule = _capsule_module().create_capsule(_data_dir(args), dissection, selected)
    _record(
        args, ledger, "capsule", dissection.get("name") or str(target),
        "{} part(s), digest {}".format(len(selected), capsule["manifest"]["content_sha256"][:12]),
        "success", refs=[capsule["capsule_dir"]],
    )
    return capsule


def _action_propose_parts(args, ledger) -> dict:
    _require(args, "devour-plan")
    dissect = _dissect_module()
    target, _fetched = _resolve_target(args, ledger)
    dissection = dissect.dissect_plugin(str(target))
    selected = _selected_parts(args, dissection)
    result = _proposal_module().propose_parts(_data_dir(args), dissection, selected)
    _record(
        args, ledger, "part-proposal", dissection.get("name") or str(target),
        "created {} / reused {}".format(result["created_count"], result["reused_count"]),
        "proposed", refs=[str(Path(_data_dir(args)) / "part-proposals.json")],
    )
    result["action"] = "propose-parts"
    return result


def _action_proposals(args, ledger) -> dict:
    _require(args, "devour-plan")
    return _proposal_module().list_proposals(_data_dir(args))


def _action_capsules(args, ledger) -> dict:
    _require(args, "devour-kbdraft")
    return _capsule_module().list_capsules(_data_dir(args), args.limit or 100)


def _action_market_capsule(args, ledger) -> dict:
    _require(args, "devour-kbdraft")
    _require(args, "devour-registry")
    provider = args.provider or "github"
    query = str(args.query or "").strip()
    if not query:
        raise ValueError("query is required")
    plugins_root = args.plugins_root or str(
        Path.home() / ".dsh" / "profiles" / "desktop" / "node_modules"
    )
    market = _market(args)
    results = market.search(provider, query, args.limit, plugins_root=plugins_root)
    capsule = _capsule_module().create_market_capsule(
        _data_dir(args), provider, query, results,
    )
    _record(
        args, ledger, "market-capsule", provider + ":" + query,
        "{} result(s), digest {}".format(len(results), capsule["manifest"]["content_sha256"][:12]),
        "success", refs=[capsule["capsule_dir"]],
    )
    capsule["provider"] = provider
    capsule["query"] = query
    capsule["result_count"] = len(results)
    capsule["meta"] = market.last_meta
    return capsule


def _action_evolution_capsule(args, ledger) -> dict:
    _require(args, "devour-kbdraft")
    run_path = Path(
        getattr(args, "run", "") or (Path(_data_dir(args)) / "evolution" / "last-run.json")
    ).expanduser()
    try:
        stat = run_path.stat()
    except OSError as exc:
        raise ValueError("evolution run artifact not found: " + str(run_path)) from exc
    if not run_path.is_file() or stat.st_size > 2 * 1024 * 1024:
        raise ValueError("evolution run artifact must be a JSON file under 2 MiB")
    try:
        run = json.loads(run_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("evolution run artifact is not valid JSON") from exc
    if not isinstance(run, dict):
        raise ValueError("evolution run artifact must be a JSON object")
    capsule = _capsule_module().create_evolution_capsule(_data_dir(args), run)
    _record(
        args, ledger, "evolution-capsule",
        "evolution: " + str(run.get("query") or "")[:160],
        "{} recommendation(s), digest {}".format(
            len(capsule["manifest"].get("recommendations") or []),
            capsule["manifest"]["content_sha256"][:12],
        ),
        "success", refs=[capsule["capsule_dir"]],
    )
    capsule["action"] = "evolution-capsule"
    return capsule


def _action_handoff(args, ledger) -> dict:
    """Read-only WorkBuddy handoff packet; never writes the knowledge base."""
    _require(args, "devour-kbdraft")
    return _ingest_module().handoff(
        _data_dir(args),
        getattr(args, "kb_root", "") or "",
        getattr(args, "target_dir", "") or "dsh-kb-viz/ingested",
    )


def _action_ingest_plan(args, ledger) -> dict:
    _require(args, "devour-kbdraft")
    capsule_module = _capsule_module()
    manifest = capsule_module.load_verified_capsule(args.capsule)
    if args.kb_root:
        plan = _ingest_module().plan_ingest(
            args.capsule, args.kb_root, args.target_dir,
        )
        return plan
    return {
        "ok": True,
        "action": "ingest-plan",
        "capsule_id": manifest["capsule_id"],
        "source": manifest.get("source") or {},
        "verified": True,
        "dry_run": True,
        "notice": "Plugin host never writes the knowledge base; WorkBuddy must run the separate CLI.",
        "command": "python src/kb_viz_ingest.py plan \"{}\" --kb-root <知识库根目录>".format(args.capsule),
        "apply_command": "python src/kb_viz_ingest.py apply \"{}\" --kb-root <知识库根目录> --apply".format(
            args.capsule,
        ),
    }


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
    search.add_argument(
        "--provider", default="github",
        choices=["github", "gitcode", "dshmarket", "npm", "openvsx", "ranked", "local"],
    )
    search.add_argument("--query", default="")
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--gh", default="gh")
    search.add_argument("--gh-proxy", default="")
    search.add_argument("--market-proxy", default="")
    search.add_argument("--markets-config", default="")
    search.add_argument("--plugins-root", default="")

    providers = sub.add_parser("providers")
    common(providers)
    providers.add_argument("--gh", default="gh")
    providers.add_argument("--gh-proxy", default="")
    providers.add_argument("--market-proxy", default="")
    providers.add_argument("--markets-config", default="")

    market_capsule = sub.add_parser("market-capsule")
    common(market_capsule)
    market_capsule.add_argument(
        "--provider", default="github",
        choices=["github", "gitcode", "dshmarket", "npm", "openvsx", "ranked", "local"],
    )
    market_capsule.add_argument("--query", default="")
    market_capsule.add_argument("--limit", type=int, default=10)
    market_capsule.add_argument("--gh", default="gh")
    market_capsule.add_argument("--gh-proxy", default="")
    market_capsule.add_argument("--market-proxy", default="")
    market_capsule.add_argument("--markets-config", default="")
    market_capsule.add_argument("--plugins-root", default="")

    fetch = sub.add_parser("fetch")
    common(fetch)
    fetch.add_argument("--repo", required=True)
    fetch.add_argument("--provider", default="github", choices=["github", "gitcode", "npm"])
    fetch.add_argument("--gh", default="gh")
    fetch.add_argument("--gh-proxy", default="")
    fetch.add_argument("--market-proxy", default="")
    fetch.add_argument("--markets-config", default="")

    for name in ("dissect", "plan", "capsule", "propose-parts"):
        cmd = sub.add_parser(name)
        common(cmd)
        cmd.add_argument("--target", default="")
        cmd.add_argument("--repo", default="")
        cmd.add_argument("--provider", default="github", choices=["github", "gitcode", "npm"])
        cmd.add_argument("--gh", default="gh")
        cmd.add_argument("--gh-proxy", default="")
        cmd.add_argument("--market-proxy", default="")
        cmd.add_argument("--markets-config", default="")
        cmd.add_argument("--focus", default="")
        cmd.add_argument("--parts", default="")
        if name == "plan":
            cmd.add_argument("--target-root", default=None)
            cmd.add_argument("--staging", default=None)

    proposals = sub.add_parser("proposals")
    common(proposals)

    capsules = sub.add_parser("capsules")
    common(capsules)
    capsules.add_argument("--limit", type=int, default=100)

    evolution_capsule = sub.add_parser("evolution-capsule")
    common(evolution_capsule)
    evolution_capsule.add_argument(
        "--run", default="",
        help="evolution run JSON; defaults to <data-dir>/evolution/last-run.json",
    )

    ingest = sub.add_parser("ingest-plan")
    common(ingest)
    ingest.add_argument("--capsule", required=True)
    ingest.add_argument("--kb-root", default="")
    ingest.add_argument("--target-dir", default="dsh-kb-viz/ingested")

    handoff = sub.add_parser("handoff")
    common(handoff)
    handoff.add_argument("--kb-root", default="")
    handoff.add_argument("--target-dir", default="dsh-kb-viz/ingested")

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
        "providers": _action_providers,
        "fetch": _action_fetch,
        "dissect": _action_dissect,
        "plan": _action_plan,
        "capsule": _action_capsule,
        "market-capsule": _action_market_capsule,
        "capsules": _action_capsules,
        "evolution-capsule": _action_evolution_capsule,
        "propose-parts": _action_propose_parts,
        "proposals": _action_proposals,
        "ingest-plan": _action_ingest_plan,
        "handoff": _action_handoff,
        "record": _action_record,
        "ledger": _action_ledger,
        "summary": _action_summary,
        "kb-draft": _action_kb_draft,
    }
    return handlers[args.action](args, ledger)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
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
