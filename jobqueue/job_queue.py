"""
Job Queue System for StegnoX

A small, durable, priority job queue stored as one JSON file.

The API process and any number of worker processes can share the same
storage directory: every operation takes an exclusive file lock, reloads the
file, applies its change and writes the file back atomically.
"""

import os
import json
import uuid
import datetime
import tempfile
import threading
from contextlib import contextmanager
from enum import Enum

try:
    import fcntl
except ImportError:  # Windows: fall back to an in-process lock only
    fcntl = None

from engine.stegnox_engine import to_jsonable


class JobStatus(Enum):
    """Job status enum"""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobPriority(Enum):
    """Job priority enum"""
    LOW = 0
    NORMAL = 1
    HIGH = 2


def _now():
    return datetime.datetime.now().isoformat()


class JobQueue:
    def __init__(self, storage_dir="queue"):
        """
        Args:
            storage_dir (str): Directory to store job data
        """
        self.storage_dir = storage_dir
        self.jobs_file = os.path.join(storage_dir, "jobs.json")
        self.lock_file = os.path.join(storage_dir, "jobs.lock")
        self.lock = threading.RLock()
        self.jobs = {}
        self._depth = 0

        os.makedirs(storage_dir, exist_ok=True)
        self._load_jobs()

    # ------------------------------------------------------------------ #
    # Persistence
    # ------------------------------------------------------------------ #

    @contextmanager
    def _locked(self, write=False):
        """Hold the thread and file lock, reload state, optionally save after."""
        with self.lock:
            outer = self._depth == 0
            fh = None
            if outer:
                if fcntl is not None:
                    fh = open(self.lock_file, "a")
                    fcntl.flock(fh, fcntl.LOCK_EX)
                self._load_jobs()
            self._depth += 1
            try:
                yield
                if write:
                    self._save_jobs()
            finally:
                self._depth -= 1
                if fh is not None:
                    fcntl.flock(fh, fcntl.LOCK_UN)
                    fh.close()

    def _save_jobs(self):
        """Write all jobs to disk atomically."""
        with self.lock:
            serializable = {}
            for job_id, job in self.jobs.items():
                item = dict(job)
                item["status"] = item["status"].value
                item["priority"] = item["priority"].value
                serializable[job_id] = item

            fd, tmp_path = tempfile.mkstemp(dir=self.storage_dir, suffix=".tmp")
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(to_jsonable(serializable), f, indent=2)
                os.replace(tmp_path, self.jobs_file)
            except BaseException:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
                raise

    def _load_jobs(self):
        """Reload jobs from disk (no-op if the file does not exist yet)."""
        if not os.path.exists(self.jobs_file):
            return
        with open(self.jobs_file, "r") as f:
            raw = json.load(f)
        jobs = {}
        for job_id, job in raw.items():
            job["status"] = JobStatus(job["status"])
            job["priority"] = JobPriority(job["priority"])
            jobs[job_id] = job
        self.jobs = jobs

    def _by_status(self, status):
        return {jid: j for jid, j in self.jobs.items() if j["status"] == status}

    # Read-only views kept for backwards compatibility
    @property
    def processing_jobs(self):
        with self.lock:
            return self._by_status(JobStatus.PROCESSING)

    @property
    def completed_jobs(self):
        with self.lock:
            return self._by_status(JobStatus.COMPLETED)

    @property
    def failed_jobs(self):
        with self.lock:
            return self._by_status(JobStatus.FAILED)

    # ------------------------------------------------------------------ #
    # Operations
    # ------------------------------------------------------------------ #

    def add_job(self, image_path, job_id=None, priority=JobPriority.NORMAL, metadata=None):
        """Add a new pending job and return its ID."""
        with self._locked(write=True):
            job_id = job_id or str(uuid.uuid4())
            now = _now()
            self.jobs[job_id] = {
                "job_id": job_id,
                "image_path": image_path,
                "status": JobStatus.PENDING,
                "priority": priority,
                "created_at": now,
                "updated_at": now,
                "metadata": metadata or {},
            }
            return job_id

    def get_next_job(self, worker_id=None):
        """Claim the oldest pending job with the highest priority, or None."""
        with self._locked(write=False):
            pending = [j for j in self.jobs.values() if j["status"] == JobStatus.PENDING]
            if not pending:
                return None
            pending.sort(key=lambda j: (-j["priority"].value, j["created_at"]))
            job = pending[0]
            now = _now()
            job["status"] = JobStatus.PROCESSING
            job["updated_at"] = now
            job["started_at"] = now
            if worker_id:
                job["worker_id"] = worker_id
            self._save_jobs()
            return dict(job)

    def mark_job_complete(self, job_id, results=None):
        with self._locked(write=False):
            job = self.jobs.get(job_id)
            if job is None:
                return False
            now = _now()
            job["status"] = JobStatus.COMPLETED
            job["updated_at"] = now
            job["completed_at"] = now
            if results:
                job["results"] = to_jsonable(results)
            self._save_jobs()
            return True

    def mark_job_failed(self, job_id, error=None):
        with self._locked(write=False):
            job = self.jobs.get(job_id)
            if job is None:
                return False
            now = _now()
            job["status"] = JobStatus.FAILED
            job["updated_at"] = now
            job["failed_at"] = now
            if error:
                job["error"] = str(error)
            self._save_jobs()
            return True

    def cancel_job(self, job_id):
        """Cancel a pending job. Returns False for any other state."""
        with self._locked(write=False):
            job = self.jobs.get(job_id)
            if job is None or job["status"] != JobStatus.PENDING:
                return False
            job["status"] = JobStatus.CANCELLED
            job["updated_at"] = _now()
            self._save_jobs()
            return True

    def requeue_stuck_jobs(self, max_age_seconds=600):
        """Put jobs that have been PROCESSING for too long back to PENDING.

        Useful after a worker crash or restart. Returns the number requeued.
        """
        with self._locked(write=False):
            cutoff = datetime.datetime.now() - datetime.timedelta(seconds=max_age_seconds)
            count = 0
            for job in self.jobs.values():
                if job["status"] != JobStatus.PROCESSING:
                    continue
                try:
                    started = datetime.datetime.fromisoformat(job.get("started_at", job["updated_at"]))
                except ValueError:
                    started = cutoff
                if started <= cutoff:
                    job["status"] = JobStatus.PENDING
                    job["updated_at"] = _now()
                    job.pop("worker_id", None)
                    count += 1
            if count:
                self._save_jobs()
            return count

    def get_job(self, job_id):
        with self._locked():
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def list_jobs(self, status=None, limit=10, offset=0, user_id=None):
        """List jobs, newest first, optionally filtered by status and owner."""
        with self._locked():
            jobs = list(self.jobs.values())
            if status:
                jobs = [j for j in jobs if j["status"] == status]
            if user_id is not None:
                jobs = [j for j in jobs if j.get("metadata", {}).get("user_id") == user_id]
            jobs.sort(key=lambda j: j["created_at"], reverse=True)
            return [dict(j) for j in jobs[offset:offset + limit]]

    def get_queue_stats(self):
        with self._locked():
            pending = [j for j in self.jobs.values() if j["status"] == JobStatus.PENDING]

            def count(p):
                return sum(1 for j in pending if j["priority"] == p)

            return {
                "total_jobs": len(self.jobs),
                "pending": {
                    "total": len(pending),
                    "high_priority": count(JobPriority.HIGH),
                    "normal_priority": count(JobPriority.NORMAL),
                    "low_priority": count(JobPriority.LOW),
                },
                "processing": len(self._by_status(JobStatus.PROCESSING)),
                "completed": len(self._by_status(JobStatus.COMPLETED)),
                "failed": len(self._by_status(JobStatus.FAILED)),
            }

    def cleanup_old_jobs(self, max_age_days=30):
        """Remove finished jobs older than max_age_days. Returns the count."""
        with self._locked(write=False):
            cutoff = datetime.datetime.now() - datetime.timedelta(days=max_age_days)
            finished = {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}
            to_remove = []
            for job_id, job in self.jobs.items():
                if job["status"] not in finished:
                    continue
                try:
                    if datetime.datetime.fromisoformat(job["updated_at"]) < cutoff:
                        to_remove.append(job_id)
                except (ValueError, KeyError):
                    continue
            for job_id in to_remove:
                del self.jobs[job_id]
            if to_remove:
                self._save_jobs()
            return len(to_remove)
