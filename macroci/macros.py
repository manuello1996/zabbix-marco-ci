"""Macro normalization, filtering, and file helpers."""

import csv
import datetime as dt
import hashlib
import re
import shutil
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import yaml

HIDDEN_VALUE = "HIDDEN_VALUE"
SECRET_TYPE = 1

# --- Normalization and filtering helpers ---


def normalize_macro(macro: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a macro into a standard dict for storage/reporting."""
    name = macro.get("macro") or macro.get("name")
    # Normalize type values that can arrive as strings.
    macro_type = macro.get("type", 0)
    if isinstance(macro_type, str):
        macro_type = macro_type.strip()
        if macro_type.isdigit():
            macro_type = int(macro_type)
    # Secret macros are stored with placeholder values only.
    value = macro.get("value", "")
    if macro_type == SECRET_TYPE:
        value = HIDDEN_VALUE
    return {
        "name": name,
        "value": value,
        "description": macro.get("description", ""),
        "type": macro_type,
    }


def is_secret_macro(macro: Dict[str, Any]) -> bool:
    """Return True when a macro is secret (type 1 or hidden value)."""
    macro_type = macro.get("type", 0)
    # A type of 1 always means secret for Zabbix user macros.
    if isinstance(macro_type, str):
        macro_type = macro_type.strip()
        if macro_type.isdigit():
            macro_type = int(macro_type)
    if macro_type == SECRET_TYPE:
        return True
    value = macro.get("value", "")
    return isinstance(value, str) and value.strip() == HIDDEN_VALUE


def coerce_macro_type(value: Any, default: int = 0) -> int:
    """Coerce macro type values into integers when possible."""
    if isinstance(value, str):
        value = value.strip()
        if value.isdigit():
            return int(value)
        return default
    if value is None:
        return default
    return value


def normalize_macro_fields(macro: Dict[str, Any]) -> Dict[str, Any]:
    """Extract value/description/type for diff and update comparisons."""
    return {
        "value": macro.get("value", ""),
        "description": macro.get("description", ""),
        "type": coerce_macro_type(macro.get("type", 0), default=0),
    }


def apply_filters(
    macros: Iterable[Dict[str, Any]],
    include_patterns: List[str],
    ignore_patterns: List[str],
) -> List[Dict[str, Any]]:
    """Filter macro objects by include/ignore regex patterns."""
    if include_patterns:
        # Combine user-provided regex patterns into a single matcher.
        include_re = re.compile("|".join(f"(?:{p})" for p in include_patterns))
    else:
        include_re = None
    if ignore_patterns:
        # Ignore patterns override any include matches.
        ignore_re = re.compile("|".join(f"(?:{p})" for p in ignore_patterns))
    else:
        ignore_re = None

    filtered = []
    for macro in macros:
        name = macro.get("macro") or macro.get("name")
        if not name:
            continue
        if include_re and not include_re.search(name):
            continue
        if ignore_re and ignore_re.search(name):
            continue
        filtered.append(macro)
    return filtered


def slugify(name: str) -> str:
    """Create a stable filename from a macro name."""
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")
    if not clean:
        clean = "macro"
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return f"{clean}_{digest}.yaml"


def load_existing_macro_names(macros_dir: Path) -> Dict[str, Path]:
    """Return a map of macro name to path for existing YAML files."""
    existing = {}
    if not macros_dir.exists():
        return existing
    for path in macros_dir.glob("*.yaml"):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = yaml.safe_load(handle) or {}
        except Exception:
            continue
        name = data.get("name")
        if name:
            existing[name] = path
    return existing


def load_macro_file(path: Path) -> Optional[Dict[str, Any]]:
    """Load a single macro file and return its dict or None."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
    except Exception:
        return None
    name = data.get("name")
    if not name:
        return None
    return data


def load_existing_macros(macros_dir: Path) -> Dict[str, Dict[str, Any]]:
    """Return a map of macro name to macro dict from YAML files."""
    existing = {}
    if not macros_dir.exists():
        return existing
    for path in macros_dir.glob("*.yaml"):
        data = load_macro_file(path)
        if data:
            existing[data["name"]] = data
    return existing


def normalize_macro_name_input(name: Optional[str]) -> Optional[str]:
    """Normalize a CLI macro name into the {$NAME} format."""
    if not name:
        return name
    if name.startswith("{"):
        return name
    return "{$" + name + "}"


def filter_repo_macros(
    repo_macros: Dict[str, Dict[str, Any]],
    include_patterns: List[str],
    ignore_patterns: List[str],
) -> Dict[str, Dict[str, Any]]:
    """Filter repo macros by include/ignore patterns."""
    macro_list = [macro for macro in repo_macros.values() if macro]
    if include_patterns or ignore_patterns:
        macro_list = apply_filters(macro_list, include_patterns, ignore_patterns)
    return {macro.get("name"): macro for macro in macro_list if macro.get("name")}


# --- File writing and deletion tracking ---

def write_macro_files(macros: Iterable[Dict[str, Any]], macros_dir: Path) -> None:
    """Write macros into individual YAML files."""
    # YAML files are named with a stable slug to keep diffs clean.
    macros_dir.mkdir(parents=True, exist_ok=True)
    for macro in macros:
        payload = normalize_macro(macro)
        name = payload["name"]
        if not name:
            continue
        filename = slugify(name)
        path = macros_dir / filename
        with open(path, "w", encoding="utf-8") as handle:
            yaml.safe_dump(payload, handle, sort_keys=False)


def write_snapshot(macros: Iterable[Dict[str, Any]], snapshot_path: Path) -> None:
    """Write a full macro snapshot YAML file."""
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    payload = []
    for macro in macros:
        normalized = normalize_macro(macro)
        if normalized.get("name"):
            payload.append(normalized)
    with open(snapshot_path, "w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, sort_keys=False)


def move_deleted_macros(
    existing: Dict[str, Path],
    current_names: Iterable[str],
    deleted_dir: Path,
    deleted_log: Path,
) -> List[Path]:
    """Move deleted macros to an archive directory and log deletions."""
    # Deleted macros are archived with a timestamp to avoid overwrites.
    deleted_dir.mkdir(parents=True, exist_ok=True)
    deleted_log.parent.mkdir(parents=True, exist_ok=True)

    now = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    moved_paths: List[Path] = []
    for name, path in existing.items():
        if name in current_names:
            continue
        dest = deleted_dir / path.name
        if dest.exists():
            stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%d%H%M%S")
            dest = deleted_dir / f"{path.stem}_deleted_{stamp}{path.suffix}"
        shutil.move(str(path), str(dest))
        moved_paths.append(dest)
        log_deletion(deleted_log, name, now)
    return moved_paths


def log_deletion(log_path: Path, name: str, timestamp: str) -> None:
    """Append a deletion entry to the CSV log."""
    new_file = not log_path.exists()
    with open(log_path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if new_file:
            writer.writerow(["macro_name", "deleted_at"])
        writer.writerow([name, timestamp])
