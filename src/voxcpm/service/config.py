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


def _provider() -> str:
    """TTS_BACKEND wins over the older TTS_PROVIDER. Mock is the default, so the real
    model or a GPU worker is only ever used when someone asks for it."""
    name = _env("TTS_BACKEND", _env("TTS_PROVIDER", "mock")).lower()
    return {"local": "voxcpm", "remote_gpu": "remote"}.get(name, name)


# Average speaking speed, rounded up: 42 Khmer characters measured 3.2 s.
SECONDS_PER_CHARACTER = 0.077


def estimate_seconds(characters: int) -> float:
    """Length of the recording a text will make. Needed before any audio exists."""
    return characters * SECONDS_PER_CHARACTER


@dataclass
class TTSConfig:
    provider: str = field(default_factory=_provider)
    mock_mode: bool = field(default_factory=lambda: _env_bool("TTS_MOCK_MODE", False))

    model: str = field(default_factory=lambda: _env("VOXCPM_MODEL", _default_model()))
    device: str = field(default_factory=lambda: _env("VOXCPM_DEVICE", "auto").lower())
    dtype: str = field(default_factory=lambda: _env("VOXCPM_DTYPE", "auto").lower())

    output_dir: str = field(default_factory=lambda: _env("VOXCPM_OUTPUT_DIR", "data/outputs"))

    max_text_length: int = field(
        default_factory=lambda: _env_int("MAX_TEXT_LENGTH", _env_int("VOXCPM_MAX_TEXT_LENGTH", 2000))
    )
    # Longest reference recording accepted for a voice (not generated audio).
    max_audio_seconds: float = field(default_factory=lambda: _env_float("VOXCPM_MAX_AUDIO_SECONDS", 60.0))
    max_upload_mb: float = field(default_factory=lambda: _env_float("VOXCPM_MAX_UPLOAD_MB", 25.0))
    allowed_audio_ext: List[str] = field(
        default_factory=lambda: [
            e.strip().lower().lstrip(".")
            for e in _env("VOXCPM_ALLOWED_AUDIO_EXT", "wav,mp3,flac,ogg").split(",")
            if e.strip()
        ]
    )
    allowed_output_formats: List[str] = field(
        default_factory=lambda: [
            e.strip().lower().lstrip(".") for e in _env("VOXCPM_ALLOWED_OUTPUT_FORMATS", "wav").split(",") if e.strip()
        ]
    )

    # Limits per request and per customer. 0 means no limit.
    max_generated_seconds: float = field(default_factory=lambda: _env_float("MAX_AUDIO_SECONDS", 0.0))
    monthly_audio_seconds: float = field(default_factory=lambda: _env_float("MONTHLY_AUDIO_SECONDS", 0.0))
    max_jobs_per_user: int = field(default_factory=lambda: max(1, _env_int("MAX_JOBS_PER_USER", 3)))
    max_concurrent_jobs: int = field(default_factory=lambda: max(1, _env_int("MAX_CONCURRENT_JOBS", 1)))

    # GPU worker. Server-side only: never sent to the browser, printed or logged.
    gpu_worker_url: str = field(default_factory=lambda: _env("GPU_WORKER_URL", ""))
    gpu_worker_api_key: str = field(default_factory=lambda: _env("GPU_WORKER_API_KEY", ""), repr=False)
    gpu_worker_timeout_seconds: float = field(default_factory=lambda: _env_float("GPU_WORKER_TIMEOUT_SECONDS", 120.0))
    gpu_worker_max_concurrency: int = field(default_factory=lambda: _env_int("GPU_WORKER_MAX_CONCURRENCY", 1))
    gpu_worker_max_audio_seconds: float = field(default_factory=lambda: _env_float("GPU_WORKER_MAX_AUDIO_SECONDS", 0.0))
    gpu_worker_max_text_length: int = field(default_factory=lambda: _env_int("GPU_WORKER_MAX_TEXT_LENGTH", 0))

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

    def text_limit(self) -> int:
        """Longest text for one piece of speech, including the GPU worker's own limit when it is used."""
        if self.effective_provider() == "remote" and self.gpu_worker_max_text_length > 0:
            return min(self.max_text_length, self.gpu_worker_max_text_length)
        return self.max_text_length

    def max_worker_seconds(self) -> float:
        """Longest audio one GPU worker job may return. 0 means no limit."""
        limits = [x for x in (self.gpu_worker_max_audio_seconds, self.max_generated_seconds) if x > 0]
        return min(limits) if limits else 0.0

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
        return {k: v for k, v in asdict(self).items() if not k.startswith("gpu_worker_")}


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
