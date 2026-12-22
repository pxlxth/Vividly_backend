from app.services.video_queue_service import start_video_workers
from fastapi import FastAPI

from app.routers import validation
from app.routers import account
from app.services.supabase_service import supabase
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from app.routers import support
import asyncio
from contextlib import asynccontextmanager
from app.services.image_cleanup_service import (
    cleanup_old_images,
    image_cleanup_loop,
)
from app.services.video_cleanup_service import (
    cleanup_expired_videos,
    video_cleanup_loop,
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    cleanup_old_images()
    cleanup_expired_videos()
    start_video_workers()
    cleanup_task = asyncio.create_task(image_cleanup_loop())
    video_cleanup_task = asyncio.create_task(video_cleanup_loop())

    yield

    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass

    video_cleanup_task.cancel()
    try:
        await video_cleanup_task
    except asyncio.CancelledError:
        pass

print("Supabase conectado:", supabase is not None)

app = FastAPI(
    title="Vividly Backend",
    version="1.0.0",
    lifespan=lifespan,
)

BASE_DIR = Path(__file__).resolve().parents[1]

app.mount(
    "/storage",
    StaticFiles(directory=BASE_DIR / "storage"),
    name="storage",
)

app.include_router(
    validation.router,
    prefix="/validation",
    tags=["Validation"]
)

app.include_router(
    account.router,
    prefix="/account",
    tags=["Account"]
)

app.include_router(
    support.router,
    prefix="/support",
    tags=["Support"]
)

@app.get("/")
def root():
    return {
        "message": "Welcome to Vividly Backend!"
    }
