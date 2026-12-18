"""How one line of speech is handed to VoxCPM2, so a voice sounds the same on every line.

Used by the GPU worker and by the model on this computer, so both make the same choices.
Plain Python with no heavy imports.

Three ways to make a voice, from strongest to weakest hold on who is speaking:

* continuation: the voice's own recording plus its exact transcript. The model carries on
  speaking as that person. Used when there is a transcript, no style direction for this
  line, and the transcript and the line are written in the same script (Khmer or not).
* reference: the recording alone, with an optional style direction such as "speaking
  calmly". The recording keeps the timbre; the direction changes only the delivery.
* description: no recording. The model invents a voice from a description and a seed.
  The same seed does not keep the same voice when the words change, which is why every
  cast voice should be anchored with a recording (an upload, or a kept take).

A voice with a recording is "anchored". An anchored line is made in one pass with its
fixed seed: no splitting into sentences that are each made from scratch, and no retry
with seed + 1, which would change the voice.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional, Tuple

_KHMER = re.compile(r"[ក-៿]")
_PARENS = re.compile(r"[()（）]")

# Longer text is still split into sentences: one pass over a long passage is slow and
# less stable. Script lines are almost always shorter than this.
DEFAULT_SINGLE_PASS_MAX_CHARS = 300


def single_pass_max_chars() -> int:
    try:
        value = int(os.environ.get("VOXCPM_SINGLE_PASS_MAX_CHARS", DEFAULT_SINGLE_PASS_MAX_CHARS))
    except ValueError:
        return DEFAULT_SINGLE_PASS_MAX_CHARS
    return max(0, value)


def is_khmer(text: str) -> bool:
    return bool(_KHMER.search(text or ""))


def same_script(a: str, b: str) -> bool:
    """Continuation reads the transcript and the new line as one passage, so both must be Khmer or both not."""
    return is_khmer(a) == is_khmer(b)


def clean_direction(instruction: Optional[str]) -> str:
    """A direction is wrapped in brackets for the model, so it must not contain any itself."""
    return _PARENS.sub("", instruction or "").strip()


def generation_kwargs(
    text: str,
    instruction: str = "",
    reference_path: Optional[str] = None,
    reference_text: Optional[str] = None,
) -> Tuple[Dict[str, Any], str]:
    """Keyword arguments for ``VoxCPM.generate`` (besides cfg, steps, seed and denoise), and the mode used."""
    direction = clean_direction(instruction)
    transcript = (reference_text or "").strip()
    anchored = reference_path is not None

    kwargs: Dict[str, Any] = {}
    if anchored and transcript and not direction and same_script(transcript, text):
        mode = "continuation"
        kwargs.update(
            text=text,
            reference_wav_path=reference_path,
            prompt_wav_path=reference_path,
            prompt_text=transcript,
        )
    else:
        mode = "reference" if anchored else "description"
        kwargs["text"] = f"({direction}){text}" if direction else text
        if anchored:
            kwargs["reference_wav_path"] = reference_path

    limit = single_pass_max_chars()
    # None keeps the model's own sentence splitting for long passages.
    kwargs["chunk_long_text"] = False if len(text) <= limit else None
    # A retry changes the seed. With a recording that would change the voice;
    # without one the retry is the only guard against a runaway take.
    kwargs["retry_badcase"] = not anchored
    return kwargs, mode


__all__ = [
    "DEFAULT_SINGLE_PASS_MAX_CHARS",
    "clean_direction",
    "generation_kwargs",
    "is_khmer",
    "same_script",
    "single_pass_max_chars",
]
