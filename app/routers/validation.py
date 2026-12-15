import uuid
import os
from fastapi import (
    APIRouter,
    File,
    UploadFile,
    Form,
    BackgroundTasks,
    HTTPException,
    Depends,
)
from app.services.auth_service import get_authenticated_user
from app.services.watermark_service import add_watermark
from app.services.face_validator import validate_uploaded_image
from app.services.facefusion_service import run_facefusion
from app.services.supabase_service import (
    download_video,
    get_lesson_by_id,
)
from app.services.file_service import save_uploaded_image
from pathlib import Path
from app.services.progress_service import (
    start_progress,
    get_progress,
    finish_progress,
    cancel_progress,
    is_cancelled,
)
from app.services.auth_service import get_authenticated_user
from app.services.quota_service import reserve_video

router = APIRouter()


def get_storage_path(url: str) -> str:
    marker = "/storage/v1/object/public/lesson-videos/"

    if marker in url:
        return url.split(marker, 1)[1]

    return url

@router.get("/health")
def health():
    return {
        "status": "ok",
        "message": "Validation service is running."
    }


@router.post("/validate-face")
async def validate_face(file: UploadFile = File(...)):
    return await validate_uploaded_image(file)


@router.get("/download-test")
def download_test():
    local_file = download_video(
        bucket="lesson-videos",
        remote_path="history/mata_hari/video_base.mp4",
        local_path="storage/videos/video_base.mp4"
    )
    return {
        "status": "ok",
        "saved_to": local_file
    }


@router.get("/test-facefusion")
def test_facefusion():
    raise HTTPException(
        status_code=501,
        detail="Esta prueba necesita una imagen y un video de entrada."
    )


def process_video_job(
    job_id: str,
    lesson_id: str,
    role: str,
    language: str,
    local_image: str,
):
    try:
        lesson = get_lesson_by_id(lesson_id)

        if role == "protagonist":
            if language == "es":
                video_path = lesson["protagonist_base_video_url_es"]
            else:
                video_path = lesson["protagonist_base_video_url_en"]
        else:
            if language == "es":
                video_path = lesson["witness_base_video_url_es"]
            else:
                video_path = lesson["witness_base_video_url_en"]

        print(f"ROL: {role}", flush=True)
        print(f"IDIOMA: {language}", flush=True)
        print(f"VIDEO PATH: {video_path}", flush=True)

        local_video = download_video(
            bucket="lesson-videos",
            remote_path=get_storage_path(video_path),
            local_path="storage/videos/base_video.mp4",
        )

        output_video = run_facefusion(
            source_image=local_image,
            target_video=local_video,
            progress_id=job_id,
        )
        if is_cancelled(job_id):
            return
        watermarked_video = add_watermark(output_video)
        if is_cancelled(job_id):
            return
        video_url = (
            f"http://35.184.12.66:8000/storage/outputs/"
            f"{watermarked_video.split('/')[-1]}"
        )

        finish_progress(
            job_id,
            success=True,
            video_url=video_url,
        )

    except Exception as exc:
        print(f"Error al generar video: {exc}", flush=True)
        finish_progress(
            job_id,
            success=False,
            error=str(exc),
        )
    finally:
        if local_image and os.path.exists(local_image):
            os.remove(local_image)


@router.post("/generate-video")
async def generate_video(
    background_tasks: BackgroundTasks,
    lesson_id: str = Form(...),
    role: str = Form(...),
    language: str = Form(...),
    file: UploadFile = File(...),
    current_user=Depends(get_authenticated_user),
):
    try:
        job_id = str(uuid.uuid4())

        try:
            reserved = reserve_video(
                user_id=str(current_user.id),
                job_id=job_id,
            )
        except Exception as exc:
            print(f"Error al reservar cuota: {exc}", flush=True)
            raise HTTPException(
                status_code=500,
                detail="No se pudo verificar la cuota de videos.",
            )

        if not reserved:
            raise HTTPException(
                status_code=403,
                detail="Has alcanzado tu límite de videos. Únete a Premium para continuar.",
            )

        local_image = save_uploaded_image(file)
        start_progress(job_id)
        background_tasks.add_task(
            process_video_job,
            job_id,
            lesson_id,
            role,
            language,
            local_image,
        )

        return {
            "success": True,
            "job_id": job_id,
            "status": "processing",
            "progress_url": f"/progress/{job_id}",
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo iniciar la generación: {exc}",
        )


@router.get("/progress/{job_id}")
def video_progress(job_id: str):
    progress = get_progress(job_id)

    if progress is None:
        raise HTTPException(
            status_code=404,
            detail="No se encontró el trabajo de generación",
        )

    return progress

@router.post("/cancel-video/{job_id}")
def cancel_video(job_id: str):
    progress = get_progress(job_id)

    if progress is None:
        raise HTTPException(
            status_code=404,
            detail="No se encontró el trabajo de generación",
        )

    if progress["status"] != "processing":
        raise HTTPException(
            status_code=409,
            detail="El trabajo ya terminó o fue cancelado",
        )

    cancel_progress(job_id)

    return {
        "success": True,
        "job_id": job_id,
        "status": "cancelled",
        "message": "Solicitud de cancelación recibida",
    }


@router.delete("/delete-video/{job_id}")
def delete_video(job_id: str):
    progress = get_progress(job_id)

    if progress is None:
        raise HTTPException(
            status_code=404,
            detail="No se encontró el trabajo de generación",
        )

    video_url = progress.get("video_url")
    deleted = False

    if video_url:
        filename = video_url.rsplit("/", 1)[-1]

        if (
            not filename.startswith("result_")
            or not filename.endswith("_final_watermarked.mp4")
        ):
            raise HTTPException(
                status_code=400,
                detail="La ruta del video no es válida",
            )

        base_dir = Path(__file__).resolve().parents[2]
        outputs_dir = base_dir / "storage" / "outputs"

        if filename.endswith("_final_watermarked.mp4"):
            prefix = filename[:-len("_final_watermarked.mp4")]

            for suffix in (
                ".mp4",
                "_final.mp4",
                "_final_watermarked.mp4",
            ):
                video_path = outputs_dir / f"{prefix}{suffix}"

                if video_path.is_file():
                    video_path.unlink()
                    deleted = True

    return {
        "success": True,
        "job_id": job_id,
        "deleted": deleted,
    }

