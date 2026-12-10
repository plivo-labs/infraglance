"""Settings. Everything specific to one organisation lives in the config file, never in code.

The file is named by INFRAGLANCE_CONFIG. With no file, the app runs in demo mode on sample data."""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    role_arn: str | None = None  # None: use the credentials the process already has
    regions: list[str] = Field(min_length=1)


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    demo: bool = False
    poll_interval_minutes: int = Field(15, ge=1)
    group_by_tag: str = "service"
    data_dir: Path = Field(default_factory=lambda: Path(os.environ.get("INFRAGLANCE_DATA_DIR", "data")))
    accounts: list[Account] = []


def load(path: str | os.PathLike[str] | None = None) -> Config:
    path = path or os.environ.get("INFRAGLANCE_CONFIG")
    if not path:
        return Config(demo=True)
    cfg = Config.model_validate(yaml.safe_load(Path(path).read_text()) or {})
    if not cfg.demo and not cfg.accounts:
        raise ValueError(f"{path}: no accounts configured; add at least one, or set demo: true")
    return cfg
