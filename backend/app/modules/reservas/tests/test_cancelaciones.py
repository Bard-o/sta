"""Cancelaciones, fuerza mayor y reembolso común (HU-32 a HU-34, RF-20, RF-24, RF-43, RF-48).

El reembolso común es el mismo para la fuerza mayor (HU-32, HU-33) y para la cancelación de
una compra (HU-34): devuelve el precio congelado del tramo, registra la fecha y el valor en el
tiquete y acredita el monedero una sola vez.
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.monedero import service as monedero_service
from app.modules.monedero.models import Movimiento
from app.modules.reservas import service
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import (
    crear_compra,
    crear_compra_con_promocion,
    crear_tiquete,
    crear_tramo,
    crear_transaccion,
    crear_viajero,
)
from app.modules.vuelos.tests.fabricas import crear_vuelo


def _movimientos(db: Session, cliente_id: int) -> list[Movimiento]:
    return list(
        db.scalars(
            select(Movimiento).where(Movimiento.cliente_id == cliente_id).order_by(Movimiento.id)
        )
    )


def test_rf20_pendiente_decision_libera_la_silla_y_el_documento(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-20 · HU-32: un tiquete pendiente de decisión no ocupa silla ni documento, así que
    otra compra puede usar ambos y la ocupación del vuelo no lo cuenta."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="rf20_libera")
    otro = cliente_verificado(db, crear_usuario, nombre_usuario="rf20_otro")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo, cantidad=1)
    tiquete = tiquetes_de(db, compra)[0]
    tiquete.estado = "pendiente_decision"
    tiquete.decidir_hasta = AHORA + timedelta(hours=48)
    db.flush()

    transaccion = crear_transaccion(db, otro.id, tipo="compra", estado="pagada")
    tramo = crear_tramo(db, transaccion, vuelo)
    viajero = crear_viajero(db, transaccion, numero_documento=tiquete.numero_documento)
    nuevo = crear_tiquete(db, tramo, viajero, vuelo=vuelo, numero_silla=tiquete.numero_silla)

    assert nuevo.estado == "comprado"
    ocupacion = service.ocupacion_de_vuelos(db, [vuelo.id])[vuelo.id]
    assert ocupacion.tiquetes_vendidos == 1
    assert ocupacion.vendidas_economica == 1
    assert ocupacion.reservadas_economica == 0


def test_rf20_pendiente_decision_no_cuenta_para_el_limite_de_cinco(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-20 · RF-32: los tiquetes pendientes de decisión no cuentan para el límite de 5
    tiquetes activos del cliente en el vuelo."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="rf20_limite")
    vuelo = crear_vuelo(db, salida=SALIDA)
    crear_compra(db, cliente.id, vuelo, cantidad=5, estado_tiquete="pendiente_decision")

    service.validar_limite_de_tiquetes(db, cliente.id, vuelo.id, 5)

    crear_compra(db, cliente.id, vuelo, cantidad=1)
    service.validar_limite_de_tiquetes(db, cliente.id, vuelo.id, 4)
    with pytest.raises(service.LimiteDeTiquetes):
        service.validar_limite_de_tiquetes(db, cliente.id, vuelo.id, 5)


def test_rf20_los_estados_terminales_no_ocupan_silla(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-20 · HU-32: pendiente de decisión, reembolsado, reubicado y cancelado liberan la
    silla; la ocupación del vuelo queda en cero."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="rf20_ocupacion")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo, cantidad=4)
    estados = ("pendiente_decision", "reembolsado", "reubicado", "cancelado")
    for tiquete, estado in zip(tiquetes_de(db, compra), estados, strict=True):
        tiquete.estado = estado
    db.flush()

    ocupacion = service.ocupacion_de_vuelos(db, [vuelo.id])[vuelo.id]

    assert ocupacion.tiquetes_vendidos == 0
    assert ocupacion.vendidas_economica == 0
    assert ocupacion.reservadas_economica == 0


def test_rf24_reembolso_usa_el_precio_congelado_con_promocion(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-24 · RF-48 · HU-33: el reembolso devuelve exactamente lo pagado con la promoción,
    registra la fecha y el valor en el tiquete y acredita el monedero con el código."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="rf24_reembolso")
    vuelo = crear_vuelo(db, salida=SALIDA, precio_economica=1_000_000)
    compra = crear_compra_con_promocion(db, cliente.id, vuelo, porcentaje=40, codigo="AB23CD")
    tiquete = tiquetes_de(db, compra)[0]
    assert tiquete.valor_reembolsado is None

    reembolsados = service._reembolsar_tiquetes(db, [tiquete.id], ahora=AHORA)

    assert reembolsados == 1
    assert tiquete.estado == "reembolsado"
    assert tiquete.valor_reembolsado == 600_000
    assert tiquete.cancelado_en == AHORA
    assert monedero_service.saldo_de(db, cliente.id) == 600_000
    (movimiento,) = _movimientos(db, cliente.id)
    assert movimiento.valor == 600_000
    assert movimiento.referencia == "AB23CD"


def test_reembolsar_dos_veces_no_acredita_dos_veces(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-48 · SUP-04: la segunda llamada no encuentra tiquetes reembolsables y no crea otro
    movimiento; el saldo queda igual."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="reembolso_idempotente")
    vuelo = crear_vuelo(db, salida=SALIDA, precio_economica=1_000_000)
    compra = crear_compra_con_promocion(db, cliente.id, vuelo, porcentaje=40, codigo="EF45GH")
    tiquete = tiquetes_de(db, compra)[0]

    assert service._reembolsar_tiquetes(db, [tiquete.id], ahora=AHORA) == 1
    assert service._reembolsar_tiquetes(db, [tiquete.id], ahora=AHORA + timedelta(minutes=5)) == 0

    assert len(_movimientos(db, cliente.id)) == 1
    assert monedero_service.saldo_de(db, cliente.id) == 600_000


def test_el_reembolso_comun_puede_dejar_el_tiquete_cancelado(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · RF-43: la cancelación de una compra usa el mismo reembolso y deja el tiquete
    en `cancelado` con su valor, sin duplicar el movimiento."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="reembolso_cancelado")
    vuelo = crear_vuelo(db, salida=SALIDA, precio_economica=280_000)
    compra = crear_compra(db, cliente.id, vuelo, cantidad=1, codigo="IJ67KL")
    tiquete = tiquetes_de(db, compra)[0]

    assert service._reembolsar_tiquetes(db, [tiquete.id], estado="cancelado", ahora=AHORA) == 1

    assert tiquete.estado == "cancelado"
    assert tiquete.valor_reembolsado == 280_000
    assert tiquete.cancelado_en == AHORA
    (movimiento,) = _movimientos(db, cliente.id)
    assert movimiento.referencia == "IJ67KL"
