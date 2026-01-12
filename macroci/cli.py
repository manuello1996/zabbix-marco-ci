"""CLI argument parsing and command dispatch."""

import argparse
from typing import Any, Dict, List, Tuple

from macroci.commands import diff_macros, export_macros, import_macros, list_macros
from macroci.config import load_settings
from macroci.reporting import build_payload, write_report


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse CLI parser."""
    parser = argparse.ArgumentParser(description="Zabbix global macro CI/CD exporter.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    export_cmd = subparsers.add_parser("export", help="Export global macros to git.")
    export_cmd.add_argument("--settings", default="settings.yaml", help="Path to settings.yaml")
    export_cmd.add_argument("--no-push", action="store_true", help="Do not push changes.")
    export_cmd.add_argument("--dry-run", action="store_true", help="Preview changes without writing.")
    export_cmd.add_argument("--format", default="json", choices=["json", "yaml"])
    export_cmd.add_argument("--output", help="Write the report to a file.")
    export_cmd.add_argument("--no-fetch", action="store_true", help="Skip git fetch/pull.")
    export_cmd.add_argument("--include", action="append", default=[], help="Regex to include macro names.")
    export_cmd.add_argument("--ignore", action="append", default=[], help="Regex to ignore macro names.")

    list_cmd = subparsers.add_parser("list", help="List global macros from Zabbix.")
    list_cmd.add_argument("--settings", default="settings.yaml", help="Path to settings.yaml")
    list_cmd.add_argument("--format", default="json", choices=["json", "yaml"])
    list_cmd.add_argument("--output", help="Write the report to a file.")
    list_cmd.add_argument("--include", action="append", default=[], help="Regex to include macro names.")
    list_cmd.add_argument("--ignore", action="append", default=[], help="Regex to ignore macro names.")

    diff_cmd = subparsers.add_parser("diff", help="Compare Zabbix macros with repo.")
    diff_cmd.add_argument("--settings", default="settings.yaml", help="Path to settings.yaml")
    diff_cmd.add_argument("--format", default="json", choices=["json", "yaml"])
    diff_cmd.add_argument("--output", help="Write the report to a file.")
    diff_cmd.add_argument("--no-fetch", action="store_true", help="Skip git fetch/pull.")
    diff_cmd.add_argument("--include", action="append", default=[], help="Regex to include macro names.")
    diff_cmd.add_argument("--ignore", action="append", default=[], help="Regex to ignore macro names.")

    import_cmd = subparsers.add_parser("import", help="Import macros from repo into Zabbix.")
    import_cmd.add_argument("--settings", default="settings.yaml", help="Path to settings.yaml")
    import_cmd.add_argument("--dry-run", action="store_true", help="Preview changes without writing.")
    import_cmd.add_argument("--no-create", action="store_true", help="Only update existing macros.")
    import_cmd.add_argument("--no-fetch", action="store_true", help="Skip git fetch/pull.")
    import_cmd.add_argument(
        "--create",
        action="store_true",
        help="Create macros that are missing in Zabbix when importing.",
    )
    import_cmd.add_argument(
        "--name",
        action="append",
        default=[],
        help="Macro name to import (repeatable). If omitted, imports all macros.",
    )
    import_cmd.add_argument("--include", action="append", default=[], help="Regex to include macro names.")
    import_cmd.add_argument("--ignore", action="append", default=[], help="Regex to ignore macro names.")

    return parser


def merge_filters(args: argparse.Namespace, settings: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Merge CLI include/ignore filters with settings defaults."""
    include_patterns = (args.include or []) + (settings.get("export", {}).get("include") or [])
    ignore_patterns = (args.ignore or []) + (settings.get("export", {}).get("ignore") or [])
    return include_patterns, ignore_patterns


def main(argv: List[str] | None = None) -> int:
    """Entry point for the CLI command dispatcher."""
    args = build_parser().parse_args(argv)
    settings = load_settings(args.settings)

    if args.command == "export":
        # Export: Zabbix -> repo -> report.
        include_patterns, ignore_patterns = merge_filters(args, settings)
        changed, repo_path, report = export_macros(
            settings,
            push_override=(False if args.no_push else None),
            dry_run=args.dry_run,
            include_patterns=include_patterns,
            ignore_patterns=ignore_patterns,
            no_fetch=args.no_fetch,
        )
        payload = build_payload(report, args.format)
        if write_report(payload, output_path=args.output):
            return 0
        if args.dry_run:
            return 0
        if changed:
            print(f"Export completed. Changes committed in {repo_path}.")
        else:
            print(f"Export completed. No changes detected in {repo_path}.")
        return 0
    if args.command == "list":
        # List: read-only view of Zabbix macros.
        include_patterns, ignore_patterns = merge_filters(args, settings)
        list_macros(settings, args.format, include_patterns, ignore_patterns, output_path=args.output)
        return 0
    if args.command == "diff":
        # Diff: compare Zabbix vs repo and emit a report.
        include_patterns, ignore_patterns = merge_filters(args, settings)
        diff_macros(
            settings,
            include_patterns,
            ignore_patterns,
            output_format=args.format,
            output_path=args.output,
            no_fetch=args.no_fetch,
        )
        return 0
    if args.command == "import":
        # Import: repo -> Zabbix.
        names = [name for name in (args.name or []) if name]
        include_patterns, ignore_patterns = merge_filters(args, settings)
        import_macros(
            settings,
            names,
            include_patterns=include_patterns,
            ignore_patterns=ignore_patterns,
            dry_run=args.dry_run,
            no_create=args.no_create,
            no_fetch=args.no_fetch,
            create_missing=args.create,
        )
        return 0
    return 1
