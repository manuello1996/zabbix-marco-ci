"""Configuration loading and validation."""

from typing import Any, Dict

import yaml


def load_settings(path: str) -> Dict[str, Any]:
    """Load and validate settings.yaml content."""
    with open(path, "r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    # Split the configuration into functional sections.
    zabbix_cfg = data.get("zabbix", {})
    git_cfg = data.get("git", {})
    export_cfg = data.get("export", {})

    # Collect required settings to provide a single error message.
    missing = []
    # Validate required settings so CLI failures are explicit.
    if not zabbix_cfg.get("url"):
        missing.append("zabbix.url")
    if not zabbix_cfg.get("token"):
        if not zabbix_cfg.get("username") or not zabbix_cfg.get("password"):
            missing.append("zabbix.username/password or zabbix.token")
    if not git_cfg.get("repo_url"):
        missing.append("git.repo_url")
    if not git_cfg.get("branch"):
        missing.append("git.branch")
    if not git_cfg.get("local_path"):
        missing.append("git.local_path")
    if not export_cfg.get("macros_dir"):
        missing.append("export.macros_dir")
    if not export_cfg.get("deleted_dir"):
        missing.append("export.deleted_dir")
    if not export_cfg.get("deleted_log"):
        missing.append("export.deleted_log")
    auth_cfg = git_cfg.get("auth", {})
    if auth_cfg.get("method") == "https_pat" and not auth_cfg.get("token"):
        missing.append("git.auth.token")

    if missing:
        raise ValueError(f"Missing settings: {', '.join(missing)}")

    # Provide safe defaults for optional export settings.
    export_cfg.setdefault("snapshot_file", "macros_snapshot.yaml")
    export_cfg.setdefault("include", [])
    export_cfg.setdefault("ignore", [])

    return data
