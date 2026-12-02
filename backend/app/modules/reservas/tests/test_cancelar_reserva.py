"""Cancelar una reserva vigente (HU-35, RF-44, RF-18, SUP-08).

Cancelar una reserva tiene el mismo efecto que dejarla vencer: libera las sillas y los
documentos, no mueve el monedero y deja el vuelo editable si no tiene otras ventas.
Los vuelos de los tests de API salen dentro de 30 días porque los endpoints usan la hora real.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.testing import CONTRASENA_TEST
from app.modules.monedero import service as monedero_service
from app.modules.monedero.models import Movimiento
from app.modules.monedero.tests.fabricas import crear_movimiento
from app.modules.reservas import service
from app.modules.reservas.models import Tiquete, Transaccion
from app.modules.reservas.tests import fabricas
from app.modules.reservas.tests.apoyo import (
    AHORA,
    SALIDA,
    cliente_con_perfil,
    cliente_verificado,
    entrada,
    tiquetes_de,
    viajero,
)
from app.modules.vuelos import service as vuelos_service
from app.modules.vuelos.tests.fabricas import crear_vuelo

P = 280_000


def _dos_viajeros() -> list[dict[str, Any]]:
    return [
        viajero("1020305001", nombres="Uno", email="uno@example.com"),
        viajero("1020305002", nombres="Dos", email="dos@example.com"),
    ]


def _movimientos(db: Session, cliente_id: int) -> int:
    return len(list(db.scalars(select(Movimiento).where(Movimiento.cliente_id == cliente_id))))


def test_hu35_rf44_la_reserva_queda_cancelada_y_libera_las_sillas(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-35 · RF-44 · SUP-08: la reserva pasa a `cancelada`, sus tiquetes a `cancelado` con

    `cancelado_en`, y las sillas y los documentos quedan libres para la búsqueda y otros clientes.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cancela_reserva")
    otro = cliente_verificado(db, crear_usuario, nombre_usuario="cancela_reserva_otro")
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = service.crear_reserva(db, cliente.id, entrada([vuelo], _dos_viajeros()), ahora=AHORA)
    assert service.ocupacion_de_vuelos(db, [vuelo.id])[vuelo.id].reservadas_economica == 2
    detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo.id, ahora=AHORA)
    assert detalle.economica.disponibles == vuelo.capacidad_economica - 2
    momento = AHORA + timedelta(hours=1)

    cancelada = service.cancelar_reserva(db, cliente.id, reserva.id, ahora=momento)

    assert cancelada.id == reserva.id
    assert reserva.estado == "cancelada"
    assert reserva.cancelada_en == momento
    tiquetes = tiquetes_de(db, reserva)
    assert [t.estado for t in tiquetes] == ["cancelado", "cancelado"]
    assert [t.cancelado_en for t in tiquetes] == [momento, momento]
    ocupacion = service.ocupacion_de_vuelos(db, [vuelo.id])[vuelo.id]
    assert ocupacion.reservadas_economica == 0
    assert ocupacion.reservas_activas == 0
    detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo.id, ahora=AHORA)
    assert detalle.economica.disponibles == vuelo.capacidad_economica
    # El documento quedó libre: otro cliente puede reservar con el mismo en el mismo vuelo.
    nueva = service.crear_reserva(db, otro.id, entrada([vuelo], _dos_viajeros()), ahora=AHORA)
    assert nueva.estado == "vigente"


def test_hu35_el_saldo_del_monedero_no_cambia(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-35 · RF-44: cancelar una reserva no cobra ni reembolsa: el saldo y los movimientos

    siguen igual.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cancela_sin_saldo")
    crear_movimiento(db, cliente.id, valor=500_000, saldo_resultante=500_000)
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = service.crear_reserva(db, cliente.id, entrada([vuelo]), ahora=AHORA)

    service.cancelar_reserva(db, cliente.id, reserva.id, ahora=AHORA)

    assert monedero_service.saldo_de(db, cliente.id) == 500_000
    assert _movimientos(db, cliente.id) == 1


@pytest.mark.parametrize("caso", ["vencida", "vencida_sin_procesar", "pagada", "cancelada"])
def test_hu35_no_se_cancela_una_reserva_que_no_esta_vigente(
    db: Session, crear_usuario: Callable[..., Any], caso: str
) -> None:
    """HU-35: una reserva vencida (también la que la tarea no procesó), pagada o ya cancelada

    responde `reserva_no_vigente`.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario=f"no_vigente_{caso}")
    crear_movimiento(db, cliente.id, valor=1_000_000, saldo_resultante=1_000_000)
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = service.crear_reserva(db, cliente.id, entrada([vuelo]), ahora=AHORA)
    despues = AHORA + timedelta(hours=25)
    momento = AHORA
    if caso == "vencida":
        assert service.vencer_reservas(db, despues) == 1
        momento = despues
    elif caso == "vencida_sin_procesar":
        momento = despues
    elif caso == "pagada":
        service.pagar_reserva(db, cliente.id, reserva.id, ahora=AHORA)
    else:
        service.cancelar_reserva(db, cliente.id, reserva.id, ahora=AHORA)

    with pytest.raises(service.ReservaNoVigente):
        service.cancelar_reserva(db, cliente.id, reserva.id, ahora=momento)

    if caso == "vencida_sin_procesar":
        db.refresh(reserva)
        assert reserva.estado == "vigente"
        assert reserva.cancelada_en is None


