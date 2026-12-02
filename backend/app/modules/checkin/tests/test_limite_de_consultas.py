"""Límite de consultas fallidas del check-in rápido por IP (RNF-13)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import DemasiadosIntentos
from app.modules.checkin import service
from app.modules.checkin.models import ConsultaCheckinFallida

AHORA = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
IP = "203.0.113.10"
OTRA_IP = "203.0.113.20"


def _fallidas(db: Session, ip: str) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(ConsultaCheckinFallida)
            .where(ConsultaCheckinFallida.ip == ip)
        )
        or 0
    )


def test_rnf13_la_consulta_fallida_numero_11_es_rechazada(db: Session) -> None:
    """RNF-13 · HU-37: tras 10 consultas fallidas, la siguiente desde la misma IP se
    rechaza con `429 demasiados_intentos`."""
    for _ in range(service.MAX_CONSULTAS_FALLIDAS):
        service.registrar_consulta_fallida(db, IP, ahora=AHORA)

    with pytest.raises(DemasiadosIntentos) as error:
        service.verificar_limite_de_consultas(db, IP, ahora=AHORA)

    assert error.value.status_code == 429
    assert error.value.codigo == "demasiados_intentos"
    assert int(error.value.headers["Retry-After"]) > 0


def test_rnf13_pasados_10_minutos_desde_la_primera_vuelve_a_pasar(db: Session) -> None:
    """RNF-13 · HU-37: al cumplirse los 10 minutos, la fallida más antigua sale de la
    ventana y la IP puede volver a consultar."""
    for _ in range(service.MAX_CONSULTAS_FALLIDAS):
        service.registrar_consulta_fallida(db, IP, ahora=AHORA)

    despues = AHORA + service.VENTANA_CONSULTAS
    service.verificar_limite_de_consultas(db, IP, ahora=despues)
    service.registrar_consulta_fallida(db, IP, ahora=despues)

    assert _fallidas(db, IP) == 1


def test_rnf13_otra_ip_no_se_ve_afectada(db: Session) -> None:
    """RNF-13 · HU-37: el límite es por IP; otra IP puede consultar aunque la primera esté
    bloqueada."""
    for _ in range(service.MAX_CONSULTAS_FALLIDAS):
        service.registrar_consulta_fallida(db, IP, ahora=AHORA)

    with pytest.raises(DemasiadosIntentos):
        service.verificar_limite_de_consultas(db, IP, ahora=AHORA)
    service.verificar_limite_de_consultas(db, OTRA_IP, ahora=AHORA)
    service.registrar_consulta_fallida(db, OTRA_IP, ahora=AHORA)

    assert _fallidas(db, OTRA_IP) == 1


def test_rnf13_borra_las_consultas_que_salieron_de_la_ventana(db: Session) -> None:
    """RNF-13: registrar una consulta elimina las filas que ya no cuentan."""
    service.registrar_consulta_fallida(db, IP, ahora=AHORA)
    assert _fallidas(db, IP) == 1

    service.registrar_consulta_fallida(db, IP, ahora=AHORA + timedelta(minutes=11))

    assert _fallidas(db, IP) == 1
    assert (
        db.scalar(
            select(func.count())
            .select_from(ConsultaCheckinFallida)
            .where(ConsultaCheckinFallida.creado_en <= AHORA)
        )
        == 0
    )


def test_verificar_no_cuenta_una_fallida_de_hace_exactamente_10_minutos(db: Session) -> None:
    """RNF-13: la ventana es deslizante y no incluye la fallida que ya cumplió 10 minutos."""
    for _ in range(service.MAX_CONSULTAS_FALLIDAS):
        service.registrar_consulta_fallida(db, IP, ahora=AHORA)

    service.verificar_limite_de_consultas(db, IP, ahora=AHORA + service.VENTANA_CONSULTAS)
