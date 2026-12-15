import os
import json
import html
import urllib.request
import urllib.error

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, EmailStr

router = APIRouter()

SUPPORT_EMAIL = "support@vividlylearn.com"


class SupportRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    subject: str = Field(min_length=3, max_length=150)
    message: str = Field(min_length=10, max_length=3000)


@router.post("/send")
def send_support_message(data: SupportRequest):

    api_key = os.getenv("RESEND_API_KEY")

    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="El servicio de correo no está configurado."
        )

    payload = {
        "from": "Vividly Support <support@vividlylearn.com>",
        "to": [SUPPORT_EMAIL],
        "reply_to": str(data.email),
        "subject": f"[Vividly Support] {data.subject}",
        "html": f"""
            <h2>Nuevo mensaje de soporte</h2>
            <p><strong>Nombre:</strong> {html.escape(data.name)}</p>
            <p><strong>Email:</strong> {html.escape(str(data.email))}</p>
            <p><strong>Asunto:</strong> {html.escape(data.subject)}</p>
            <p><strong>Mensaje:</strong></p>
            <p>{html.escape(data.message).replace(chr(10), '<br>')}</p>
        """
    }

    request = urllib.request.Request(
        "https://api.resend.com/emails",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "VividlyBackend/1.0"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))

            return {
                "success": True,
                "message": "Mensaje enviado correctamente.",
                "id": result.get("id")
            }

    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8")
        print("RESEND STATUS:", exc.code, flush=True)
        print("RESEND DETAIL:", error_body, flush=True)

        raise HTTPException(
            status_code=502,
            detail="No se pudo enviar el mensaje."
        )

    except Exception as exc:
        print("Error enviando soporte:", str(exc), flush=True)

        raise HTTPException(
            status_code=502,
            detail="Error al contactar el servicio de correo."
        )
