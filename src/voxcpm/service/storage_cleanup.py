"""Opportunistic retention/cleanup for the generated-audio output directory.

Local filesystem only. Deletes are confined to the configured output directory
and only touch generated artifact files (never profiles, projects, or keys).
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Iterable

from .config import TTSConfig, get_config

logger = logging.getLogger(__name__)

# Only these generated artifact types are ever eligible for cleanup.
_MANAGED_SUFFIXES = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".srt", ".zip"}


def _managed_files(output_dir: Path) -> Iterable[Path]:
    if not output_dir.is_dir():
        return []
    return [p for p in output_dir.iterdir() if p.is_file() and p.suffix.lower() in _MANAGED_SUFFIXES]


def cleanup_outputs(config: TTSConfig | None = None, now: float | None = None) -> dict:
    """Remove outputs older than the retention window, then enforce a size cap
    (deleting oldest first). Returns a small summary. Never raises outward."""
    cfg = config or get_config()
    now = now if now is not None else time.time()
    out = Path(cfg.output_dir)
    removed_age = 0
    removed_size = 0
    try:
        files = list(_managed_files(out))
        max_age_s = cfg.output_retention_hours * 3600.0

        # 1) Age-based retention.
        survivors = []
        for f in files:
            try:
                if max_age_s > 0 and (now - f.stat().st_mtime) > max_age_s:
                    f.unlink(missing_ok=True)
                    removed_age += 1
                else:
                    survivors.append(f)
            except OSError:
                survivors.append(f)

        # 2) Total-size cap (oldest first).
        cap_bytes = int(cfg.max_output_storage_mb * 1024 * 1024)
        if cap_bytes > 0:
            survivors.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0)
            total = sum(p.stat().st_size for p in survivors if p.exists())
            i = 0
            while total > cap_bytes and i < len(survivors):
                f = survivors[i]
                try:
                    sz = f.stat().st_size
                    f.unlink(missing_ok=True)
                    total -= sz
                    removed_size += 1
                except OSError:
                    pass
                i += 1
    except Exception as exc:  # cleanup must never break a request
        logger.warning("Output cleanup skipped: %s", exc)

    return {"removed_by_age": removed_age, "removed_by_size": removed_size}
