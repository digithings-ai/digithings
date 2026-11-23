"""Argparse glue for the workspace-maintenance commands.

Four subcommands share one surface and one config: `compact`, `update`,
`check` (alias `doctor`) and `tune`. Dry-run is the default; `--apply` is the
only way to ask for a write.

`compact` is implemented by `compact.py`; `check` by `check.py`, and `doctor`
is the same engine with `--verbose --explain` already on; `update` by
`update.py`; `tune` by `tune.py`, which classifies every proposal and applies
only T0.
"""

from __future__ import annotations

import json
import sys

import check
import compact
import tune
import update

import config

# Subcommand -> the leaf that implements its engine. The message is the
# contract a caller can read: nothing writes until that leaf exists.
LEAVES = {"compact": "L2", "check": "L3", "update": "L4", "tune": "L5"}

HELP = {
    "compact": "compress the instruction set to its line budget; changes nothing by default",
    "update": "re-derive generated files from their sources; changes nothing by default",
    "check": "find broken links, stale rules, budget overruns and drift",
    "tune": "turn evidence into instruction proposals, classified by risk",
}
DOCTOR_HELP = "check --verbose --explain: the full report, with the fix for each finding"

OUTPUT_HELP = "one JSON object on stdout"
WORKSPACE_HELP = f"workspace root; default: nearest ancestor holding {config.TOML_NAME}"
DRY_RUN_HELP = "report the change and write nothing (default)"
APPLY_HELP = "write the change through the sanctioned path and log it"
BUDGET_HELP = "override a line budget, e.g. policy=60 or pages=90; repeatable"
QUIET_HELP = "no human summary; errors still print"
VERBOSE_HELP = "add the per-class tally to the human summary"
EXPLAIN_HELP = "add the fix command to every finding"
CHECK_HELP = "report drift and write nothing (the default; kept for scripts)"


def add_common_flags(parser):
    """The six flags every maintenance command takes."""
    parser.add_argument("--workspace", default=None, metavar="DIR", help=WORKSPACE_HELP)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--dry-run", dest="dry_run", action="store_true", help=DRY_RUN_HELP)
    choice.add_argument("--apply", dest="dry_run", action="store_false", help=APPLY_HELP)
    parser.add_argument("--json", action="store_true", help=OUTPUT_HELP)
    parser.add_argument("--budget", action="append", default=[], metavar="NAME=N", help=BUDGET_HELP)
    parser.add_argument("--quiet", action="store_true", help=QUIET_HELP)
    parser.set_defaults(dry_run=True)


def _add_report_flags(parser):
    parser.add_argument("--verbose", action="store_true", help=VERBOSE_HELP)
    parser.add_argument("--explain", action="store_true", help=EXPLAIN_HELP)


def add_subcommands(subparsers):
    """Register the four commands (and the `doctor` alias) on the parser group."""
    for name, leaf in LEAVES.items():
        # `check` and `update` are registered below with their own flags.
        if name in {"check", "update"}:
            continue
        parser = subparsers.add_parser(name, help=HELP[name])
        add_common_flags(parser)
        parser.set_defaults(func=cmd_workspace, workspace_command=name, leaf=leaf)

    report = subparsers.add_parser("check", help=HELP["check"])
    add_common_flags(report)
    _add_report_flags(report)
    report.set_defaults(
        func=cmd_check, workspace_command="check", leaf="L3", verbose=False, explain=False
    )

    # doctor is the same engine with both report flags on, spelled as its own
    # parser so the defaults are the definition rather than a special case.
    doctor = subparsers.add_parser("doctor", help=DOCTOR_HELP)
    add_common_flags(doctor)
    _add_report_flags(doctor)
    doctor.set_defaults(
        func=cmd_check, workspace_command="check", leaf="L3", verbose=True, explain=True
    )

    # `--check` spells out the default, so a script can say what it means.
    sync = subparsers.add_parser("update", help=HELP["update"])
    add_common_flags(sync)
    sync.add_argument("--check", action="store_true", help=CHECK_HELP)
    sync.set_defaults(func=cmd_update, workspace_command="update", leaf="L4", check=False)


