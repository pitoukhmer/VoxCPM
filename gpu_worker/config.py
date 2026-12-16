"""Worker settings, read from the environment. Unsafe settings stop the worker from starting."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path

MIN_TOKEN_LENGTH = 32


class ConfigError(Exception):
    """A setting is missing or unsafe. The message never contains the value of a secret."""


def _text(name: str, default: str = "") -> str:
    return (os.environ.get(name) or "").strip() or default


def _number(name: str, default: float, low: float, high: float) -> float:
    raw = _text(name)
    try:
        value = float(raw) if raw else default
    except ValueError:
        raise ConfigError(f"{name} must be a number.") from None
    if not low <= value <= high:  # also refuses NaN
        raise ConfigError(f"{name} must be between {low:g} and {high:g}.")
    return value


def _flag(name: str) -> bool:
    return _text(name).lower() in {"1", "true", "yes", "on"}


def _is_loopback(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class WorkerConfig:
    auth_token: str = field(repr=False)
    output_dir: Path
    mode: str = "real"  # real | mock
    device: str = "cuda"
    model: str = ""
    bind_host: str = "127.0.0.1"
    bind_port: int = 9100
    allow_non_local_bind: bool = False
    max_concurrency: int = 1
    max_queue: int = 1
    timeout_seconds: float = 120.0
    max_text_length: int = 2000
    max_audio_seconds: float = 0.0  # 0 => only the limit sent with each job
    max_reference_mb: float = 25.0
    max_reference_seconds: float = 60.0
    audio_ttl_seconds: float = 900.0
    job_ttl_seconds: float = 3600.0
    denoiser: bool = False

    def __post_init__(self) -> None:
        if self.mode not in {"real", "mock"}:
            raise ConfigError("WORKER_MODE must be 'real' or 'mock'.")
        if not self.auth_token:
            raise ConfigError("WORKER_AUTH_TOKEN is not set. The worker does not start without it.")
        if len(self.auth_token) < MIN_TOKEN_LENGTH or self.auth_token.upper().startswith("REPLACE"):
            raise ConfigError(f"WORKER_AUTH_TOKEN must be a random value of at least {MIN_TOKEN_LENGTH} characters.")
        if not self.auth_token.isascii() or any(c.isspace() for c in self.auth_token):
            raise ConfigError("WORKER_AUTH_TOKEN must be plain characters without spaces.")
        if self.max_concurrency != 1:
            # One loaded model keeps the state of one generation. A second one would corrupt both.
            raise ConfigError("WORKER_MAX_CONCURRENCY must be 1: the loaded model makes one piece of audio at a time.")
        if not _is_loopback(self.bind_host) and not self.allow_non_local_bind:
            raise ConfigError(
                "WORKER_BIND_HOST is not a local address. Keep 127.0.0.1, or set WORKER_ALLOW_NON_LOCAL_BIND=true "
                "when a container or a private network keeps the port closed to the internet."
            )
        if self.mode == "real" and not self.model:
            raise ConfigError("VOXCPM_MODEL must be the folder that holds the model files.")


def load_config() -> WorkerConfig:
    output = _text("WORKER_OUTPUT_DIR")
    if not output:
        raise ConfigError("WORKER_OUTPUT_DIR is not set.")
    return WorkerConfig(
        auth_token=_text("WORKER_AUTH_TOKEN"),
        output_dir=Path(output),
        mode=_text("WORKER_MODE", "real").lower(),
        device=_text("VOXCPM_DEVICE", "cuda").lower(),
        model=_text("VOXCPM_MODEL"),
        bind_host=_text("WORKER_BIND_HOST", "127.0.0.1"),
        bind_port=int(_number("WORKER_BIND_PORT", 9100, 1, 65535)),
        allow_non_local_bind=_flag("WORKER_ALLOW_NON_LOCAL_BIND"),
        max_concurrency=int(_number("WORKER_MAX_CONCURRENCY", 1, 1, 64)),
        max_queue=int(_number("WORKER_MAX_QUEUE", 1, 0, 20)),
        timeout_seconds=_number("WORKER_TIMEOUT_SECONDS", 120, 1, 3600),
        max_text_length=int(_number("WORKER_MAX_TEXT_LENGTH", 2000, 1, 20000)),
        max_audio_seconds=_number("WORKER_MAX_AUDIO_SECONDS", 0, 0, 3600),
        denoiser=_flag("WORKER_DENOISER"),
    )
