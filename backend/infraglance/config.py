"""Settings. Everything specific to one organisation lives in the config file, never in code.

The file is named by INFRAGLANCE_CONFIG, or else is DEFAULT_PATH if that exists, so a container only needs the file
mounted there. Where mounting a file is awkward (a container service, say), INFRAGLANCE_CONFIG_YAML carries the same
YAML as text. With none of these, the app runs in demo mode on sample data."""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from infraglance import metrics as measured

DEFAULT_PATH = Path("/etc/infraglance/config.yaml")


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    role_arn: str | None = None  # None: use the credentials the process already has
    regions: list[str] = Field(min_length=1)


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    demo: bool = False
    poll_interval_minutes: int = Field(15, ge=1)
    cost_refresh_hours: int = Field(24, ge=0)  # 0 = never ask Cost Explorer
    access: bool = True  # read IAM logins and security group rules open to the internet
    metrics: bool = True  # read how busy each resource has been from CloudWatch
    changed_by: bool = True  # look up in CloudTrail who added or removed each resource in the history
    # Limits past which a resource counts as degraded, over the built-in ones: {"rds.cpu": 90}. null = never judge.
    thresholds: dict[str, float | None] = {}
    group_by_tag: str = "service"
    data_dir: Path = Field(default_factory=lambda: Path(os.environ.get("INFRAGLANCE_DATA_DIR", "data")))
    accounts: list[Account] = []

    @field_validator("thresholds")
    @classmethod
    def _known(cls, value: dict[str, float | None]) -> dict[str, float | None]:
        measured.limits(value)  # raises on a name that is no metric's
        return value


def load(path: str | os.PathLike[str] | None = None) -> Config:
    path = path or os.environ.get("INFRAGLANCE_CONFIG")
    if path:
        source, text = str(path), Path(path).read_text()
    elif text := os.environ.get("INFRAGLANCE_CONFIG_YAML"):
        source = "INFRAGLANCE_CONFIG_YAML"
    elif DEFAULT_PATH.is_file():
        source, text = str(DEFAULT_PATH), DEFAULT_PATH.read_text()
    else:
        return Config(demo=True)
    cfg = Config.model_validate(yaml.safe_load(text) or {})
    if not cfg.demo and not cfg.accounts:
        raise ValueError(f"{source}: no accounts configured; add at least one, or set demo: true")
    return cfg
