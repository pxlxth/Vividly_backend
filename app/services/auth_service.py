from fastapi import HTTPException, Request
from app.services.supabase_service import supabase


def get_authenticated_user(request: Request):
    authorization = request.headers.get("authorization") or request.headers.get("Authorization")
    if not authorization and request.query_params.get("token"):
        authorization = f"Bearer {request.query_params.get('token')}"

    if not authorization or not authorization.startswith("Bearer "):
        print(f"AUTH HEADER FALTANTE O INVALIDO. Headers recibidos: {dict(request.headers)}", flush=True)
        raise HTTPException(
            status_code=401,
            detail="Token de autenticación inválido o faltante",
        )

    token = authorization.split(" ", 1)[1].strip()

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Token de autenticación vacío",
        )

    try:
        response = supabase.auth.get_user(token)
        user = response.user

        if not user:
            raise HTTPException(
                status_code=401,
                detail="Usuario no autenticado",
            )

        return user

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Token inválido o expirado",
        )
