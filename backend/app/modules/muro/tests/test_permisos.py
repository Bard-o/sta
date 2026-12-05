"""RNF-10, Apéndice B: el muro es solo del cliente y la bandeja solo del administrador.

Matriz del contrato en docs/api/iteracion-3.md (HU-41 a HU-43). El root no tiene acceso a la
bandeja. Los roles permitidos pueden recibir 404 si el recurso no existe, pero nunca 401 ni 403.
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.core.security import Rol

CLIENTE = (Rol.CLIENTE,)
ADMIN = (Rol.ADMIN,)

ENDPOINTS: list[tuple[str, str, dict[str, object], tuple[Rol, ...]]] = [
    ("GET", "/api/v1/muro", {}, CLIENTE),
    ("POST", "/api/v1/muro/mensajes", {"tipo": "queja", "texto": "Hola"}, CLIENTE),
    ("GET", "/api/v1/muros/mensajes", {}, ADMIN),
    ("GET", "/api/v1/muros/clientes/1", {}, ADMIN),
    ("POST", "/api/v1/muros/mensajes/1/respuestas", {"texto": "Hola"}, ADMIN),
]


@pytest.mark.parametrize("rol", [None, *Rol], ids=lambda r: r or "visitante")
def test_matriz_de_permisos(
    rol: Rol | None, client: TestClient, client_como: Callable[[Rol], TestClient]
):
    # Apéndice B: escribir en el muro es del cliente; la bandeja y las respuestas, del
    # administrador. Ni el administrador escribe en un muro ni el root entra a la bandeja.
    cliente_http = client_como(rol) if rol else client
    for metodo, ruta, cuerpo, permitidos in ENDPOINTS:
        respuesta = cliente_http.request(metodo, ruta, json=cuerpo)
        if rol in permitidos:
            assert respuesta.status_code not in (401, 403), f"{metodo} {ruta} como {rol}"
        else:
            esperado, codigo = (401, "no_autenticado") if rol is None else (403, "sin_permiso")
            assert respuesta.status_code == esperado, f"{metodo} {ruta} como {rol}"
            assert respuesta.json()["error"]["codigo"] == codigo, f"{metodo} {ruta} como {rol}"


@pytest.mark.parametrize(
    ("metodo", "ruta"),
    [
        ("PUT", "/api/v1/muro/mensajes/1"),
        ("PATCH", "/api/v1/muro/mensajes/1"),
        ("DELETE", "/api/v1/muro/mensajes/1"),
        ("PUT", "/api/v1/muros/mensajes/1/respuestas/1"),
        ("DELETE", "/api/v1/muros/mensajes/1/respuestas/1"),
    ],
)
def test_hu41_los_mensajes_y_las_respuestas_no_se_editan_ni_se_borran(
    client_como: Callable[[Rol], TestClient], metodo: str, ruta: str
):
    """HU-41, HU-43: no hay endpoint para editar ni borrar un mensaje o una respuesta."""
    rol = Rol.ADMIN if "/muros/" in ruta else Rol.CLIENTE

    respuesta = client_como(rol).request(metodo, ruta, json={})

    assert respuesta.status_code in (404, 405)


@pytest.mark.parametrize("texto", ["", "   ", "\n\t "])
def test_hu41_un_texto_vacio_o_de_espacios_responde_422(
    client_como: Callable[[Rol], TestClient], texto: str
):
    """HU-41: el cliente que publica un texto vacío o de puros espacios recibe 422 con
    `campos.texto`."""
    respuesta = client_como(Rol.CLIENTE).post(
        "/api/v1/muro/mensajes", json={"tipo": "queja", "texto": texto}
    )

    assert respuesta.status_code == 422
    assert "texto" in respuesta.json()["error"]["campos"]


def test_hu41_un_texto_de_mas_de_2000_caracteres_responde_422(
    client_como: Callable[[Rol], TestClient],
):
    """HU-41: el mensaje admite hasta 2000 caracteres."""
    respuesta = client_como(Rol.CLIENTE).post(
        "/api/v1/muro/mensajes", json={"tipo": "queja", "texto": "a" * 2001}
    )

    assert respuesta.status_code == 422
    assert "texto" in respuesta.json()["error"]["campos"]


def test_hu41_el_tipo_es_obligatorio(client_como: Callable[[Rol], TestClient]):
    """HU-41: sin tipo, 422 con `campos.tipo`."""
    respuesta = client_como(Rol.CLIENTE).post("/api/v1/muro/mensajes", json={"texto": "Hola"})

    assert respuesta.status_code == 422
    assert "tipo" in respuesta.json()["error"]["campos"]


def test_hu41_un_texto_con_html_es_valido_y_se_guarda_tal_cual(
    client_como: Callable[[Rol], TestClient],
):
    """HU-41, RNF-11: el HTML no se rechaza ni se escapa; se devuelve tal cual."""
    texto = "<script>alert(1)</script>"
    respuesta = client_como(Rol.CLIENTE).post(
        "/api/v1/muro/mensajes",
        json={"tipo": "peticion", "texto": texto},
    )

    assert respuesta.status_code == 201
    assert respuesta.json()["texto"] == texto


def test_hu41_el_403_sale_antes_que_el_422_del_cuerpo(client_como: Callable[[Rol], TestClient]):
    """RNF-10, Apéndice B: un administrador que escribe en el muro con un cuerpo vacío recibe 403,
    no 422: la regla de rol va en una dependencia."""
    respuesta = client_como(Rol.ADMIN).post("/api/v1/muro/mensajes", json={})

    assert respuesta.status_code == 403
    assert respuesta.json()["error"]["codigo"] == "sin_permiso"


def test_hu43_el_root_con_un_cuerpo_invalido_recibe_403(
    client_como: Callable[[Rol], TestClient],
):
    """RNF-10: el root no responde mensajes: 403 aunque el cuerpo no sea válido."""
    respuesta = client_como(Rol.ROOT).post(
        "/api/v1/muros/mensajes/1/respuestas", json={"texto": "   "}
    )

    assert respuesta.status_code == 403
    assert respuesta.json()["error"]["codigo"] == "sin_permiso"
