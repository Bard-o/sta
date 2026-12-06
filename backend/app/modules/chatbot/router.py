"""Endpoint del chatbot. Contrato: docs/api/iteracion-4.md (HU-46 a HU-49).

Es un stub: valida el rol y el cuerpo, y responde NoImplementado (501) hasta el issue #235. El
chatbot es del visitante y del cliente; administrador y root reciben 403 (RF-65, Apéndice B).
Sin sesión se atiende como visitante: nunca responde 401. La regla de rol va en una dependencia
para que el 403 salga antes que el 422 del cuerpo.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import UsuarioActual, UsuarioOpcional
from app.core.db import DbSession
from app.core.errors import NoImplementado, SinPermiso, respuestas_error
from app.core.security import Rol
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
    datos: MensajeChatbotEntrada, usuario: VisitanteOCliente, db: DbSession
) -> RespuestaChatbot:
    """Responde un mensaje con texto, tarjetas de vuelos y enlaces internos (HU-46 a HU-49).
    Si el proveedor del modelo falla, 503 `chatbot_no_disponible` (RF-71)."""
    raise NoImplementado()
