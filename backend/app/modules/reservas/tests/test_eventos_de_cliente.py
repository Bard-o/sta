"""Eventos de reservas, compras y cancelaciones para la recomendación (RF-60 a RF-62)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.modules.reservas import service
from app.modules.reservas.tests.apoyo import cliente_con_perfil
from app.modules.reservas.tests.fabricas import (
    crear_compra,
    crear_compra_con_promocion,
    crear_reserva,
    crear_trayecto_completo,
)
from app.modules.vuelos.tests.fabricas import crear_vuelo

SALIDA = datetime(2099, 1, 15, 10, 0, tzinfo=UTC)
_MOMENTO = datetime(2098, 12, 1, 9, 0, tzinfo=UTC)


def test_rf60_reserva_genera_evento_con_sus_atributos(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60: una reserva genera un evento del cliente con ruta, vuelo, clase y antelación."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_reserva")
    vuelo = crear_vuelo(db, origen="PEI", destino="MIA", tipo="internacional", salida=SALIDA)
    reserva = crear_reserva(db, cliente.id, vuelo, cantidad=2)
    reserva.creado_en = _MOMENTO
    db.flush()

    eventos = service.eventos_de_cliente(db, cliente.id)

    assert len(eventos) == 1
    evento = eventos[0]
    assert evento.tipo == "reserva"
    assert evento.fecha == _MOMENTO
    assert evento.vuelo_id == vuelo.id
    assert evento.vuelo_codigo == vuelo.codigo
    assert evento.origen == "PEI"
    assert evento.destino == "MIA"
    assert evento.origen_zona_horaria == "America/Bogota"
    assert evento.tipo_vuelo == "internacional"
    assert evento.salida == SALIDA
    assert evento.clase == "economica"
    assert evento.cantidad_tiquetes == 2
    assert evento.precio == vuelo.precio_economica
    assert evento.con_promocion is False
    assert evento.antelacion == SALIDA - _MOMENTO


def test_rf60_compra_de_trayecto_completo_genera_un_evento_por_vuelo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60: una compra de ida y regreso genera un evento por cada vuelo del trayecto."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_trayecto")
    ida = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=4))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, cantidad=2)
    compra.pagada_en = _MOMENTO
    db.flush()

    eventos = service.eventos_de_cliente(db, cliente.id)

    assert len(eventos) == 2
    assert {evento.vuelo_id for evento in eventos} == {ida.id, regreso.id}
    assert {evento.cantidad_tiquetes for evento in eventos} == {2}
    assert {evento.tipo for evento in eventos} == {"compra"}
    assert {evento.fecha for evento in eventos} == {_MOMENTO}


def test_rf60_cancelacion_genera_un_evento_aparte_con_su_fecha(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60, HU-35: cancelar una reserva deja el evento de reserva y uno de cancelación."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_cancelacion")
    vuelo = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    momento = _MOMENTO
    reserva = crear_reserva(
        db,
        cliente.id,
        vuelo,
        cantidad=2,
        vence_en=momento + timedelta(hours=24),
    )
    reserva.creado_en = momento - timedelta(days=5)
    db.flush()
    service.cancelar_reserva(db, cliente.id, reserva.id, ahora=momento)

    eventos = service.eventos_de_cliente(db, cliente.id)

    assert [evento.tipo for evento in eventos] == ["reserva", "cancelacion"]
    assert [evento.cantidad_tiquetes for evento in eventos] == [2, 2]
    assert eventos[1].fecha == momento
    assert eventos[1].vuelo_id == vuelo.id


def test_rf61_compra_con_promocion_usa_el_precio_pagado(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-61: el evento conserva el precio con descuento y marca el uso de la promoción."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_promocion")
    vuelo = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    compra = crear_compra_con_promocion(db, cliente.id, vuelo, porcentaje=20)
    compra.pagada_en = _MOMENTO
    db.flush()

    eventos = service.eventos_de_cliente(db, cliente.id)

    assert len(eventos) == 1
    evento = eventos[0]
    assert evento.tipo == "compra"
    assert evento.precio == vuelo.precio_economica * 80 // 100
    assert evento.con_promocion is True


def test_compra_sin_pagar_no_genera_evento(db: Session, crear_usuario: Callable[..., Any]) -> None:
    """RF-60: una compra abandonada antes del pago no es un evento de comportamiento."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_sin_pagar")
    vuelo = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    crear_compra(
        db,
        cliente.id,
        vuelo,
        estado="pendiente",
        estado_tiquete="bloqueado",
    )

    assert service.eventos_de_cliente(db, cliente.id) == []
    assert service.vuelos_de_cliente(db, cliente.id) == set()


