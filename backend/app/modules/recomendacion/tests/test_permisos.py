"""RNF-10, Apéndice B: las recomendaciones son solo del cliente.

Matriz del contrato en docs/api/iteracion-4.md (HU-44).
"""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.core.security import Rol

RUTA = "/api/v1/recomendaciones"


@pytest.mark.parametrize("rol", [None, *Rol], ids=lambda r: r or "visitante")
def test_matriz_de_permisos(
    rol: Rol | None, client: TestClient, client_como: Callable[[Rol], TestClient]
):
    # Apéndice B: ver recomendaciones es del cliente; el visitante recibe 401 y el
    # administrador y el root, 403.
    cliente_http = client_como(rol) if rol else client

    respuesta = cliente_http.get(RUTA)

    if rol == Rol.CLIENTE:
        assert respuesta.status_code == 200
    else:
        esperado, codigo = (401, "no_autenticado") if rol is None else (403, "sin_permiso")
        assert respuesta.status_code == esperado
        assert respuesta.json()["error"]["codigo"] == codigo


def test_rf64_hu44_cliente_recien_registrado_recibe_sin_historial(
    client_como: Callable[[Rol], TestClient],
):
    """HU-44 · RF-64: un cliente recién registrado recibe `sin_historial`."""
    respuesta = client_como(Rol.CLIENTE).get(RUTA)

    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "sin_historial", "recomendaciones": []}
