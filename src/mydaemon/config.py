"""YAML configuration.

One file, mounted read-only into the container at $MYDAEMON_CONFIG.
Every missing/invalid required value is reported in a single ConfigError.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ENV_CONFIG = "MYDAEMON_CONFIG"
ENV_STATE_DIR = "MYDAEMON_STATE_DIR"
DEFAULT_CONFIG = "config.yaml"


class ConfigError(Exception):
    """Configuration is missing or invalid."""


@dataclass(frozen=True)
class SourceConfig:
    url: str
    token: str
    timeout: float = 30.0


@dataclass(frozen=True)
class SinkConfig:
    url: str
    token: str = ""


@dataclass(frozen=True)
class AppConfig:
    source: SourceConfig
    sink: SinkConfig
    log_level: str = "INFO"
    interval_seconds: int = 3600
    state_dir: Path = field(default_factory=lambda: Path(os.environ.get(ENV_STATE_DIR, ".state")))
    template_file: Path | None = None


def resolve_config_path(cli_value: str | None) -> Path:
    """CLI flag -> $MYDAEMON_CONFIG -> ./config.yaml."""
    return Path(cli_value or os.environ.get(ENV_CONFIG) or DEFAULT_CONFIG)


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    value = raw.get(name) or {}
    if not isinstance(value, dict):
        raise ConfigError(f"'{name}' must be a mapping")
    return value


def load_config(path: Path) -> AppConfig:
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: top level must be a mapping")

    source = _section(raw, "source")
    sink = _section(raw, "sink")

    missing = [
        key
        for key, value in (
            ("source.url", source.get("url")),
            ("source.token", source.get("token")),
            ("sink.url", sink.get("url")),
        )
        if not value
    ]
    if missing:
        raise ConfigError(f"{path}: missing required values: {', '.join(missing)}")

    kwargs: dict[str, Any] = {}
    if raw.get("state_dir"):
        kwargs["state_dir"] = Path(raw["state_dir"])
    if raw.get("template_file"):
        kwargs["template_file"] = Path(raw["template_file"])

    try:
        return AppConfig(
            source=SourceConfig(
                url=str(source["url"]).rstrip("/"),
                token=str(source["token"]),
                timeout=float(source.get("timeout", 30)),
            ),
            sink=SinkConfig(url=str(sink["url"]), token=str(sink.get("token") or "")),
            log_level=str(raw.get("log_level", "INFO")).upper(),
            interval_seconds=int(raw.get("interval_seconds", 3600)),
            **kwargs,
        )
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{path}: invalid value: {exc}") from exc
