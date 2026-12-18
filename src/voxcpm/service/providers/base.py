"""TTS provider abstraction.

A provider hides *how* audio is produced behind a small, stable interface so the
API routes never talk to a concrete model directly. Three concrete providers exist:
MockTTSProvider (deterministic, no model), VoxCPMProvider (real model on this
computer) and RemoteGPUProvider (a separate GPU worker).
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

from ..validation import ValidationError


class ProviderError(ValidationError):
    """The provider could not make the audio. Has a stable code and a message that is safe to show."""


@dataclass
class SynthesisRequest:
    """Validated synthesis parameters passed to a provider.

    Fields mirror what the existing VoxCPMDemo.generate_tts_audio accepts, so the
    VoxCPM provider is a faithful pass-through.
    """

    text: str
    control_instruction: str = ""
    reference_wav_path: Optional[str] = None
    prompt_text: str = ""  # exactly what is said in the reference recording
    # The reference is a take the model made and the owner kept, not a person's recording.
    synthetic_reference: bool = False
    cfg_value: float = 2.0
    inference_timesteps: int = 10
    denoise: bool = False
    seed: Optional[int] = None
    language: Optional[str] = None  # ISO code when known; the model detects it otherwise
    job_id: Optional[str] = None  # lets a remote worker recognise a repeated request
    # Called while waiting. Raises to stop the work (see jobs.JobCancelled).
    check_cancel: Optional[Callable[[], None]] = None


@dataclass
class SynthesisResult:
    sample_rate: int
    audio: np.ndarray
    seed: Optional[int] = None
    provider: str = ""
    device: str = ""
    duration_s: float = 0.0
    model_version: str = ""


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

    @property
    def model_version(self) -> str:
        return "unknown"

    @abc.abstractmethod
    def synthesize(self, req: SynthesisRequest) -> SynthesisResult: ...

    @abc.abstractmethod
    def health(self) -> ProviderHealth: ...
