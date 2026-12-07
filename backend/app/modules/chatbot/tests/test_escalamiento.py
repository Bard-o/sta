"""Escalamiento al muro (HU-49; RF-57, RF-70).

El modelo no escribe rutas: pide el enlace con `ofrecer_enlaces` y el servidor arma la ruta
según el rol. Todos los tests usan `llm_falso` (sin red).
"""

from collections.abc import Callable

from fastapi.testclient import TestClient

from app.core.security import Rol
from app.core.testing import LLMFalso, PeticionLLM
from app.modules.chatbot.tests.apoyo import enviar

QUEJA = "Mi vuelo de ayer salió tarde y quiero poner una queja"


def _sistema(peticion: PeticionLLM) -> str:
    assert peticion.mensajes[0].rol == "system"
    return peticion.mensajes[0].contenido


def _enlace(tipo: str, texto: str, ruta: str) -> dict[str, str]:
    return {"tipo": tipo, "texto": texto, "ruta": ruta}


def test_hu49_rf70_el_cliente_que_se_queja_de_un_vuelo_realizado_recibe_su_muro(
    client_como: Callable[[Rol], TestClient], llm_falso: LLMFalso
):
    """HU-49, RF-70: ante una queja, el chatbot le ofrece al cliente el enlace a su muro."""
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["muro"]}).responder(
        "Lamento lo del vuelo. Una persona del equipo te va a atender por tu muro."
    )

    cuerpo = enviar(client_como(Rol.CLIENTE), QUEJA).json()

    assert cuerpo["enlaces"] == [_enlace("muro", "Escribir en mi muro", "/muro?escribir=1")]
    assert cuerpo["vuelos"] == []


def test_hu49_el_visitante_en_la_misma_situacion_recibe_la_invitacion_a_registrarse(
    client: TestClient, llm_falso: LLMFalso
):
    """HU-49: a un visitante se le invita a crear una cuenta para poder usar el muro."""
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["registro"]}).responder(
        "Para escribir en el muro necesitas una cuenta. Puedes crear una gratis."
    )

    cuerpo = enviar(client, QUEJA).json()

    assert cuerpo["enlaces"] == [_enlace("registro", "Crear cuenta", "/registro")]
    assert cuerpo["vuelos"] == []


def test_hu49_una_pregunta_que_no_sabe_responder_sugiere_el_muro_sin_inventar(
    client_como: Callable[[Rol], TestClient], llm_falso: LLMFalso
):
    """HU-49: si no sabe la respuesta, ofrece el muro; no arma vuelos ni datos inventados."""
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["muro"]}).responder(
        "No tengo esa información. Una persona del equipo puede ayudarte por tu muro."
    )

    cuerpo = enviar(client_como(Rol.CLIENTE), "¿Puedo llevar a mi gato?").json()

    assert cuerpo["vuelos"] == []
    assert [e["tipo"] for e in cuerpo["enlaces"]] == ["muro"]


def test_hu49_las_instrucciones_explican_el_escalamiento_y_la_ruta_de_cada_rol(
    client: TestClient,
    client_como: Callable[[Rol], TestClient],
    llm_falso: LLMFalso,
):
    """HU-49, RF-70: las instrucciones escalan al muro o al registro según el rol."""
    llm_falso.responder("Hola.").responder("Hola.")

    enviar(client, QUEJA)
    enviar(client_como(Rol.CLIENTE), QUEJA)

    sistema_visitante = _sistema(llm_falso.peticiones[0])
    sistema_cliente = _sistema(llm_falso.peticiones[1])
    assert "Escalamiento" in sistema_visitante
    assert "crear una cuenta con ofrecer_enlaces" in sistema_visitante
    assert "registro" in sistema_visitante
    assert "ofrécele su muro con ofrecer_enlaces" in sistema_cliente
    # Cada rol solo ve su ruta: el visitante no puede escribir en el muro sin cuenta.
    assert "ofrécele su muro" not in sistema_visitante
    assert "crear una cuenta con ofrecer_enlaces" not in sistema_cliente


def test_hu49_las_instrucciones_piden_el_enlace_en_el_mismo_mensaje_que_lo_anuncia(
    client: TestClient, client_como: Callable[[Rol], TestClient], llm_falso: LLMFalso
):
    """HU-49: el modelo debe llamar ofrecer_enlaces antes de decir que deja un enlace."""
    llm_falso.responder("Hola.").responder("Hola.")

    enviar(client, QUEJA)
    enviar(client_como(Rol.CLIENTE), QUEJA)

    frase = "Llama ofrecer_enlaces en ese mismo mensaje, antes de responder"
    for peticion in llm_falso.peticiones:
        assert frase in _sistema(peticion)
