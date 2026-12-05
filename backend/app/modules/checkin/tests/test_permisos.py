"""RNF-10, Apéndice B: matriz de roles del check-in (docs/api/iteracion-3.md, HU-37 a HU-40).

El check-in rápido es del visitante y del cliente; administrador y root reciben 403. El mapa y el
cambio de silla son del cliente o de quien trae el acceso de su consulta (`X-Acceso-Checkin`).
Para un rol permitido, la respuesta puede ser otro error de negocio (404 sin tiquetes, 403
acceso_vencido); lo que no puede pasar es que se le niegue el rol.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import Rol
from app.modules.checkin import service
from app.modules.checkin.tests.apoyo import compra_de
from app.modules.reservas.tests.apoyo import tiquetes_de

CLIENTE = (Rol.CLIENTE,)
VISITANTE_O_CLIENTE = (None, Rol.CLIENTE)
ACCESO = {"X-Acceso-Checkin": "acceso-1"}

ENDPOINTS: list[tuple[str, str, dict[str, object], tuple[Rol | None, ...]]] = [
    ("POST", "/api/v1/checkin/consultas", {"codigo": "T3K9WE"}, VISITANTE_O_CLIENTE),
    ("POST", "/api/v1/checkin/confirmaciones", {"tiquete_ids": [1]}, VISITANTE_O_CLIENTE),
    ("GET", "/api/v1/checkin/compras/1", {}, CLIENTE),
    ("POST", "/api/v1/checkin/compras/1", {"tiquete_ids": [1]}, CLIENTE),
    ("POST", "/api/v1/checkin/tiquetes/1/reenviar", {}, CLIENTE),
    ("GET", "/api/v1/checkin/tiquetes/1/sillas", {}, CLIENTE),
    ("POST", "/api/v1/checkin/tiquetes/1/silla", {"numero_silla": 58}, CLIENTE),
]


@pytest.mark.parametrize("rol", [None, *Rol], ids=lambda r: r or "visitante")
def test_matriz_de_permisos(
    rol: Rol | None, client: TestClient, client_como: Callable[[Rol], TestClient]
):
    # Apéndice B: el check-in rápido es público; lo de la cuenta es solo del cliente. Las
    # confirmaciones llevan el acceso porque el encabezado es obligatorio.
    cliente_http = client_como(rol) if rol else client
    for metodo, ruta, cuerpo, permitidos in ENDPOINTS:
        encabezados = ACCESO if ruta.endswith("confirmaciones") else {}
        respuesta = cliente_http.request(metodo, ruta, json=cuerpo, headers=encabezados)
        if rol in permitidos:
            if respuesta.status_code in (401, 403):
                assert respuesta.json()["error"]["codigo"] not in (
                    "no_autenticado",
                    "sin_permiso",
                ), f"{metodo} {ruta} como {rol}"
        else:
            esperado, codigo = (401, "no_autenticado") if rol is None else (403, "sin_permiso")
            assert respuesta.status_code == esperado, f"{metodo} {ruta} como {rol}"
            assert respuesta.json()["error"]["codigo"] == codigo, f"{metodo} {ruta} como {rol}"


@pytest.mark.parametrize("metodo", ["GET", "POST"])
def test_hu39_el_visitante_con_acceso_llega_a_las_sillas(
    db: Session,
    client: TestClient,
    crear_usuario: Callable[..., Any],
    metodo: str,
):
    """HU-39: con el acceso válido de su consulta, el visitante entra al mapa y al cambio de
    silla aunque no tenga sesión."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="PERM39")
    tiquete = tiquetes_de(db, compra)[0]
    acceso, _ = service.crear_acceso([tiquete.id])
    ruta = f"/api/v1/checkin/tiquetes/{tiquete.id}/" + ("sillas" if metodo == "GET" else "silla")

    respuesta = client.request(
        metodo,
        ruta,
        json={"numero_silla": 41} if metodo == "POST" else None,
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 200, respuesta.text


@pytest.mark.parametrize("metodo", ["GET", "POST"])
@pytest.mark.parametrize("rol", [Rol.ADMIN, Rol.ROOT])
def test_hu39_admin_y_root_con_acceso_reciben_403(
    client_como: Callable[[Rol], TestClient], metodo: str, rol: Rol
):
    """HU-39 · Apéndice B: el encabezado no le da permiso a un administrador ni al root."""
    ruta = "/api/v1/checkin/tiquetes/1/" + ("sillas" if metodo == "GET" else "silla")

    respuesta = client_como(rol).request(metodo, ruta, json={"numero_silla": 58}, headers=ACCESO)

    assert respuesta.status_code == 403
    assert respuesta.json()["error"]["codigo"] == "sin_permiso"


def test_hu37_confirmar_sin_acceso_responde_422(client: TestClient):
    """HU-37: las confirmaciones exigen el encabezado `X-Acceso-Checkin`."""
    respuesta = client.post("/api/v1/checkin/confirmaciones", json={"tiquete_ids": [1]})

    assert respuesta.status_code == 422
    assert "X-Acceso-Checkin" in respuesta.json()["error"]["campos"]


@pytest.mark.parametrize(
    ("cuerpo", "campo"),
    [
        ({}, "codigo"),
        ({"codigo": "T3K9WE", "tipo_documento": "CC", "numero_documento": "42118907"}, "codigo"),
        ({"tipo_documento": "CC"}, "numero_documento"),
        ({"numero_documento": "42118907"}, "tipo_documento"),
        ({"codigo": "ABC"}, "codigo"),
    ],
)
def test_hu37_la_consulta_pide_codigo_o_documento(
    client: TestClient, cuerpo: dict[str, str], campo: str
):
    """HU-37, RF-49: la consulta lleva el código o el documento, y nunca los dos."""
    respuesta = client.post("/api/v1/checkin/consultas", json=cuerpo)

    assert respuesta.status_code == 422
    assert campo in respuesta.json()["error"]["campos"]


def test_hu37_la_consulta_sin_tiquetes_responde_404(client: TestClient):
    """HU-37 · RNF-11: una consulta válida que no encuentra tiquetes responde el 404 común."""
    respuesta = client.post(
        "/api/v1/checkin/consultas",
        json={"tipo_documento": "CC", "numero_documento": "42118907"},
    )

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "sin_tiquetes_para_checkin"


@pytest.mark.parametrize("rol", [Rol.ADMIN, Rol.ROOT])
def test_hu37_el_403_de_la_consulta_sale_antes_que_el_422_del_cuerpo(
    client_como: Callable[[Rol], TestClient], rol: Rol
):
    """Apéndice B: administrador y root reciben 403 en la consulta del check-in rápido aunque el
    cuerpo esté vacío."""
    respuesta = client_como(rol).post("/api/v1/checkin/consultas", json={})

    assert respuesta.status_code == 403
    assert respuesta.json()["error"]["codigo"] == "sin_permiso"


def test_hu37_el_codigo_de_reserva_puede_ser_null_en_la_consulta_por_documento():
    """HU-37, RNF-11: `TiqueteCheckin.codigo_reserva` admite `null` (consulta por documento)."""
    from app.modules.checkin.schemas import TiqueteCheckin

    tiquete = TiqueteCheckin(
        id=1,
        codigo_reserva=None,
        nombres="Laura",
        apellidos="Gómez",
        tipo_documento="CC",
        documento_enmascarado="****5921",
        clase="economica",
        silla="18C",
        numero_silla=88,
        checkin=False,
        cambio_de_silla_usado=False,
    )

    assert tiquete.model_dump()["codigo_reserva"] is None
