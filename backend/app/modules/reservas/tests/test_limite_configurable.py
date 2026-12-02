"""RNF-23 · RF-32: el máximo de tiquetes por vuelo configurable llega hasta la asignación de
sillas (issue #175)."""

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.testing import ReglasCambiadas
from app.modules.reservas import service
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado, entrada, viajero
from app.modules.vuelos.tests.fabricas import crear_vuelo


def _viajeros(cantidad: int, prefijo: str) -> list[dict[str, Any]]:
    return [
        viajero(f"{prefijo}{indice:02d}", email=f"{prefijo}{indice}@example.com")
        for indice in range(cantidad)
    ]


def test_rnf23_con_maximo_7_una_reserva_de_6_viajeros_en_una_clase_asigna_las_sillas(
    db: Session,
    crear_usuario: Callable[..., Any],
    cambiar_reglas: Callable[..., ReglasCambiadas],
) -> None:
    """RNF-23 · RF-32 · RF-41: 6 viajeros superan el ancho de la fila (5) y no dan un 500."""
    cambiar_reglas(maximo_tiquetes_por_vuelo=7)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_max7_reserva")
    vuelo = crear_vuelo(db, salida=SALIDA)

    reserva = service.crear_reserva(
        db, cliente.id, entrada([vuelo], _viajeros(6, "2030405")), ahora=AHORA
    )

    assert service.tiquetes_activos_en_vuelo(db, cliente.id, vuelo.id) == 6
    assert reserva.codigo


def test_rnf23_con_maximo_7_una_compra_de_7_viajeros_en_una_clase_asigna_las_sillas(
    db: Session,
    crear_usuario: Callable[..., Any],
    cambiar_reglas: Callable[..., ReglasCambiadas],
) -> None:
    """RNF-23 · RF-32 · HU-25: la compra con 7 viajeros bloquea 7 sillas distintas."""
    cambiar_reglas(maximo_tiquetes_por_vuelo=7)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_max7_compra")
    vuelo = crear_vuelo(db, salida=SALIDA)

    compra = service.crear_compra(
        db, cliente.id, entrada([vuelo], _viajeros(7, "2030406")), ahora=AHORA
    )

    assert service.tiquetes_activos_en_vuelo(db, cliente.id, vuelo.id) == 7
    assert compra.codigo


def test_rnf23_con_maximo_7_el_octavo_tiquete_se_rechaza_con_el_valor_en_el_mensaje(
    db: Session,
    crear_usuario: Callable[..., Any],
    cambiar_reglas: Callable[..., ReglasCambiadas],
) -> None:
    """RNF-23 · RF-32: el límite y su mensaje siguen la configuración."""
    cambiar_reglas(maximo_tiquetes_por_vuelo=7)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_max7_octavo")
    vuelo = crear_vuelo(db, salida=SALIDA)
    service.crear_reserva(db, cliente.id, entrada([vuelo], _viajeros(7, "2030407")), ahora=AHORA)

    with pytest.raises(service.LimiteDeTiquetes) as error:
        service.validar_limite_de_tiquetes(db, cliente.id, vuelo.id, 1)

    assert error.value.mensaje == (
        "Un cliente puede tener máximo 7 tiquetes activos en el mismo vuelo."
    )
