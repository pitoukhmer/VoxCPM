"""Project management — named containers with cast (char->voice) and script drafts."""
import json
import re
import uuid
import shutil
from pathlib import Path
from dataclasses import dataclass, asdict, field
from typing import Optional, List, Dict
from datetime import datetime

_BASE = Path("data")
PROJECTS_DIR = _BASE / "projects"
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


@dataclass
class Project:
    id: str
    name: str
    description: str = ""
    theme: str = "default"
    cast: Dict[str, str] = field(default_factory=dict)   # char_name -> profile_id
    created_at: str = ""
    owner_id: str = ""      # access key that created it; empty => created by the operator

    @classmethod
    def create(cls, name: str, **kwargs) -> "Project":
        return cls(
            id=str(uuid.uuid4()),
            name=name,
            created_at=datetime.now().strftime("%Y-%m-%d"),
            **kwargs,
        )

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        valid = {k for k in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in valid})

    def display_name(self) -> str:
        return f"{self.name} [{self.id[:8]}]"


class ProjectStore:
    def __init__(self, base_dir: Path = PROJECTS_DIR):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _dir(self, pid: str) -> Path:
        # Ids come from URLs: anything that is not a plain id ("..", ".") must never reach the disk.
        if not _ID_RE.match(pid or ""):
            return self.base_dir / "_invalid_id"
        return self.base_dir / pid

    def _meta(self, pid: str) -> Path:
        return self._dir(pid) / "project.json"

    def save(self, project: Project) -> Project:
        d = self._dir(project.id)
        d.mkdir(exist_ok=True)
        (d / "scripts").mkdir(exist_ok=True)
        (d / "outputs").mkdir(exist_ok=True)
        self._meta(project.id).write_text(json.dumps(project.to_dict(), indent=2))
        return project

    def load(self, pid: str) -> Optional[Project]:
        p = self._meta(pid)
        if not p.exists():
            return None
        return Project.from_dict(json.loads(p.read_text()))

    def list_all(self) -> List[Project]:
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

    def display_names(self) -> List[str]:
        return [p.display_name() for p in self.list_all()]

    def find_by_display(self, display: str) -> Optional[Project]:
        for p in self.list_all():
            if p.display_name() == display:
                return p
        return None

    # ── Script drafts ─────────────────────────────────────────────────────
    def _safe_name(self, draft_name: str) -> str:
        return re.sub(r"[^\w\-\u1780-\u17FF]", "_", (draft_name or "draft").strip()) or "draft"

    def save_draft(self, pid: str, draft_name: str, content: str) -> str:
        scripts_dir = self._dir(pid) / "scripts"
        scripts_dir.mkdir(exist_ok=True)
        name = self._safe_name(draft_name)
        (scripts_dir / f"{name}.txt").write_text(content, encoding="utf-8")
        return name

    def list_drafts(self, pid: str) -> List[str]:
        scripts_dir = self._dir(pid) / "scripts"
        if not scripts_dir.exists():
            return []
        return sorted(p.stem for p in scripts_dir.glob("*.txt"))

    def load_draft(self, pid: str, draft_name: str) -> Optional[str]:
        path = self._dir(pid) / "scripts" / f"{self._safe_name(draft_name)}.txt"
        return path.read_text(encoding="utf-8") if path.exists() else None

    def delete_draft(self, pid: str, draft_name: str) -> bool:
        path = self._dir(pid) / "scripts" / f"{self._safe_name(draft_name)}.txt"
        if path.exists():
            path.unlink()
            return True
        return False

    def outputs_dir(self, pid: str) -> Path:
        d = self._dir(pid) / "outputs"
        d.mkdir(parents=True, exist_ok=True)
        return d


_pstore: Optional[ProjectStore] = None


def get_project_store() -> ProjectStore:
    global _pstore
    if _pstore is None:
        _pstore = ProjectStore()
    return _pstore
