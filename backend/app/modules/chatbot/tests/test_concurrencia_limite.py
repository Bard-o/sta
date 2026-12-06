"""Concurrencia del límite de mensajes por IP, con hilos y conexiones reales (HU-46, RNF-21).

Sin el lock por IP, varias peticiones simultáneas contarían lo mismo y entrarían todas.
"""

from collections.abc import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import DemasiadosIntentos
from app.core.testing import BaseConfirmada
from app.modules.chatbot import service
from app.modules.chatbot.models import MensajeChatbot

IP = "203.0.113.50"


def _mensaje(ip: str) -> Callable[[Session], str]:
    def _trabajo(sesion: Session) -> str:
        try:
            service.registrar_mensaje(sesion, ip)
            sesion.commit()  # como el router: suelta el lock antes de llamar al proveedor
            return "pasa"
        except DemasiadosIntentos:
            sesion.rollback()
            return "429"

    return _trabajo


def test_hu46_peticiones_simultaneas_de_una_ip_no_pasan_del_maximo(
    base_confirmada: BaseConfirmada, cambiar_reglas: Callable[..., object]
):
    """HU-46: con el máximo en 5, 15 mensajes simultáneos de la misma IP dejan pasar 5 y
    rechazan 10; el lock por IP serializa el conteo."""
    cambiar_reglas(chatbot_mensajes_max=5)

    resultados = base_confirmada.en_paralelo([_mensaje(IP)] * 15)

    assert resultados.count("pasa") == 5
    assert resultados.count("429") == 10
    with base_confirmada.sesion() as sesion:
        filas = sesion.scalar(select(func.count()).where(MensajeChatbot.ip == IP))
    assert filas == 5


def test_hu46_el_lock_de_una_ip_no_frena_a_las_demas(
    base_confirmada: BaseConfirmada, cambiar_reglas: Callable[..., object]
):
    """HU-46: el lock es por IP: otras IP simultáneas pasan todas."""
    cambiar_reglas(chatbot_mensajes_max=2)

    resultados = base_confirmada.en_paralelo(
        [_mensaje(f"203.0.113.{i}") for i in range(100, 108)] + [_mensaje(IP)] * 4
    )

    assert resultados[:8] == ["pasa"] * 8
    assert resultados[8:].count("pasa") == 2
