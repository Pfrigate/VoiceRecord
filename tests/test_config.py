"""Pruebas unitarias para la persistencia de utils.config."""

from __future__ import annotations

from pathlib import Path

from utils.config import AppConfig, load_config, save_config


def test_round_trip_save_and_load(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    original = AppConfig()
    original.recording.sample_rate = 44_100
    original.thresholds.min_snr_db = 25.0

    save_config(original, path=config_path)
    loaded = load_config(path=config_path)

    assert loaded.recording.sample_rate == 44_100
    assert loaded.thresholds.min_snr_db == 25.0


def test_load_missing_file_returns_defaults(tmp_path: Path) -> None:
    config = load_config(path=tmp_path / "does_not_exist.json")
    assert config.recording.sample_rate == 16_000


def test_load_corrupt_file_returns_defaults(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text("{ not valid json", encoding="utf-8")

    config = load_config(path=config_path)

    assert config.recording.sample_rate == 16_000


def test_load_ignores_unknown_keys(tmp_path: Path) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text(
        '{"recording": {"sample_rate": 8000, "unknown_field": 1}, "thresholds": {}}',
        encoding="utf-8",
    )

    config = load_config(path=config_path)

    assert config.recording.sample_rate == 8_000
