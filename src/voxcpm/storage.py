"""Persistent storage for voice profiles."""
import json
import re
import uuid
import shutil
import random
from pathlib import Path
from dataclasses import dataclass, asdict, field
from typing import Optional, List

_BASE = Path("data")
PROFILES_DIR = _BASE / "profiles"
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


@dataclass
class VoiceProfile:
    id: str
    name: str
    description: str = ""
    control_instruction: str = ""
    voice_preset: str = "Default / Custom"
    voice_style: str = "Standard / Neutral"
    cfg_value: float = 2.0
    inference_timesteps: int = 10
    has_reference_audio: bool = False   # an uploaded recording of a real person (reference.wav)
    voice_seed: int = field(default_factory=lambda: random.randint(1, 2**31 - 1))
    # Exactly what is said in reference.wav. With it the model continues as that speaker.
    reference_text: str = ""
    reference_text_source: str = ""     # "typed", or "auto" when speech recognition filled it in
    # A take the model made from the description and the owner kept (anchor.wav).
    # It is not a person's recording, so recording permissions do not apply to it.
    has_anchor: bool = False
    anchor_text: str = ""
    anchor_seed: Optional[int] = None

    owner_id: str = ""      # access key that created it; empty => created by the operator
    shared: bool = True     # shared voices are offered to every customer

    @classmethod
    def create(cls, name: str, **kwargs) -> "VoiceProfile":
        return cls(id=str(uuid.uuid4()), name=name, **kwargs)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "VoiceProfile":
        valid = {k for k in cls.__dataclass_fields__}
        filtered = {k: v for k, v in d.items() if k in valid}
        # Backward compat: derive a stable seed from the UUID for profiles saved before this field
        if "voice_seed" not in filtered and "id" in d:
            filtered["voice_seed"] = int(d["id"].replace("-", ""), 16) % (2**31 - 1) or 1
        return cls(**filtered)

    @property
    def anchored(self) -> bool:
        """Has a recording that holds the voice: an upload or a kept take."""
        return self.has_reference_audio or self.has_anchor

    def display_name(self) -> str:
        return f"{self.name} [{self.id[:8]}]"


class ProfileStore:
    def __init__(self, base_dir: Path = PROFILES_DIR):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _dir(self, pid: str) -> Path:
        # Ids come from URLs: anything that is not a plain id ("..", ".") must never reach the disk.
        if not _ID_RE.match(pid or ""):
            return self.base_dir / "_invalid_id"
        return self.base_dir / pid

    def _meta(self, pid: str) -> Path:
        return self._dir(pid) / "meta.json"

    def save(self, profile: VoiceProfile, audio_src: Optional[str] = None) -> VoiceProfile:
        d = self._dir(profile.id)
        d.mkdir(exist_ok=True)
        if audio_src and Path(audio_src).exists():
            dst = d / "reference.wav"
            shutil.copy2(audio_src, dst)
            profile.has_reference_audio = True
        self._meta(profile.id).write_text(json.dumps(profile.to_dict(), indent=2))
        return profile

    def load(self, pid: str) -> Optional[VoiceProfile]:
        p = self._meta(pid)
        if not p.exists():
            return None
        return VoiceProfile.from_dict(json.loads(p.read_text()))

    def list_all(self) -> List[VoiceProfile]:
        result = []
        if not self.base_dir.exists():
            return result
        for d in sorted(self.base_dir.iterdir()):
            if d.is_dir():
                pr = self.load(d.name)
                if pr:
                    result.append(pr)
        return result

    def delete(self, pid: str) -> bool:
        d = self._dir(pid)
        if d.exists():
            shutil.rmtree(d)
            return True
        return False

    def audio_path(self, pid: str) -> Optional[str]:
        p = self._dir(pid) / "reference.wav"
        return str(p) if p.exists() else None

    # ── Takes and anchors for voices made from a description ──────────────

    def take_path(self, pid: str) -> Path:
        """Where the latest take waits to be kept or replaced."""
        return self._dir(pid) / "take.wav"

    def take_info(self, pid: str) -> Optional[dict]:
        meta = self._dir(pid) / "take.json"
        if not meta.is_file() or not self.take_path(pid).is_file():
            return None
        try:
            info = json.loads(meta.read_text())
        except (OSError, ValueError):
            return None
        if not isinstance(info, dict) or not isinstance(info.get("text"), str) or not isinstance(info.get("seed"), int):
            return None
        return info

    def save_take_info(self, pid: str, *, text: str, seed: int, model_version: str = "") -> None:
        (self._dir(pid) / "take.json").write_text(
            json.dumps({"text": text, "seed": seed, "model_version": model_version}, ensure_ascii=False)
        )

    def keep_take(self, profile: VoiceProfile) -> VoiceProfile:
        """Make the waiting take this voice's anchor, so every line starts from the same sound."""
        info = self.take_info(profile.id)
        if info is None:
            raise FileNotFoundError("no take")
        d = self._dir(profile.id)
        shutil.move(str(self.take_path(profile.id)), str(d / "anchor.wav"))
        (d / "take.json").unlink(missing_ok=True)
        profile.has_anchor = True
        profile.anchor_text = info["text"]
        profile.anchor_seed = info["seed"]
        # The kept take's seed is the voice's seed from now on.
        profile.voice_seed = info["seed"]
        return self.save(profile)

    def anchor_path(self, pid: str) -> Optional[str]:
        p = self._dir(pid) / "anchor.wav"
        return str(p) if p.exists() else None

    def drop_anchor(self, profile: VoiceProfile) -> VoiceProfile:
        """The description changed, so the kept take no longer matches it."""
        d = self._dir(profile.id)
        for name in ("anchor.wav", "take.wav", "take.json"):
            (d / name).unlink(missing_ok=True)
        profile.has_anchor, profile.anchor_text, profile.anchor_seed = False, "", None
        return self.save(profile)

    def display_names(self) -> List[str]:
        return [p.display_name() for p in self.list_all()]

    def find_by_display(self, display: str) -> Optional[VoiceProfile]:
        for p in self.list_all():
            if p.display_name() == display:
                return p
        return None


_store: Optional[ProfileStore] = None


def get_profile_store() -> ProfileStore:
    global _store
    if _store is None:
        _store = ProfileStore()
    return _store
