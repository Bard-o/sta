"""Check-in desde la cuenta del cliente (HU-38, RF-49 a RF-52)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import CorreoEnCola
from app.modules.checkin.models import Checkin
from app.modules.checkin.tests.apoyo import compra_de, consultar, entrar
from app.modules.reservas.models import Viajero
from app.modules.reservas.tests.apoyo import tiquetes_de
from app.modules.reservas.tests.fabricas import crear_compra
from app.modules.vuelos import service as vuelos_service
from app.modules.vuelos.tests.fabricas import crear_vuelo


def test_hu37_la_consulta_solo_trae_tiquetes_pagados_de_vuelos_programados(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-49: reservados, cancelados y vuelos cancelados no salen en la consulta."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=3, codigo="MIX123")
    tiquetes = tiquetes_de(db, compra)
    tiquetes[0].estado = "reservado"
    tiquetes[1].estado = "cancelado"
    vuelo_cancelado = crear_vuelo(
        db,
        salida=datetime.now(UTC) + timedelta(hours=5),
        estado="cancelado",
    )
    crear_compra(db, cliente.id, vuelo_cancelado, cantidad=1, codigo="CAN123")
    db.flush()

    consulta = consultar(client, codigo="MIX123")

    assert len(consulta["vuelos"]) == 1
    assert [tiquete["id"] for tiquete in consulta["vuelos"][0]["tiquetes"]] == [tiquetes[2].id]

    cancelado = client.post("/api/v1/checkin/consultas", json={"codigo": "CAN123"})
    assert cancelado.status_code == 404
    assert cancelado.json()["error"]["codigo"] == "sin_tiquetes_para_checkin"


def test_hu38_el_dueno_ve_los_viajeros_y_la_ventana_de_su_compra(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: GET de la compra trae los viajeros pagados, el código y la ventana."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=2, codigo="CUE123")
    entrar(client, cliente)

    respuesta = client.get(f"/api/v1/checkin/compras/{compra.id}")

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["compra_id"] == compra.id
    assert cuerpo["codigo"] == "CUE123"
    assert len(cuerpo["vuelos"]) == 1
    assert cuerpo["vuelos"][0]["ventana"]["estado"] == "abierta"
    assert len(cuerpo["vuelos"][0]["tiquetes"]) == 2
    assert all(tiquete["checkin"] is False for tiquete in cuerpo["vuelos"][0]["tiquetes"])


def test_hu38_la_compra_ajena_o_sin_pagar_responde_404(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: una compra de otro cliente o que no está pagada no se revela: 404."""
    _dueno, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="AJU123")
    otro, _, _ = compra_de(db, crear_usuario, cantidad=1, codigo="OTR123")
    sin_pagar_cliente, _, sin_pagar = compra_de(
        db,
        crear_usuario,
        cantidad=1,
        codigo="SIN123",
        estado="vigente",
        estado_tiquete="reservado",
    )

    entrar(client, otro)
    ajena = client.get(f"/api/v1/checkin/compras/{compra.id}")
    entrar(client, sin_pagar_cliente)
    no_pagada = client.get(f"/api/v1/checkin/compras/{sin_pagar.id}")

    assert ajena.status_code == 404
    assert ajena.json()["error"]["codigo"] == "no_encontrado"
    assert no_pagada.status_code == 404
    assert no_pagada.json()["error"]["codigo"] == "no_encontrado"


