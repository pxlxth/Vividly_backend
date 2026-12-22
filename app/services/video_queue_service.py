import queue
import threading
from typing import Callable, Any

MAX_CONCURRENT_JOBS = 1

_job_queue: queue.Queue = queue.Queue()
_workers_started = False
_workers_lock = threading.Lock()


def _worker_loop(worker_id: int):
    while True:
        job_fn, args, kwargs = _job_queue.get()
        try:
            job_fn(*args, **kwargs)
        except Exception as exc:
            print(f"[Worker-{worker_id}] Error inesperado en cola: {exc}", flush=True)
        finally:
            _job_queue.task_done()


def start_video_workers():
    global _workers_started
    with _workers_lock:
        if _workers_started:
            return
        for i in range(1, MAX_CONCURRENT_JOBS + 1):
            t = threading.Thread(
                target=_worker_loop,
                args=(i,),
                name=f"video-worker-{i}",
                daemon=True,
            )
            t.start()
        _workers_started = True
        print(
            f"Cola de video iniciada con {MAX_CONCURRENT_JOBS} workers simultáneos.",
            flush=True,
        )


def enqueue_video_job(job_fn: Callable[..., Any], *args: Any, **kwargs: Any) -> int:
    start_video_workers()
    _job_queue.put((job_fn, args, kwargs))
    return _job_queue.qsize()