def test_hu35_rf18_el_vuelo_vuelve_a_ser_editable(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-35 · RF-18 · HU-15: con una sola reserva el vuelo no se edita; al cancelarla vuelve

    a ser editable sin tocar el módulo de vuelos.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cancela_edita")
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = service.crear_reserva(db, cliente.id, entrada([vuelo]), ahora=AHORA)
    antes = vuelos_service.obtener_vuelo_gestion(db, vuelo.id, ahora=AHORA)
    assert antes.editable is False

    service.cancelar_reserva(db, cliente.id, reserva.id, ahora=AHORA)

    despues = vuelos_service.obtener_vuelo_gestion(db, vuelo.id, ahora=AHORA)
    assert despues.editable is True
    assert despues.motivo_no_editable is None


@pytest.mark.parametrize("otra", ["reserva", "compra"])
def test_hu35_rf18_sigue_sin_editarse_con_otra_reserva_o_una_compra(
    db: Session, crear_usuario: Callable[..., Any], otra: str
) -> None:
    """RF-18 · HU-35: si el vuelo tiene otra reserva vigente o una compra, cancelar una reserva

    no lo deja editable.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario=f"cancela_con_{otra}")
    otro = cliente_verificado(db, crear_usuario, nombre_usuario=f"cancela_con_{otra}_otro")
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = service.crear_reserva(db, cliente.id, entrada([vuelo]), ahora=AHORA)
    if otra == "reserva":
        service.crear_reserva(db, otro.id, entrada([vuelo], [viajero("1020309999")]), ahora=AHORA)
    else:
        fabricas.crear_compra(db, otro.id, vuelo)

    service.cancelar_reserva(db, cliente.id, reserva.id, ahora=AHORA)

    assert vuelos_service.obtener_vuelo_gestion(db, vuelo.id, ahora=AHORA).editable is False


def test_hu35_la_reserva_de_otro_cliente_o_una_compra_no_existen(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-35: la reserva de otro cliente, el id de una compra y un id inexistente responden

    `no_encontrado`; la reserva ajena no cambia.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cancela_ajena")
    otro = cliente_verificado(db, crear_usuario, nombre_usuario="cancela_ajena_otro")
    vuelo = crear_vuelo(db, salida=SALIDA)
    ajena = service.crear_reserva(db, otro.id, entrada([vuelo]), ahora=AHORA)
    compra = fabricas.crear_compra(db, cliente.id, vuelo)

    for id_ in (ajena.id, compra.id, 999_999):
        with pytest.raises(service.ReservaNoEncontrada):
            service.cancelar_reserva(db, cliente.id, id_, ahora=AHORA)

    assert ajena.estado == "vigente"


def test_hu35_reserva_pagada_en_parte_cancela_solo_los_sin_pagar(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-35 · HU-27: en una reserva pagada en parte, cancelar solo libera al viajero sin pagar;

    la compra, su tiquete y su silla siguen igual y el saldo no cambia.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cancela_en_parte")
    crear_movimiento(db, cliente.id, valor=1_000_000, saldo_resultante=1_000_000)
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = service.crear_reserva(db, cliente.id, entrada([vuelo], _dos_viajeros()), ahora=AHORA)
    primero, segundo = (v.id for v in service.viaje_de(db, reserva).viajeros)
    _, compra = service.pagar_reserva(db, cliente.id, reserva.id, [primero], ahora=AHORA)
    saldo = monedero_service.saldo_de(db, cliente.id)
    momento = AHORA + timedelta(hours=2)

    service.cancelar_reserva(db, cliente.id, reserva.id, ahora=momento)

    assert reserva.estado == "cancelada"
    assert reserva.cancelada_en == momento
    por_viajero = {
        t.viajero_id: t for t in db.scalars(select(Tiquete).where(Tiquete.vuelo_id == vuelo.id))
    }
    assert por_viajero[segundo].estado == "cancelado"
    assert por_viajero[primero].estado == "comprado"
    assert compra.estado == "activa"
    assert compra.cancelada_en is None
    assert service.ocupacion_de_vuelos(db, [vuelo.id])[vuelo.id].vendidas_economica == 1
    assert monedero_service.saldo_de(db, cliente.id) == saldo


def test_hu35_no_exige_el_correo_verificado(db: Session, crear_usuario: Callable[..., Any]) -> None:
    """HU-35 (convención del contrato): quien reservó y luego quedó con el correo sin verificar

    puede cancelar su reserva.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cancela_sin_correo")
    vuelo = crear_vuelo(db, salida=SALIDA)
    reserva = service.crear_reserva(db, cliente.id, entrada([vuelo]), ahora=AHORA)
    cliente.email_verificado = False
    db.flush()

    service.cancelar_reserva(db, cliente.id, reserva.id, ahora=AHORA)

    assert reserva.estado == "cancelada"


def _login(client: TestClient, usuario: object) -> None:
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200


def test_hu35_api_cancelar_reserva_responde_el_viaje_cancelado(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-35: POST /reservas/{id}/cancelar responde 200 con la reserva `cancelada`, su

    `cancelada_en` y sus tiquetes `cancelado` con `cancelado_en`.
    """
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="api_cancela_reserva")
    vuelo = crear_vuelo(db, salida=datetime.now(UTC) + timedelta(days=30))
    _login(client, cliente)
    reserva = client.post("/api/v1/reservas", json=entrada([vuelo]).model_dump(mode="json"))
    assert reserva.status_code == 201

    respuesta = client.post(f"/api/v1/reservas/{reserva.json()['id']}/cancelar")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["estado"] == "cancelada"
    assert cuerpo["cancelada_en"] is not None
    tiquete = cuerpo["viajeros"][0]["tiquetes"][0]
    assert tiquete["estado"] == "cancelado"
    assert tiquete["cancelado_en"] is not None


def test_hu35_api_errores_en_el_formato_unico(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-35: cancelar dos veces responde 409 `reserva_no_vigente` con el mensaje del contrato;

    la reserva de otro cliente, 404 `no_encontrado`.
    """
    cliente = cliente_con_perfil(db, crear_usuario, nombre_usuario="api_cancela_errores")
    otro = cliente_con_perfil(db, crear_usuario, nombre_usuario="api_cancela_errores_otro")
    vuelo = crear_vuelo(db, salida=datetime.now(UTC) + timedelta(days=30))
    ajena = service.crear_reserva(db, otro.id, entrada([vuelo]))
    _login(client, cliente)
    reserva = client.post(
        "/api/v1/reservas", json=entrada([vuelo], [viajero("1020307777")]).model_dump(mode="json")
    )
    assert reserva.status_code == 201
    ruta = f"/api/v1/reservas/{reserva.json()['id']}/cancelar"
    assert client.post(ruta).status_code == 200

    repetida = client.post(ruta)
    de_otro = client.post(f"/api/v1/reservas/{ajena.id}/cancelar")

    assert repetida.status_code == 409
    assert repetida.json()["error"]["codigo"] == "reserva_no_vigente"
    assert repetida.json()["error"]["mensaje"] == (
        "La reserva ya no está vigente: venció, se canceló o ya está pagada."
    )
    assert de_otro.status_code == 404
    assert de_otro.json()["error"]["codigo"] == "no_encontrado"
    assert db.get(Transaccion, ajena.id).estado == "vigente"
