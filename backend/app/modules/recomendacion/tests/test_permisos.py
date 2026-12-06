"""RNF-10, Apéndice B: las recomendaciones son solo del cliente.

Matriz del contrato en docs/api/iteracion-4.md (HU-44). El endpoint es un stub (#234): el
cliente llega a él y recibe 501, y nadie más pasa de la dependencia de rol.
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
        assert respuesta.status_code not in (401, 403)
    else:
        esperado, codigo = (401, "no_autenticado") if rol is None else (403, "sin_permiso")
        assert respuesta.status_code == esperado
        assert respuesta.json()["error"]["codigo"] == codigo


def test_hu44_el_cliente_llega_al_stub(client_como: Callable[[Rol], TestClient]):
    """HU-44: mientras no exista la implementación (#234), el cliente recibe 501."""
    respuesta = client_como(Rol.CLIENTE).get(RUTA)

    assert respuesta.status_code == 501
    assert respuesta.json()["error"]["codigo"] == "no_implementado"
