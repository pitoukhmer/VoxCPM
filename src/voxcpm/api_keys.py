"""API Key Management & Authentication for VoxCPM (ElevenLabs-style).

Supports:
- Generation of secret keys formatted as `vox_live_<32_random_hex>`
- Masking for UI display (e.g. `vox_live_••••••••3a9f`)
- Full reveal for admin management
- Tracking creation timestamp, last used timestamp, and usage counts
- Thread-safe persistent JSON storage in data/api_keys.json
- Authentication verification for FastAPI endpoints
"""

import os
import json
import time
import hmac
import hashlib
import secrets
import threading
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any

_DATA_DIR = Path("data")
_KEYS_FILE = _DATA_DIR / "api_keys.json"
_LOCK = threading.RLock()


@dataclass
class APIKey:
    id: str
    name: str
    key: str
    prefix: str
    masked_key: str
    created_at: str
    last_used_at: Optional[str] = None
    usage_count: int = 0
    is_active: bool = True
    # "customer" sees only its own work; "admin" can also manage keys and every voice.
    role: str = "customer"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def to_dict(self, expose_full_key: bool = False) -> Dict[str, Any]:
        data = asdict(self)
        if not expose_full_key:
            data["key"] = self.masked_key
        return data

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "APIKey":
        return cls(
            id=d["id"],
            name=d.get("name", "Default Key"),
            key=d["key"],
            prefix=d.get("prefix", "vox_live_"),
            masked_key=d.get("masked_key", mask_key(d["key"])),
            created_at=d.get("created_at", time.strftime("%Y-%m-%d %H:%M:%S")),
            last_used_at=d.get("last_used_at"),
            usage_count=int(d.get("usage_count", 0)),
            is_active=bool(d.get("is_active", True)),
            role="admin" if d.get("role") == "admin" else "customer",
        )


def mask_key(key: str) -> str:
    """Mask key preserving prefix and last 4 characters, e.g. vox_live_••••••••3a9f."""
    if len(key) <= 12:
        return key[:4] + "••••" + key[-2:]
    prefix = "vox_live_" if key.startswith("vox_live_") else key[:6]
    suffix = key[-4:]
    return f"{prefix}••••••••{suffix}"


class APIKeyStore:
    def __init__(self, file_path: Path = _KEYS_FILE):
        self.file_path = Path(file_path)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_file()

    def _ensure_file(self):
        with _LOCK:
            if not self.file_path.exists():
                self._write_raw([])

    def _read_raw(self) -> List[Dict[str, Any]]:
        with _LOCK:
            if not self.file_path.exists():
                return []
            try:
                with open(self.file_path, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if not content:
                        return []
                    return json.loads(content)
            except Exception:
                return []

    def _write_raw(self, items: List[Dict[str, Any]]):
        with _LOCK:
            tmp = self.file_path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, indent=2)
            tmp.replace(self.file_path)

    def list_all(self, expose_full_key: bool = False) -> List[Dict[str, Any]]:
        with _LOCK:
            raw = self._read_raw()
            keys = [APIKey.from_dict(d) for d in raw]
            return [k.to_dict(expose_full_key=expose_full_key) for k in keys]

    def count(self) -> int:
        with _LOCK:
            return len(self._read_raw())

    def get_by_id(self, key_id: str) -> Optional[APIKey]:
        with _LOCK:
            for d in self._read_raw():
                if d.get("id") == key_id:
                    return APIKey.from_dict(d)
            return None

    def get_by_key(self, raw_key: str) -> Optional[APIKey]:
        with _LOCK:
            raw_key_clean = raw_key.strip()
            for d in self._read_raw():
                if d.get("key") == raw_key_clean:
                    return APIKey.from_dict(d)
            return None

    def create(self, name: str = "College Dev Key", role: str = "customer") -> APIKey:
        with _LOCK:
            raw_list = self._read_raw()
            key_id = f"key_{secrets.token_hex(6)}"
            token_secret = secrets.token_hex(16)
            full_key = f"vox_live_{token_secret}"
            masked = mask_key(full_key)
            created_at = time.strftime("%Y-%m-%d %H:%M:%S")

            api_key = APIKey(
                id=key_id,
                name=name.strip() or "Unnamed Key",
                key=full_key,
                prefix="vox_live_",
                masked_key=masked,
                created_at=created_at,
                last_used_at=None,
                usage_count=0,
                is_active=True,
                role="admin" if role == "admin" else "customer",
            )

            raw_list.insert(0, asdict(api_key))
            self._write_raw(raw_list)
            return api_key

    def delete(self, key_id: str) -> bool:
        with _LOCK:
            raw_list = self._read_raw()
            initial_len = len(raw_list)
            filtered = [d for d in raw_list if d.get("id") != key_id]
            if len(filtered) != initial_len:
                self._write_raw(filtered)
                return True
            return False

    def toggle_active(self, key_id: str) -> Optional[APIKey]:
        with _LOCK:
            raw_list = self._read_raw()
            found = None
            for d in raw_list:
                if d.get("id") == key_id:
                    d["is_active"] = not d.get("is_active", True)
                    found = APIKey.from_dict(d)
                    break
            if found:
                self._write_raw(raw_list)
            return found

    def set_role(self, key_id: str, role: str) -> Optional[APIKey]:
        with _LOCK:
            raw_list = self._read_raw()
            for d in raw_list:
                if d.get("id") == key_id:
                    d["role"] = "admin" if role == "admin" else "customer"
                    self._write_raw(raw_list)
                    return APIKey.from_dict(d)
            return None

    def touch(self, key_id: Optional[str]) -> None:
        """Note that a key was used through the studio, which signs in with a cookie."""
        with _LOCK:
            raw_list = self._read_raw()
            for d in raw_list:
                if d.get("id") == key_id:
                    d["last_used_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                    self._write_raw(raw_list)
                    return

    def verify_and_record(self, raw_key: str) -> Optional[APIKey]:
        """Verify the given key string and record usage timestamp + counter."""
        if not raw_key:
            return None
        with _LOCK:
            raw_list = self._read_raw()
            clean_key = raw_key.strip()
            for d in raw_list:
                if d.get("key") == clean_key and d.get("is_active", True):
                    d["usage_count"] = int(d.get("usage_count", 0)) + 1
                    d["last_used_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                    self._write_raw(raw_list)
                    return APIKey.from_dict(d)
            return None


SESSION_SECONDS = 30 * 24 * 3600


def _session_signature(key: APIKey, expires: int) -> str:
    return hmac.new(key.key.encode(), f"session:{key.id}:{expires}".encode(), hashlib.sha256).hexdigest()


def make_session(key: APIKey) -> str:
    """Signed browser session. It is signed with the key itself, so disabling or
    deleting the key ends every session, and the key never sits in the cookie."""
    expires = int(time.time()) + SESSION_SECONDS
    return f"{key.id}.{expires}.{_session_signature(key, expires)}"


def read_session(store: APIKeyStore, token: Optional[str]) -> Optional[APIKey]:
    try:
        key_id, expires, signature = (token or "").split(".")
        if int(expires) < time.time():
            return None
    except ValueError:
        return None
    key = store.get_by_id(key_id)
    if not key or not key.is_active:
        return None
    return key if hmac.compare_digest(signature, _session_signature(key, int(expires))) else None


_STORE: Optional[APIKeyStore] = None


def get_api_key_store() -> APIKeyStore:
    global _STORE
    if _STORE is None:
        _STORE = APIKeyStore()
    return _STORE
