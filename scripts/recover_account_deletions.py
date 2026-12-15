
from app.services.supabase_service import supabase
from supabase_auth.errors import AuthApiError


def recover_account_deletions():
    response = (
        supabase.table("account_deletion_requests")
        .select("id")
        .in_("status", ["pending", "auth_deleted", "processing"])
        .not_.is_("user_id", "null")
        .execute()
    )

    requests = response.data or []

    print(f"Solicitudes por revisar: {len(requests)}")

    for request in requests:
        request_id = request["id"]
        lock_token = None

        try:
            # 1. Reclamar la solicitud mediante bloqueo atómico
            claim = supabase.rpc(
                "claim_account_deletion_request",
                {"p_request_id": request_id},
            ).execute()

            if not claim.data:
                print(
                    f"Solicitud {request_id}: no disponible "
                    "o ya está siendo procesada."
                )
                continue

            claimed = claim.data[0]
            user_id = str(claimed["user_id"])
            lock_token = claimed["lock_token"]
            auth_deleted_at = claimed["auth_deleted_at"]

            # 2. Comprobar y eliminar Auth si todavía corresponde
            if auth_deleted_at is None:
                try:
                    supabase.auth.admin.get_user_by_id(user_id)

                except AuthApiError as exc:
                    if exc.code != "user_not_found":
                        raise

                    print(f"Usuario {user_id} ya no existe en Auth.")

                else:
                    supabase.auth.admin.delete_user(
                        user_id,
                        should_soft_delete=False,
                    )
                    print(f"Usuario {user_id} eliminado de Auth.")

                # 3. Registrar la eliminación de Auth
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

            # 4. Finalizar la limpieza pública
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

            print(f"Solicitud {request_id} completada.")

        except Exception as exc:
            print(
                f"Error recuperando solicitud {request_id}: {exc}",
                flush=True,
            )

            if lock_token:
                try:
                    supabase.table(
                        "account_deletion_requests"
                    ).update({
                        "last_error": str(exc)[:1000],
                    }).eq(
                        "id", request_id
                    ).eq(
                        "lock_token", lock_token
                    ).eq(
                        "status", "processing"
                    ).execute()

                except Exception as log_error:
                    print(
                        f"Error guardando el fallo: {log_error}",
                        flush=True,
                    )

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


if __name__ == "__main__":
    recover_account_deletions()

