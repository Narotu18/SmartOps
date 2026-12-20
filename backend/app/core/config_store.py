import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.system import SysConfig

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def _parse_value(config: SysConfig) -> Any:
    raw = config.config_value
    if config.value_type == "int":
        return int(raw)
    if config.value_type == "bool":
        lowered = raw.strip().lower()
        if lowered in _TRUE_VALUES:
            return True
        if lowered in _FALSE_VALUES:
            return False
        raise ValueError(raw)
    if config.value_type == "json":
        return json.loads(raw)
    return raw


def load_config_values(db: Session, prefix: str) -> dict[str, Any]:
    rows = db.scalars(
        select(SysConfig).where(SysConfig.config_key.like(f"{prefix}.%"))
    ).all()
    values: dict[str, Any] = {}
    for row in rows:
        key = row.config_key[len(prefix) + 1 :]
        if not key or "." in key:
            continue
        try:
            values[key] = _parse_value(row)
        except (TypeError, ValueError):
            continue
    return values
