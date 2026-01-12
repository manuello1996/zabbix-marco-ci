"""Command implementations for export, import, list, and diff."""

from pathlib import Path
from typing import Any, Dict, List, Tuple

from macroci.git_repo import ensure_repo, git_commit_paths, git_push
from macroci.macros import (
    apply_filters,
    filter_repo_macros,
    is_secret_macro,
    load_existing_macro_names,
    load_existing_macros,
    normalize_macro,
    normalize_macro_fields,
    normalize_macro_name_input,
    write_macro_files,
    write_snapshot,
    move_deleted_macros,
    slugify,
)
from macroci.reporting import build_payload, write_report
from macroci.zabbix_api import connect_zabbix, create_global_macro, fetch_global_macros, update_global_macro


def export_macros(
    settings: Dict[str, Any],
    push_override: bool | None,
    dry_run: bool,
    include_patterns: List[str],
    ignore_patterns: List[str],
    no_fetch: bool,
) -> Tuple[bool, Path, Dict[str, Any]]:
    """Export Zabbix macros to the git repo and return a report."""
    # Fetch macros from Zabbix first to build the report.
    api = connect_zabbix(settings["zabbix"])
    macros = fetch_global_macros(api)
    macros = apply_filters(macros, include_patterns, ignore_patterns)
    repo_path = ensure_repo(settings["git"], no_fetch=no_fetch)

    export_cfg = settings["export"]
    macros_dir = repo_path / export_cfg["macros_dir"]
    deleted_dir = repo_path / export_cfg["deleted_dir"]
    deleted_log = repo_path / export_cfg["deleted_log"]
    snapshot_path = repo_path / export_cfg["snapshot_file"]

    # Determine changes relative to the repo.
    existing = load_existing_macro_names(macros_dir)
    existing_macros = load_existing_macros(macros_dir)
    current_names = {m.get("macro") or m.get("name") for m in macros if m.get("macro") or m.get("name")}
    current_map = {}
    for macro in macros:
        normalized = normalize_macro(macro)
        name = normalized.get("name")
        if name:
            current_map[name] = normalized

    added = sorted(name for name in current_names if name not in existing)
    deleted = sorted(name for name in existing if name not in current_names)
    changed = sorted(
        name for name in current_map if name in existing_macros and current_map[name] != existing_macros[name]
    )
    report = {
        "dry_run": dry_run,
        "fetched": len(current_names),
        "added": added,
        "deleted": deleted,
        "changed": changed,
    }

    if dry_run:
        return False, repo_path, report

    # Write changes to disk and commit.
    moved_paths = move_deleted_macros(existing, current_names, deleted_dir, deleted_log)
    write_macro_files(macros, macros_dir)
    write_snapshot(macros, snapshot_path)

    base_message = settings["git"].get("commit_message") or "Update Zabbix global macros"
    push_flag = settings["git"].get("push", True) if push_override is None else push_override

    committed = False
    snapshot_included = False
    if added:
        added_paths = [macros_dir / slugify(name) for name in added]
        if not snapshot_included:
            added_paths.append(snapshot_path)
            snapshot_included = True
        committed |= git_commit_paths(
            repo_path,
            f"{base_message}: added {len(added)}",
            added_paths,
        )
    if changed:
        changed_paths = [macros_dir / slugify(name) for name in changed]
        if not snapshot_included:
            changed_paths.append(snapshot_path)
            snapshot_included = True
        committed |= git_commit_paths(
            repo_path,
            f"{base_message}: updated {len(changed)}",
            changed_paths,
        )
    if deleted:
        deleted_paths = list(moved_paths)
        deleted_paths.append(deleted_log)
        if not snapshot_included:
            deleted_paths.append(snapshot_path)
            snapshot_included = True
        committed |= git_commit_paths(
            repo_path,
            f"{base_message}: deleted {len(deleted)}",
            deleted_paths,
        )
    if push_flag and committed:
        git_push(repo_path)

    return committed, repo_path, report


