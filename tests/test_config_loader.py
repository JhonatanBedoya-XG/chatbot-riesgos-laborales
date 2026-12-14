"""Pruebas del cargador de configuración YAML."""

from pathlib import Path

import pytest

from app.config_loader import load_config


def test_load_config_reads_key_value_pairs(tmp_path: Path) -> None:
    """Un archivo YAML válido se devuelve como diccionario."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text("logging:\n  level: INFO\n", encoding="utf-8")

    assert load_config(config_file) == {"logging": {"level": "INFO"}}


def test_load_config_fails_when_file_is_missing(tmp_path: Path) -> None:
    """Un archivo inexistente lanza FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "missing.yaml")


def test_load_config_fails_when_content_is_not_a_mapping(tmp_path: Path) -> None:
    """Un archivo YAML que no es de pares clave-valor (aquí una lista) lanza ValueError."""
    config_file = tmp_path / "config.yaml"
    config_file.write_text("- just\n- a list\n", encoding="utf-8")

    with pytest.raises(ValueError):
        load_config(config_file)
