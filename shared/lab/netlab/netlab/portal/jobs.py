"""Background deploy/destroy jobs. One at a time: containerlab runs are not safe to overlap."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

LineSink = Callable[[str], None]
Work = Callable[[LineSink], object]


class BusyError(RuntimeError):
    """Another job is still running."""


@dataclass
class Job:
    id: str
    lab: str
    action: str
    lines: list[str] = field(default_factory=list)
    done: bool = False
    ok: bool = False
    error: str = ""
    started: float = field(default_factory=time.time)
    finished: float = 0.0

    def summary(self) -> dict[str, object]:
        return {
            "id": self.id,
            "lab": self.lab,
            "action": self.action,
            "done": self.done,
            "ok": self.ok,
            "error": self.error,
            "lines": len(self.lines),
        }


class JobManager:
    def __init__(self, keep: int = 20) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}
        self._current: Job | None = None
        self._keep = keep

    def start(self, lab: str, action: str, work: Work) -> Job:
        with self._lock:
            if self._current and not self._current.done:
                c = self._current
                raise BusyError(f"{c.action} of {c.lab} is still running")
            job = Job(id=uuid.uuid4().hex[:12], lab=lab, action=action)
            self._jobs[job.id] = job
            self._current = job
            for old in list(self._jobs)[: -self._keep]:
                del self._jobs[old]
        threading.Thread(target=self._run, args=(job, work), daemon=True).start()
        return job

    def _run(self, job: Job, work: Work) -> None:
        try:
            work(job.lines.append)
            job.ok = True
        except Exception as exc:  # every failure must reach the browser
            job.error = str(exc)
            job.lines.append(f"error: {exc}")
        finally:
            job.finished = time.time()
            job.done = True

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def current(self) -> Job | None:
        c = self._current
        return c if c and not c.done else None