def import_macros(
    settings: Dict[str, Any],
    names: List[str],
    include_patterns: List[str],
    ignore_patterns: List[str],
    dry_run: bool,
    no_create: bool,
    no_fetch: bool,
    create_missing: bool,
) -> None:
    """Import macros from the repo into Zabbix and emit a JSON report."""
    # Load repo macros and the current Zabbix state.
    api = connect_zabbix(settings["zabbix"])
    repo_path = ensure_repo(settings["git"], no_fetch=no_fetch)
    macros_dir = repo_path / settings["export"]["macros_dir"]

    repo_macros = load_existing_macros(macros_dir)
    updated = 0
    created = 0
    skipped = 0
    missing = 0
    passed = []
    updated_names = []
    created_names = []
    skipped_names = []
    missing_names = []
    if names:
        # Explicit macro names override the full repo list.
        selected = {}
        for name in names:
            lookup = normalize_macro_name_input(name)
            if lookup in repo_macros:
                selected[lookup] = repo_macros.get(lookup)
            else:
                missing += 1
                missing_names.append(name)
        repo_macros = selected

    repo_macros = filter_repo_macros(repo_macros, include_patterns, ignore_patterns)

    existing = fetch_global_macros(api)
    existing_by_name = {
        (m.get("macro") or m.get("name")): m
        for m in existing
        if (m.get("macro") or m.get("name"))
    }

    missing_names = list(missing_names)
    for name, macro in repo_macros.items():
        if not macro:
            missing += 1
            missing_names.append(name)
            continue
        if is_secret_macro(macro):
            skipped += 1
            skipped_names.append(name)
            continue
        desired = normalize_macro_fields(macro)

        current = existing_by_name.get(name)
        if current:
            macro_id = current.get("globalmacroid")
            if not macro_id:
                if create_missing:
                    payload = {
                        "macro": name,
                        "value": desired["value"],
                        "description": desired["description"],
                        "type": desired["type"],
                    }
                    if not dry_run:
                        create_global_macro(api, payload)
                    created += 1
                    created_names.append(name)
                else:
                    missing += 1
                    missing_names.append(name)
                continue
            current_fields = normalize_macro_fields(current)
            if current_fields == desired:
                passed.append(name)
                continue
            payload = {
                "globalmacroid": macro_id,
                "value": desired["value"],
                "description": desired["description"],
                "type": desired["type"],
            }
            if not dry_run:
                update_global_macro(api, macro_id, payload)
            updated += 1
            updated_names.append(name)
            continue

        if no_create and not create_missing:
            missing += 1
            missing_names.append(name)
            continue
        payload = {
            "macro": name,
            "value": desired["value"],
            "description": desired["description"],
            "type": desired["type"],
        }
        if not dry_run:
            create_global_macro(api, payload)
        created += 1
        created_names.append(name)

    missing = len(missing_names)
    report = {
        "dry_run": dry_run,
        "updated": updated_names,
        "created": created_names,
        "skipped_secrets": skipped_names,
        "missing": missing_names,
        "passed": passed,
        "counts": {
            "updated": updated,
            "created": created,
            "skipped_secrets": skipped,
            "missing": missing,
            "passed": len(passed),
        },
    }
    print(build_payload(report, "json"))


def list_macros(
    settings: Dict[str, Any],
    output_format: str,
    include_patterns: List[str],
    ignore_patterns: List[str],
    output_path: str | None = None,
) -> None:
    """List macros from Zabbix in JSON or YAML format."""
    # Fetch and normalize macros for output.
    api = connect_zabbix(settings["zabbix"])
    macros = fetch_global_macros(api)
    macros = apply_filters(macros, include_patterns, ignore_patterns)

    normalized = []
    for macro in macros:
        item = normalize_macro(macro)
        if item.get("name"):
            normalized.append(item)
    payload = build_payload(normalized, output_format)
    write_report(payload, output_path=output_path)


def diff_macros(
    settings: Dict[str, Any],
    include_patterns: List[str],
    ignore_patterns: List[str],
    output_format: str = "json",
    output_path: str | None = None,
    no_fetch: bool = False,
) -> None:
    """Compare Zabbix macros with repo content and emit a report."""
    # Compare the live Zabbix state with the repo snapshot.
    api = connect_zabbix(settings["zabbix"])
    macros = fetch_global_macros(api)
    macros = apply_filters(macros, include_patterns, ignore_patterns)

    repo_path = ensure_repo(settings["git"], no_fetch=no_fetch)
    macros_dir = repo_path / settings["export"]["macros_dir"]
    existing = load_existing_macros(macros_dir)
    current = {m.get("name"): m for m in (normalize_macro(m) for m in macros) if m.get("name")}

    added = []
    deleted = []
    changed = []
    for name in sorted(current):
        if name not in existing:
            added.append({"name": name, "new": current[name]})
    for name in sorted(existing):
        if name not in current:
            deleted.append({"name": name, "old": existing[name]})
    for name, macro in current.items():
        if name not in existing:
            continue
        if normalize_macro_fields(macro) != normalize_macro_fields(existing[name]):
            changed.append({"name": name, "old": existing[name], "new": macro})

    report = {
        "added": added,
        "deleted": deleted,
        "changed": sorted(changed, key=lambda item: item["name"]),
        "counts": {
            "added": len(added),
            "deleted": len(deleted),
            "changed": len(changed),
        },
    }
    payload = build_payload(report, output_format)
    write_report(payload, output_path=output_path)
