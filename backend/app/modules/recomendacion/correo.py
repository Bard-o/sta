"""Correo semanal con las recomendaciones del cliente (HU-45; RF-63, SUP-33, SUP-34, RNF-21).

La tarea `recomendacion.enviar_correo_semanal`, que registra `service.py`, recorre
`usuarios.service.destinatarios_recomendaciones` (clientes activos, con el correo verificado, la
preferencia activa y sin correo de recomendaciones en los últimos 7 días) y a cada uno le pide
`recomendacion.service.recomendaciones_de`. Solo con `con_recomendaciones` y al menos un vuelo,
encola el correo con `core.mail.encolar_correo` y llama a
`usuarios.service.marcar_correo_recomendaciones`, todo dentro de la transacción del planificador:
sin commit. Correrla dos veces seguidas no envía dos correos, y un rollback no deja correos en la
cola ni clientes marcados.

El correo trae las mismas recomendaciones que S29, con su motivo, la salida en hora local del
origen (`dd/mm/aaaa`, 24 h), el precio vigente con punto de miles y el enlace a
`{frontend_url}/vuelos/{id}`. Cierra con la línea «Puedes desactivar este correo en tu perfil.» y
el enlace a `{frontend_url}/perfil`; no lleva token de baja (HU-45).

El envío real lo hace la tarea `core.enviar_correos`: si el SMTP falla, el correo sigue en
`cola_correos` y se reintenta con espera creciente, sin volver a encolarlo ni marcarlo otra vez
(RNF-21).
"""

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta
from html import escape
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.mail import encolar_correo
from app.modules.usuarios import service as usuarios_service

if TYPE_CHECKING:
    from app.modules.recomendacion.service import VueloRecomendado
    from app.modules.usuarios.service import DestinatarioRecomendaciones

logger = logging.getLogger(__name__)

NOMBRE_TAREA = "recomendacion.enviar_correo_semanal"
ASUNTO = "Tus recomendaciones de vuelos de esta semana"
# HU-45, decisión 11 del contrato: una vuelta por hora; los 7 días los filtra
# `destinatarios_recomendaciones`, no esta tarea.
INTERVALO = timedelta(hours=1)
_NOMBRE_CLASE: dict[str, str] = {"economica": "económica", "primera": "primera clase"}


def enviar_correos_semanales(db: Session, ahora: datetime) -> int:
    """Tarea `recomendacion.enviar_correo_semanal` (HU-45, RF-63).

    Encola el correo de cada cliente al que le toca y lo marca como enviado en la misma
    transacción. Un cliente sin historial suficiente (`sin_historial`) o sin vuelos que
    recomendar (`sin_vuelos`) no recibe correo y no se marca: la siguiente vuelta lo vuelve a
    evaluar. Sin commit; devuelve cuántos correos encoló.
    """
    # Import diferido: `service.py` importa este módulo para registrar la tarea.
    from app.modules.recomendacion import service as recomendacion_service

    encolados = 0
    for destinatario in usuarios_service.destinatarios_recomendaciones(db, ahora):
        resultado = recomendacion_service.recomendaciones_de(
            db, destinatario.usuario_id, ahora=ahora
        )
        if resultado.estado != "con_recomendaciones" or not resultado.recomendaciones:
            continue
        texto, html = _cuerpo_correo(destinatario, resultado.recomendaciones)
        encolar_correo(db, destinatario.email, ASUNTO, texto, html)
        usuarios_service.marcar_correo_recomendaciones(db, destinatario.usuario_id, ahora)
        encolados += 1
    logger.debug("Correo semanal de recomendaciones: %s correos encolados", encolados)
    return encolados


def _pesos(valor: int) -> str:
    """Formato de dinero del correo: COP con punto de miles (IU-06)."""
    return f"$ {valor:,}".replace(",", ".")


def _cuerpo_correo(
    destinatario: "DestinatarioRecomendaciones",
    recomendaciones: Sequence["VueloRecomendado"],
) -> tuple[str, str]:
    """Texto y HTML del correo: las recomendaciones de S29 y el enlace al perfil (HU-45)."""
    base = get_settings().frontend_url.rstrip("/")
    bloques_texto: list[str] = []
    bloques_html: list[str] = []
    for vuelo in recomendaciones:
        salida = vuelo.salida.astimezone(ZoneInfo(vuelo.origen_zona_horaria))
        fecha = f"{salida:%d/%m/%Y}"
        hora = f"{salida:%H:%M}"
        ruta = f"{vuelo.origen_nombre} → {vuelo.destino_nombre}"
        clase = _NOMBRE_CLASE[vuelo.clase]
        precio = _pesos(vuelo.precio_vigente)
        if vuelo.porcentaje_descuento is not None:
            precio += f" (antes {_pesos(vuelo.precio_base)}, {vuelo.porcentaje_descuento} % menos)"
        enlace = f"{base}/vuelos/{vuelo.vuelo_id}"
        bloques_texto.append(
            f"- {vuelo.codigo}: {ruta}\n"
            f"  Sale el {fecha} a las {hora} (hora local de {vuelo.origen_nombre}).\n"
            f"  Clase {clase}, {precio}.\n"
            f"  {vuelo.motivo}\n"
            f"  Consulta el vuelo: {enlace}\n"
        )
        bloques_html.append(
            "<li>"
            f"<strong>{escape(vuelo.codigo)}: {escape(ruta)}</strong><br>"
            f"Sale el {fecha} a las {hora} (hora local de {escape(vuelo.origen_nombre)}).<br>"
            f"Clase {clase}, {precio}.<br>"
            f"{escape(vuelo.motivo)}<br>"
            f'<a href="{escape(enlace, quote=True)}">Consultar el vuelo</a>'
            "</li>"
        )

    enlace_perfil = f"{base}/perfil"
    texto = (
        f"Hola {destinatario.nombres}:\n\n"
        "Estos son los vuelos que te recomendamos esta semana:\n\n"
        f"{''.join(bloques_texto)}\n"
        "Puedes desactivar este correo en tu perfil: "
        f"{enlace_perfil}\n"
    )
    html = (
        f"<p>Hola {escape(destinatario.nombres)}:</p>"
        "<p>Estos son los vuelos que te recomendamos esta semana:</p>"
        f"<ul>{''.join(bloques_html)}</ul>"
        "<p>Puedes desactivar este correo en tu perfil: "
        f'<a href="{escape(enlace_perfil, quote=True)}">{escape(enlace_perfil)}</a>.</p>'
    )
    return texto, html
