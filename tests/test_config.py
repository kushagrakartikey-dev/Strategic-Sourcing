"""Tests for the config loader."""
import pytest

from src.shared.config import ConfigError, get, load_config


def test_load_config_has_all_required_sections(cfg):
    for section in ["meta", "data_generation", "spend_cube", "kraljic", "negotiation",
                    "contracts", "award_optimizer", "validation", "theme"]:
        assert section in cfg


def test_get_dotted_path(cfg):
    assert get("kraljic.quadrant_split", config=cfg) == 50


def test_get_missing_path_raises_without_default(cfg):
    with pytest.raises(ConfigError):
        get("nonexistent.path", config=cfg)


def test_get_missing_path_returns_default(cfg):
    assert get("nonexistent.path", default="fallback", config=cfg) == "fallback"


def test_load_config_missing_file_raises():
    with pytest.raises(ConfigError):
        load_config("does/not/exist.yaml")


def test_meta_flags_synthetic_data(cfg):
    assert cfg["meta"]["data_is_synthetic"] is True
    assert cfg["meta"]["company_is_fictitious"] is True
