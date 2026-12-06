"""API del detalle de una reserva (HU-36, RF-45)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.testing import CONTRASENA_TEST
from app.modules.reservas.tests.apoyo import cliente_verificado
from app.modules.reservas.tests.fabricas import crear_compra, crear_reserva
from app.modules.vuelos.tests.fabricas import crear_vuelo


def _login(client: TestClient, usuario: object) -> None:
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200


def _vuelo(db: Session, **cambios: Any) -> Any:
    return crear_vuelo(db, salida=datetime.now(UTC) + timedelta(days=30), **cambios)


def test_hu36_el_detalle_de_la_reserva_trae_el_historico_y_las_acciones(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: `GET /reservas/{id}` devuelve el detalle completo con `acciones`,
    `cancelada_en` y `total_reembolsado`; las reservas ajenas dan 404 en el formato único."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_historico_reserva")
    otro = cliente_verificado(db, crear_usuario, nombre_usuario="api_historico_otro")
    vuelo = _vuelo(db)
    reserva = crear_reserva(db, cliente.id, vuelo, vence_en=datetime.now(UTC) + timedelta(days=1))
    ajena = crear_reserva(db, otro.id, vuelo)
    _login(client, cliente)

    respuesta = client.get(f"/api/v1/reservas/{reserva.id}")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["id"] == reserva.id
    assert cuerpo["tipo"] == "reserva"
    assert cuerpo["estado"] == "vigente"
    assert cuerpo["cancelada_en"] is None
    assert cuerpo["total_reembolsado"] == 0
    assert cuerpo["acciones"]["pagar"] is True
    assert cuerpo["acciones"]["cancelar"] is True
    assert datetime.fromisoformat(cuerpo["acciones"]["cancelar_hasta"]) == reserva.vence_en
    assert cuerpo["tramos"][0]["orden"] == 0
    assert cuerpo["tramos"][0]["vuelo"]["id"] == vuelo.id
    assert len(cuerpo["viajeros"][0]["tiquetes"]) == 1

    for reserva_id in (ajena.id, 999_999):
        error = client.get(f"/api/v1/reservas/{reserva_id}")
        assert error.status_code == 404, error.text
        assert error.json()["error"]["codigo"] == "no_encontrado"


def test_hu38_el_detalle_de_la_compra_trae_el_cierre_del_checkin(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: `GET /compras/{id}` con el check-in cerrado trae `acciones.checkin_cierra_en` y no
    la apertura."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_historico_cierre")
    vuelo = crear_vuelo(db, salida=datetime.now(UTC) + timedelta(minutes=30))
    compra = crear_compra(db, cliente.id, vuelo, estado="activa", pagada_en=datetime.now(UTC))
    _login(client, cliente)

    respuesta = client.get(f"/api/v1/compras/{compra.id}")

    assert respuesta.status_code == 200, respuesta.text
    acciones = respuesta.json()["acciones"]
    assert acciones["checkin"] is False
    assert acciones["checkin_abre_en"] is None
    assert datetime.fromisoformat(acciones["checkin_cierra_en"]) == vuelo.salida - timedelta(
        hours=1
    )
