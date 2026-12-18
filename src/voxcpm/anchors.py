"""Anchor recordings for the ready-made voices, and the sentences anchor takes are made from.

A ready-made voice without an anchor is only a description and a seed, so the model invents
it again for every line. Once an operator keeps a take (scripts/anchor_voices.py), every
line in that voice starts from the same recording and its transcript.

Files, under data/anchors/ (VOXCPM_ANCHORS_DIR):

    <voice id>/anchor.wav, anchor.json    the kept take and its transcript, seed and model
    _takes/<voice id>/<seed>.wav, .json   takes waiting to be listened to
"""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from .voice_policy import is_khmer

# Read aloud by the voice when a take is made, and kept as the anchor's transcript.
# About ten seconds: long enough to hold the voice, short enough for the worker's limits.
ANCHOR_TEXT = {
    "km": "សួស្តី! ខ្ញុំរីករាយណាស់ដែលបានជួបអ្នកនៅថ្ងៃនេះ។ ចូរយើងចាប់ផ្ដើមរឿងរបស់យើងជាមួយគ្នា។ "
    "រឿងនេះនិយាយអំពីភាពក្លាហាន មិត្តភាព និងក្ដីស្រឡាញ់។",
    "en": "Hello! I'm really glad to meet you today. Let's begin our story together. "
    "It is a story about courage, friendship, and love.",
}
ANCHOR_LANGUAGES = tuple(ANCHOR_TEXT)

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def anchor_text(language: str) -> str:
    return ANCHOR_TEXT.get(language, ANCHOR_TEXT["km"])


def anchor_language_for(text: str) -> str:
    return "km" if is_khmer(text) else "en"


@dataclass
class Anchor:
    path: str
    text: str
    seed: Optional[int] = None
    model_version: str = ""


@dataclass
class Take:
    voice_id: str
    seed: int
    path: str
    text: str
    model_version: str = ""


def _default_dir() -> Path:
    return Path(os.environ.get("VOXCPM_ANCHORS_DIR", "data/anchors"))


class AnchorStore:
    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = Path(base_dir) if base_dir is not None else _default_dir()

    def _voice_dir(self, voice_id: str) -> Optional[Path]:
        return self.base_dir / voice_id if _ID.match(voice_id or "") and not voice_id.startswith("_") else None

    def _take_dir(self, voice_id: str) -> Optional[Path]:
        return self.base_dir / "_takes" / voice_id if self._voice_dir(voice_id) else None

    def get(self, voice_id: str) -> Optional[Anchor]:
        d = self._voice_dir(voice_id)
        if d is None:
            return None
        wav, meta = d / "anchor.wav", d / "anchor.json"
        if not wav.is_file() or wav.is_symlink() or not meta.is_file():
            return None
        try:
            info = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        text = info.get("text") if isinstance(info, dict) else None
        if not isinstance(text, str) or not text.strip():
            return None
        seed = info.get("seed")
        return Anchor(
            str(wav), text.strip(), seed if isinstance(seed, int) else None, str(info.get("model_version", ""))
        )

    def add_take(self, voice_id: str, seed: int, source: Path, text: str, model_version: str = "") -> Take:
        d = self._take_dir(voice_id)
        if d is None:
            raise ValueError("invalid voice id")
        d.mkdir(parents=True, exist_ok=True)
        wav = d / f"{int(seed)}.wav"
        shutil.copyfile(source, wav)
        (d / f"{int(seed)}.json").write_text(
            json.dumps({"text": text, "seed": int(seed), "model_version": model_version}, ensure_ascii=False),
            encoding="utf-8",
        )
        return Take(voice_id, int(seed), str(wav), text, model_version)

    def takes(self, voice_id: str) -> List[Take]:
        d = self._take_dir(voice_id)
        found: List[Take] = []
        if d is None or not d.is_dir():
            return found
        for meta in sorted(d.glob("*.json")):
            try:
                info = json.loads(meta.read_text(encoding="utf-8"))
                wav = meta.with_suffix(".wav")
                if wav.is_file() and isinstance(info.get("seed"), int) and isinstance(info.get("text"), str):
                    found.append(
                        Take(voice_id, info["seed"], str(wav), info["text"], str(info.get("model_version", "")))
                    )
            except (OSError, ValueError, AttributeError):
                continue
        return found

    def keep(self, voice_id: str, seed: int) -> Anchor:
        """Make one waiting take the voice's anchor. Earlier anchors are replaced."""
        take = next((t for t in self.takes(voice_id) if t.seed == int(seed)), None)
        d = self._voice_dir(voice_id)
        if take is None or d is None:
            raise FileNotFoundError(f"no take {seed} for {voice_id}")
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "anchor.wav.tmp"
        shutil.copyfile(take.path, tmp)
        os.replace(tmp, d / "anchor.wav")
        (d / "anchor.json").write_text(
            json.dumps({"text": take.text, "seed": take.seed, "model_version": take.model_version}, ensure_ascii=False),
            encoding="utf-8",
        )
        return Anchor(str(d / "anchor.wav"), take.text, take.seed, take.model_version)

    def remove(self, voice_id: str) -> bool:
        d = self._voice_dir(voice_id)
        if d is None or not (d / "anchor.wav").exists():
            return False
        (d / "anchor.wav").unlink(missing_ok=True)
        (d / "anchor.json").unlink(missing_ok=True)
        return True


_store: Optional[AnchorStore] = None


def get_anchor_store() -> AnchorStore:
    global _store
    if _store is None:
        _store = AnchorStore()
    return _store


__all__ = [
    "ANCHOR_LANGUAGES",
    "ANCHOR_TEXT",
    "Anchor",
    "AnchorStore",
    "Take",
    "anchor_language_for",
    "anchor_text",
    "get_anchor_store",
]
