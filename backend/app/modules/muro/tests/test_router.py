"""Contrato HTTP del muro (HU-41 a HU-43): persistencia, errores y respuestas."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.testing import CONTRASENA_TEST
from app.modules.muro.tests.fabricas import (
    administrador_muro,
    cliente_muro,
    mensaje_muro,
    respuesta_muro,
)


def _entrar(client: TestClient, usuario: Any) -> None:
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200, respuesta.text


def test_hu41_el_mensaje_sigue_visible_al_volver_a_entrar(
    client: TestClient, db: Session, crear_usuario: Any
):
    """HU-41: el mensaje queda guardado y no depende de la sesión en que se escribió."""
    cliente = cliente_muro(db, crear_usuario, nombre_usuario="persistente")
    _entrar(client, cliente)

    creado = client.post(
        "/api/v1/muro/mensajes",
        json={"tipo": "felicitacion", "texto": "Excelente atención"},
    )
    assert creado.status_code == 201
    mensaje_id = creado.json()["id"]

    assert client.post("/api/v1/auth/logout").status_code == 204
    _entrar(client, cliente)

    muro = client.get("/api/v1/muro")
    assert muro.status_code == 200
    assert [item["id"] for item in muro.json()["items"]] == [mensaje_id]
    assert muro.json()["items"][0]["texto"] == "Excelente atención"


def test_hu41_un_cliente_no_ve_el_muro_de_otro(client: TestClient, db: Session, crear_usuario: Any):
    """HU-41, RNF-10: el muro es privado; la bandeja y el detalle son del administrador."""
    laura = cliente_muro(db, crear_usuario, nombre_usuario="lauragomez")
    carlos = cliente_muro(
        db, crear_usuario, nombre_usuario="carlosgomez", nombres="Carlos", apellidos="Gómez"
    )
    mensaje_muro(db, laura.id, texto="De Laura")
    mensaje_muro(db, carlos.id, texto="De Carlos")
    _entrar(client, laura)

    muro = client.get("/api/v1/muro")
    bandeja = client.get("/api/v1/muros/mensajes")
    detalle = client.get(f"/api/v1/muros/clientes/{carlos.id}")

    assert [item["texto"] for item in muro.json()["items"]] == ["De Laura"]
    assert bandeja.status_code == 403
    assert detalle.status_code == 403


def test_hu42_la_bandeja_filtra_y_cuenta_los_pendientes(
    client: TestClient, db: Session, crear_usuario: Any
):
    """HU-42: el contrato de la bandeja incluye el contador de pendientes."""
    cliente = cliente_muro(db, crear_usuario)
    admin = administrador_muro(db, crear_usuario)
    ahora = datetime(2026, 10, 3, 12, tzinfo=UTC)
    pendiente = mensaje_muro(
        db, cliente.id, texto="Pendiente", creado_en=ahora - timedelta(hours=1)
    )
    respondido = mensaje_muro(
        db, cliente.id, texto="Respondido", creado_en=ahora - timedelta(hours=2)
    )
    respuesta_muro(db, respondido.id, admin.id)
    _entrar(client, admin)

    bandeja = client.get("/api/v1/muros/mensajes?estado=respondido")

    assert bandeja.status_code == 200
    cuerpo = bandeja.json()
    assert [item["id"] for item in cuerpo["items"]] == [respondido.id]
    assert cuerpo["total"] == 1
    assert cuerpo["sin_responder"] == 1
    assert cuerpo["items"][0]["cliente"]["nombre_usuario"] == cliente.nombre_usuario
    assert pendiente.id != cuerpo["items"][0]["id"]


def test_hu42_un_rango_invertido_responde_422_con_su_codigo(
    client: TestClient, db: Session, crear_usuario: Any
):
    """HU-42: el error de fechas usa el formato único de la API."""
    admin = administrador_muro(db, crear_usuario)
    _entrar(client, admin)

    respuesta = client.get("/api/v1/muros/mensajes?desde=2026-10-02&hasta=2026-10-01")

    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "rango_invalido"
    assert "hasta" in respuesta.json()["error"]["campos"]


def test_hu43_responder_desde_la_api_devuelve_el_hilo_completo(
    client: TestClient, db: Session, crear_usuario: Any
):
    """HU-43: la respuesta sale con su autor y el mensaje queda respondido."""
    cliente = cliente_muro(db, crear_usuario)
    admin = administrador_muro(
        db, crear_usuario, nombre_usuario="mlopez", nombres="María", apellidos="López"
    )
    mensaje = mensaje_muro(db, cliente.id)
    _entrar(client, admin)

    respuesta = client.post(
        f"/api/v1/muros/mensajes/{mensaje.id}/respuestas",
        json={"texto": "Revisamos el caso."},
    )

    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert cuerpo["estado"] == "respondido"
    assert cuerpo["respuestas"][0]["texto"] == "Revisamos el caso."
    assert cuerpo["respuestas"][0]["administrador"] == {
        "id": admin.id,
        "nombre": "María López",
    }


def test_hu43_los_errores_de_la_respuesta_son_404_y_422(
    client: TestClient, db: Session, crear_usuario: Any
):
    """HU-43: mensaje inexistente y texto vacío usan el formato único."""
    admin = administrador_muro(db, crear_usuario)
    _entrar(client, admin)

    inexistente = client.post("/api/v1/muros/mensajes/999999/respuestas", json={"texto": "Hola"})
    vacia = client.post("/api/v1/muros/mensajes/999999/respuestas", json={"texto": "   "})

    assert inexistente.status_code == 404
    assert inexistente.json()["error"]["mensaje"] == "El mensaje no existe."
    assert vacia.status_code == 422
    assert "texto" in vacia.json()["error"]["campos"]


def test_hu42_el_detalle_de_un_cliente_inexistente_responde_404(
    client: TestClient, db: Session, crear_usuario: Any
):
    """HU-42: el detalle no revela si la cuenta existe."""
    admin = administrador_muro(db, crear_usuario)
    _entrar(client, admin)

    respuesta = client.get("/api/v1/muros/clientes/999999")

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["mensaje"] == "El cliente no existe."
