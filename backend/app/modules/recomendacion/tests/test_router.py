"""HU-44 por HTTP: GET /api/v1/recomendaciones."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import Rol
from app.core.testing import CONTRASENA_TEST
from app.modules.recomendacion.tests.apoyo import fila_de_perfil
from app.modules.reservas.tests.fabricas import crear_compra
from app.modules.vuelos.tests.fabricas import crear_vuelo

RUTA = "/api/v1/recomendaciones"


def _cliente_con_historial(db: Session, client: TestClient, crear_usuario: Any):
    cli = crear_usuario(Rol.CLIENTE, nombre_usuario="reco_http", email="reco_http@example.com")
    ahora = datetime.now(UTC)
    comprado = crear_vuelo(db, origen="PEI", destino="BOG", salida=ahora + timedelta(days=20))
    candidato = crear_vuelo(db, origen="PEI", destino="BOG", salida=ahora + timedelta(days=10))
    crear_compra(db, cli.id, comprado, estado="activa", pagada_en=ahora - timedelta(days=2))
    login = client.post(
        "/api/v1/auth/login", json={"usuario": "reco_http", "contrasena": CONTRASENA_TEST}
    )
    assert login.status_code == 200
    return cli, comprado, candidato


def test_hu44_cliente_con_historial_recibe_tarjetas_con_motivo(
    db: Session, client: TestClient, crear_usuario: Any
):
    """HU-44: el cliente con historial recibe recomendaciones con su motivo."""
    _, comprado, candidato = _cliente_con_historial(db, client, crear_usuario)

    respuesta = client.get(RUTA)

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["estado"] == "con_recomendaciones"
    primera = cuerpo["recomendaciones"][0]
    assert primera["vuelo"]["id"] == candidato.id
    assert primera["vuelo"]["origen"]["nombre"] == "Pereira"
    assert primera["vuelo"]["destino"]["zona_horaria"] == "America/Bogota"
    assert primera["clase"] == "economica"
    assert primera["precio_base"] == primera["precio_vigente"] == 280000
    assert primera["porcentaje_descuento"] is None
    assert primera["dimension"] == "ruta"
    assert primera["motivo"] == "Porque sueles volar de Pereira a Bogotá."
    assert comprado.id not in [r["vuelo"]["id"] for r in cuerpo["recomendaciones"]]


def test_hu44_el_get_guarda_el_perfil(db: Session, client: TestClient, crear_usuario: Any):
    """HU-44 · RF-61: el GET deja guardado el perfil recalculado."""
    cli, _, _ = _cliente_con_historial(db, client, crear_usuario)

    assert client.get(RUTA).status_code == 200

    assert fila_de_perfil(db, cli.id) is not None
