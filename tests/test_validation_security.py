"""Tests for validation, filename sanitisation, path-traversal and consent policy."""

import wave
from pathlib import Path

import numpy as np
import pytest

from voxcpm.service import config as config_mod
from voxcpm.service.validation import (
    ValidationError,
    sanitize_filename,
    resolve_within,
    validate_text,
    validate_output_format,
    validate_upload_extension,
    validate_upload_size,
    validate_reference_audio,
    probe_audio,
    check_voice_consent,
)


@pytest.fixture(autouse=True)
def _reset():
    config_mod.reset_config()
    yield
    config_mod.reset_config()


def _write_wav(path: Path, seconds: float = 1.0, sr: int = 16000):
    n = int(seconds * sr)
    data = (0.1 * np.sin(np.linspace(0, 100, n))).astype(np.float32)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((data * 32767).astype("<i2").tobytes())


# ---- filename / path ----


@pytest.mark.parametrize("bad", ["../../etc/passwd", "a/b/c.wav", "..\\..\\x", "/abs/path"])
def test_sanitize_strips_paths(bad):
    out = sanitize_filename(bad)
    assert "/" not in out and "\\" not in out and ".." not in out


def test_sanitize_empty_returns_default():
    assert sanitize_filename("") == "file"
    assert sanitize_filename("...") == "file"


@pytest.mark.parametrize("bad", ["../secret", "../../x", "/etc/passwd", "sub/../../../x"])
def test_resolve_within_blocks_traversal(tmp_path, bad):
    with pytest.raises(ValidationError) as ei:
        resolve_within(tmp_path, bad)
    assert ei.value.code == "invalid_path"


def test_resolve_within_allows_plain_name(tmp_path):
    p = resolve_within(tmp_path, "ok.wav")
    assert str(p).startswith(str(tmp_path.resolve()))


# ---- text ----


def test_empty_text_rejected():
    with pytest.raises(ValidationError) as ei:
        validate_text("   ")
    assert ei.value.code == "empty_text"


def test_text_too_long_rejected(monkeypatch):
    monkeypatch.setenv("VOXCPM_MAX_TEXT_LENGTH", "5")
    config_mod.reset_config()
    with pytest.raises(ValidationError) as ei:
        validate_text("way too long")
    assert ei.value.code == "text_too_long"
    assert ei.value.http_status == 400


def test_valid_text_returned_trimmed():
    assert validate_text("  hi  ") == "hi"


# ---- formats / uploads ----


def test_output_format_whitelist():
    assert validate_output_format("wav") == "wav"
    with pytest.raises(ValidationError) as ei:
        validate_output_format("exe")
    assert ei.value.code == "unsupported_output_format"


def test_upload_extension_whitelist():
    assert validate_upload_extension("ref.WAV") == "wav"
    with pytest.raises(ValidationError) as ei:
        validate_upload_extension("ref.txt")
    assert ei.value.code == "unsupported_audio_format"
    assert ei.value.http_status == 415


def test_upload_size_limits(monkeypatch):
    monkeypatch.setenv("VOXCPM_MAX_UPLOAD_MB", "1")
    config_mod.reset_config()
    with pytest.raises(ValidationError) as ei:
        validate_upload_size(2 * 1024 * 1024)
    assert ei.value.code == "upload_too_large"
    assert ei.value.http_status == 413
    with pytest.raises(ValidationError):
        validate_upload_size(0)


# ---- audio decode / duration ----


def test_probe_and_duration(tmp_path):
    f = tmp_path / "a.wav"
    _write_wav(f, seconds=1.0)
    dur, sr, ch = probe_audio(f)
    assert 0.9 < dur < 1.1 and sr == 16000 and ch == 1


def test_undecodable_audio_rejected(tmp_path):
    f = tmp_path / "bad.wav"
    f.write_bytes(b"not audio at all")
    with pytest.raises(ValidationError) as ei:
        probe_audio(f)
    assert ei.value.code == "invalid_audio"


def test_audio_too_long_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("VOXCPM_MAX_AUDIO_SECONDS", "0.5")
    config_mod.reset_config()
    f = tmp_path / "long.wav"
    _write_wav(f, seconds=1.0)
    with pytest.raises(ValidationError) as ei:
        validate_reference_audio(f)
    assert ei.value.code == "audio_too_long"


# ---- consent policy ----


def test_consent_not_required_without_reference():
    check_voice_consent(has_reference=False, per_request_consent=None)  # no raise


def test_consent_required_for_reference():
    with pytest.raises(ValidationError) as ei:
        check_voice_consent(has_reference=True, per_request_consent=False)
    assert ei.value.code == "voice_consent_required"
    assert ei.value.http_status == 403


def test_consent_satisfied_per_request():
    check_voice_consent(has_reference=True, per_request_consent=True)  # no raise


def test_consent_satisfied_by_env(monkeypatch):
    monkeypatch.setenv("VOXCPM_VOICE_CONSENT_ACK", "true")
    config_mod.reset_config()
    check_voice_consent(has_reference=True, per_request_consent=None)  # no raise
