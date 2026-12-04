"""Reenvío del pasabordo (HU-40, RF-52, RF-54)."""

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import archivos
from app.core.db import AdjuntoEnCola, CorreoEnCola
from app.modules.checkin.models import Checkin
from app.modules.checkin.tests.apoyo import compra_de, entrar
from app.modules.reservas.models import Viajero
from app.modules.reservas.tests.apoyo import tiquetes_de


def _hacer_checkin(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> tuple[Any, Any, Any]:
    """Compra con check-in hecho por la cuenta; devuelve cliente, compra y tiquetes ORM."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=2, codigo="REE123")
    tiquetes = tiquetes_de(db, compra)
    entrar(client, cliente)
    respuesta = client.post(
        f"/api/v1/checkin/compras/{compra.id}",
        json={"tiquete_ids": [tiquete.id for tiquete in tiquetes]},
    )
    assert respuesta.status_code == 200, respuesta.text
    return cliente, compra, tiquetes


def _ultimo_correo(db: Session) -> CorreoEnCola:
    correo = db.scalar(select(CorreoEnCola).order_by(CorreoEnCola.id.desc()))
    assert correo is not None
    return correo


def _adjunto(db: Session, correo_id: int) -> AdjuntoEnCola:
    adjunto = db.scalar(select(AdjuntoEnCola).where(AdjuntoEnCola.correo_id == correo_id))
    assert adjunto is not None
    return adjunto


def test_hu40_reenvia_el_mismo_archivo_al_correo_del_viajero(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-40 · RF-52, RF-54: el reenvío adjunta el PDF guardado, no uno nuevo, al correo
    que el viajero dio al comprar."""
    _cliente, _, tiquetes = _hacer_checkin(db, client, crear_usuario)
    tiquete = tiquetes[0]
    pdf_guardado = archivos.leer(
        db.scalar(select(Checkin.pasabordo_clave).where(Checkin.tiquete_id == tiquete.id))
    )
    antes = db.scalar(select(func.count()).select_from(CorreoEnCola))

    respuesta = client.post(f"/api/v1/checkin/tiquetes/{tiquete.id}/reenviar")

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    viajero = db.get(Viajero, tiquete.viajero_id)
    assert cuerpo["tiquete_id"] == tiquete.id
    assert cuerpo["correo_enmascarado"] == viajero.email[0] + "****@" + viajero.email.split("@")[1]
    assert db.scalar(select(func.count()).select_from(CorreoEnCola)) == antes + 1
    correo = _ultimo_correo(db)
    assert correo.destinatario == viajero.email
    assert archivos.leer(_adjunto(db, correo.id).clave) == pdf_guardado
    assert _adjunto(db, correo.id).nombre.endswith(".pdf")


def test_hu40_reenviar_varias_veces_vuelve_a_encolar_el_mismo_pdf(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-40: se puede reenviar las veces que haga falta y siempre es el archivo guardado."""
    _, _, tiquetes = _hacer_checkin(db, client, crear_usuario)
    tiquete = tiquetes[0]
    clave = db.scalar(select(Checkin.pasabordo_clave).where(Checkin.tiquete_id == tiquete.id))
    archivos.guardar(clave, b"%PDF-1.4 archivo-guardado")
    antes = db.scalar(select(func.count()).select_from(CorreoEnCola))

    for _ in range(2):
        respuesta = client.post(f"/api/v1/checkin/tiquetes/{tiquete.id}/reenviar")
        assert respuesta.status_code == 200, respuesta.text

    assert db.scalar(select(func.count()).select_from(CorreoEnCola)) == antes + 2
    for correo in db.scalars(select(CorreoEnCola).order_by(CorreoEnCola.id.desc()).limit(2)):
        assert archivos.leer(_adjunto(db, correo.id).clave) == b"%PDF-1.4 archivo-guardado"


def test_hu40_sin_checkin_responde_409(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-40: reenviar un tiquete sin check-in responde `409 sin_checkin`."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="SIN123")
    tiquete = tiquetes_de(db, compra)[0]
    entrar(client, cliente)

    respuesta = client.post(f"/api/v1/checkin/tiquetes/{tiquete.id}/reenviar")

    assert respuesta.status_code == 409
    error = respuesta.json()["error"]
    assert error["codigo"] == "sin_checkin"
    assert error["mensaje"] == (
        "Este tiquete todavía no tiene check-in: no hay pasabordo para reenviar."
    )


def test_hu40_un_tiquete_ajeno_o_no_pagado_responde_404(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-40: un tiquete de otro cliente o que no está pagado responde 404."""
    _, _, tiquetes = _hacer_checkin(db, client, crear_usuario)
    tiquete = tiquetes[0]
    otro, _, _ = compra_de(db, crear_usuario, cantidad=1, codigo="OTR123")
    sin_pagar_cliente, _, sin_pagar = compra_de(
        db,
        crear_usuario,
        cantidad=1,
        codigo="NOP123",
        estado="vigente",
        estado_tiquete="reservado",
    )
    tiquete_sin_pagar = tiquetes_de(db, sin_pagar)[0]

    entrar(client, otro)
    ajeno = client.post(f"/api/v1/checkin/tiquetes/{tiquete.id}/reenviar")
    entrar(client, sin_pagar_cliente)
    no_pagado = client.post(f"/api/v1/checkin/tiquetes/{tiquete_sin_pagar.id}/reenviar")

    assert ajeno.status_code == 404
    assert ajeno.json()["error"]["codigo"] == "no_encontrado"
    assert no_pagado.status_code == 404
    assert no_pagado.json()["error"]["codigo"] == "no_encontrado"


def test_hu40_un_tiquete_inexistente_responde_404(
    client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-40: el tiquete inexistente también es 404."""
    cliente = crear_usuario()
    entrar(client, cliente)

    respuesta = client.post("/api/v1/checkin/tiquetes/999999/reenviar")

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrado"
