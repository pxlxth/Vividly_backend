from app.services.video_queue_service import (
    enqueue_video_job,
    MAX_CONCURRENT_JOBS,
)
from app.services.progress_service import update_progress
import uuid
import os
import shutil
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
from app.services.image_cleanup_service import (
    register_active_image,
    unregister_active_image,
)
from pathlib import Path
from app.services.progress_service import (
    start_progress,
    get_progress,
    finish_progress,
    cancel_progress,
    is_cancelled,
)
from app.services.auth_service import get_authenticated_user
from app.services.quota_service import (
    reserve_video,
    complete_video,
    refund_video,
)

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
    user_id: str,
    job_id: str,
    lesson_id: str,
    role: str,
    language: str,
    local_image: str,
):
    local_video_dir = Path(__file__).resolve().parents[2] / "storage" / "videos" / job_id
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
            local_path=f"storage/videos/{job_id}/base_{job_id}.mp4",
        )

        output_video = run_facefusion(
            source_image=local_image,
            target_video=local_video,
            progress_id=job_id,
        )
        if is_cancelled(job_id):
            if not complete_video(user_id, job_id):
                raise RuntimeError("No se pudo confirmar la reserva del video.")
            return
        watermarked_video = add_watermark(output_video)
        try:
            if output_video and os.path.exists(output_video):
                os.remove(output_video)
        except OSError as cleanup_err:
            print(f"No se pudo borrar intermedio {output_video}: {cleanup_err}", flush=True)
        if is_cancelled(job_id):
            if not complete_video(user_id, job_id):
                raise RuntimeError("No se pudo confirmar la reserva del video.")
            return
        video_url = (
            f"http://35.184.12.66:8000/storage/outputs/"
            f"{watermarked_video.split('/')[-1]}"
        )
        if not complete_video(user_id, job_id):
            raise RuntimeError("No se pudo confirmar la reserva del video.")

        finish_progress(
            job_id,
            success=True,
            video_url=video_url,
        )

    except Exception as exc:
        print(f"Error al generar video: {exc}", flush=True)

        try:
            if is_cancelled(job_id):
                complete_video(user_id, job_id)
            else:
                refund_video(user_id, job_id)
        except Exception as reservation_error:
            print(
                f"Error al actualizar la reserva: {reservation_error}",
                flush=True,
            )

        finish_progress(
            job_id,
            success=False,
            error=str(exc),
        )

    finally:
        if local_image:
            try:
                if os.path.exists(local_image):
                    os.remove(local_image)
            except OSError as cleanup_error:
                print(
                    f"Error al eliminar fotografía: {cleanup_error}",
                    flush=True,
                 )
            finally:
                unregister_active_image(local_image)

        try:
            if local_video_dir.exists():
                shutil.rmtree(local_video_dir)
        except OSError as cleanup_error:
            print(
                f"Error al eliminar video temporal: {cleanup_error}",
                flush=True,
            )

@router.post("/generate-video")
async def generate_video(
    background_tasks: BackgroundTasks,
    lesson_id: str = Form(...),
    role: str = Form(...),
    language: str = Form(...),
    file: UploadFile = File(...),
    current_user=Depends(get_authenticated_user),
):
    reservation_created = False
    local_image = None
    job_id = str(uuid.uuid4())
    user_id = str(current_user.id)

    try:
        try:
            reserved = reserve_video(
                user_id=user_id,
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

        reservation_created = True

        local_image = save_uploaded_image(file)
        register_active_image(local_image)
        start_progress(job_id, user_id)

        queue_size = enqueue_video_job(
            process_video_job,
            user_id,
            job_id,
            lesson_id,
            role,
            language,
            local_image,
        )
        if queue_size > MAX_CONCURRENT_JOBS:
            position = queue_size - MAX_CONCURRENT_JOBS
            update_progress(
                job_id,
                1,
                f"En fila de espera (turno #{position})",
            )

        return {
            "success": True,
            "job_id": job_id,
            "status": "processing",
            "progress_url": f"/progress/{job_id}",
        }

    except HTTPException:
        if local_image:
            try:
                if os.path.exists(local_image):
                    os.remove(local_image)
            finally:
                unregister_active_image(local_image)

        if reservation_created:
            refund_video(user_id, job_id)

        raise

    except Exception as exc:
        if local_image:
            try:
                if os.path.exists(local_image):
                    os.remove(local_image)
            finally:
                unregister_active_image(local_image)

        if reservation_created:
            try:
                refund_video(user_id, job_id)
            except Exception as refund_error:
                print(
                    f"Error al devolver la reserva: {refund_error}",
                    flush=True,
                )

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

    progress.pop("user_id", None)
    return progress

@router.post("/cancel-video/{job_id}")
def cancel_video(
    job_id: str,
    current_user=Depends(get_authenticated_user),
):
    progress = get_progress(job_id)

    if progress is None or progress.get("user_id") != str(current_user.id):
        raise HTTPException(
            status_code=404,
            detail="No se encontró el trabajo de generación",
        )

    if progress["status"] != "processing":
        raise HTTPException(
            status_code=409,
            detail="El trabajo ya terminó o fue cancelado",
        )

    if not cancel_progress(job_id):
        raise HTTPException(
            status_code=409,
            detail="No se pudo cancelar el trabajo",
        )

    return {
        "success": True,
        "job_id": job_id,
        "status": "cancelled",
        "message": "Solicitud de cancelación recibida",
    }


@router.delete("/delete-video/{job_id}")
def delete_video(
    job_id: str,
    current_user=Depends(get_authenticated_user),
):
    progress = get_progress(job_id)

    if progress is None or progress.get("user_id") != str(current_user.id):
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

