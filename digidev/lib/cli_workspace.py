"""Argparse glue for the workspace-maintenance commands.

Four subcommands share one surface and one config: `compact`, `update`,
`check` (alias `doctor`) and `tune`. Dry-run is the default; `--apply` is the
only way to ask for a write.

`check` is implemented by `check.py`; `doctor` is the same engine with
`--verbose --explain` already on. The other three are still skeletons: each
resolves and reports its config, then refuses with the leaf that will
implement it.
"""

from __future__ import annotations

import json
import sys

import check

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
        if name == "check":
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
    """Resolve the workspace, report it, and refuse until the engine leaf lands."""
    command = args.workspace_command
    message = f"digidev {command}: not implemented yet (leaf {args.leaf})"
    try:
        cfg = config.load(args.workspace, budgets=args.budget)
    except config.ConfigError as exc:
        if args.json:
            print(json.dumps({"command": command, "error": str(exc)}, indent=2, sort_keys=True))
        print(f"error: {exc}", file=sys.stderr)
        return 2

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
