"""Argparse glue for the workspace-maintenance commands.

Four subcommands share one surface and one config: `compact`, `update`,
`check` (alias `doctor`) and `tune`. Dry-run is the default; `--apply` is the
only way to ask for a write. This leaf is the skeleton: the engines arrive in
later leaves, so each command resolves and reports its config, then refuses
with the leaf that will implement it.
"""

from __future__ import annotations

import json
import sys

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

OUTPUT_HELP = "one JSON object on stdout"
WORKSPACE_HELP = f"workspace root; default: nearest ancestor holding {config.TOML_NAME}"
DRY_RUN_HELP = "report the change and write nothing (default)"
APPLY_HELP = "write the change through the sanctioned path and log it"
BUDGET_HELP = "override a line budget, e.g. policy=60 or pages=90; repeatable"
QUIET_HELP = "no human summary; errors still print"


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


def add_subcommands(subparsers):
    """Register the four commands on the main parser's subparser group."""
    for name, leaf in LEAVES.items():
        aliases = ("doctor",) if name == "check" else ()
        parser = subparsers.add_parser(name, help=HELP[name], aliases=aliases)
        add_common_flags(parser)
        parser.set_defaults(func=cmd_workspace, workspace_command=name, leaf=leaf)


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
