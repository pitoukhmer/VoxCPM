"""Background generation jobs: one worker, because the model serves one request at a time."""

import logging
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

_KEEP_SECONDS = 3600


class JobCancelled(Exception):
    pass


class QueueFull(Exception):
    pass


@dataclass
class Job:
    id: str
    owner: str
    status: str = "queued"  # queued | running | done | error | cancelled
    done: int = 0
    total: int = 1
    note: str = ""
    result: Optional[Any] = None
    error: str = ""
    created: float = field(default_factory=time.time)
    cancel_requested: bool = False

    def step(self, done: int, note: str = "") -> None:
        if self.cancel_requested:
            raise JobCancelled()
        self.done, self.note = done, note


class JobManager:
    def __init__(self, max_queue: int = 20, max_per_owner: int = 3):
        self.max_queue, self.max_per_owner = max_queue, max_per_owner
        self._jobs: Dict[str, Job] = {}
        self._queue: "queue.Queue" = queue.Queue()
        self._lock = threading.Lock()
        self._worker: Optional[threading.Thread] = None

    def submit(self, owner: str, total: int, work: Callable[[Job], Any], max_active: Optional[int] = None) -> Job:
        with self._lock:
            now = time.time()
            self._jobs = {
                k: j for k, j in self._jobs.items()
                if j.status in ("queued", "running") or now - j.created < _KEEP_SECONDS
            }
            active = [j for j in self._jobs.values() if j.status in ("queued", "running")]
            mine = sum(1 for j in active if j.owner == owner)
            if len(active) >= self.max_queue or mine >= (max_active or self.max_per_owner):
                raise QueueFull()
            job = Job(id=uuid.uuid4().hex, owner=owner, total=total)
            self._jobs[job.id] = job
            self._queue.put((job, work))
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, daemon=True, name="voice-jobs")
                self._worker.start()
            return job

    def _run(self) -> None:
        while True:
            job, work = self._queue.get()
            if job.cancel_requested:
                job.status = "cancelled"
                continue
            job.status = "running"
            try:
                job.result = work(job)
                job.status = "done"
            except JobCancelled:
                job.status = "cancelled"
            except Exception as exc:
                # Validation messages are written for users; anything else stays in the log.
                job.error = getattr(exc, "message", "") or "Audio could not be generated. Please try again."
                job.status = "error"
                logger.error("job %s failed: %s: %s", job.id, type(exc).__name__, str(exc)[:300])

    def get(self, job_id: str, owner: str) -> Optional[Job]:
        job = self._jobs.get(job_id)
        return job if job and job.owner == owner else None

    def cancel(self, job: Job) -> None:
        job.cancel_requested = True
        if job.status == "queued":
            job.status = "cancelled"

    def view(self, job: Job) -> Dict[str, Any]:
        ahead = 0
        if job.status == "queued":
            ahead = sum(1 for j in list(self._jobs.values())
                        if j.status in ("queued", "running") and j.created < job.created)
        return {"id": job.id, "status": job.status, "done": job.done, "total": job.total, "note": job.note,
                "ahead": ahead, "result": job.result, "error": job.error}


jobs = JobManager()
