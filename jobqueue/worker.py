"""
StegnoX job worker.

Claims jobs from the queue, runs every analysis method on the image and
stores the results. Run it as its own process:

    python -m jobqueue.worker --data-dir data

or start it inside the API process with ``start_background_worker``.
"""

import os
import uuid
import signal
import logging
import argparse
import datetime
import threading

from engine.stegnox_engine import StegnoxEngine
from jobqueue.job_queue import JobQueue
from storage.storage_service import StorageService

logger = logging.getLogger("stegnox.worker")


class Worker:
    def __init__(self, queue, storage, engine=None, worker_id=None, poll_interval=1.0):
        self.worker_id = worker_id or f"worker_{uuid.uuid4().hex[:8]}"
        self.queue = queue
        self.storage = storage
        self.engine = engine or StegnoxEngine()
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self.thread = None
        self.stats = {
            "jobs_processed": 0,
            "jobs_completed": 0,
            "jobs_failed": 0,
            "start_time": None,
        }

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive() and not self._stop.is_set()

    def process_one(self):
        """Process a single job if one is waiting. Returns True if it did work."""
        job = self.queue.get_next_job(worker_id=self.worker_id)
        if not job:
            return False
        job_id = job["job_id"]
        self.stats["jobs_processed"] += 1
        try:
            if not os.path.exists(job["image_path"]):
                raise FileNotFoundError("Image file is missing")
            results = self.engine.extract_all_methods(job["image_path"])
            self.storage.save_results(job_id, results)
            self.queue.mark_job_complete(job_id, results)
            self.stats["jobs_completed"] += 1
            logger.info("Completed job %s", job_id)
        except Exception as e:
            self.queue.mark_job_failed(job_id, str(e))
            self.stats["jobs_failed"] += 1
            logger.warning("Job %s failed: %s", job_id, e)
        finally:
            # Uploads made through the API are temporary; drop them once analysed.
            if job.get("metadata", {}).get("delete_image_after"):
                try:
                    os.remove(job["image_path"])
                except OSError:
                    pass
        return True

    def run_forever(self):
        self.stats["start_time"] = datetime.datetime.now().isoformat()
        requeued = self.queue.requeue_stuck_jobs()
        if requeued:
            logger.info("Requeued %d stuck job(s)", requeued)
        logger.info("Worker %s started", self.worker_id)
        while not self._stop.is_set():
            try:
                if not self.process_one():
                    self._stop.wait(self.poll_interval)
            except Exception:
                logger.exception("Error in worker loop")
                self._stop.wait(5)
        logger.info("Worker %s stopped", self.worker_id)

    def start(self):
        if self.running:
            return
        self._stop.clear()
        self.thread = threading.Thread(target=self.run_forever, name=self.worker_id, daemon=True)
        self.thread.start()

    def stop(self, timeout=5):
        self._stop.set()
        if self.thread:
            self.thread.join(timeout=timeout)


def start_background_worker(queue_dir, storage_dir):
    """Start a daemon worker thread for the API process and return it."""
    worker = Worker(JobQueue(storage_dir=queue_dir), StorageService(storage_dir=storage_dir))
    worker.start()
    return worker


def main():
    parser = argparse.ArgumentParser(description="StegnoX worker")
    parser.add_argument("--data-dir", default=os.environ.get("STEGNOX_DATA_DIR", "data"),
                        help="Data directory shared with the API (contains queue/ and storage/)")
    parser.add_argument("--worker-id", help="Worker ID")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    worker = Worker(
        JobQueue(storage_dir=os.path.join(args.data_dir, "queue")),
        StorageService(storage_dir=os.path.join(args.data_dir, "storage")),
        worker_id=args.worker_id,
    )

    def shutdown(*_):
        worker._stop.set()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    worker.run_forever()


if __name__ == "__main__":
    main()