def test_vuelos_de_cliente_incluye_reservas_vigentes_y_compras_activas(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-62: la recomendación excluye los vuelos con reserva vigente o compra activa."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="vuelos_incluidos")

    reserva = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    compra = crear_vuelo(db, origen="BOG", destino="MDE", salida=SALIDA)
    reubicada = crear_vuelo(db, origen="MDE", destino="CLO", salida=SALIDA)

    crear_reserva(db, cliente.id, reserva)
    crear_compra(db, cliente.id, compra, estado="activa")
    crear_compra(db, cliente.id, reubicada, estado="reubicada")

    assert service.vuelos_de_cliente(db, cliente.id) == {
        reserva.id,
        compra.id,
        reubicada.id,
    }


def test_rf62_vuelos_de_cliente_incluye_compra_pendiente_con_bloqueo_vigente(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-62: mientras el bloqueo de pago está vigente, el vuelo no se recomienda."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="vuelos_pendiente_vigente")
    vuelo = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    crear_compra(
        db,
        cliente.id,
        vuelo,
        estado="pendiente",
        estado_tiquete="bloqueado",
        bloqueo_hasta=datetime.now(UTC) + timedelta(minutes=10),
    )

    assert service.vuelos_de_cliente(db, cliente.id) == {vuelo.id}


def test_rf62_vuelos_de_cliente_excluye_compra_pendiente_con_bloqueo_vencido(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-62: un bloqueo vencido no cuenta aunque la tarea no haya liberado las sillas."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="vuelos_pendiente_vencido")
    vuelo = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    crear_compra(
        db,
        cliente.id,
        vuelo,
        estado="pendiente",
        estado_tiquete="bloqueado",
        bloqueo_hasta=datetime.now(UTC) - timedelta(seconds=1),
    )

    assert service.vuelos_de_cliente(db, cliente.id) == set()


def test_vuelos_de_cliente_excluye_canceladas_vencidas_y_reembolsadas(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-62: las reservas y compras terminadas no excluyen vuelos de la recomendación."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="vuelos_excluidos")

    vencida = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    cancelada_reserva = crear_vuelo(db, origen="BOG", destino="MDE", salida=SALIDA)
    reembolsada = crear_vuelo(db, origen="MDE", destino="CLO", salida=SALIDA)
    cancelada_compra = crear_vuelo(db, origen="CLO", destino="PEI", salida=SALIDA)

    crear_reserva(db, cliente.id, vencida, estado="vencida", estado_tiquete="vencido")
    crear_reserva(
        db,
        cliente.id,
        cancelada_reserva,
        estado="cancelada",
        estado_tiquete="cancelado",
    )
    crear_compra(db, cliente.id, reembolsada, estado="reembolsada", estado_tiquete="reembolsado")
    crear_compra(db, cliente.id, cancelada_compra, estado="cancelada", estado_tiquete="cancelado")

    assert service.vuelos_de_cliente(db, cliente.id) == set()


def test_eventos_y_vuelos_de_cliente_no_mezclan_clientes(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60, RF-62: los eventos y los vuelos de otro cliente nunca aparecen."""
    titular = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_titular")
    otro = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_otro")

    vuelo_titular = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    vuelo_otro = crear_vuelo(db, origen="BOG", destino="MDE", salida=SALIDA)
    crear_reserva(db, titular.id, vuelo_titular)
    compra_otro = crear_compra(db, otro.id, vuelo_otro, estado="activa")
    compra_otro.pagada_en = _MOMENTO
    db.flush()

    eventos = service.eventos_de_cliente(db, titular.id)

    assert [evento.vuelo_id for evento in eventos] == [vuelo_titular.id]
    assert service.vuelos_de_cliente(db, titular.id) == {vuelo_titular.id}
    assert service.vuelos_de_cliente(db, otro.id) == {vuelo_otro.id}


def test_desde_filtra_por_la_fecha_del_evento(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60: el corte `desde` deja fuera los eventos anteriores."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_desde")
    viejo = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)
    reciente = crear_vuelo(db, origen="BOG", destino="MDE", salida=SALIDA)

    reserva_vieja = crear_reserva(db, cliente.id, viejo)
    reserva_vieja.creado_en = _MOMENTO - timedelta(days=10)
    reserva_reciente = crear_reserva(db, cliente.id, reciente)
    reserva_reciente.creado_en = _MOMENTO
    db.flush()

    eventos = service.eventos_de_cliente(
        db, cliente.id, desde=(_MOMENTO - timedelta(days=1)).date()
    )

    assert [evento.vuelo_id for evento in eventos] == [reciente.id]


def test_eventos_de_cliente_ordenados_por_fecha(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60: los eventos salen en orden cronológico y determinista."""
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="eventos_orden")
    posterior = crear_vuelo(db, origen="BOG", destino="MDE", salida=SALIDA)
    anterior = crear_vuelo(db, origen="PEI", destino="BOG", salida=SALIDA)

    reserva_posterior = crear_reserva(db, cliente.id, posterior)
    reserva_posterior.creado_en = _MOMENTO
    reserva_anterior = crear_reserva(db, cliente.id, anterior)
    reserva_anterior.creado_en = _MOMENTO - timedelta(days=1)
    db.flush()

    eventos = service.eventos_de_cliente(db, cliente.id)

    assert [evento.vuelo_id for evento in eventos] == [anterior.id, posterior.id]
