"""RNF-10, RNF-16, Apéndice B: la consulta de auditoría es de lectura y de administrador y root.

Contrato en docs/api/iteracion-4.md (HU-50). El 403 del cliente sale antes que la validación
de los filtros.
"""

from collections.abc import Callable
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from app.core.security import Rol
from app.main import app
from app.modules.auditoria.service import AccionAuditada

RUTA = "/api/v1/auditoria"
RUTAS_DE_LECTURA = [RUTA, f"{RUTA}/usuarios"]


@pytest.mark.parametrize("ruta", RUTAS_DE_LECTURA)
@pytest.mark.parametrize("rol", [None, *Rol], ids=lambda r: r or "visitante")
def test_matriz_de_permisos(
    ruta: str, rol: Rol | None, client: TestClient, client_como: Callable[[Rol], TestClient]
):
    """HU-50, Apéndice B: la auditoría es del administrador y el root; el cliente, 403."""
    cliente_http = client_como(rol) if rol else client

    respuesta = cliente_http.get(ruta)

    if rol in (Rol.ADMIN, Rol.ROOT):
        assert respuesta.status_code not in (401, 403)
    else:
        esperado, codigo = (401, "no_autenticado") if rol is None else (403, "sin_permiso")
        assert respuesta.status_code == esperado
        assert respuesta.json()["error"]["codigo"] == codigo


def test_hu50_un_cliente_con_un_filtro_invalido_recibe_403(
    client_como: Callable[[Rol], TestClient],
):
    """HU-50: el 403 del rol sale antes que el 422 de los filtros."""
    respuesta = client_como(Rol.CLIENTE).get(RUTA, params={"accion": "no.existe"})

    assert respuesta.status_code == 403
    assert respuesta.json()["error"]["codigo"] == "sin_permiso"


@pytest.mark.parametrize(
    ("filtro", "campo"),
    [
        ({"accion": "no.existe"}, "accion"),
        ({"usuario_id": 0}, "usuario_id"),
        ({"desde": "2026-13-01"}, "desde"),
        ({"por_pagina": 101}, "por_pagina"),
    ],
)
def test_hu50_los_filtros_invalidos_responden_422(
    client_como: Callable[[Rol], TestClient], filtro: dict[str, object], campo: str
):
    """HU-50: un filtro con un valor inválido responde 422 con el campo en `campos`."""
    respuesta = client_como(Rol.ADMIN).get(RUTA, params=filtro)

    assert respuesta.status_code == 422
    assert campo in respuesta.json()["error"]["campos"]


@pytest.mark.parametrize("accion", get_args(AccionAuditada))
def test_hu50_acepta_cada_accion_del_catalogo(
    client_como: Callable[[Rol], TestClient], accion: str
):
    """HU-50: el filtro `accion` acepta las 10 acciones que registra el sistema (RF-26)."""
    respuesta = client_como(Rol.ADMIN).get(RUTA, params={"accion": accion})

    assert respuesta.status_code == 200
    assert respuesta.json()["items"] == []


def test_hu50_un_rango_al_reves_responde_rango_invalido(
    client_como: Callable[[Rol], TestClient],
):
    """HU-50: `hasta` anterior a `desde` responde 422 `rango_invalido` en `campos.hasta`."""
    respuesta = client_como(Rol.ADMIN).get(
        RUTA, params={"desde": "2026-10-02", "hasta": "2026-10-01"}
    )

    assert respuesta.status_code == 422
    error = respuesta.json()["error"]
    assert error["codigo"] == "rango_invalido"
    assert "hasta" in error["campos"]


def test_rnf16_la_auditoria_solo_tiene_endpoints_de_lectura():
    """RNF-16: bajo /auditoria solo hay GET (se lee del esquema OpenAPI de la aplicación)."""
    rutas = {ruta: set(metodos) for ruta, metodos in app.openapi()["paths"].items()}

    de_auditoria = {ruta: metodos for ruta, metodos in rutas.items() if ruta.startswith(RUTA)}

    assert set(de_auditoria) == {RUTA, f"{RUTA}/usuarios"}
    assert all(metodos == {"get"} for metodos in de_auditoria.values())


@pytest.mark.parametrize("ruta", [RUTA, f"{RUTA}/usuarios"])
@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize("rol", [Rol.ADMIN, Rol.ROOT])
def test_rnf16_la_api_no_permite_crear_editar_ni_borrar(
    client_como: Callable[[Rol], TestClient], rol: Rol, metodo: str, ruta: str
):
    """RNF-16: ni el root puede crear, editar ni borrar registros: 405 `metodo_no_permitido`."""
    respuesta = client_como(rol).request(metodo, ruta, json={})

    assert respuesta.status_code == 405
    assert respuesta.json()["error"]["codigo"] == "metodo_no_permitido"


@pytest.mark.parametrize("metodo", ["PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize("rol", [Rol.ADMIN, Rol.ROOT])
def test_rnf16_no_hay_ruta_para_modificar_un_registro_por_id(
    client_como: Callable[[Rol], TestClient], rol: Rol, metodo: str
):
    """RNF-16: sobre `/auditoria/{id}` no hay ruta: 404 `no_encontrado`."""
    respuesta = client_como(rol).request(metodo, f"{RUTA}/1", json={})

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrado"


def test_rnf16_no_hay_consulta_de_un_registro_por_id(client_como: Callable[[Rol], TestClient]):
    """RNF-16: no hay endpoint para consultar un registro por id."""
    respuesta = client_como(Rol.ROOT).get(f"{RUTA}/1")

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrado"
