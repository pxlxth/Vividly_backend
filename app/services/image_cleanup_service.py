import asyncio
import time
from pathlib import Path
from threading import Lock

BASE_DIR = Path(__file__).resolve().parents[2]
UPLOADS_DIR = BASE_DIR / "storage" / "uploads"

MAX_AGE_SECONDS = 15 * 60
CLEANUP_INTERVAL_SECONDS = 5 * 60

_active_images = set()
_active_lock = Lock()


def register_active_image(image_path: str):
    with _active_lock:
        _active_images.add(str(Path(image_path).resolve()))


def unregister_active_image(image_path: str):
    with _active_lock:
        _active_images.discard(str(Path(image_path).resolve()))


def cleanup_old_images():
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

    now = time.time()
    deleted = []

    with _active_lock:
        active_images = set(_active_images)

    for image_path in UPLOADS_DIR.glob("source_*.jpg"):
        try:
            resolved_path = str(image_path.resolve())

            if resolved_path in active_images:
                continue

            age = now - image_path.stat().st_mtime

            if age >= MAX_AGE_SECONDS:
                image_path.unlink()
                deleted.append(image_path.name)

        except FileNotFoundError:
            continue
        except OSError as exc:
            print(
                f"No se pudo eliminar {image_path.name}: {exc}",
                flush=True,
            )

    if deleted:
        print(
            f"Fotografías antiguas eliminadas: {deleted}",
            flush=True,
        )


async def image_cleanup_loop():
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
        cleanup_old_images()
