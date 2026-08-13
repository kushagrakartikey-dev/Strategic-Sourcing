"""Config loader for the Strategic Sourcing Intelligence Engine.

Single entry point for reading config/sourcing_config.yaml. Every business
number (threshold, weight, rule) used anywhere in src/ or dashboard/ must be
read through this module rather than hardcoded.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "sourcing_config.yaml"

_REQUIRED_TOP_LEVEL_KEYS = {
    "meta",
    "data_generation",
    "spend_cube",
    "kraljic",
    "negotiation",
    "contracts",
    "award_optimizer",
    "validation",
    "theme",
}


class ConfigError(RuntimeError):
    """Raised when the sourcing config is missing or structurally invalid."""


@functools.lru_cache(maxsize=None)
def load_config(path: str | Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load and lightly validate sourcing_config.yaml. Cached per path."""
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    with path.open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)

    if not isinstance(cfg, dict):
        raise ConfigError("Config root must be a mapping")

    missing = _REQUIRED_TOP_LEVEL_KEYS - cfg.keys()
    if missing:
        raise ConfigError(f"Config is missing required sections: {sorted(missing)}")

    return cfg


def get(path: str, default: Any = ..., config: dict[str, Any] | None = None) -> Any:
    """Dotted-path lookup, e.g. get('kraljic.quadrant_split').

    Raises ConfigError if the path doesn't exist and no default was given.
    """
    cfg = config if config is not None else load_config()
    node: Any = cfg
    for part in path.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            if default is not ...:
                return default
            raise ConfigError(f"Config path not found: {path}")
    return node


def crore_divisor(config: dict[str, Any] | None = None) -> float:
    return float(get("meta.crore_divisor", config=config))


def random_seed(config: dict[str, Any] | None = None) -> int:
    return int(get("meta.random_seed", config=config))


def clear_cache() -> None:
    """Test helper: forces the next load_config() to re-read from disk."""
    load_config.cache_clear()
