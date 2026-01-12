"""Report rendering helpers for JSON and YAML output."""

import json
from typing import Any, Optional

import yaml


def build_payload(data: Any, output_format: str) -> str:
    """Serialize a Python object into JSON or YAML text."""
    # YAML is used when explicitly requested; JSON is the default.
    if output_format == "yaml":
        return yaml.safe_dump(data, sort_keys=False)
    return json.dumps(data, indent=2)


def write_report(payload: str, output_path: Optional[str] = None) -> bool:
    """Write a report to a file or stdout and return True when written to a file."""
    if output_path:
        # Writing to a file is useful for CI integrations.
        with open(output_path, "w", encoding="utf-8") as handle:
            handle.write(payload)
        return True
    # Default to stdout for CLI usage.
    print(payload)
    return False
