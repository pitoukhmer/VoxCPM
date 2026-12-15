"""Tests for the service config module (loading, defaults, invalid values)."""

import importlib
import os

import pytest

from voxcpm.service import config as config_mod


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in list(os.environ):
        if k.startswith("VOXCPM_") or k.startswith("TTS_"):
            monkeypatch.delenv(k, raising=False)
    config_mod.reset_config()
    yield
    config_mod.reset_config()


def test_defaults():
    cfg = config_mod.TTSConfig()
    assert cfg.provider == "voxcpm"
    assert cfg.mock_mode is False
    assert cfg.device == "auto"
    assert cfg.max_text_length == 2000
    assert cfg.allowed_output_formats == ["wav"]
    assert cfg.enable_share is False
    assert cfg.require_auth == "auto"


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("VOXCPM_MAX_TEXT_LENGTH", "50")
    monkeypatch.setenv("VOXCPM_DEVICE", "cpu")
    monkeypatch.setenv("TTS_MOCK_MODE", "true")
    monkeypatch.setenv("VOXCPM_ALLOWED_AUDIO_EXT", "wav, mp3 ,flac")
    cfg = config_mod.TTSConfig()
    assert cfg.max_text_length == 50
    assert cfg.device == "cpu"
    assert cfg.mock_mode is True
    assert cfg.effective_provider() == "mock"
    assert cfg.allowed_audio_ext == ["wav", "mp3", "flac"]


def test_invalid_numeric_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("VOXCPM_MAX_TEXT_LENGTH", "not-a-number")
    cfg = config_mod.TTSConfig()
    assert cfg.max_text_length == 2000  # falls back, does not crash


def test_mock_mode_forces_mock_provider(monkeypatch):
    monkeypatch.setenv("TTS_PROVIDER", "voxcpm")
    monkeypatch.setenv("TTS_MOCK_MODE", "true")
    cfg = config_mod.TTSConfig()
    assert cfg.effective_provider() == "mock"


def test_safe_summary_has_no_secret_fields():
    cfg = config_mod.TTSConfig()
    summary = cfg.safe_summary()
    for forbidden in ("key", "secret", "token", "password"):
        assert not any(forbidden in k.lower() for k in summary)


def test_bool_parsing(monkeypatch):
    for val, expected in [
        ("1", True),
        ("true", True),
        ("YES", True),
        ("on", True),
        ("0", False),
        ("no", False),
        ("", False),
    ]:
        monkeypatch.setenv("VOXCPM_ENABLE_SHARE", val)
        assert config_mod.TTSConfig().enable_share is expected
