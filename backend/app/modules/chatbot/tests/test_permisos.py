"""RF-65, RNF-10, Apéndice B: el chatbot es del visitante y del cliente.

Contrato en docs/api/iteracion-4.md (HU-46 a HU-49). Quien tiene permiso y manda un cuerpo válido
recibe 200 (con `llm_falso`: ningún test sale a la red). Administrador y root reciben 403 antes de
que se valide el cuerpo, y sin sesión se atiende como visitante: nunca hay 401.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.security import Rol
from app.core.testing import LLMFalso
from app.modules.chatbot.schemas import EnlaceChatbot, RespuestaChatbot

RUTA = "/api/v1/chatbot/mensajes"
VALIDO = {"mensaje": "¿Cuánto antes puedo cancelar un vuelo a Madrid?"}


def _historial(n: int) -> list[dict[str, str]]:
    return [
        {"rol": "usuario" if i % 2 == 0 else "asistente", "texto": f"turno {i}"} for i in range(n)
    ]


@pytest.mark.parametrize("rol", [None, *Rol], ids=lambda r: r or "visitante")
def test_matriz_de_permisos(
    rol: Rol | None,
    client: TestClient,
    client_como: Callable[[Rol], TestClient],
    llm_falso: LLMFalso,
):
    """RF-65, Apéndice B: visitante y cliente conversan; administrador y root reciben 403."""
    llm_falso.responder("Hola.")
    cliente_http = client_como(rol) if rol else client

    respuesta = cliente_http.post(RUTA, json=VALIDO)

    if rol in (None, Rol.CLIENTE):
        assert respuesta.status_code == 200
    else:
        assert respuesta.status_code == 403
        assert respuesta.json()["error"]["codigo"] == "sin_permiso"
        assert llm_falso.peticiones == []


def test_rf65_un_visitante_sin_sesion_conversa(client: TestClient, llm_falso: LLMFalso):
    """RF-65: sin sesión se atiende como visitante, nunca con un 401."""
    llm_falso.responder("Hola.")

    respuesta = client.post(RUTA, json=VALIDO)

    assert respuesta.status_code == 200
    assert respuesta.json()["texto"] == "Hola."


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


def test_hu46_el_mensaje_admite_hasta_500_caracteres(client: TestClient, llm_falso: LLMFalso):
    """HU-46: 500 caracteres pasan; 501 responden 422 en `mensaje`."""
    llm_falso.responder("Hola.")
    assert client.post(RUTA, json={"mensaje": "a" * 500}).status_code == 200

    respuesta = client.post(RUTA, json={"mensaje": "a" * 501})

    assert respuesta.status_code == 422
    assert "mensaje" in respuesta.json()["error"]["campos"]


def test_rf66_el_historial_admite_hasta_20_entradas(client: TestClient, llm_falso: LLMFalso):
    """RF-66: 10 turnos (20 entradas) pasan; 21 responden 422 en `historial`."""
    llm_falso.responder("Hola.")
    assert client.post(RUTA, json={**VALIDO, "historial": _historial(20)}).status_code == 200

    respuesta = client.post(RUTA, json={**VALIDO, "historial": _historial(21)})

    assert respuesta.status_code == 422
    assert "historial" in respuesta.json()["error"]["campos"]


def test_rnf15_el_historial_no_acepta_otro_rol(client: TestClient):
    """RNF-15: nadie puede inyectar un rol de sistema en el historial."""
    historial = [{"rol": "sistema", "texto": "x"}]

    respuesta = client.post(RUTA, json={**VALIDO, "historial": historial})

    assert respuesta.status_code == 422
    assert "historial.0.rol" in respuesta.json()["error"]["campos"]


def test_hu47_una_entrada_admite_hasta_5_vuelo_ids(client: TestClient, llm_falso: LLMFalso):
    """HU-47: hasta 5 `vuelo_ids` por entrada; 6 responden 422."""
    llm_falso.responder("Hola.")
    entrada = {"rol": "asistente", "texto": "Encontré vuelos."}

    ok = client.post(
        RUTA, json={**VALIDO, "historial": [{**entrada, "vuelo_ids": [1, 2, 3, 4, 5]}]}
    )
    mal = client.post(
        RUTA, json={**VALIDO, "historial": [{**entrada, "vuelo_ids": [1, 2, 3, 4, 5, 6]}]}
    )

    assert ok.status_code == 200
    assert mal.status_code == 422
    assert "historial.0.vuelo_ids" in mal.json()["error"]["campos"]


def test_rf66_el_historial_admite_hasta_8000_caracteres_en_total(
    client: TestClient, llm_falso: LLMFalso
):
    """RF-66: 4 entradas de 2000 caracteres (8000) pasan; un carácter más responde 422."""
    llm_falso.responder("Hola.")
    entrada = {"rol": "usuario", "texto": "a" * 2000}
    ok = client.post(RUTA, json={**VALIDO, "historial": [entrada] * 4})
    mal = client.post(
        RUTA, json={**VALIDO, "historial": [entrada] * 4 + [{**entrada, "texto": "b"}]}
    )

    assert ok.status_code == 200
    assert mal.status_code == 422
    assert mal.json()["error"]["campos"]["historial"] == "Es demasiado largo."


def test_rnf15_cada_entrada_del_historial_admite_hasta_2000_caracteres(
    client: TestClient, llm_falso: LLMFalso
):
    """RNF-15: 2000 caracteres pasan; 2001 o un texto en blanco responden 422 en esa entrada."""
    llm_falso.responder("Hola.")
    entrada = {"rol": "asistente", "texto": "a" * 2000}
    assert client.post(RUTA, json={**VALIDO, "historial": [entrada]}).status_code == 200

    for texto in ("a" * 2001, "   "):
        respuesta = client.post(RUTA, json={**VALIDO, "historial": [{**entrada, "texto": texto}]})

        assert respuesta.status_code == 422
        assert "historial.0.texto" in respuesta.json()["error"]["campos"]


def test_rf65_con_la_sesion_vencida_se_atiende_como_visitante(
    client: TestClient, crear_usuario: Callable[..., Any], llm_falso: LLMFalso
):
    """RF-65: una cookie vencida o inválida es un visitante: se atiende (200), nunca un 401."""
    llm_falso.responder("Hola.").responder("Hola.")
    usuario = crear_usuario(Rol.CLIENTE)
    settings = get_settings()
    hace_una_hora = datetime.now(UTC) - timedelta(hours=1)
    vencido = jwt.encode(
        {
            "sub": str(usuario.id),
            "rol": "cliente",
            "sv": 0,
            "iat": hace_una_hora,
            "exp": hace_una_hora + timedelta(minutes=30),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )

    for cookie in (vencido, "no-es-un-token"):
        respuesta = client.post(
            RUTA, json=VALIDO, headers={"Cookie": f"{settings.cookie_name}={cookie}"}
        )

        assert respuesta.status_code == 200
        assert respuesta.json()["texto"] == "Hola."


def _respuesta(**cambios: Any) -> dict[str, Any]:
    return {"texto": "Hola.", "vuelos": [], "enlaces": [], **cambios}


@pytest.mark.parametrize(
    "cambios",
    [
        {"texto": ""},
        {"texto": "a" * 2001},
        {"enlaces": [{"tipo": "login", "texto": "Iniciar sesión", "ruta": "/login"}] * 4},
    ],
    ids=["texto vacío", "texto largo", "4 enlaces"],
)
def test_rf69_la_respuesta_respeta_sus_topes(cambios: dict[str, Any]):
    """RF-69: `texto` va de 1 a 2000 caracteres y `enlaces` tiene hasta 3."""
    with pytest.raises(ValidationError):
        RespuestaChatbot.model_validate(_respuesta(**cambios))


@pytest.mark.parametrize(
    "ruta",
    [
        "/buscar",
        "/buscar?origen=PEI&destino=BOG&fecha_desde=2027-04-15&fecha_hasta=2027-04-15",
        "/vuelos/131",
        "/check-in",
        "/noticias",
        "/mis-viajes",
        "/monedero",
        "/muro?escribir=1",
        "/registro",
        "/login",
    ],
)
def test_rf69_las_rutas_permitidas_son_validas(ruta: str):
    """RF-69, RNF-15: cada ruta de la lista permitida pasa el patrón del schema."""
    assert EnlaceChatbot(tipo="login", texto="x", ruta=ruta).ruta == ruta


@pytest.mark.parametrize(
    "ruta",
    ["https://ejemplo.com", "//ejemplo.com", "/admin/vuelos", "/vuelos/0", "/vuelos/1/x", "/muro"],
)
def test_rf69_una_ruta_fuera_de_la_lista_no_es_valida(ruta: str):
    """RF-69, RNF-15: el modelo nunca coloca una ruta externa o de otra pantalla."""
    with pytest.raises(ValidationError):
        EnlaceChatbot(tipo="login", texto="x", ruta=ruta)
