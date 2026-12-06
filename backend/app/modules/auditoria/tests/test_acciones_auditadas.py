"""HU-50, RF-26, RNF-16: las 10 acciones auditadas aparecen en la consulta y no se modifican.

El recorrido usa los endpoints reales, no `service.registrar`: así se comprueba que cada acción
deja su registro con el «Objeto» y los resúmenes que muestra la pantalla.
"""

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import Rol
from app.core.testing import CONTRASENA_TEST
from app.modules.auditoria.models import RegistroAuditoria
from app.modules.vuelos.tests.fabricas import cuerpo_promocion, cuerpo_vuelo

RUTA = "/api/v1/auditoria"
ACCIONES_ESPERADAS = {
    "vuelo.crear",
    "vuelo.editar",
    "vuelo.cancelar",
    "vuelo.cancelar_fuerza_mayor",
    "promocion.crear",
    "administrador.crear",
    "administrador.reenviar_invitacion",
    "administrador.desactivar",
    "administrador.reactivar",
    "muro.responder",
}


def _entrar(client: TestClient, usuario: Any) -> None:
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200, respuesta.text


def _crear_vuelo(client: TestClient, hora: str) -> dict[str, Any]:
    respuesta = client.post("/api/v1/vuelos", json=cuerpo_vuelo(hora_salida=hora))
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def test_hu50_las_diez_acciones_quedan_en_la_consulta(
    client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50 · RF-26: crear, editar, cancelar, promocionar, invitar y responder se auditan."""
    root = crear_usuario(Rol.ROOT, nombre_usuario="root_e2e")
    operador = crear_usuario(Rol.ADMIN, nombre_usuario="operador_e2e")
    cliente = crear_usuario(
        Rol.CLIENTE, nombre_usuario="cliente_e2e", email="cliente.e2e@example.com"
    )

    _entrar(client, root)
    invitado = client.post(
        "/api/v1/administradores",
        json={"nombre_usuario": "jtorres", "email": "jorge.torres@avianco.test"},
    )
    assert invitado.status_code == 201, invitado.text
    admin_id = invitado.json()["id"]
    assert client.post(f"/api/v1/administradores/{admin_id}/invitacion").status_code == 200
    assert client.post(f"/api/v1/administradores/{admin_id}/desactivar").status_code == 200
    assert client.post(f"/api/v1/administradores/{admin_id}/reactivar").status_code == 200

    _entrar(client, operador)
    vuelo = _crear_vuelo(client, "10:00")
    editado = client.put(
        f"/api/v1/vuelos/{vuelo['id']}",
        json=cuerpo_vuelo(hora_salida="10:00", precio_economica=2_500_000),
    )
    assert editado.status_code == 200, editado.text
    assert client.post(f"/api/v1/vuelos/{vuelo['id']}/cancelar").status_code == 200

    vuelo_fuerza_mayor = _crear_vuelo(client, "12:00")
    fuerza_mayor = client.post(
        f"/api/v1/vuelos/{vuelo_fuerza_mayor['id']}/fuerza-mayor",
        json={"motivo": "huelga"},
    )
    assert fuerza_mayor.status_code == 200, fuerza_mayor.text

    vuelo_promocion = _crear_vuelo(client, "14:00")
    promocion = client.post(
        f"/api/v1/vuelos/{vuelo_promocion['id']}/promociones",
        json=cuerpo_promocion(),
    )
    assert promocion.status_code == 201, promocion.text

    _entrar(client, cliente)
    mensaje = client.post(
        "/api/v1/muro/mensajes",
        json={"tipo": "queja", "texto": "Mi vuelo salió con retraso."},
    )
    assert mensaje.status_code == 201, mensaje.text

    _entrar(client, operador)
    respuesta = client.post(
        f"/api/v1/muros/mensajes/{mensaje.json()['id']}/respuestas",
        json={"texto": "Revisamos el caso y te contactamos."},
    )
    assert respuesta.status_code == 201, respuesta.text

    consulta = client.get(RUTA, params={"por_pagina": 100})

    assert consulta.status_code == 200, consulta.text
    items = consulta.json()["items"]
    assert {item["accion"] for item in items} == ACCIONES_ESPERADAS
    assert all(item["objeto"] for item in items)
    assert all(item["usuario"]["nombre_usuario"] for item in items)
    # El «Antes» y el «Después» guardados llegan a la pantalla (RF-26).
    edicion = next(item for item in items if item["accion"] == "vuelo.editar")
    assert edicion["antes"] == {"precio_economica": 2_450_000}
    assert edicion["despues"] == {"precio_economica": 2_500_000}
    assert edicion["resumen_antes"] == "Precio económica $ 2.450.000"
    assert edicion["resumen_despues"] == "Precio económica $ 2.500.000"


def test_rnf16_los_intentos_de_modificar_no_cambian_la_auditoria(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """RNF-16: ni el root puede modificar un registro; la consulta queda igual."""
    root = crear_usuario(Rol.ROOT, nombre_usuario="root_e2e")
    registro = RegistroAuditoria(
        usuario_id=root.id,
        accion="vuelo.crear",
        entidad="vuelo",
        entidad_id=1,
        despues={"codigo": "STA-00001"},
    )
    db.add(registro)
    db.flush()
    _entrar(client, root)

    antes = client.get(RUTA).json()

    assert client.post(RUTA, json={}).status_code == 405
    assert client.put(f"{RUTA}/{registro.id}", json={}).status_code == 404
    assert client.patch(f"{RUTA}/{registro.id}", json={}).status_code == 404
    assert client.delete(f"{RUTA}/{registro.id}").status_code == 404

    despues = client.get(RUTA).json()

    assert despues == antes
