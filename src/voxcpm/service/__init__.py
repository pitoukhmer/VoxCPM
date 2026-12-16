"""VoxCPM service layer: environment-driven config + pluggable TTS providers.

This package is a thin, additive integration layer. It does NOT replace the
existing Gradio `VoxCPMDemo` or model code — the VoxCPM provider delegates to it
so runtime behavior is unchanged. It makes the service testable (mock mode),
configurable (env-driven), and safe (validation + provider health).
"""

from .config import TTSConfig, get_config, reset_config
from .providers import (
    ProviderError,
    TTSProvider,
    SynthesisRequest,
    SynthesisResult,
    build_provider,
    get_provider,
    set_provider,
    reset_provider,
)

__all__ = [
    "TTSConfig",
    "get_config",
    "reset_config",
    "ProviderError",
    "TTSProvider",
    "SynthesisRequest",
    "SynthesisResult",
    "build_provider",
    "get_provider",
    "set_provider",
    "reset_provider",
]
