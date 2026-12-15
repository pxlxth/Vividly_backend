
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from supabase_auth.errors import AuthApiError

from app.services.auth_service import get_authenticated_user
from app.services.supabase_service import supabase

router = APIRouter()


class AccountDeletionRequest(BaseModel):
    reasons: List[str]
    other_reason: Optional[str] = None


@router.delete("/delete")
def delete_account(
    data: AccountDeletionRequest,
    current_user=Depends(get_authenticated_user),
):
    user_id = str(current_user.id)
    request_id = None
    lock_token = None

    if "other" in data.reasons and not (data.other_reason or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Debes explicar el motivo seleccionado.",
        )

    try:
        # 1. Registrar solicitud y feedback
        response = supabase.rpc(
            "create_account_deletion_request",
            {
                "p_user_id": user_id,
                "p_reasons": data.reasons,
                "p_other_reason": data.other_reason,
            },
        ).execute()

        request_id = str(response.data)

        # 2. Reclamar la solicitud
        claim = supabase.rpc(
            "claim_account_deletion_request",
            {"p_request_id": request_id},
        ).execute()

        if not claim.data:
            raise HTTPException(
                status_code=409,
                detail="La solicitud ya está siendo procesada.",
            )

        claimed = claim.data[0]
        lock_token = claimed["lock_token"]
        claimed_user_id = str(claimed["user_id"])

        if claimed_user_id != user_id:
            raise HTTPException(
                status_code=403,
                detail="La solicitud no pertenece al usuario autenticado.",
            )
        auth_deleted_at = claimed["auth_deleted_at"]

        # 3. Eliminar Auth si todavía no se había eliminado
        if auth_deleted_at is None:
            try:
                supabase.auth.admin.delete_user(
                    user_id,
                    should_soft_delete=False,
                )

            except AuthApiError as exc:
                if exc.code != "user_not_found":
                    raise

            # 4. Registrar que Auth ya fue eliminado
            marked = supabase.rpc(
                "mark_account_auth_deleted",
                {
                    "p_request_id": request_id,
                    "p_lock_token": lock_token,
                },
            ).execute()

            if marked.data is not True:
                raise RuntimeError(
                    "No se pudo registrar la eliminación de Auth."
                )

        # 5. Limpiar los datos públicos y finalizar
        finalized = supabase.rpc(
            "finalize_account_deletion",
            {
                "p_request_id": request_id,
                "p_lock_token": lock_token,
            },
        ).execute()

        if finalized.data is not True:
            raise RuntimeError(
                "No se pudo completar la limpieza de la cuenta."
            )

        return {
            "success": True,
            "message": "La cuenta fue eliminada definitivamente.",
        }

    except HTTPException:
        if request_id and lock_token:
            try:
                supabase.rpc(
                    "release_account_deletion_lock",
                    {
                        "p_request_id": request_id,
                        "p_lock_token": lock_token,
                    },
                ).execute()
            except Exception as release_error:
                print(
                    f"Error liberando bloqueo: {release_error}",
                    flush=True,
                )
        raise

    except Exception as exc:
        print(
            f"Error eliminando cuenta {request_id}: {exc}",
            flush=True,
        )

        if request_id and lock_token:
            try:
                supabase.rpc(
                    "release_account_deletion_lock",
                    {
                        "p_request_id": request_id,
                        "p_lock_token": lock_token,
                    },
                ).execute()
            except Exception as release_error:
                print(
                    f"Error liberando bloqueo: {release_error}",
                    flush=True,
                )

        raise HTTPException(
            status_code=500,
            detail="No se pudo completar la eliminación de la cuenta.",
        )

