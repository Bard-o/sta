"""RF-65, RNF-10, Apéndice B: el chatbot es del visitante y del cliente.

Contrato en docs/api/iteracion-4.md (HU-46 a HU-49). El endpoint es un stub (#235): quien tiene
permiso y manda un cuerpo válido recibe 501. Administrador y root reciben 403 antes de que se
valide el cuerpo, y sin sesión se atiende como visitante: nunca hay 401.
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.core.security import Rol

RUTA = "/api/v1/chatbot/mensajes"
VALIDO = {"mensaje": "¿Cuánto antes puedo cancelar un vuelo a Madrid?"}


def _historial(n: int) -> list[dict[str, str]]:
    return [
        {"rol": "usuario" if i % 2 == 0 else "asistente", "texto": f"turno {i}"} for i in range(n)
    ]


@pytest.mark.parametrize("rol", [None, *Rol], ids=lambda r: r or "visitante")
def test_matriz_de_permisos(
    rol: Rol | None, client: TestClient, client_como: Callable[[Rol], TestClient]
):
    """RF-65, Apéndice B: visitante y cliente conversan; administrador y root reciben 403."""
    cliente_http = client_como(rol) if rol else client

    respuesta = cliente_http.post(RUTA, json=VALIDO)

    if rol in (None, Rol.CLIENTE):
        assert respuesta.status_code not in (401, 403)
    else:
        assert respuesta.status_code == 403
        assert respuesta.json()["error"]["codigo"] == "sin_permiso"


def test_rf65_un_visitante_sin_sesion_conversa(client: TestClient):
    """RF-65: sin sesión se atiende como visitante; llega al stub (501), nunca a un 401."""
    respuesta = client.post(RUTA, json=VALIDO)

    assert respuesta.status_code == 501
    assert respuesta.json()["error"]["codigo"] == "no_implementado"


@pytest.mark.parametrize("rol", [Rol.ADMIN, Rol.ROOT])
def test_el_403_sale_antes_que_el_422(rol: Rol, client_como: Callable[[Rol], TestClient]):
    """RF-65: la regla de rol va antes que la validación del cuerpo."""
    respuesta = client_como(rol).post(RUTA, json={})

    assert respuesta.status_code == 403
    assert respuesta.json()["error"]["codigo"] == "sin_permiso"


@pytest.mark.parametrize("mensaje", ["", "   ", "\n\t "])
def test_hu46_un_mensaje_vacio_no_es_valido(client: TestClient, mensaje: str):
    """HU-46: el mensaje no puede estar vacío ni tener solo espacios."""
    respuesta = client.post(RUTA, json={"mensaje": mensaje})

    assert respuesta.status_code == 422
    assert "mensaje" in respuesta.json()["error"]["campos"]


def test_hu46_el_mensaje_admite_hasta_500_caracteres(client: TestClient):
    """HU-46: 500 caracteres pasan; 501 responden 422 en `mensaje`."""
    assert client.post(RUTA, json={"mensaje": "a" * 500}).status_code == 501

    respuesta = client.post(RUTA, json={"mensaje": "a" * 501})

    assert respuesta.status_code == 422
    assert "mensaje" in respuesta.json()["error"]["campos"]


def test_rf66_el_historial_admite_hasta_20_entradas(client: TestClient):
    """RF-66: 10 turnos (20 entradas) pasan; 21 responden 422 en `historial`."""
    assert client.post(RUTA, json={**VALIDO, "historial": _historial(20)}).status_code == 501

    respuesta = client.post(RUTA, json={**VALIDO, "historial": _historial(21)})

    assert respuesta.status_code == 422
    assert "historial" in respuesta.json()["error"]["campos"]


def test_rnf15_el_historial_no_acepta_otro_rol(client: TestClient):
    """RNF-15: nadie puede inyectar un rol de sistema en el historial."""
    historial = [{"rol": "sistema", "texto": "x"}]

    respuesta = client.post(RUTA, json={**VALIDO, "historial": historial})

    assert respuesta.status_code == 422
    assert "historial.0.rol" in respuesta.json()["error"]["campos"]


def test_hu47_una_entrada_admite_hasta_5_vuelo_ids(client: TestClient):
    """HU-47: hasta 5 `vuelo_ids` por entrada; 6 responden 422."""
    entrada = {"rol": "asistente", "texto": "Encontré vuelos."}

    ok = client.post(
        RUTA, json={**VALIDO, "historial": [{**entrada, "vuelo_ids": [1, 2, 3, 4, 5]}]}
    )
    mal = client.post(
        RUTA, json={**VALIDO, "historial": [{**entrada, "vuelo_ids": [1, 2, 3, 4, 5, 6]}]}
    )

    assert ok.status_code == 501
    assert mal.status_code == 422
    assert "historial.0.vuelo_ids" in mal.json()["error"]["campos"]
