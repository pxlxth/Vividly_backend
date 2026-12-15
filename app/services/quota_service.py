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
        "reserve_video_quota",
        {
            "p_user_id": user_id,
            "p_job_id": job_id,
        },
    ).execute()

    return response.data is True


def refund_video(user_id: str, job_id: str):
    # No devolver automáticamente la cuota:
    # la política definida consume el cupo cuando comienza
    # la generación, incluso si falla o se cancela.
    pass