def test_hu38_el_dueno_hace_el_checkin_de_sus_cuatro_acompanantes(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38 · RF-51, RF-52: el comprador hace el check-in de sus 4 acompañantes en una sola
    operación y cada uno recibe su pasabordo en su propio correo."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=5, codigo="MIA123")
    tiquetes = tiquetes_de(db, compra)
    ids = [tiquete.id for tiquete in tiquetes]
    entrar(client, cliente)

    respuesta = client.post(
        f"/api/v1/checkin/compras/{compra.id}",
        json={"tiquete_ids": list(reversed(ids))},
    )

    assert respuesta.status_code == 200, respuesta.text
    pasabordos = respuesta.json()["pasabordos"]
    assert [pasabordo["tiquete_id"] for pasabordo in pasabordos] == list(reversed(ids))
    assert db.scalar(select(func.count()).select_from(Checkin)) == 5
    assert db.scalar(select(func.count()).select_from(CorreoEnCola)) == 5
    destinatarios = set(db.scalars(select(CorreoEnCola.destinatario)))
    assert destinatarios == {db.get(Viajero, tiquete.viajero_id).email for tiquete in tiquetes}
    assert len(destinatarios) == 5
    assert all(pasabordo["qr_imagen"].startswith("data:image/svg+xml") for pasabordo in pasabordos)

    visto = client.get(f"/api/v1/checkin/compras/{compra.id}")
    assert visto.status_code == 200
    assert all(tiquete["checkin"] for tiquete in visto.json()["vuelos"][0]["tiquetes"])


@pytest.mark.parametrize("caso", ["ajeno", "repetido"])
def test_hu38_los_ids_que_no_son_de_la_compra_responden_422(
    db: Session,
    client: TestClient,
    crear_usuario: Callable[..., Any],
    caso: str,
) -> None:
    """HU-38: un id de otra compra o repetido responde 422 con `campos.tiquete_ids`."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=2, codigo="MIA123")
    ids = [tiquete.id for tiquete in tiquetes_de(db, compra)]
    _, _, otra = compra_de(db, crear_usuario, cantidad=1, codigo="OTR123")
    ajeno = tiquetes_de(db, otra)[0].id
    seleccion = [ids[0], ids[0]] if caso == "repetido" else [ids[0], ajeno]
    entrar(client, cliente)

    respuesta = client.post(f"/api/v1/checkin/compras/{compra.id}", json={"tiquete_ids": seleccion})

    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["campos"]["tiquete_ids"] == (
        "Elige viajeros de tu consulta con el check-in pendiente."
    )


def test_hu38_otro_cliente_recibe_404_antes_de_validar_los_ids(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: la compra ajena responde 404 aunque los ids tampoco sean válidos."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="AJU123")
    otro, _, _ = compra_de(db, crear_usuario, cantidad=1, codigo="OTR123")
    entrar(client, otro)

    respuesta = client.post(f"/api/v1/checkin/compras/{compra.id}", json={"tiquete_ids": [999_999]})

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrado"


def test_hu38_un_viajero_con_checkin_impide_el_de_los_demas(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38 · RNF-17: el 409 no deja el check-in a medias."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=2, codigo="DOS123")
    tiquetes = tiquetes_de(db, compra)
    db.add(
        Checkin(
            tiquete_id=tiquetes[0].id,
            pasabordo_clave=f"pasabordos/{tiquetes[0].id}",
            realizado_en=datetime.now(UTC),
        )
    )
    db.flush()
    entrar(client, cliente)

    respuesta = client.post(
        f"/api/v1/checkin/compras/{compra.id}",
        json={"tiquete_ids": [tiquete.id for tiquete in tiquetes]},
    )

    assert respuesta.status_code == 409
    assert respuesta.json()["error"]["codigo"] == "tiquete_con_checkin"
    assert db.scalar(select(func.count()).select_from(Checkin)) == 1


def test_hu38_la_compra_con_ventana_cerrada_responde_409(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38 · RF-49: el check-in de la cuenta respeta la ventana y cita la hora local."""
    ahora = datetime.now(UTC)
    cliente, vuelo, compra = compra_de(
        db, crear_usuario, salida=ahora + timedelta(minutes=30), codigo="CER123"
    )
    entrar(client, cliente)
    zona = vuelos_service.obtener_ciudad(db, vuelo.origen_codigo).zona_horaria
    hora = (
        (vuelo.salida - timedelta(hours=1))
        .astimezone(ZoneInfo(zona))
        .strftime("%d/%m/%Y a las %H:%M")
    )

    vista = client.get(f"/api/v1/checkin/compras/{compra.id}")
    assert vista.status_code == 200, vista.text
    ventana = vista.json()["vuelos"][0]["ventana"]
    assert ventana["estado"] == "cerrada"
    assert ventana["cierra_en"] is not None
    assert vista.json()["vuelos"][0]["tiquetes"][0]["checkin"] is False

    respuesta = client.post(
        f"/api/v1/checkin/compras/{compra.id}",
        json={"tiquete_ids": [tiquete.id for tiquete in tiquetes_de(db, compra)]},
    )

    assert respuesta.status_code == 409
    error = respuesta.json()["error"]
    assert error["codigo"] == "checkin_cerrado"
    assert error["mensaje"] == f"El check-in de {vuelo.codigo} cerró el {hora}."
