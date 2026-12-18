"""Fill in what is said in an uploaded voice recording, when the person left it blank.

Off unless VOXCPM_ASR=sensevoice and FunASR is installed. SenseVoice understands Chinese,
English, Cantonese, Japanese and Korean, not Khmer, so a Khmer recording still needs its
transcript typed in. A wrong transcript hurts the voice more than none, so an automatic
one is marked "auto" for the owner to check, and anything that fails leaves it blank.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from typing import Any, Optional

logger = logging.getLogger(__name__)

MAX_TRANSCRIPT_CHARS = 1000
_TAGS = re.compile(r"<\|[^|]*\|>")

_lock = threading.Lock()
_model: Any = None


def asr_engine() -> str:
    return os.environ.get("VOXCPM_ASR", "off").strip().lower()


def transcription_available() -> bool:
    if asr_engine() != "sensevoice":
        return False
    try:
        import funasr  # noqa: F401
    except Exception:
        return False
    return True


def _load() -> Any:
    global _model
    with _lock:
        if _model is None:
            from funasr import AutoModel

            device = os.environ.get("VOXCPM_ASR_DEVICE", "cpu")
            _model = AutoModel(model="iic/SenseVoiceSmall", disable_update=True, log_level="ERROR", device=device)
        return _model


def transcribe(path: str) -> str:
    """What is said in the recording, or "" when it cannot be told."""
    if not transcription_available():
        return ""
    try:
        result = _load().generate(input=path, language="auto", use_itn=True)
        text = str(result[0].get("text", "")) if result else ""
    except Exception as exc:
        logger.warning("transcription failed: %s", type(exc).__name__)
        return ""
    return clean_transcript(_TAGS.sub("", text))


def clean_transcript(text: Optional[str]) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:MAX_TRANSCRIPT_CHARS]


__all__ = ["MAX_TRANSCRIPT_CHARS", "asr_engine", "clean_transcript", "transcribe", "transcription_available"]
