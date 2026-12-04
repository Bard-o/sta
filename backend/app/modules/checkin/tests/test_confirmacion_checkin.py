"""Confirmación del check-in rápido (HU-37, RF-49 a RF-52, RNF-17)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import archivos
from app.core.db import AdjuntoEnCola, CorreoEnCola
from app.modules.checkin import service
from app.modules.checkin.models import Checkin
from app.modules.checkin.tests.apoyo import compra_de, consultar
from app.modules.reservas import service as reservas_service
from app.modules.reservas.models import Viajero
from app.modules.reservas.tests.apoyo import tiquetes_de
from app.modules.reservas.tests.fabricas import crear_tiquete, crear_tramo
from app.modules.vuelos import service as vuelos_service
from app.modules.vuelos.tests.fabricas import crear_vuelo


def _acceso_de(client: TestClient, codigo: str) -> tuple[str, list[dict[str, Any]]]:
    consulta = consultar(client, codigo=codigo)
    tiquetes = [tiquete for vuelo in consulta["vuelos"] for tiquete in vuelo["tiquetes"]]
    return consulta["acceso"], tiquetes


def _emails(db: Session) -> list[CorreoEnCola]:
    return list(db.scalars(select(CorreoEnCola).order_by(CorreoEnCola.id)))


def _adjuntos(db: Session, correo_id: int) -> list[AdjuntoEnCola]:
    return list(
        db.scalars(
            select(AdjuntoEnCola)
            .where(AdjuntoEnCola.correo_id == correo_id)
            .order_by(AdjuntoEnCola.posicion)
        )
    )


def test_hu37_confirmar_hace_el_checkin_de_todos_y_envia_su_pasabordo(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-51, RF-52, RNF-17: todos o ninguno; cada viajero recibe su PDF y la
    respuesta trae los mismos datos con el QR para S24."""
    _, vuelo, compra = compra_de(db, crear_usuario, cantidad=2, codigo="CON123")
    acceso, tiquetes = _acceso_de(client, compra.codigo)
    ids = [tiquete["id"] for tiquete in tiquetes]
    tiquetes_orm = {tiquete.id: tiquete for tiquete in tiquetes_de(db, compra)}

    respuesta = client.post(
        "/api/v1/checkin/confirmaciones",
        json={"tiquete_ids": list(reversed(ids))},
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 200, respuesta.text
    pasabordos = respuesta.json()["pasabordos"]
    assert [pasabordo["tiquete_id"] for pasabordo in pasabordos] == list(reversed(ids))
    assert db.scalar(select(func.count()).select_from(Checkin)) == 2
    emails = _emails(db)
    assert len(emails) == 2
    assert {correo.destinatario for correo in emails} == {
        db.get(Viajero, tiquete.viajero_id).email for tiquete in tiquetes_orm.values()
    }

    for pasabordo, correo in zip(pasabordos, emails, strict=False):
        tiquete = tiquetes_orm[pasabordo["tiquete_id"]]
        detalle = reservas_service.obtener_tiquete(db, tiquete.id)
        assert pasabordo["codigo_reserva"] == compra.codigo
        assert pasabordo["numero_documento"] == tiquete.numero_documento
        assert pasabordo["vuelo"]["codigo"] == vuelo.codigo
        assert pasabordo["silla"] == detalle.silla
        assert pasabordo["correo_enmascarado"].endswith("@example.com")
        assert pasabordo["qr"] == (
            f"{compra.codigo}|{tiquete.tipo_documento}|{tiquete.numero_documento}|{vuelo.codigo}"
        )
        assert pasabordo["qr_imagen"].startswith("data:image/svg+xml")
        assert correo.asunto.startswith("Tu pasabordo")
        adjuntos = _adjuntos(db, correo.id)
        assert len(adjuntos) == 1
        assert adjuntos[0].tipo_mime == "application/pdf"
        assert adjuntos[0].nombre == (f"pasabordo-{compra.codigo}-{tiquete.numero_documento}.pdf")
        assert archivos.leer(adjuntos[0].clave).startswith(b"%PDF")

    claves = db.scalars(select(Checkin.pasabordo_clave)).all()
    assert all(archivos.leer(clave).startswith(b"%PDF") for clave in claves)

    # Un segundo intento de los mismos viajeros no vuelve a hacer check-in.
    repetido = client.post(
        "/api/v1/checkin/confirmaciones",
        json={"tiquete_ids": ids},
        headers={"X-Acceso-Checkin": acceso},
    )
    assert repetido.status_code == 409
    assert repetido.json()["error"]["codigo"] == "tiquete_con_checkin"


@pytest.mark.parametrize("caso", ["ajeno", "repetido"])
def test_hu37_los_ids_que_no_son_de_la_consulta_responden_422(
    db: Session,
    client: TestClient,
    crear_usuario: Callable[..., Any],
    caso: str,
) -> None:
    """HU-37: un id de otra compra o un id repetido responde 422 antes que cualquier 409."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="PRO123")
    _, _, otra = compra_de(db, crear_usuario, cantidad=1, codigo="OTR123")
    acceso, tiquetes = _acceso_de(client, compra.codigo)
    propio = tiquetes[0]["id"]
    ajeno = tiquetes_de(db, otra)[0].id
    ids = [propio, propio] if caso == "repetido" else [propio, ajeno]

    respuesta = client.post(
        "/api/v1/checkin/confirmaciones",
        json={"tiquete_ids": ids},
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 422
    error = respuesta.json()["error"]
    assert error["codigo"] == "datos_invalidos"
    assert error["campos"]["tiquete_ids"] == (
        "Elige viajeros de tu consulta con el check-in pendiente."
    )


def test_hu37_un_viajero_con_checkin_impide_el_de_los_demas(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RNF-17: si uno ya hizo check-in, el 409 no deja a medias a los demás."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=2, codigo="DOS123")
    tiquetes = tiquetes_de(db, compra)
    db.add(
        Checkin(
            tiquete_id=tiquetes[0].id,
            pasabordo_clave=f"pasabordos/{tiquetes[0].id}",
            realizado_en=datetime.now(UTC),
        )
    )
    db.flush()
    acceso, consultados = _acceso_de(client, compra.codigo)
    ids = [tiquete["id"] for tiquete in consultados]

    respuesta = client.post(
        "/api/v1/checkin/confirmaciones",
        json={"tiquete_ids": ids},
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 409
    assert respuesta.json()["error"]["codigo"] == "tiquete_con_checkin"
    assert db.scalar(select(func.count()).select_from(Checkin)) == 1
    assert _emails(db) == []


@pytest.mark.parametrize(
    ("desplazamiento", "verbo"),
    [
        (timedelta(days=2), "abre"),
        (timedelta(minutes=30), "cerró"),
    ],
)
def test_hu37_el_checkin_cerrado_dice_la_hora_local_del_origen(
    db: Session,
    client: TestClient,
    crear_usuario: Callable[..., Any],
    desplazamiento: timedelta,
    verbo: str,
) -> None:
    """HU-37 · RF-49: 409 `checkin_cerrado` con la hora local del origen, abre o cerró."""
    ahora = datetime.now(UTC)
    _, vuelo, compra = compra_de(db, crear_usuario, salida=ahora + desplazamiento, codigo="CER123")
    acceso, tiquetes = _acceso_de(client, compra.codigo)
    zona = vuelos_service.obtener_ciudad(db, vuelo.origen_codigo).zona_horaria
    borde = (
        vuelo.salida - timedelta(hours=24) if verbo == "abre" else vuelo.salida - timedelta(hours=1)
    )
    hora = borde.astimezone(ZoneInfo(zona)).strftime("%d/%m/%Y a las %H:%M")

    respuesta = client.post(
        "/api/v1/checkin/confirmaciones",
        json={"tiquete_ids": [tiquete["id"] for tiquete in tiquetes]},
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 409
    error = respuesta.json()["error"]
    assert error["codigo"] == "checkin_cerrado"
    assert error["mensaje"] == f"El check-in de {vuelo.codigo} {verbo} el {hora}."
    assert db.scalar(select(func.count()).select_from(Checkin)) == 0
    assert _emails(db) == []


def test_rnf17_si_un_tramo_esta_cerrado_no_se_hace_ninguno(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """RNF-17 · HU-37: en un trayecto con un tramo cerrado no se hace el check-in del otro."""
    ahora = datetime.now(UTC)
    _, _, compra = compra_de(db, crear_usuario, salida=ahora + timedelta(hours=5), codigo="IDA123")
    primer_tiquete = tiquetes_de(db, compra)[0]
    viajero = db.get(Viajero, primer_tiquete.viajero_id)
    vuelo_cerrado = crear_vuelo(
        db,
        origen="BOG",
        destino="PEI",
        salida=ahora + timedelta(minutes=30),
    )
    tramo_cerrado = crear_tramo(db, compra, vuelo_cerrado, orden=2)
    crear_tiquete(db, tramo_cerrado, viajero, vuelo=vuelo_cerrado)
    db.flush()
    acceso, tiquetes = _acceso_de(client, compra.codigo)

    respuesta = client.post(
        "/api/v1/checkin/confirmaciones",
        json={"tiquete_ids": [tiquete["id"] for tiquete in tiquetes]},
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 409
    assert respuesta.json()["error"]["codigo"] == "checkin_cerrado"
    assert db.scalar(select(func.count()).select_from(Checkin)) == 0


@pytest.mark.parametrize("caso", ["vencido", "adulterado"])
def test_hu37_el_acceso_vencido_o_adulterado_es_403_acceso_vencido(
    db: Session,
    client: TestClient,
    crear_usuario: Callable[..., Any],
    caso: str,
) -> None:
    """HU-37: el acceso vencido o adulterado responde 403 `acceso_vencido`, no 401."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="ACC123")
    ids = [tiquete.id for tiquete in tiquetes_de(db, compra)]
    if caso == "vencido":
        acceso, _ = service.crear_acceso(ids, ahora=datetime.now(UTC) - timedelta(minutes=31))
    else:
        acceso, _ = service.crear_acceso(ids)
        acceso = acceso[:-1] + ("a" if acceso[-1] != "a" else "b")

    respuesta = client.post(
        "/api/v1/checkin/confirmaciones",
        json={"tiquete_ids": ids},
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 403
    assert respuesta.json()["error"]["codigo"] == "acceso_vencido"
    assert db.scalar(select(func.count()).select_from(Checkin)) == 0


def test_hu37_el_acceso_solo_alcanza_los_tiquetes_de_su_consulta(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37, decisión 1: un tiquete que no estaba en la consulta no se puede confirmar."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="UNO123")
    _, _, otra = compra_de(db, crear_usuario, cantidad=1, codigo="DOS123")
    acceso, _ = _acceso_de(client, compra.codigo)
    ajeno = tiquetes_de(db, otra)[0].id

    respuesta = client.post(
        "/api/v1/checkin/confirmaciones",
        json={"tiquete_ids": [ajeno]},
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "datos_invalidos"
