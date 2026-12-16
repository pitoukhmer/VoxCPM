"""Input and audio validation + filesystem safety helpers.

Pure functions where possible so they are trivial to unit-test without the model.
Raises ``ValidationError`` (mapped to HTTP 400/413/415 by the API layer).
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import Optional, Tuple

from .config import TTSConfig, estimate_seconds, get_config


class ValidationError(Exception):
    """Raised for invalid user input. ``code`` is a stable machine code."""

    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(name: str, default: str = "file") -> str:
    """Return a safe, flat filename: no directories, no traversal, ASCII-ish."""
    name = unicodedata.normalize("NFKD", name or "")
    name = name.replace("\\", "/").split("/")[-1]  # strip any path components
    name = _SAFE_NAME_RE.sub("_", name).strip("._")
    name = name[:128]
    if not name or name in {".", ".."}:
        return default
    return name


def resolve_within(base_dir: os.PathLike | str, candidate_name: str) -> Path:
    """Resolve ``candidate_name`` strictly inside ``base_dir``.

    Rejects absolute paths and any traversal that escapes the base directory.
    Returns the resolved absolute path (which may not yet exist).
    """
    base = Path(base_dir).resolve()
    # Reject obvious traversal / absolute inputs before resolving.
    if candidate_name.startswith(("/", "\\")) or ".." in Path(candidate_name).parts:
        raise ValidationError("invalid_path", "Invalid filename.", 400)
    target = (base / candidate_name).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        raise ValidationError("invalid_path", "Invalid filename.", 400)
    return target


def validate_text(text: Optional[str], config: Optional[TTSConfig] = None) -> str:
    cfg = config or get_config()
    text = (text or "").strip()
    if not text:
        raise ValidationError("empty_text", "Text must not be empty.", 400)
    limit = cfg.text_limit()
    if len(text) > limit:
        raise ValidationError("text_too_long", f"Text exceeds maximum length of {limit} characters.", 400)
    if cfg.effective_provider() == "remote" and 0 < cfg.max_worker_seconds() < estimate_seconds(len(text)):
        raise ValidationError(
            "text_too_long", f"This text would make more than {cfg.max_worker_seconds():.0f} seconds of audio.", 400
        )
    return text


def validate_output_format(fmt: Optional[str], config: Optional[TTSConfig] = None) -> str:
    cfg = config or get_config()
    fmt = (fmt or "wav").strip().lower().lstrip(".")
    if fmt not in cfg.allowed_output_formats:
        raise ValidationError(
            "unsupported_output_format",
            f"Unsupported output format '{fmt}'. Allowed: {', '.join(cfg.allowed_output_formats)}.",
            400,
        )
    return fmt


def validate_upload_extension(filename: str, config: Optional[TTSConfig] = None) -> str:
    cfg = config or get_config()
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if not ext or ext not in cfg.allowed_audio_ext:
        raise ValidationError(
            "unsupported_audio_format",
            f"Unsupported audio format '{ext or '?'}'. Allowed: {', '.join(cfg.allowed_audio_ext)}.",
            415,
        )
    return ext


def validate_upload_size(num_bytes: int, config: Optional[TTSConfig] = None) -> None:
    cfg = config or get_config()
    limit = int(cfg.max_upload_mb * 1024 * 1024)
    if num_bytes <= 0:
        raise ValidationError("empty_upload", "Uploaded file is empty.", 400)
    if num_bytes > limit:
        raise ValidationError(
            "upload_too_large",
            f"Upload exceeds maximum size of {cfg.max_upload_mb:.0f} MB.",
            413,
        )


# What the decoder must recognise, whatever the file name claims.
_AUDIO_FORMATS = {"WAV", "WAVEX", "RF64", "MP3", "FLAC", "OGG"}


def probe_audio(path: os.PathLike | str) -> Tuple[float, int, int]:
    """Decode-probe an audio file. Returns (duration_s, sample_rate, channels).

    Uses soundfile; raises ValidationError if the file cannot be decoded.
    """
    try:
        import soundfile as sf

        info = sf.info(str(path))
        if info.format not in _AUDIO_FORMATS:
            raise ValidationError("unsupported_audio_format", "Use a WAV, MP3, FLAC or OGG recording.", 415)
        duration = float(info.frames) / float(info.samplerate) if info.samplerate else 0.0
        return duration, int(info.samplerate), int(info.channels)
    except ValidationError:
        raise
    except Exception as exc:
        # Do not echo exc: decoder messages include the server-side temp file path.
        raise ValidationError("invalid_audio", "Audio file could not be decoded.", 400) from exc


def validate_reference_audio(path: os.PathLike | str, config: Optional[TTSConfig] = None) -> Tuple[float, int, int]:
    cfg = config or get_config()
    duration, sr, channels = probe_audio(path)
    if duration <= 0:
        raise ValidationError("invalid_audio", "Audio has zero duration.", 400)
    if duration > cfg.max_audio_seconds:
        raise ValidationError(
            "audio_too_long",
            f"Reference audio exceeds maximum duration of {cfg.max_audio_seconds:.0f}s.",
            400,
        )
    return duration, sr, channels


def check_voice_consent(
    has_reference: bool, per_request_consent: Optional[bool], config: Optional[TTSConfig] = None
) -> None:
    """Using someone's reference voice requires explicit consent.

    Consent is satisfied by either the operator-level env ack (VOXCPM_VOICE_CONSENT_ACK)
    or a per-request ``consent=true``. No reference voice => nothing to consent to.
    """
    if not has_reference:
        return
    cfg = config or get_config()
    if cfg.voice_consent_ack or per_request_consent:
        return
    raise ValidationError(
        "voice_consent_required",
        "Confirm that this is your own voice, or that the speaker gave you permission (consent=true).",
        403,
    )
