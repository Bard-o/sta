"""API de la decisión tras una fuerza mayor (HU-33, RF-20, RF-21, RF-48).

Los vuelos salen dentro de 30 días porque los endpoints usan la hora real. Las compras se hacen
por el flujo real y la cancelación se simula sobre el vuelo, como la deja HU-32.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.testing import CONTRASENA_TEST
from app.modules.monedero import service as monedero_service
from app.modules.reservas.models import Tiquete, Tramo, Transaccion
from app.modules.reservas.tests.apoyo import cliente_verificado, comprar, entrada
from app.modules.vuelos.models import Vuelo
from app.modules.vuelos.tests.fabricas import crear_vuelo

P = 280_000


def _login(client: TestClient, usuario: object) -> None:
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200


def _vuelo(db: Session, dias: int = 30, **cambios: Any) -> Vuelo:
    return crear_vuelo(db, salida=datetime.now(UTC) + timedelta(days=dias), **cambios)


def _comprar(db: Session, cliente: Any, vuelos: list[Vuelo]) -> Transaccion:
    return comprar(db, cliente.id, vuelos, ahora=datetime.now(UTC))


def _cancelar(db: Session, vuelo: Vuelo) -> None:
    """Deja el vuelo y sus tiquetes como una fuerza mayor recién aplicada (HU-32)."""
    ahora = datetime.now(UTC)
    vuelo.estado = "cancelado"
    vuelo.motivo_cancelacion = "huelga"
    vuelo.detalle_cancelacion = "Paro de controladores aéreos."
    vuelo.cancelado_en = ahora
    for tiquete in db.scalars(select(Tiquete).where(Tiquete.vuelo_id == vuelo.id)):
        if tiquete.estado == "comprado":
            tiquete.estado = "pendiente_decision"
            tiquete.decidir_hasta = ahora + timedelta(hours=48)
    db.flush()


def _tiquete(db: Session, compra: Transaccion, vuelo: Vuelo) -> Tiquete:
    return db.scalars(
        select(Tiquete)
        .join(Tramo, Tiquete.tramo_id == Tramo.id)
        .where(Tramo.transaccion_id == compra.id, Tiquete.vuelo_id == vuelo.id)
    ).one()


def _error(respuesta: Any, estado: int, codigo: str) -> dict[str, Any]:
    assert respuesta.status_code == estado, respuesta.text
    error = respuesta.json()["error"]
    assert error["codigo"] == codigo
    assert error["mensaje"]
    return error


def test_hu33_get_y_post_reembolso_por_la_api(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-20 · RF-21 · RF-48: el cliente consulta la decisión y reembolsa por la API;
    repetir la decisión responde `decision_tomada`."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_decision_reembolso")
    ida = _vuelo(db)
    alternativa = _vuelo(db, 31)
    compra = _comprar(db, cliente, [ida])
    _cancelar(db, ida)
    tiquete = _tiquete(db, compra, ida)
    saldo_antes = monedero_service.saldo_de(db, cliente.id)
    _login(client, cliente)

    consulta = client.get(f"/api/v1/compras/{compra.id}/decision")

    assert consulta.status_code == 200, consulta.text
    cuerpo = consulta.json()
    assert cuerpo["compra_id"] == compra.id
    assert cuerpo["codigo"] == compra.codigo
    (pendiente,) = cuerpo["tiquetes"]
    assert pendiente["tiquete_id"] == tiquete.id
    assert pendiente["vuelo"]["id"] == ida.id
    assert pendiente["fuerza_mayor"]["motivo"] == "huelga"
    assert pendiente["valor_pagado"] == P
    assert pendiente["decidir_hasta"]
    assert pendiente["regreso"] is None
    assert [alternativa_["vuelo"]["id"] for alternativa_ in pendiente["alternativas"]] == [
        alternativa.id
    ]

    respuesta = client.post(
        f"/api/v1/compras/{compra.id}/decision",
        json={"decisiones": [{"tiquete_id": tiquete.id, "opcion": "reembolso"}]},
    )

    assert respuesta.status_code == 200, respuesta.text
    salida = respuesta.json()
    assert salida["reembolsado"] == P
    assert salida["compra"]["id"] == compra.id
    assert salida["compra"]["estado"] == "reembolsada"
    assert monedero_service.saldo_de(db, cliente.id) == saldo_antes + P
    assert db.get_one(Tiquete, tiquete.id).estado == "reembolsado"

    repetida = client.post(
        f"/api/v1/compras/{compra.id}/decision",
        json={"decisiones": [{"tiquete_id": tiquete.id, "opcion": "reembolso"}]},
    )
    error = _error(repetida, 409, "decision_tomada")
    assert error["mensaje"] == "Ya decidiste sobre este tiquete."


def test_hu33_reubicacion_por_la_api(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-21 · RF-41: la API reubica, devuelve el viaje con el tramo alternativo al
    final y conserva el precio congelado."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_decision_reubicacion")
    ida = _vuelo(db)
    alternativa = _vuelo(db, 31)
    compra = _comprar(db, cliente, [ida])
    _cancelar(db, ida)
    tiquete = _tiquete(db, compra, ida)
    _login(client, cliente)

    respuesta = client.post(
        f"/api/v1/compras/{compra.id}/decision",
        json={
            "decisiones": [
                {
                    "tiquete_id": tiquete.id,
                    "opcion": "reubicacion",
                    "vuelo_id": alternativa.id,
                }
            ]
        },
    )

    assert respuesta.status_code == 200, respuesta.text
    salida = respuesta.json()
    assert salida["reembolsado"] == 0
    assert salida["compra"]["estado"] == "reubicada"
    assert salida["compra"]["tramos"][-1]["vuelo"]["id"] == alternativa.id
    assert salida["compra"]["tramos"][-1]["reemplaza_tramo"] == 0
    nuevos = [t for t in db.scalars(select(Tiquete).where(Tiquete.vuelo_id == alternativa.id))]
    assert len(nuevos) == 1
    assert nuevos[0].tiquete_original_id == tiquete.id
    assert db.get_one(Tiquete, tiquete.id).estado == "reubicado"


def test_hu33_api_404_y_422(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · IU-07: compra ajena o sin pagar 404; cuerpo incompleto o alternativa inválida
    422 con el formato único de error."""
    dueno = cliente_verificado(db, crear_usuario, nombre_usuario="api_decision_dueno")
    intruso = cliente_verificado(db, crear_usuario, nombre_usuario="api_decision_intruso")
    ida = _vuelo(db)
    _vuelo(db, 31)
    compra = _comprar(db, dueno, [ida])
    _cancelar(db, ida)
    tiquete = _tiquete(db, compra, ida)

    _login(client, intruso)
    ajeno = client.get(f"/api/v1/compras/{compra.id}/decision")
    _error(ajeno, 404, "no_encontrado")
    ajeno_post = client.post(
        f"/api/v1/compras/{compra.id}/decision",
        json={"decisiones": [{"tiquete_id": tiquete.id, "opcion": "reembolso"}]},
    )
    _error(ajeno_post, 404, "no_encontrado")

    client.post("/api/v1/auth/logout")
    _login(client, dueno)
    incompleto = client.post(f"/api/v1/compras/{compra.id}/decision", json={"decisiones": []})
    _error(incompleto, 422, "datos_invalidos")
    sin_vuelo = client.post(
        f"/api/v1/compras/{compra.id}/decision",
        json={"decisiones": [{"tiquete_id": tiquete.id, "opcion": "reubicacion"}]},
    )
    error = _error(sin_vuelo, 422, "datos_invalidos")
    assert error["campos"] == {"decisiones.0.vuelo_id": "Elige el vuelo de la reubicación."}
    antes = client.get(f"/api/v1/compras/{compra.id}/decision").json()
    assert antes["tiquetes"][0]["tiquete_id"] == tiquete.id

    wrong_route = _vuelo(db, 32, destino="MDE")
    invalida = client.post(
        f"/api/v1/compras/{compra.id}/decision",
        json={
            "decisiones": [
                {
                    "tiquete_id": tiquete.id,
                    "opcion": "reubicacion",
                    "vuelo_id": wrong_route.id,
                }
            ]
        },
    )
    error = _error(invalida, 422, "alternativa_invalida")
    assert error["campos"] == {
        "decisiones.0.vuelo_id": "Elige uno de los vuelos alternativos que te ofrecemos."
    }
    assert db.get_one(Tiquete, tiquete.id).estado == "pendiente_decision"


def test_hu33_get_de_una_compra_sin_pagar_es_404(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33: una compra que todavía no se pagó no tiene decisión pendiente."""
    from app.modules.reservas import service

    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_decision_sin_pagar")
    vuelo = _vuelo(db)
    compra = service.crear_compra(
        db,
        cliente.id,
        entrada([vuelo]),
        ahora=datetime.now(UTC),
    )
    _login(client, cliente)

    _error(client.get(f"/api/v1/compras/{compra.id}/decision"), 404, "no_encontrado")
