"""Tests of the YAML configuration loader."""

from pathlib import Path

import pytest

from app.config_loader import load_config


def test_load_config_reads_key_value_pairs(tmp_path: Path) -> None:
    """A valid YAML file is returned as a dictionary."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text("logging:\n  level: INFO\n", encoding="utf-8")

    assert load_config(config_file) == {"logging": {"level": "INFO"}}


def test_load_config_fails_when_file_is_missing(tmp_path: Path) -> None:
    """A missing file raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "missing.yaml")


def test_load_config_fails_when_content_is_not_a_mapping(tmp_path: Path) -> None:
    """A YAML file that is not key-value pairs (here a list) raises ValueError."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text("- just\n- a list\n", encoding="utf-8")

    with pytest.raises(ValueError):
        load_config(config_file)
