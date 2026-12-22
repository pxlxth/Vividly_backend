import shutil
import re
import subprocess
import uuid
from pathlib import Path
import threading
import queue
import os
import signal
import time
from app.services.progress_service import update_progress
from app.services.progress_service import is_cancelled

FACEFUSION_PATH = Path("/home/doriamedinarojascarla/facefusion")
PYTHON_EXECUTABLE = "python3"
BASE_DIR = Path(__file__).resolve().parents[2]


def _run_facefusion(
    source_image: str,
    target_video: str,
    progress_id: str | None = None,
):
    job_uuid = uuid.uuid4()
    output_video = (
        BASE_DIR / "storage" / "outputs" / f"result_{job_uuid}.mp4"
    )
    output_video.parent.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(f"/dev/shm/ff_{job_uuid}")
    temp_dir.mkdir(parents=True, exist_ok=True)

    command = [
        PYTHON_EXECUTABLE,
        str(FACEFUSION_PATH / "facefusion.py"),
        "headless-run",
        "-s", source_image,
        "-t", target_video,
        "-o", str(output_video),
        "--processors", "face_swapper", "face_enhancer",
        "--face-swapper-model", "ghost_3_256",
        "--face-enhancer-model", "gfpgan_1.4",
        "--face-enhancer-blend", "70",
        "--face-mask-types", "region",
        "--face-mask-regions", "skin", "left-eyebrow", "right-eyebrow", "left-eye", "right-eye", "nose", "mouth", "upper-lip", "lower-lip",
        "--face-mask-blur", "0.2",
        "--face-mask-padding", "-15", "0", "0", "0",
        "--execution-thread-count", "4",
        "--execution-providers", "cuda",
        "--temp-path", str(temp_dir),
        "--log-level", "info",
    ]

    total_start = time.perf_counter()
    facefusion_start = time.perf_counter()

    print("Iniciando FaceFusion:", command, flush=True)

    process = subprocess.Popen(
        command,
        cwd=str(FACEFUSION_PATH),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        start_new_session=True,
    )

    if progress_id and is_cancelled(progress_id):
        process.terminate()
        process.wait()

        if output_video.exists():
            output_video.unlink()

        raise RuntimeError("Generación cancelada por el usuario")

    current_line = ""
    output_queue = queue.Queue()

    def read_output():
        try:
            while True:
                char = process.stdout.read(1)
                if char == "":
                    break
                output_queue.put(char)
        finally:
            output_queue.put(None)

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()

    try:
        while True:
            if progress_id and is_cancelled(progress_id):
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                except ProcessLookupError:
                    pass

                if output_video.exists():
                    output_video.unlink()
                raise RuntimeError("Generación cancelada por el usuario")
            try:
                char = output_queue.get(timeout=0.2)
            except queue.Empty:
                if process.poll() is not None and not reader.is_alive():
                    break
                continue

            if char is None:
                break

            if char not in ("\r", "\n"):
                current_line += char
                continue

            line = current_line
            current_line = ""

            if line:
                print("FaceFusion:", line, flush=True)

                if progress_id:
                    match = re.search(r"(\d{1,3})%", line)
                    if match and (
                        "frame" in line.lower()
                        or "processing" in line.lower()
                    ):
                        frame_percent = min(100, int(match.group(1)))
                        overall_percent = 5 + int(frame_percent * 0.50)
                        update_progress(
                            progress_id,
                            overall_percent,
                            f"Procesando video: {frame_percent}% de fotogramas",
                        )

        if current_line:
            print("FaceFusion:", current_line, flush=True)
    finally:
        process.stdout.close()
        reader.join(timeout=1)
        shutil.rmtree(temp_dir, ignore_errors=True)

    return_code = process.wait()

    facefusion_elapsed = time.perf_counter() - facefusion_start
    print(f"TIEMPO FACEFUSION: {facefusion_elapsed:.2f} segundos", flush=True)

    if return_code != 0:
        if output_video.exists():
            output_video.unlink()

        raise RuntimeError(
            f"FaceFusion terminó con código de error {return_code}"
        )

    final_output = output_video.with_name(
        f"{output_video.stem}_final.mp4"
    )

    if progress_id:
        update_progress(
            progress_id, 95, "Uniendo el video con el audio"
        )

    merge_start = time.perf_counter()
    merge_result = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i", str(output_video),
            "-i", target_video,
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac",
            "-shortest",
            str(final_output),
        ],
        capture_output=True,
        text=True,
    )
    merge_elapsed = time.perf_counter() - merge_start
    print(f"TIEMPO FFMPEG: {merge_elapsed:.2f} segundos", flush=True)

    if merge_result.returncode != 0:
        raise RuntimeError(
            f"Error al unir video y audio: {merge_result.stderr}"
        )

    if not final_output.exists():
        raise RuntimeError("No se encontró el video final generado")

    print("Video final:", final_output, flush=True)

    if output_video.exists():
        output_video.unlink()

    total_elapsed = time.perf_counter() - total_start
    print(f"TIEMPO TOTAL: {total_elapsed:.2f} segundos", flush=True)

    return str(final_output)


def run_facefusion(
    source_image: str,
    target_video: str,
    progress_id: str | None = None,
):
    if progress_id and is_cancelled(progress_id):
        raise RuntimeError("Generación cancelada por el usuario")

    return _run_facefusion(
        source_image=source_image,
        target_video=target_video,
        progress_id=progress_id,
    )
