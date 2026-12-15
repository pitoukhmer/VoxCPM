"""TTS provider abstraction.

A provider hides *how* audio is produced behind a small, stable interface so the
API routes never talk to a concrete model directly. Two concrete providers exist:
VoxCPMProvider (real model) and MockTTSProvider (deterministic, no model).
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Optional

import numpy as np


@dataclass
class SynthesisRequest:
    """Validated synthesis parameters passed to a provider.

    Fields mirror what the existing VoxCPMDemo.generate_tts_audio accepts, so the
    VoxCPM provider is a faithful pass-through.
    """

    text: str
    control_instruction: str = ""
    reference_wav_path: Optional[str] = None
    prompt_text: str = ""
    cfg_value: float = 2.0
    inference_timesteps: int = 10
    denoise: bool = False
    seed: Optional[int] = None


@dataclass
class SynthesisResult:
    sample_rate: int
    audio: np.ndarray
    seed: Optional[int] = None
    provider: str = ""
    device: str = ""
    duration_s: float = 0.0


@dataclass
class ProviderHealth:
    name: str
    ready: bool
    device: str = "unknown"
    model: str = "unknown"
    detail: str = ""
    extra: dict = field(default_factory=dict)


class TTSProvider(abc.ABC):
    """Abstract TTS provider. Implementations must be safe to construct cheaply;
    heavy model loading happens in load() so startup failure is graceful."""

    name: str = "base"

    @abc.abstractmethod
    def load(self) -> None:
        """Load/initialise the backend. Should be idempotent and may raise on
        unrecoverable failure (caller decides how to surface it)."""

    @property
    @abc.abstractmethod
    def is_ready(self) -> bool:
        """True once the provider can serve synthesize() calls."""

    @property
    @abc.abstractmethod
    def sample_rate(self) -> int: ...

    @property
    def device(self) -> str:
        return "unknown"

    @abc.abstractmethod
    def synthesize(self, req: SynthesisRequest) -> SynthesisResult: ...

    @abc.abstractmethod
    def health(self) -> ProviderHealth: ...
