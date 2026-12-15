"""Small structured-logging helpers.

Emits a single key=value line per request with only safe fields. Never logs
text content, API keys, authorization headers, or reference-voice data.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Optional

logger = logging.getLogger("voxcpm.service")

# Fields that must never be logged even if passed in.
_FORBIDDEN = {"text", "api_key", "authorization", "key", "secret", "token", "prompt_text"}


def new_request_id() -> str:
    return uuid.uuid4().hex[:16]


def log_event(event: str, **fields: Any) -> None:
    safe = {k: v for k, v in fields.items() if k.lower() not in _FORBIDDEN and v is not None}
    parts = [f"event={event}"] + [f"{k}={v}" for k, v in safe.items()]
    logger.info(" ".join(parts))


def log_error(event: str, request_id: Optional[str], code: str, **fields: Any) -> None:
    safe = {k: v for k, v in fields.items() if k.lower() not in _FORBIDDEN and v is not None}
    parts = [f"event={event}", f"request_id={request_id}", f"error_code={code}"]
    parts += [f"{k}={v}" for k, v in safe.items()]
    logger.warning(" ".join(parts))
