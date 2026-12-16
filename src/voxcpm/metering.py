"""Usage records and limits for every piece of audio the service makes.

Each request or background job holds one ``Ticket`` from the moment it is accepted.
Limits are checked before the ticket is given out, so a request over a limit never
reaches the model or a GPU worker. When the ticket is closed, one line is added to
``data/usage/<YYYY-MM>.jsonl``.

Records hold ids, durations and codes only: no text, keys, voices or file paths.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Optional

from .service.config import estimate_seconds, get_config
from .service.validation import ValidationError

logger = logging.getLogger(__name__)

USAGE_DIR = Path("data") / "usage"


class Ticket:
    """One accepted request or job."""

    def __init__(self, meter: "Meter", user_id: str, job_id: str, reserved: float) -> None:
        self._meter = meter
        self.user_id, self.job_id, self.reserved = user_id, job_id, reserved
        self.created_at = time.time()
        self.started_at: Optional[float] = None
        self.audio_seconds = 0.0
        self.provider = self.model_version = ""
        self.parts = 0
        self.closed = False
        self.check_cancel: Optional[Callable[[], None]] = None

    def start(self) -> None:
        """Waiting in the queue is over."""
        self.started_at = time.time()

    def next_part(self) -> str:
        """Id for the next worker call. A script makes one call per line."""
        self.parts += 1
        return f"{self.job_id}-{self.parts}"

    def add(self, seconds: float, provider: str, model_version: str) -> None:
        self.audio_seconds += seconds
        self.provider, self.model_version = provider, model_version

    def close(self, status: str, error_code: str = "") -> None:
        self._meter.close(self, status, error_code)


class Meter:
    def __init__(self, base_dir: Path = USAGE_DIR) -> None:
        self.base_dir = Path(base_dir)
        self._lock = threading.RLock()
        self._month = ""
        self._used: Dict[str, float] = {}
        self._open: Dict[str, Ticket] = {}

    def _file(self, month: str) -> Path:
        return self.base_dir / f"{month}.jsonl"

    def _totals(self) -> Dict[str, float]:
        """Seconds made this month per user. Read from disk once, then kept up to date."""
        month = time.strftime("%Y-%m")
        if month != self._month:
            used: Dict[str, float] = {}
            try:
                lines = self._file(month).read_text(encoding="utf-8").splitlines()
            except FileNotFoundError:
                lines = []
            for line in lines:
                try:
                    row = json.loads(line)
                    used[row["user_id"]] = used.get(row["user_id"], 0.0) + float(row["audio_seconds"])
                except (ValueError, KeyError, TypeError):
                    logger.warning("skipped an unreadable usage record")
            self._month, self._used = month, used
        return self._used

    def used_this_month(self, user_id: str) -> float:
        with self._lock:
            return round(self._totals().get(user_id, 0.0), 2)

    def open(self, user_id: str, characters: int, job_id: Optional[str] = None) -> Ticket:
        """Accept a request, or raise ValidationError when it would break a limit."""
        cfg = get_config()
        expected = estimate_seconds(characters)
        if 0 < cfg.max_generated_seconds < expected:
            raise ValidationError(
                "text_too_long",
                f"This text would make more than {cfg.max_generated_seconds:.0f} seconds of audio.",
                400,
            )
        with self._lock:
            mine = [t for t in self._open.values() if t.user_id == user_id]
            if len(mine) >= cfg.max_jobs_per_user:
                raise ValidationError("busy", "Other audio is still being made. Please wait for it to finish.", 429)
            if cfg.monthly_audio_seconds > 0:
                planned = self._totals().get(user_id, 0.0) + sum(t.reserved for t in mine) + expected
                if planned > cfg.monthly_audio_seconds:
                    raise ValidationError("monthly_limit", "This would go over your audio limit for this month.", 429)
            ticket = Ticket(self, user_id, job_id or uuid.uuid4().hex, expected)
            self._open[ticket.job_id] = ticket
            return ticket

    def close(self, ticket: Ticket, status: str, error_code: str = "") -> None:
        now = time.time()
        with self._lock:
            if ticket.closed:
                return
            ticket.closed = True
            self._open.pop(ticket.job_id, None)
            row: Dict[str, Any] = {
                "user_id": ticket.user_id,
                "job_id": ticket.job_id,
                "status": status,
                "error_code": error_code,
                "audio_seconds": round(ticket.audio_seconds, 3),
                "request_seconds": round(now - ticket.started_at, 3) if ticket.started_at else 0.0,
                "provider": ticket.provider or get_config().effective_provider(),
                "model_version": ticket.model_version,
                "created_at": round(ticket.created_at, 3),
                "completed_at": round(now, 3),
            }
            used = self._totals()
            used[ticket.user_id] = used.get(ticket.user_id, 0.0) + ticket.audio_seconds
            try:
                self.base_dir.mkdir(parents=True, exist_ok=True)
                with self._file(self._month).open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
            except OSError as exc:
                logger.error("usage record not saved: %s", type(exc).__name__)

    @contextmanager
    def request(self, user_id: str, characters: int) -> Iterator[Ticket]:
        """A request answered directly, without the queue."""
        ticket = self.open(user_id, characters)
        ticket.start()
        try:
            yield ticket
        except ValidationError as exc:
            ticket.close("failed", exc.code)
            raise
        except BaseException:
            ticket.close("failed", "internal_error")
            raise
        ticket.close("completed")


_meter: Optional[Meter] = None


def get_meter() -> Meter:
    global _meter
    if _meter is None:
        _meter = Meter()
    return _meter
