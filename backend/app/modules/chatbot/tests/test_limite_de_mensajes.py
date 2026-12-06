"""Límite de mensajes por IP del chatbot (docs/api/iteracion-4.md, HU-46; RNF-23).

Contra el service, con la hora fija y una IP dada; el cliente de pruebas llega siempre con la
misma IP, así que el test por HTTP solo comprueba el 429 y que no se llama al proveedor.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import DemasiadosIntentos
from app.core.testing import LLMFalso
from app.modules.chatbot import service
from app.modules.chatbot.models import MensajeChatbot
from app.modules.chatbot.tests.apoyo import enviar

AHORA = datetime(2099, 1, 10, 15, 0, tzinfo=UTC)
IP = "203.0.113.10"


def _filas(db: Session, ip: str | None = None) -> int:
    consulta = select(func.count()).select_from(MensajeChatbot)
    if ip is not None:
        consulta = consulta.where(MensajeChatbot.ip == ip)
    return db.scalar(consulta) or 0


def _llenar(db: Session, ip: str = IP, *, ahora: datetime = AHORA) -> None:
    for _ in range(service.MAX_MENSAJES):
        service.registrar_mensaje(db, ip, ahora=ahora)


def test_limite_el_mensaje_31_responde_429_con_retry_after(db: Session):
    """HU-46: 30 mensajes pasan; el 31 da 429 `demasiados_intentos` con Retry-After (600 s)."""
    _llenar(db)

    with pytest.raises(DemasiadosIntentos) as error:
        service.registrar_mensaje(db, IP, ahora=AHORA)

    assert error.value.status_code == 429
    assert error.value.codigo == "demasiados_intentos"
    assert error.value.mensaje == service.MENSAJE_LIMITE
    assert error.value.headers == {"Retry-After": "600"}


def test_limite_retry_after_cuenta_desde_el_mensaje_mas_antiguo(db: Session):
    """HU-46: Retry-After son los segundos que faltan para que salga el mensaje más antiguo."""
    _llenar(db)

    with pytest.raises(DemasiadosIntentos) as error:
        service.registrar_mensaje(db, IP, ahora=AHORA + timedelta(minutes=4, seconds=30))

    assert error.value.headers == {"Retry-After": "330"}


def test_limite_pasada_la_ventana_vuelve_a_pasar(db: Session):
    """HU-46: pasada la ventana la IP vuelve a pasar y se borran las filas viejas."""
    _llenar(db)

    service.registrar_mensaje(db, IP, ahora=AHORA + service.VENTANA_MENSAJES)

    assert _filas(db, IP) == 1


def test_limite_otra_ip_no_se_ve_afectada(db: Session):
    """HU-46: el límite es por IP."""
    _llenar(db)

    service.registrar_mensaje(db, "203.0.113.11", ahora=AHORA)

    assert _filas(db, "203.0.113.11") == 1


def test_rnf23_el_limite_sale_de_la_configuracion(
    db: Session, cambiar_reglas: Callable[..., object]
):
    """RNF-23: `chatbot_mensajes_max` y la ventana se leen de la configuración en cada mensaje."""
    cambiar_reglas(chatbot_mensajes_max=2, chatbot_mensajes_ventana_minutos=1)
    service.registrar_mensaje(db, IP, ahora=AHORA)
    service.registrar_mensaje(db, IP, ahora=AHORA)

    with pytest.raises(DemasiadosIntentos) as error:
        service.registrar_mensaje(db, IP, ahora=AHORA)

    assert error.value.headers == {"Retry-After": "60"}


def test_limite_el_429_no_cuenta(db: Session):
    """HU-46: un mensaje rechazado no se registra, así que no alarga la espera."""
    _llenar(db)
    antes = _filas(db)

    with pytest.raises(DemasiadosIntentos):
        service.registrar_mensaje(db, IP, ahora=AHORA)

    assert _filas(db) == antes


def test_limite_exige_ip_y_hora_con_zona(db: Session):
    """Una IP vacía o una hora sin zona horaria son errores de quien llama."""
    with pytest.raises(ValueError):
        service.registrar_mensaje(db, "  ", ahora=AHORA)
    with pytest.raises(ValueError):
        service.registrar_mensaje(db, IP, ahora=datetime(2099, 1, 10, 15, 0))


def test_limite_pasado_el_limite_no_llama_al_proveedor(
    client: TestClient, llm_falso: LLMFalso, cambiar_reglas: Callable[..., object]
):
    """HU-46: el mensaje que pasa el límite da 429 con Retry-After, sin llamar al proveedor."""
    cambiar_reglas(chatbot_mensajes_max=2)
    llm_falso.responder("Uno.").responder("Dos.")

    estados = [enviar(client, "Hola").status_code for _ in range(2)]
    tercero = enviar(client, "Hola")

    assert estados == [200, 200]
    assert tercero.status_code == 429
    assert tercero.json()["error"]["codigo"] == "demasiados_intentos"
    assert tercero.json()["error"]["mensaje"] == service.MENSAJE_LIMITE
    assert int(tercero.headers["Retry-After"]) > 0
    assert len(llm_falso.peticiones) == 2
