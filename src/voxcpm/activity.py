"""Per-customer generation history and usage totals (one JSON file per access key)."""

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

ACTIVITY_DIR = Path("data") / "activity"
MAX_ITEMS = 200
_LOCK = threading.RLock()
_OWNER_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class ActivityStore:
    def __init__(self, base_dir: Path = ACTIVITY_DIR):
        self.base_dir = Path(base_dir)

    def _path(self, owner: str) -> Path:
        owner = owner or "local"
        if not _OWNER_RE.match(owner):
            raise ValueError("invalid owner id")
        return self.base_dir / f"{owner}.json"

    def _read(self, owner: str) -> Dict[str, Any]:
        try:
            data = json.loads(self._path(owner).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        data.setdefault("totals", {"generations": 0, "characters": 0, "seconds": 0.0})
        data.setdefault("months", {})
        data.setdefault("items", [])
        return data

    def _write(self, owner: str, data: Dict[str, Any]) -> None:
        path = self._path(owner)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def record(
        self, owner: str, *, kind: str, title: str, voice: str, file: str, characters: int, seconds: float,
        source: str = "studio", cues: Optional[List[dict]] = None,
    ) -> Dict[str, Any]:
        item = {
            "id": uuid.uuid4().hex,
            "kind": kind,
            "title": " ".join(title.split())[:160],
            "voice": voice,
            "file": file,
            "characters": int(characters),
            "seconds": round(float(seconds), 2),
            "source": source,
            "created_at": int(time.time()),
        }
        if cues:
            item["cues"] = cues
        with _LOCK:
            data = self._read(owner)
            month = time.strftime("%Y-%m")
            for bucket in (data["totals"], data["months"].setdefault(
                    month, {"generations": 0, "characters": 0, "seconds": 0.0})):
                bucket["generations"] += 1
                bucket["characters"] += item["characters"]
                bucket["seconds"] = round(bucket["seconds"] + item["seconds"], 2)
            data["items"] = [item, *data["items"]][:MAX_ITEMS]
            self._write(owner, data)
        return item

    def items(self, owner: str) -> List[Dict[str, Any]]:
        with _LOCK:
            return self._read(owner)["items"]

    def get(self, owner: str, item_id: str) -> Optional[Dict[str, Any]]:
        return next((i for i in self.items(owner) if i["id"] == item_id), None)

    def remove(self, owner: str, item_id: str) -> Optional[Dict[str, Any]]:
        """Remove one history row. Usage totals are kept."""
        with _LOCK:
            data = self._read(owner)
            found = next((i for i in data["items"] if i["id"] == item_id), None)
            if found:
                data["items"] = [i for i in data["items"] if i["id"] != item_id]
                self._write(owner, data)
            return found

    def usage(self, owner: str) -> Dict[str, Any]:
        with _LOCK:
            data = self._read(owner)
        empty = {"generations": 0, "characters": 0, "seconds": 0.0}
        return {"total": data["totals"], "month": data["months"].get(time.strftime("%Y-%m"), empty)}


_store: Optional[ActivityStore] = None


def get_activity_store() -> ActivityStore:
    global _store
    if _store is None:
        _store = ActivityStore()
    return _store
