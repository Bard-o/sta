"""Funciones públicas del check-in (HU-37 a HU-40, RF-49 a RF-54).

Las consultas solo ven tiquetes pagados de vuelos programados y el cambio de silla respeta la
clase, libera la anterior y deja que el índice único resuelva la carrera por una silla.
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.modules.reservas import service
from app.modules.reservas.models import Viajero
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import crear_compra, crear_transaccion
from app.modules.vuelos.tests.fabricas import crear_vuelo


def test_tiquetes_por_codigo_y_documento_solo_pagados_de_vuelos_programados(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-49: las consultas del check-in solo ven tiquetes comprados de vuelos
    programados; los demás estados y los vuelos cancelados o realizados quedan fuera."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_filtro")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo, cantidad=5, codigo="AB23CD")
    tiquetes = tiquetes_de(db, compra)
    estados = ("comprado", "reservado", "cancelado", "vencido", "pendiente_decision")
    for tiquete, estado in zip(tiquetes, estados, strict=True):
        tiquete.estado = estado
    db.flush()

    por_codigo = service.tiquetes_por_codigo(db, "ab23cd")
    assert [tiquete.id for tiquete in por_codigo] == [tiquetes[0].id]
    assert por_codigo[0].codigo == "AB23CD"
    assert por_codigo[0].numero_silla == tiquetes[0].numero_silla
    assert por_codigo[0].silla

    viajero = db.get(Viajero, tiquetes[0].viajero_id)
    assert viajero is not None
    por_documento = service.tiquetes_por_documento(
        db, viajero.tipo_documento, viajero.numero_documento
    )
    assert [tiquete.id for tiquete in por_documento] == [tiquetes[0].id]

    assert [tiquete.id for tiquete in service.tiquetes_de_compra(db, compra.id)] == [tiquetes[0].id]
    assert service.obtener_tiquete(db, tiquetes[0].id).id == tiquetes[0].id
    with pytest.raises(service.TiqueteNoEncontrado):
        service.obtener_tiquete(db, tiquetes[1].id)

    vuelo_cancelado = crear_vuelo(db, salida=SALIDA + timedelta(days=1), estado="cancelado")
    crear_compra(db, cliente.id, vuelo_cancelado, cantidad=1, codigo="EF45GH")
    assert service.tiquetes_por_codigo(db, "EF45GH") == []

    vuelo_realizado = crear_vuelo(db, salida=SALIDA + timedelta(days=2), estado="realizado")
    crear_compra(db, cliente.id, vuelo_realizado, cantidad=1, codigo="IJ67KL")
    assert service.tiquetes_por_codigo(db, "IJ67KL") == []


def test_sillas_ocupadas_solo_estados_activos(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39 · RF-54: el mapa de sillas ocupa bloqueos, reservas y ventas; los estados
    terminales ya liberaron su silla."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_mapa")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo, cantidad=8)
    tiquetes = tiquetes_de(db, compra)
    estados = (
        "bloqueado",
        "reservado",
        "comprado",
        "pendiente_decision",
        "cancelado",
        "vencido",
        "reembolsado",
        "reubicado",
    )
    for tiquete, estado in zip(tiquetes, estados, strict=True):
        tiquete.estado = estado
    db.flush()

    assert service.sillas_ocupadas(db, vuelo.id) == {
        tiquetes[0].numero_silla,
        tiquetes[1].numero_silla,
        tiquetes[2].numero_silla,
    }


def test_cambiar_silla_mueve_y_libera_la_anterior(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-53 · HU-39: cambiar la silla libera la anterior de inmediato y confirmar la misma
    silla no hace nada."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_cambia")
    vuelo = crear_vuelo(db, salida=SALIDA)
    tiquete_a = tiquetes_de(db, crear_compra(db, cliente.id, vuelo, cantidad=1))[0]
    tiquete_b = tiquetes_de(db, crear_compra(db, cliente.id, vuelo, cantidad=1))[0]
    silla_vieja = tiquete_a.numero_silla
    silla_nueva = 100

    resultado = service.cambiar_silla(db, tiquete_a.id, silla_nueva, ahora=AHORA)

    assert resultado.numero_silla == silla_nueva
    assert tiquete_a.numero_silla == silla_nueva
    assert silla_nueva in service.sillas_ocupadas(db, vuelo.id)
    assert silla_vieja not in service.sillas_ocupadas(db, vuelo.id)

    # La silla anterior quedó libre y otro tiquete puede tomarla.
    service.cambiar_silla(db, tiquete_b.id, silla_vieja, ahora=AHORA)
    assert tiquete_b.numero_silla == silla_vieja

    # Confirmar la silla asignada no consume el cambio ni falla.
    assert service.cambiar_silla(db, tiquete_b.id, silla_vieja, ahora=AHORA).numero_silla == (
        silla_vieja
    )


def test_cambiar_silla_ocupada_no_cambia_nada(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-42 · RF-53: si la silla ya está ocupada, el cambio falla con `silla_ocupada` y el
    tiquete conserva la suya."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_ocupada")
    vuelo = crear_vuelo(db, salida=SALIDA)
    tiquete_a = tiquetes_de(db, crear_compra(db, cliente.id, vuelo, cantidad=1))[0]
    tiquete_b = tiquetes_de(db, crear_compra(db, cliente.id, vuelo, cantidad=1))[0]
    silla_original = tiquete_a.numero_silla

    with pytest.raises(service.SillaOcupada) as error:
        service.cambiar_silla(db, tiquete_a.id, tiquete_b.numero_silla, ahora=AHORA)

    assert error.value.codigo == "silla_ocupada"
    assert tiquete_a.numero_silla == silla_original
    assert tiquete_b.numero_silla != silla_original


def test_cambiar_silla_valida_la_clase(db: Session, crear_usuario: Callable[..., Any]) -> None:
    """RF-53: una silla de primera no se puede asignar a un tiquete de económica."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_clase")
    vuelo = crear_vuelo(db, salida=SALIDA)
    tiquete = tiquetes_de(db, crear_compra(db, cliente.id, vuelo, cantidad=1))[0]

    with pytest.raises(service.SillaDeOtraClase) as error:
        service.cambiar_silla(db, tiquete.id, 1, ahora=AHORA)

    assert error.value.codigo == "silla_de_otra_clase"


