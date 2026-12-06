"""Lógica del chatbot (HU-46, HU-47; RF-65 a RF-69, RF-71, RNF-15, RNF-21, RNF-26, RNF-29).

Por ahora, solo el límite de mensajes por IP.
"""

import math
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import constantes_desde_configuracion, get_settings
from app.core.errors import DemasiadosIntentos
from app.modules.chatbot.models import MensajeChatbot

# Reglas de core/config.py (RNF-23), de solo lectura y leídas en cada acceso: 30 mensajes por IP
# en una ventana deslizante de 10 minutos. En los tests, `cambiar_reglas`.
constantes_desde_configuracion(
    __name__, MAX_MENSAJES="chatbot_mensajes_max", VENTANA_MENSAJES="ventana_mensajes_chatbot"
)

MENSAJE_LIMITE = "Enviaste muchos mensajes seguidos. Espera unos minutos y vuelve a intentarlo."


# ---------- Límite de mensajes por IP ----------


def registrar_mensaje(db: Session, ip: str, *, ahora: datetime | None = None) -> None:
    """Cuenta un mensaje de la IP o, si ya alcanzó el máximo en la ventana, lanza el 429.

    Pasado el límite lanza `DemasiadosIntentos` (429 `demasiados_intentos`) con `Retry-After`:
    los segundos que faltan para que el mensaje más antiguo de la ventana salga de ella. Un
    mensaje rechazado no se registra, así que no alarga la espera. Si pasa, borra los
    registros que ya salieron de la ventana, inserta el nuevo y hace `flush`. No hace commit:
    quien llama debe confirmarlo antes de llamar al proveedor, para que el mensaje cuente
    aunque termine en 503.
    """
    momento = ahora or datetime.now(UTC)
    if momento.tzinfo is None or momento.utcoffset() is None:
        raise ValueError("La hora actual debe incluir zona horaria.")
    clave = _clave_de_ip(ip)
    ventana = get_settings().ventana_mensajes_chatbot
    desde = momento - ventana

    en_ventana = (
        db.scalar(
            select(func.count())
            .select_from(MensajeChatbot)
            .where(MensajeChatbot.ip == clave, MensajeChatbot.creado_en > desde)
        )
        or 0
    )
    if en_ventana >= get_settings().chatbot_mensajes_max:
        primero = db.scalar(
            select(func.min(MensajeChatbot.creado_en)).where(
                MensajeChatbot.ip == clave, MensajeChatbot.creado_en > desde
            )
        )
        if primero is None:
            segundos = int(ventana.total_seconds())
        else:
            segundos = max(1, math.ceil((primero + ventana - momento).total_seconds()))
        raise DemasiadosIntentos(mensaje=MENSAJE_LIMITE, headers={"Retry-After": str(segundos)})

    db.execute(delete(MensajeChatbot).where(MensajeChatbot.creado_en <= desde))
    db.add(MensajeChatbot(ip=clave, creado_en=momento))
    db.flush()


def _clave_de_ip(ip: str) -> str:
    if not isinstance(ip, str) or not ip.strip():
        raise ValueError("La IP del cliente no puede estar vacía.")
    return ip.strip()
