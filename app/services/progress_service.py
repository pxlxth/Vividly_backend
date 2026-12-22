from threading import Lock
from datetime import datetime, timezone

_progress = {}
_lock = Lock()


def start_progress(job_id: str, user_id: str = None):
    with _lock:
        _progress[job_id] = {
            "job_id": job_id,
            "user_id": str(user_id) if user_id is not None else None,
            "status": "processing",
            "progress": 0,
            "message": "Iniciando generación",
            "video_url": None,
            "error": None,
            "finished_at": None,
        }


def update_progress(job_id: str, progress: int, message: str = "Procesando video"):
    with _lock:
        if job_id in _progress:
            current = _progress[job_id]

            if current["status"] != "processing":
                return

            current["progress"] = max(
                current["progress"], max(0, min(99, int(progress)))
            )
            current["message"] = message


def finish_progress(
    job_id: str,
    success: bool,
    video_url: str = None,
    error: str = None,
):
    with _lock:
        if job_id in _progress:
            current = _progress[job_id]

            if current["status"] in ("cancelled", "completed", "error"):
                return

            current["status"] = "completed" if success else "error"
            current["progress"] = 100 if success else current["progress"]
            current["message"] = (
                "Video generado" if success else "Error al generar video"
            )
            current["video_url"] = video_url
            current["error"] = error
            current["finished_at"] = datetime.now(timezone.utc).timestamp()

def cancel_progress(job_id: str) -> bool:
    with _lock:
        current = _progress.get(job_id)

        if not current or current["status"] != "processing":
            return False

        current["status"] = "cancelled"
        current["message"] = "Generación cancelada"
        current["error"] = None

        return True


def is_cancelled(job_id: str) -> bool:
    with _lock:
        current = _progress.get(job_id)
        return current is None or current["status"] == "cancelled"


def get_progress(job_id: str):
    with _lock:
        item = _progress.get(job_id)
        return item.copy() if item else None


def get_expired_video_jobs(retention_seconds: int):
    import time

    now = time.time()
    expired = []

    with _lock:
        for job_id, current in _progress.items():
            if (
                current["status"] == "completed"
                and current.get("video_url")
                and current.get("finished_at") is not None
                and not current.get("video_cleaned", False)
                and now - current["finished_at"] >= retention_seconds
            ):
                expired.append((job_id, current["video_url"]))

    return expired


def mark_video_cleaned(job_id: str):
    with _lock:
        if job_id in _progress:
            _progress[job_id]["video_cleaned"] = True
