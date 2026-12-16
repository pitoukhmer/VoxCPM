"""Background generation jobs, kept in this process.

MAX_CONCURRENT_JOBS sets how many run at once. The default is one, because the model
serves one request at a time. Limits and usage records live in metering.py.
"""

import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .metering import Ticket, get_meter
from .service.config import get_config
from .service.validation import ValidationError

logger = logging.getLogger(__name__)

_KEEP_SECONDS = 3600
_ACTIVE = ("queued", "running")


class JobCancelled(Exception):
    pass


class QueueFull(Exception):
    pass


@dataclass
class Job:
    id: str
    owner: str
    ticket: Ticket
    status: str = "queued"  # queued | running | completed | failed | cancelled
    done: int = 0
    total: int = 1
    note: str = ""
    result: Optional[Any] = None
    error: str = ""
    error_code: str = ""
    created: float = field(default_factory=time.time)
    cancel_requested: bool = False

    def check_cancel(self) -> None:
        if self.cancel_requested:
            raise JobCancelled()

    def step(self, done: int, note: str = "") -> None:
        self.check_cancel()
        self.done, self.note = done, note


class JobManager:
    def __init__(self, max_queue: int = 20):
        self.max_queue = max_queue
        self._jobs: Dict[str, Job] = {}
        self._queue: "queue.Queue" = queue.Queue()
        self._lock = threading.Lock()
        self._workers: List[threading.Thread] = []

    def submit(self, owner: str, total: int, work: Callable[[Job], Any], characters: int = 0) -> Job:
        with self._lock:
            now = time.time()
            self._jobs = {k: j for k, j in self._jobs.items()
                          if j.status in _ACTIVE or now - j.created < _KEEP_SECONDS}
            if sum(1 for j in self._jobs.values() if j.status in _ACTIVE) >= self.max_queue:
                raise QueueFull()
            job_id = uuid.uuid4().hex
            job = Job(id=job_id, owner=owner, total=total, ticket=get_meter().open(owner, characters, job_id))
            job.ticket.check_cancel = job.check_cancel
            self._jobs[job.id] = job
            self._queue.put((job, work))
            self._workers = [w for w in self._workers if w.is_alive()]
            while len(self._workers) < get_config().max_concurrent_jobs:
                worker = threading.Thread(target=self._run, daemon=True, name=f"voice-jobs-{len(self._workers) + 1}")
                worker.start()
                self._workers.append(worker)
            return job

    def _run(self) -> None:
        while True:
            job, work = self._queue.get()
            with self._lock:
                if job.status != "queued":
                    continue  # cancelled while waiting
                job.status = "running"
            job.ticket.start()
            status = "failed"
            try:
                job.result = work(job)
                status = "completed"
            except JobCancelled:
                status = "cancelled"
            except Exception as exc:
                # Validation and provider messages are written for users; anything else stays in the log.
                known = isinstance(exc, ValidationError)
                job.error = exc.message if known else "Audio could not be generated. Please try again."
                job.error_code = exc.code if known else "internal_error"
                logger.error("job %s failed: %s: %s", job.id, type(exc).__name__, str(exc)[:300])
            # Recorded before the status changes, so a finished job is always in the usage records.
            job.ticket.close(status, job.error_code)
            job.status = status

    def get(self, job_id: str, owner: str) -> Optional[Job]:
        job = self._jobs.get(job_id)
        return job if job and job.owner == owner else None

    def cancel(self, job: Job) -> None:
        with self._lock:
            job.cancel_requested = True
            waiting = job.status == "queued"
            if waiting:
                job.status = "cancelled"
        if waiting:
            job.ticket.close("cancelled")

    def view(self, job: Job) -> Dict[str, Any]:
        ahead = 0
        if job.status == "queued":
            ahead = sum(1 for j in list(self._jobs.values()) if j.status in _ACTIVE and j.created < job.created)
        return {"id": job.id, "status": job.status, "done": job.done, "total": job.total, "note": job.note,
                "ahead": ahead, "result": job.result, "error": job.error, "error_code": job.error_code}


jobs = JobManager()
