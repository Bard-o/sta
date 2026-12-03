"""Fuerza mayor en el módulo reservas y la tarea de las 48 horas (HU-32, RF-20, SUP-04, RNF-18).

`cancelar_por_fuerza_mayor` deja pendientes los tiquetes vendidos, anula las reservas sin pagar y
avisa a cada afectado; `reembolsar_sin_decision` devuelve lo que nadie decidió, con un movimiento
por compra y sin reembolsar dos veces.
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import CorreoEnCola
from app.core.planificador import planificador
from app.modules.monedero import service as monedero_service
from app.modules.monedero.models import Movimiento
from app.modules.reservas import service
from app.modules.reservas.models import Tramo, Transaccion, Viajero
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import (
    crear_compra,
    crear_compra_con_promocion,
    crear_reserva,
    crear_trayecto_completo,
)
from app.modules.vuelos.tests.fabricas import crear_vuelo

PLAZO = timedelta(hours=48)


def _correos(db: Session) -> list[CorreoEnCola]:
    return list(db.scalars(select(CorreoEnCola).order_by(CorreoEnCola.id)))


def _movimientos(db: Session, cliente_id: int) -> list[Movimiento]:
    return list(
        db.scalars(
            select(Movimiento).where(Movimiento.cliente_id == cliente_id).order_by(Movimiento.id)
        )
    )


def _pendiente_de_decision(db: Session, compra_id: int) -> None:
    """Deja los tiquetes de la compra en el estado que los deja una fuerza mayor, ya vencidos."""
    compra = db.get_one(Transaccion, compra_id)
    compra.pagada_en = AHORA
    for tiquete in tiquetes_de(db, compra):
        tiquete.estado = "pendiente_decision"
        tiquete.decidir_hasta = AHORA
    db.flush()


def test_hu32_avisa_al_comprador_y_a_cada_viajero(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · RF-20: el comprador y cada viajero con correo reciben el aviso con el motivo, el
    plazo y el enlace a la decisión."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_aviso")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(
        db,
        cliente.id,
        vuelo,
        cantidad=2,
        email="ana@example.com",
    )
    # El segundo viajero tiene su propio correo.
    segundo = tiquetes_de(db, compra)[1]
    viajero = db.get_one(Viajero, segundo.viajero_id)
    viajero.email = "luis@example.com"
    db.flush()

    aplicada = service.cancelar_por_fuerza_mayor(
        db, vuelo.id, motivo="Huelga", detalle="Paro de controladores.", ahora=AHORA
    )

    assert aplicada.tiquetes_afectados == 2
    correos = _correos(db)
    assert [correo.destinatario for correo in correos] == [
        cliente.email,
        "ana@example.com",
        "luis@example.com",
    ]
    assert all("fuerza mayor" in correo.asunto for correo in correos)
    assert "Motivo: Huelga." in correos[0].texto
    assert "Paro de controladores." in correos[0].texto
    # Las 48 horas se cuentan desde la cancelación, en hora de Colombia.
    assert "03/12/2026 05:00" in correos[0].texto
    assert f"/mis-viajes/compras/{compra.id}/decision" in correos[0].texto


def test_hu32_no_avisa_dos_veces_a_la_misma_direccion(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32: si el correo del viajero es el del comprador, recibe un solo aviso."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_dedupe")
    vuelo = crear_vuelo(db, salida=SALIDA)
    crear_compra(db, cliente.id, vuelo, email=cliente.email)

    service.cancelar_por_fuerza_mayor(db, vuelo.id, motivo="Huelga", detalle=None, ahora=AHORA)

    assert [correo.destinatario for correo in _correos(db)] == [cliente.email]


def test_hu32_sup04_anula_las_reservas_sin_pagar_y_libera_las_sillas(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · SUP-04: las reservas vigentes y las compras sin pagar se anulan, sus sillas se
    liberan y cada cliente recibe el aviso."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_reserva_anulada")
    otro = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_compra_pendiente")
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = crear_reserva(db, cliente.id, vuelo)
    compra_pendiente = crear_compra(
        db, otro.id, vuelo, estado="pendiente", estado_tiquete="bloqueado"
    )

    aplicada = service.cancelar_por_fuerza_mayor(
        db, vuelo.id, motivo="Huelga", detalle=None, ahora=AHORA
    )

    assert aplicada.reservas_anuladas == 2
    assert aplicada.tiquetes_afectados == 0
    assert reserva.estado == "cancelada"
    assert compra_pendiente.estado == "cancelada"
    assert [tiquete.estado for tiquete in tiquetes_de(db, reserva)] == ["cancelado"]
    assert [tiquete.estado for tiquete in tiquetes_de(db, compra_pendiente)] == ["cancelado"]
    assert service.sillas_ocupadas(db, vuelo.id) == set()
    assert {correo.destinatario for correo in _correos(db)} == {cliente.email, otro.email}


def test_hu32_cancelar_dos_veces_no_afecta_ni_avisa_dos_veces(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · SUP-04: repetir la cancelación no encuentra nada que mover ni vuelve a avisar."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_repetida")
    vuelo = crear_vuelo(db, salida=SALIDA)
    crear_compra(db, cliente.id, vuelo)

    service.cancelar_por_fuerza_mayor(db, vuelo.id, motivo="Huelga", detalle=None, ahora=AHORA)
    correos = len(_correos(db))
    repetida = service.cancelar_por_fuerza_mayor(
        db, vuelo.id, motivo="Huelga", detalle=None, ahora=AHORA
    )

    assert repetida.tiquetes_afectados == 0
    assert repetida.reservas_anuladas == 0
    assert len(_correos(db)) == correos


def test_rf20_la_tarea_reembolsa_lo_vencido_con_el_valor_pagado(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · RF-20 · RNF-18: la tarea reembolsa el precio congelado (con su promoción) al
    monedero, deja el tiquete reembolsado y la compra reembolsada, y avisa al comprador."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_tarea")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra_con_promocion(db, cliente.id, vuelo, porcentaje=20)
    precio = db.get_one(Tramo, tiquetes_de(db, compra)[0].tramo_id).precio
    _pendiente_de_decision(db, compra.id)

    reembolsados = service.reembolsar_sin_decision(db, AHORA)

    assert reembolsados == 1
    tiquete = tiquetes_de(db, compra)[0]
    assert tiquete.estado == "reembolsado"
    assert tiquete.cancelado_en == AHORA
    assert tiquete.valor_reembolsado == precio
    assert monedero_service.saldo_de(db, cliente.id) == precio
    assert [(movimiento.tipo, movimiento.valor) for movimiento in _movimientos(db, cliente.id)] == [
        ("reembolso", precio)
    ]
    assert compra.estado == "reembolsada"
    assert compra.cancelada_en == AHORA
    (correo,) = _correos(db)
    assert correo.destinatario == cliente.email
    assert f"{precio:,}".replace(",", ".") in correo.texto


def test_rf20_la_tarea_no_reembolsa_antes_del_plazo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · SUP-04: mientras el plazo siga abierto, la tarea no reembolsa nada."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_en_plazo")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo)
    _pendiente_de_decision(db, compra.id)
    for tiquete in tiquetes_de(db, compra):
        tiquete.decidir_hasta = AHORA + timedelta(seconds=1)
    db.flush()

    assert service.reembolsar_sin_decision(db, AHORA) == 0
    assert tiquetes_de(db, compra)[0].estado == "pendiente_decision"
    assert monedero_service.saldo_de(db, cliente.id) == 0
    assert _correos(db) == []


def test_rf20_correr_la_tarea_dos_veces_no_reembolsa_dos_veces(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · SUP-04: la tarea es idempotente: la segunda corrida no acredita otra vez."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_idempotente")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo)
    precio = db.get_one(Tramo, tiquetes_de(db, compra)[0].tramo_id).precio
    _pendiente_de_decision(db, compra.id)

    assert service.reembolsar_sin_decision(db, AHORA) == 1
    assert service.reembolsar_sin_decision(db, AHORA) == 0

    assert monedero_service.saldo_de(db, cliente.id) == precio
    assert len(_movimientos(db, cliente.id)) == 1
    assert len(_correos(db)) == 1


def test_rf20_un_movimiento_por_compra(db: Session, crear_usuario: Callable[..., Any]) -> None:
    """HU-32 · RF-48: dos tiquetes de la misma compra suman un solo movimiento, con el código de
    la compra como referencia."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_movimiento")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo, cantidad=2)
    precio = db.get_one(Tramo, tiquetes_de(db, compra)[0].tramo_id).precio
    _pendiente_de_decision(db, compra.id)

    assert service.reembolsar_sin_decision(db, AHORA) == 2

    movimientos = _movimientos(db, cliente.id)
    assert len(movimientos) == 1
    assert movimientos[0].valor == precio * 2
    assert movimientos[0].tipo == "reembolso"
    assert monedero_service.saldo_de(db, cliente.id) == precio * 2


def test_rf20_la_tarea_conserva_el_regreso_del_trayecto_completo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-20: si vence la decisión de la ida, se reembolsa solo la ida y el regreso se conserva."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_regreso")
    ida = crear_vuelo(db, salida=SALIDA)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=2))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")
    for tiquete in tiquetes_de(db, compra):
        if tiquete.vuelo_id == ida.id:
            tiquete.estado = "pendiente_decision"
            tiquete.decidir_hasta = AHORA
    db.flush()

    assert service.reembolsar_sin_decision(db, AHORA) == 1

    estados = {tiquete.vuelo_id: tiquete.estado for tiquete in tiquetes_de(db, compra)}
    assert estados == {ida.id: "reembolsado", regreso.id: "comprado"}
    assert compra.estado == "activa"
    assert service.tiquetes_activos_en_vuelo(db, cliente.id, regreso.id) == 1


def test_rf20_la_tarea_queda_registrada_en_el_planificador() -> None:
    """HU-32 · RNF-18: la tarea `reservas.reembolsar_sin_decision` corre cada minuto."""
    assert "reservas.reembolsar_sin_decision" in planificador.tareas
    assert planificador._tareas["reservas.reembolsar_sin_decision"].cada == timedelta(minutes=1)