def test_cambiar_silla_rechaza_tiquetes_no_pagados_o_vuelos_no_programados(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-53: solo se cambia la silla de un tiquete pagado de un vuelo programado."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_no_pagado")
    vuelo = crear_vuelo(db, salida=SALIDA)
    reservado = tiquetes_de(
        db, crear_compra(db, cliente.id, vuelo, cantidad=1, estado_tiquete="reservado")
    )[0]

    with pytest.raises(service.TiqueteNoEncontrado):
        service.cambiar_silla(db, reservado.id, 100, ahora=AHORA)

    cancelado = crear_vuelo(db, salida=SALIDA + timedelta(days=1), estado="cancelado")
    tiquete_cancelado = tiquetes_de(db, crear_compra(db, cliente.id, cancelado, cantidad=1))[0]

    with pytest.raises(service.TiqueteNoEncontrado):
        service.cambiar_silla(db, tiquete_cancelado.id, 100, ahora=AHORA)


def test_tiquete_de_viaje_trae_el_cliente_que_compro(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38 · HU-39 · HU-40: cada consulta del check-in y el cambio de silla devuelven el
    cliente de la compra, aunque el mismo viajero viaje en compras de clientes distintos."""
    cliente_a = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_dueno_a")
    cliente_b = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_dueno_b")
    vuelo_a = crear_vuelo(db, salida=SALIDA)
    vuelo_b = crear_vuelo(db, salida=SALIDA + timedelta(days=1))
    # El mismo documento de viajero en dos compras de clientes distintos (vuelos distintos).
    compra_a = crear_compra(db, cliente_a.id, vuelo_a, codigo="QR23ST", numero_documento="5550001")
    compra_b = crear_compra(db, cliente_b.id, vuelo_b, codigo="UV45WX", numero_documento="5550001")
    tiquete_a = tiquetes_de(db, compra_a)[0]
    tiquete_b = tiquetes_de(db, compra_b)[0]

    assert [t.cliente_id for t in service.tiquetes_por_codigo(db, "qr23st")] == [cliente_a.id]
    assert [t.cliente_id for t in service.tiquetes_por_codigo(db, "UV45WX")] == [cliente_b.id]

    por_documento = service.tiquetes_por_documento(db, "CC", "5550001")
    assert {t.id: t.cliente_id for t in por_documento} == {
        tiquete_a.id: cliente_a.id,
        tiquete_b.id: cliente_b.id,
    }

    assert [t.cliente_id for t in service.tiquetes_de_compra(db, compra_a.id)] == [cliente_a.id]
    assert [t.cliente_id for t in service.tiquetes_de_compra(db, compra_b.id)] == [cliente_b.id]

    assert service.obtener_tiquete(db, tiquete_a.id).cliente_id == cliente_a.id
    assert service.obtener_tiquete(db, tiquete_b.id).cliente_id == cliente_b.id

    cambiado = service.cambiar_silla(db, tiquete_b.id, 100, ahora=AHORA)
    assert cambiado.numero_silla == 100
    assert cambiado.cliente_id == cliente_b.id


def test_codigo_de_reserva_pagada_trae_el_cliente_de_la_compra(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-27 · HU-37: el código de una reserva pagada devuelve los tiquetes de su compra, con el
    cliente y la transacción de esa compra."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_dueno_reserva")
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = crear_transaccion(db, cliente.id, tipo="reserva", estado="pagada", codigo="YZ67AB")
    compra = crear_compra(db, cliente.id, vuelo)
    # La compra de una reserva repite su código (HU-27); el índice único la excluye por
    # `reserva_id`, así que ambos campos se asignan en el mismo flush.
    compra.codigo = reserva.codigo
    compra.reserva_id = reserva.id
    db.flush()

    tiquetes = service.tiquetes_por_codigo(db, "yz67ab")

    assert [t.transaccion_id for t in tiquetes] == [compra.id]
    assert [t.cliente_id for t in tiquetes] == [cliente.id]
