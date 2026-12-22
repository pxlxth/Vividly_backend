import asyncio
import shutil
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = BASE_DIR / "storage" / "outputs"
VIDEOS_DIR = BASE_DIR / "storage" / "videos"
VIDEO_TTL_SECONDS = 600


def cleanup_expired_videos() -> list[str]:
    removed: list[str] = []
    now = time.time()

    if OUTPUTS_DIR.exists():
        for file_path in OUTPUTS_DIR.iterdir():
            if not file_path.is_file():
                continue
            try:
                age = now - file_path.stat().st_mtime
                if age >= VIDEO_TTL_SECONDS:
                    file_path.unlink()
                    removed.append(file_path.name)
            except FileNotFoundError:
                pass
            except Exception as exc:
                print(f"Error eliminando video expirado {file_path.name}: {exc}", flush=True)

    if VIDEOS_DIR.exists():
        for item_path in VIDEOS_DIR.iterdir():
            try:
                age = now - item_path.stat().st_mtime
                if age >= VIDEO_TTL_SECONDS:
                    if item_path.is_dir():
                        shutil.rmtree(item_path, ignore_errors=True)
                    else:
                        item_path.unlink()
                    removed.append(item_path.name)
            except FileNotFoundError:
                pass
            except Exception as exc:
                print(f"Error eliminando temporal {item_path.name}: {exc}", flush=True)

    if removed:
        print(f"Limpieza efímera ({len(removed)} elementos): {removed}", flush=True)

    return removed


async def video_cleanup_loop():
    while True:
        await asyncio.sleep(60)
        cleanup_expired_videos()
