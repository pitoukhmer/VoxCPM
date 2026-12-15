"""Environment-driven configuration for the VoxCPM TTS service.

Safe local defaults. No secrets are stored here. CLI args in server.py may
override individual values where explicitly passed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import List, Optional


def _env(name: str, default: str) -> str:
    val = os.environ.get(name)
    return default if val is None or val.strip() == "" else val.strip()


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except (TypeError, ValueError):
        return default


def _default_model() -> str:
    """Prefer a local model directory if present, else the HF id."""
    local = Path("pretrained_models/VoxCPM2")
    if local.is_dir() and (local / "model.safetensors").exists():
        return str(local)
    return "openbmb/VoxCPM2"


@dataclass
class TTSConfig:
    provider: str = field(default_factory=lambda: _env("TTS_PROVIDER", "voxcpm").lower())
    mock_mode: bool = field(default_factory=lambda: _env_bool("TTS_MOCK_MODE", False))

    model: str = field(default_factory=lambda: _env("VOXCPM_MODEL", _default_model()))
    device: str = field(default_factory=lambda: _env("VOXCPM_DEVICE", "auto").lower())
    dtype: str = field(default_factory=lambda: _env("VOXCPM_DTYPE", "auto").lower())

    output_dir: str = field(default_factory=lambda: _env("VOXCPM_OUTPUT_DIR", "data/outputs"))

    max_text_length: int = field(default_factory=lambda: _env_int("VOXCPM_MAX_TEXT_LENGTH", 2000))
    max_audio_seconds: float = field(default_factory=lambda: _env_float("VOXCPM_MAX_AUDIO_SECONDS", 60.0))
    max_upload_mb: float = field(default_factory=lambda: _env_float("VOXCPM_MAX_UPLOAD_MB", 25.0))
    allowed_audio_ext: List[str] = field(
        default_factory=lambda: [
            e.strip().lower().lstrip(".")
            for e in _env("VOXCPM_ALLOWED_AUDIO_EXT", "wav,mp3,flac,m4a,ogg").split(",")
            if e.strip()
        ]
    )
    allowed_output_formats: List[str] = field(
        default_factory=lambda: [
            e.strip().lower().lstrip(".") for e in _env("VOXCPM_ALLOWED_OUTPUT_FORMATS", "wav").split(",") if e.strip()
        ]
    )

    output_retention_hours: float = field(default_factory=lambda: _env_float("VOXCPM_OUTPUT_RETENTION_HOURS", 72.0))
    max_output_storage_mb: float = field(default_factory=lambda: _env_float("VOXCPM_MAX_OUTPUT_STORAGE_MB", 2000.0))

    enable_share: bool = field(default_factory=lambda: _env_bool("VOXCPM_ENABLE_SHARE", False))
    # "auto" => require auth only when at least one key exists (preserves dev-open default);
    # "true" => always require; "false" => never require (NOT recommended outside tests)
    require_auth: str = field(default_factory=lambda: _env("VOXCPM_REQUIRE_AUTH", "auto").lower())
    voice_consent_ack: bool = field(default_factory=lambda: _env_bool("VOXCPM_VOICE_CONSENT_ACK", False))

    def effective_provider(self) -> str:
        """Mock mode forces the mock provider regardless of TTS_PROVIDER."""
        if self.mock_mode or self.provider == "mock":
            return "mock"
        return self.provider

    def safe_summary(self) -> dict:
        """Startup/diagnostic info with NO secrets and NO sensitive paths leaked."""
        model = self.model
        # Avoid leaking absolute filesystem layout; show only the leaf for local paths.
        if os.path.sep in model and Path(model).exists():
            model = f"local:{Path(model).name}"
        return {
            "provider": self.effective_provider(),
            "device": self.device,
            "model": model,
            "mock_mode": self.mock_mode,
            "max_text_length": self.max_text_length,
            "require_auth": self.require_auth,
            "enable_share": self.enable_share,
        }

    def as_dict(self) -> dict:
        return asdict(self)


_CONFIG: Optional[TTSConfig] = None


def get_config() -> TTSConfig:
    global _CONFIG
    if _CONFIG is None:
        _CONFIG = TTSConfig()
    return _CONFIG


def reset_config() -> None:
    """Testing helper: force re-read from the environment on next get_config()."""
    global _CONFIG
    _CONFIG = None
