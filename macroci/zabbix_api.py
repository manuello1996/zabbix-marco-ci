"""Zabbix API access helpers for global macros."""

from typing import Any, Dict, List

try:
    from zabbix_utils import ZabbixAPI
except Exception as exc:  # pragma: no cover - import error handled at runtime
    ZabbixAPI = None
    ZABBIX_IMPORT_ERROR = exc
else:
    ZABBIX_IMPORT_ERROR = None


def connect_zabbix(cfg: Dict[str, Any]) -> Any:
    """Create and authenticate a Zabbix API client."""
    if ZabbixAPI is None:
        raise RuntimeError(f"zabbix-utils import failed: {ZABBIX_IMPORT_ERROR}")

    api = ZabbixAPI(cfg["url"])
    token = cfg.get("token")
    if isinstance(token, str):
        token = token.strip() or None
    if token:
        # Prefer token authentication when provided.
        try:
            api.login(token=token)
        except TypeError:
            try:
                api.login(token)
            except Exception:
                # Fallback for older client implementations.
                setattr(api, "token", token)
                setattr(api, "auth", token)
    else:
        # Username/password is the fallback.
        api.login(user=cfg.get("username"), password=cfg.get("password"), token=None)
    return api


def fetch_global_macros(api: Any) -> List[Dict[str, Any]]:
    """Return the list of global macros using available API methods."""
    last_error = None
    if hasattr(api, "globalmacro"):
        try:
            return api.globalmacro.get(output="extend")
        except Exception as exc:
            last_error = exc

    # Fallback for versions where globalmacro is not available.
    if hasattr(api, "usermacro"):
        for params in (
            {"output": "extend", "globalmacro": True},
            {"output": "extend", "globalmacros": True},
        ):
            try:
                return api.usermacro.get(**params)
            except Exception as exc:
                last_error = exc

    raise RuntimeError(f"Unable to fetch global macros: {last_error}")


def update_global_macro(api: Any, macro_id: str, payload: Dict[str, Any]) -> Any:
    """Update a global macro using usermacro.updateglobal."""
    errors = []
    for params in (payload, [payload]):
        # Zabbix API accepts either a dict or list of dicts.
        try:
            return api.usermacro.updateglobal(params)
        except Exception as exc:
            errors.append(exc)
    raise RuntimeError(f"Unable to update global macro {macro_id}: {errors[-1] if errors else None}")


def create_global_macro(api: Any, payload: Dict[str, Any]) -> Any:
    """Create a global macro using usermacro.createglobal."""
    errors = []
    for params in (payload, [payload]):
        # Keep the same parameter shape handling as update.
        try:
            return api.usermacro.createglobal(params)
        except Exception as exc:
            errors.append(exc)
    raise RuntimeError(f"Unable to create global macro {payload.get('macro')}: {errors[-1] if errors else None}")
