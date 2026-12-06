"""Endpoint del chatbot. Contrato: docs/api/iteracion-4.md (HU-46 a HU-49).

El chatbot es del visitante y del cliente; administrador y root reciben 403 (RF-65, Apéndice B).
Sin sesión se atiende como visitante: nunca responde 401. La regla de rol va en una dependencia
para que el 403 salga antes que el 422 del cuerpo. Después, el orden es: 429 si la IP pasó el
límite (sin llamar al proveedor), el mensaje que cuenta aunque termine en 503, y la respuesta.
Toda la lógica está en `service`.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.core.auth import UsuarioActual, UsuarioOpcional
from app.core.db import DbSession
from app.core.errors import SinPermiso, respuestas_error
from app.core.red import ip_del_cliente
from app.core.security import Rol
from app.modules.chatbot import service
from app.modules.chatbot.schemas import MensajeChatbotEntrada, RespuestaChatbot


def visitante_o_cliente(usuario: UsuarioOpcional) -> UsuarioActual | None:
    """RF-65, Apéndice B: el chatbot es del visitante y del cliente; admin y root, 403."""
    if usuario is not None and usuario.rol != Rol.CLIENTE:
        raise SinPermiso()
    return usuario


VisitanteOCliente = Annotated[UsuarioActual | None, Depends(visitante_o_cliente)]

router = APIRouter(prefix="/chatbot", tags=["chatbot"])


@router.post(
    "/mensajes",
    response_model=RespuestaChatbot,
    responses=respuestas_error(429, 503),
)
def enviar_mensaje_chatbot(
    datos: MensajeChatbotEntrada,
    usuario: VisitanteOCliente,
    request: Request,
    response: Response,
    db: DbSession,
) -> RespuestaChatbot:
    """Responde un mensaje con texto, tarjetas de vuelos y enlaces internos (HU-46 a HU-49).
    Si el proveedor del modelo falla, 503 `chatbot_no_disponible` (RF-71)."""
    service.registrar_mensaje(db, ip_del_cliente(request))  # 429 sin llamar al proveedor
    db.commit()  # el mensaje cuenta aunque termine en 503 (HU-46)
    resultado = service.responder(db, datos, usuario)
    db.commit()
    response.headers["X-Chatbot-Modelo"] = resultado.modelo
    return resultado.respuesta
