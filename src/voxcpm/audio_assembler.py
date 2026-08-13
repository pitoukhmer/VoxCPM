"""Assemble multiple audio clips with silence gaps."""
import numpy as np
import soundfile as sf
from typing import List, Tuple


def silence(seconds: float, sample_rate: int) -> np.ndarray:
    return np.zeros(max(1, int(seconds * sample_rate)), dtype=np.float32)


def assemble(clips: List[Tuple[np.ndarray, float]], sample_rate: int) -> np.ndarray:
    """Concatenate audio clips with silence gaps between them."""
    if not clips:
        return np.zeros(0, dtype=np.float32)
    parts = []
    for i, (audio, gap) in enumerate(clips):
        parts.append(np.asarray(audio, dtype=np.float32))
        if i < len(clips) - 1 and gap > 0:
            parts.append(silence(gap, sample_rate))
    return np.concatenate(parts)


def assemble_with_timings(
    clips: List[Tuple[np.ndarray, float]],
    sample_rate: int,
) -> Tuple[np.ndarray, List[Tuple[float, float]]]:
    """Like assemble() but also returns (start_sec, end_sec) per clip."""
    if not clips:
        return np.zeros(0, dtype=np.float32), []
    parts = []
    timings = []
    cursor = 0.0
    for i, (audio, gap) in enumerate(clips):
        audio_arr = np.asarray(audio, dtype=np.float32)
        duration = len(audio_arr) / sample_rate
        timings.append((cursor, cursor + duration))
        cursor += duration
        parts.append(audio_arr)
        if i < len(clips) - 1 and gap > 0:
            gap_samples = max(1, int(gap * sample_rate))
            parts.append(np.zeros(gap_samples, dtype=np.float32))
            cursor += gap
    return np.concatenate(parts), timings


def _fmt_srt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds % 1) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def generate_srt(
    characters: List[str],
    texts: List[str],
    timings: List[Tuple[float, float]],
) -> str:
    """Build an SRT subtitle string from characters, texts, and (start, end) timings."""
    entries = []
    for i, (char, text, (start, end)) in enumerate(zip(characters, texts, timings), 1):
        entries.append(
            f"{i}\n"
            f"{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n"
            f"[{char}] {text}\n"
        )
    return "\n".join(entries)


def save_wav(audio: np.ndarray, sample_rate: int, path: str) -> str:
    sf.write(path, audio, sample_rate)
    return path
