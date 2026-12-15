"""Tests for generated-audio retention and size-cap cleanup (deletes files, so it must be exact)."""

import os

from voxcpm.service.config import TTSConfig
from voxcpm.service.storage_cleanup import cleanup_outputs

NOW = 1_000_000_000.0


def _cfg(tmp_path, monkeypatch, hours="1", cap_mb="0"):
    monkeypatch.setenv("VOXCPM_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("VOXCPM_OUTPUT_RETENTION_HOURS", hours)
    monkeypatch.setenv("VOXCPM_MAX_OUTPUT_STORAGE_MB", cap_mb)
    return TTSConfig()


def _file(path, age_s, size=10):
    path.write_bytes(b"x" * size)
    os.utime(path, (NOW - age_s, NOW - age_s))
    return path


def test_removes_only_expired_outputs(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, hours="1")
    old = _file(tmp_path / "old.wav", age_s=7200)
    fresh = _file(tmp_path / "fresh.wav", age_s=60)
    result = cleanup_outputs(cfg, now=NOW)
    assert not old.exists()
    assert fresh.exists()
    assert result == {"removed_by_age": 1, "removed_by_size": 0}


def test_never_touches_unmanaged_files_or_subdirs(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, hours="1")
    keys = _file(tmp_path / "api_keys.json", age_s=10**6)
    meta = _file(tmp_path / "meta.txt", age_s=10**6)
    sub = tmp_path / "profiles"
    sub.mkdir()
    nested = _file(sub / "ref.wav", age_s=10**6)
    cleanup_outputs(cfg, now=NOW)
    assert keys.exists() and meta.exists() and nested.exists()


def test_size_cap_deletes_oldest_first(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, hours="0", cap_mb=str(2.5 / 1024))  # 2.5 KB cap
    a = _file(tmp_path / "a.wav", age_s=300, size=1024)
    b = _file(tmp_path / "b.wav", age_s=200, size=1024)
    c = _file(tmp_path / "c.wav", age_s=100, size=1024)
    result = cleanup_outputs(cfg, now=NOW)
    assert not a.exists()
    assert b.exists() and c.exists()
    assert result["removed_by_size"] == 1


def test_zero_limits_disable_cleanup(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, hours="0", cap_mb="0")
    f = _file(tmp_path / "ancient.wav", age_s=10**7, size=4096)
    assert cleanup_outputs(cfg, now=NOW) == {"removed_by_age": 0, "removed_by_size": 0}
    assert f.exists()


def test_missing_output_dir_is_harmless(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path / "does-not-exist", monkeypatch)
    assert cleanup_outputs(cfg, now=NOW) == {"removed_by_age": 0, "removed_by_size": 0}
