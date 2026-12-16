"""The request body of POST /v1/jobs, and every check made before a job is accepted.

Unknown fields are refused. The worker has no voices of its own, so a request that names
a voice or profile must fail instead of quietly using a different voice.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Optional

import numpy as np
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import CONTRACT_VERSION
from .config import WorkerConfig

JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
# Languages of VoxCPM2 (see README.md), by ISO code.
LANGUAGES = frozenset(
    "ar my zh da nl en fi fr de el he hi id it ja km ko lo ms no nb nn pl pt ru es sw sv tl fil th tr vi".split()
)
_AUDIO_FORMATS = {"WAV", "WAVEX", "RF64", "MP3", "FLAC", "OGG"}


class JobError(Exception):
    """Refused or failed, with a code from the contract. The message never holds input, paths or secrets."""

    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.http_status = code, message, http_status


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class ReferenceAudio(_Strict):
    encoding: Literal["base64"]
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    data: str


class Voice(_Strict):
    instruction: str = Field("", max_length=2000)
    seed: Optional[int] = Field(None, ge=0, lt=2**32)
    reference_audio: Optional[ReferenceAudio] = None
    reference_text: Optional[str] = Field(None, max_length=5000)


class Options(_Strict):
    cfg_value: float = Field(2.0, ge=0.1, le=10)
    inference_timesteps: int = Field(10, ge=1, le=50)
    denoise: bool = False


class JobRequest(_Strict):
    contract_version: Literal["1"]
    job_id: str
    text: str
    language: Optional[str] = None
    voice: Voice = Field(default_factory=Voice)
    options: Options = Field(default_factory=Options)
    output_format: Literal["wav"] = "wav"
    max_audio_seconds: Optional[float] = Field(None, gt=0, le=3600)


@dataclass
class Work:
    """A checked job. Holds private text and audio, so it is dropped as soon as the job ends."""

    text: str
    instruction: str
    seed: Optional[int]
    reference: Optional[np.ndarray]
    reference_rate: int
    reference_text: Optional[str]
    cfg_value: float
    steps: int
    denoise: bool
    max_audio_seconds: float  # 0 => no limit


def _bad(message: str) -> JobError:
    return JobError("invalid_request", message)


def _clean(text: str) -> str:
    if any(unicodedata.category(c) in {"Cc", "Cs"} and c not in "\n\r\t" for c in text):
        raise _bad("The text contains characters that cannot be spoken.")
    return text.strip()


def read_reference(ref: ReferenceAudio, config: WorkerConfig) -> "tuple[np.ndarray, int]":
    """Decode the recording in memory. The model only ever sees a clean WAV made from the result."""

    def refuse(why: str) -> JobError:
        return JobError("invalid_reference_audio", why)

    limit = int(config.max_reference_mb * 1024 * 1024)
    if len(ref.data) > limit * 4 // 3 + 4:
        raise refuse("The recording is too large.")
    try:
        data = base64.b64decode(ref.data, validate=True)
    except (binascii.Error, ValueError):
        raise refuse("The recording is not valid base64.") from None
    if not data or len(data) > limit:
        raise refuse("The recording is empty or too large.")
    if hashlib.sha256(data).hexdigest() != ref.sha256:
        raise refuse("The recording does not match its checksum.")
    try:
        with sf.SoundFile(io.BytesIO(data)) as f:
            if f.format not in _AUDIO_FORMATS:
                raise refuse("The recording must be WAV, MP3, FLAC or OGG.")
            if not 1 <= f.channels <= 2 or not 8000 <= f.samplerate <= 192000:
                raise refuse("The recording has an unusual format.")
            # Read by count, not by the length the file claims, so a false header cannot fill the memory.
            most = int(config.max_reference_seconds * f.samplerate)
            audio = f.read(most + 1, dtype="float32", always_2d=True)
            rate = int(f.samplerate)
    except JobError:
        raise
    except Exception:
        raise refuse("The recording could not be decoded.") from None
    if len(audio) > most:
        raise refuse(f"The recording is longer than {config.max_reference_seconds:.0f} seconds.")
    if not len(audio) or not np.isfinite(audio).all():
        raise refuse("The recording has no usable sound.")
    return audio.mean(axis=1), rate


def parse_job(body: bytes, config: WorkerConfig) -> "tuple[str, Work]":
    try:
        req = JobRequest.model_validate_json(body)
    except ValidationError as exc:
        # Name the field only: pydantic's own message repeats the input.
        where = ".".join(str(p) for p in exc.errors(include_input=False, include_url=False)[0]["loc"])
        known = re.fullmatch(r"[a-z0-9_.]{1,60}", where)
        raise _bad(f"Check the field '{where}'." if known else "The request is not valid.") from None
    except ValueError:
        raise _bad("The request is not valid.") from None
    if not JOB_ID.fullmatch(req.job_id):
        raise _bad("Check the field 'job_id'.")
    text = _clean(req.text)
    if not text:
        raise _bad("The text is empty.")
    if len(text) > config.max_text_length:
        raise JobError("text_too_long", f"The text is longer than {config.max_text_length} characters.")
    if req.language is not None and req.language.lower().split("-")[0] not in LANGUAGES:
        raise JobError("unsupported_language", "The model does not support this language.")

    reference, rate = None, 0
    if req.voice.reference_audio is not None:
        if req.options.denoise and not config.denoiser:
            raise _bad("This worker has no noise removal.")
        reference, rate = read_reference(req.voice.reference_audio, config)
    elif (req.voice.reference_text or "").strip():
        raise _bad("reference_text needs reference_audio.")
    limits = [x for x in (req.max_audio_seconds, config.max_audio_seconds) if x]
    return req.job_id, Work(
        text=text,
        instruction=_clean(req.voice.instruction),
        seed=req.voice.seed,
        reference=reference,
        reference_rate=rate,
        reference_text=_clean(req.voice.reference_text or "") or None,
        cfg_value=req.options.cfg_value,
        steps=req.options.inference_timesteps,
        denoise=req.options.denoise and reference is not None,
        max_audio_seconds=min(limits) if limits else 0.0,
    )


__all__ = ["CONTRACT_VERSION", "JOB_ID", "JobError", "Work", "parse_job", "read_reference"]
