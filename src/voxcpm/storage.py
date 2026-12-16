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
    has_reference_audio: bool = False
    voice_seed: int = field(default_factory=lambda: random.randint(1, 2**31 - 1))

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