def cmd_update(args):
    """Report drift (default), or apply it; exit 0 clean, 1 drift, 2 refused."""
    try:
        cfg = config.load(args.workspace, budgets=args.budget)
        if args.dry_run or args.check:
            result = update.plan(cfg)
        else:
            result = update.apply(cfg)
    except update.UpdateError as exc:
        mode = "apply" if not args.dry_run else "dry-run"
        if args.json:
            print(
                json.dumps(
                    {
                        "command": "update",
                        "mode": mode,
                        "status": exc.status,
                        "error": str(exc),
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except config.ConfigError as exc:
        _error("update", args.json, str(exc), status="refused")
        return 2

    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    elif not args.quiet:
        print(update.render(result))
    return update.exit_code(result)


def cmd_check(args):
    """Report findings; exit 1 when there is at least one, 0 when clean."""
    try:
        cfg = config.load(args.workspace, budgets=args.budget)
        result = check.run(cfg, verbose=args.verbose, explain=args.explain)
    except config.ConfigError as exc:
        if args.json:
            print(json.dumps({"command": "check", "error": str(exc)}, indent=2, sort_keys=True))
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    elif not args.quiet:
        print(check.render(result, verbose=args.verbose, explain=args.explain))
    return 0 if result["clean"] else 1


def cmd_workspace(args):
    """Resolve the workspace, run the engine or refuse until its leaf lands."""
    command = args.workspace_command
    try:
        cfg = config.load(args.workspace, budgets=args.budget)
    except config.ConfigError as exc:
        _error(command, args.json, str(exc))
        return 2

    if command == "compact":
        return _compact(args, cfg)
    if command == "tune":
        return _tune(args, cfg)

    message = f"digidev {command}: not implemented yet (leaf {args.leaf})"
    if args.json:
        print(
            json.dumps(
                {
                    "command": command,
                    "workspace": str(cfg.root),
                    "config": cfg.as_dict(),
                    "dry_run": bool(args.dry_run),
                    "leaf": args.leaf,
                    "status": "not implemented",
                },
                indent=2,
                sort_keys=True,
            )
        )
    elif not args.quiet:
        print(f"workspace  {cfg.root}")
        print(f"mode       {'dry-run (default)' if args.dry_run else 'apply (--apply)'}")
        print(f"config     {cfg.source}: instruction root {cfg.instruction_root}")
    print(message, file=sys.stderr)
    return 2


def _error(command, as_json, message, **extra):
    if as_json:
        payload = {"command": command, "error": message}
        payload.update(extra)
        print(json.dumps(payload, indent=2, sort_keys=True))
    print(f"error: {message}", file=sys.stderr)


def _render_compact(plan, applied, dry_run):
    for entry in plan["files"]:
        mark = "OVER" if entry["file"] in plan["over_budget"] else "ok"
        before, after = entry["before"], entry["after"]
        print(
            f"{entry['file']}  {before['lines']} -> {after['lines']} lines, "
            f"{before['bytes']} -> {after['bytes']} bytes  ({mark})"
        )
        diff = plan["diffs"].get(entry["file"])
        if diff:
            print(diff, end="" if diff.endswith("\n") else "\n")
        for kept in entry["kept_over_budget"]:
            print(f"  kept, over budget: line {kept['line']}: {kept['text']}")
    if dry_run:
        print("dry-run: nothing written (pass --apply to write)")
    else:
        print(f"applied: {len(applied)} file(s)")


def _compact(args, cfg):
    try:
        plan = compact.plan_workspace(cfg)
    except compact.CompactError as exc:
        _error("compact", args.json, str(exc), dry_run=bool(args.dry_run))
        return 2

    applied = []
    if not args.dry_run:
        try:
            applied = compact.apply(plan, cfg)
        except compact.WriteRefused as exc:
            _error("compact", args.json, str(exc), dry_run=False, refused=True)
            return 2
        except compact.CompactError as exc:
            _error("compact", args.json, str(exc), dry_run=False)
            return 2

    if args.json:
        print(
            json.dumps(
                {
                    "command": "compact",
                    "workspace": str(cfg.root),
                    "config": cfg.as_dict(),
                    "dry_run": bool(args.dry_run),
                    "files": plan["files"],
                    "over_budget": plan["over_budget"],
                    "diffs": plan["diffs"],
                    "applied": applied,
                    "status": "over budget" if plan["over_budget"] else "within budget",
                },
                indent=2,
                sort_keys=True,
            )
        )
    elif not args.quiet:
        _render_compact(plan, applied, args.dry_run)

    return 1 if plan["over_budget"] else 0


def _tune_evidence(item):
    evidence = item["evidence"]
    if "counter" in evidence:
        return f"counter:{evidence['counter']}={evidence.get('value')}"
    return f"{evidence['file']}:{evidence['line']}"


def _render_tune(plan, applied, dry_run, refused=None):
    for item in plan["proposals"]:
        if item["card"]:
            card = item["card"]
            print(card, end="" if card.endswith("\n") else "\n")
            continue
        print(f"{item['tier']}  {item['file']}")
        print(f"why       {item['why']}")
        print(f"evidence  {_tune_evidence(item)}")
        print(
            f"diffstat  {item['diffstat']['lines']} line(s), "
            f"{item['diffstat']['characters']} character(s)"
        )
        diff = item["diff"]
        print(diff, end="" if diff.endswith("\n") else "\n")
    if refused:
        return
    if dry_run:
        print("dry-run: nothing written (pass --apply to write)")
    else:
        print(f"applied: {len(applied)} file(s)")


def _tune(args, cfg):
    """Propose, classify, and apply only T0; T1/T2 are cards, never writes."""
    try:
        plan = tune.plan(cfg)
    except tune.TuneError as exc:
        _error("tune", args.json, str(exc), dry_run=bool(args.dry_run), status="refused")
        return 2

    mode = "apply" if not args.dry_run else "dry-run"
    applied, refused = [], None
    if not args.dry_run:
        try:
            applied = tune.apply(plan, cfg)
        except tune.TuneRefused as exc:
            refused = str(exc)
        except tune.TuneError as exc:
            _error("tune", args.json, str(exc), dry_run=False, status="refused")
            return 2

    if refused:
        status = "refused"
    elif applied:
        status = "applied"
    elif plan["proposals"]:
        status = "proposals"
    else:
        status = "clean"

    if applied:
        for item in plan["proposals"]:
            item["applied"] = item["file"] in applied

    payload = {
        "command": "tune",
        "workspace": plan["workspace"],
        "config": cfg.as_dict(),
        "mode": mode,
        "dry_run": bool(args.dry_run),
        "counters": plan["counters"],
        "counters_error": plan["counters_error"],
        "proposals": plan["proposals"],
        "applied": applied,
        "status": status,
        "totals": plan["totals"],
    }
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    elif not args.quiet:
        _render_tune(plan, applied, args.dry_run, refused)

    if refused:
        print(f"refused: {refused}", file=sys.stderr)
        return 2
    return 0
