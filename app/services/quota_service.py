from app.services.supabase_service import supabase


def get_user_plan(user_id: str) -> str:
    response = (
        supabase.table("public_profiles")
        .select("plan")
        .eq("id", user_id)
        .single()
        .execute()
    )

    if not response.data:
        raise ValueError("No se encontró el perfil del usuario")

    return response.data["plan"]


def reserve_video(user_id: str, job_id: str) -> bool:
    response = supabase.rpc(
        "reserve_video_access",
        {
            "p_user_id": user_id,
            "p_job_id": job_id,
        },
    ).execute()

    return response.data is True


def complete_video(user_id: str, job_id: str) -> bool:
    response = supabase.rpc(
        "finish_video_reservation",
        {
            "p_user_id": user_id,
            "p_job_id": job_id,
            "p_refund": False,
        },
    ).execute()

    return response.data is True


def refund_video(user_id: str, job_id: str) -> bool:
    response = supabase.rpc(
        "finish_video_reservation",
        {
            "p_user_id": user_id,
            "p_job_id": job_id,
            "p_refund": True,
        },
    ).execute()

    return response.data is True
