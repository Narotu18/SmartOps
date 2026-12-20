import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config_store import load_config_values

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    scheduler_enabled: bool = False
    scheduler_tick_sec: int = Field(default=15, ge=1, le=60)
    timeout_sec: int = Field(default=20, ge=1, le=300)
    max_output_bytes: int = Field(default=2097152, ge=1024, le=16777216)
    interval_sec: int = Field(default=300, ge=60, le=3600)
    kernel_interval_sec: int = Field(default=600, ge=60)
    raid_interval_sec: int = Field(default=900, ge=60)
    interfaces: tuple[str, ...] = ()
    raid_tools: tuple[str, ...] = ()


def _file_settings() -> Settings:
    path = os.getenv("SMARTOPS_COLLECTOR_CONFIG")
    if not path:
        return Settings()
    return Settings.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


def load_settings(db: "Session | None" = None) -> Settings:
    settings = _file_settings()
    if db is None:
        return settings
    overrides = {
        key: value
        for key, value in load_config_values(db, "collect").items()
        if key in Settings.model_fields
    }
    if not overrides:
        return settings
    try:
        return Settings.model_validate({**settings.model_dump(), **overrides})
    except ValidationError:
        logger.warning("Invalid collect.* sys_config values ignored")
        return settings
