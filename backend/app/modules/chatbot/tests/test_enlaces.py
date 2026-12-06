"""Enlaces del chatbot: solo la lista permitida del rol (HU-46; RF-69, RNF-15).

El modelo elige un `tipo`; el servidor arma la `ruta`. Todos los tests usan `llm_falso`.
"""

import re
from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import Rol
from app.core.testing import LLMFalso
from app.modules.chatbot import service
from app.modules.chatbot.schemas import PATRON_RUTA
from app.modules.chatbot.tests.apoyo import (
    crear_vuelo_publico,
    definicion,
    enviar,
    resultado_de_herramienta,
)


def _enlace(tipo: str, texto: str, ruta: str) -> dict[str, str]:
    return {"tipo": tipo, "texto": texto, "ruta": ruta}


def test_rf69_el_visitante_solo_recibe_enlaces_de_visitante(
    client: TestClient, llm_falso: LLMFalso
):
    """RF-69: un visitante no recibe `muro` ni `mis_viajes`, ni rutas que invente el modelo."""
    llm_falso.llamar(
        "ofrecer_enlaces", {"tipos": ["login", "muro", "mis_viajes", "admin", "https://x.com"]}
    ).responder("Inicia sesión.")

    cuerpo = enviar(client, "¿Cuáles son mis reservas?").json()

    assert cuerpo["enlaces"] == [_enlace("login", "Iniciar sesión", "/login")]
    resultado = resultado_de_herramienta(llm_falso)
    assert resultado["ignorados"] == ["muro", "mis_viajes", "admin", "https://x.com"]


def test_rf69_el_visitante_puede_recibir_registro_y_los_comunes(
    client: TestClient, llm_falso: LLMFalso
):
    """RF-69: un visitante recibe `registro`, `check_in`, `noticias` y `buscar`."""
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["registro", "check_in", "noticias"]}).responder(
        "Crea tu cuenta."
    )

    cuerpo = enviar(client, "Quiero escribirles una queja").json()

    assert cuerpo["enlaces"] == [
        _enlace("registro", "Crear cuenta", "/registro"),
        _enlace("check_in", "Hacer check-in", "/check-in"),
        _enlace("noticias", "Ver noticias y promociones", "/noticias"),
    ]


def test_rf69_el_cliente_no_recibe_login_ni_registro(
    client_como: Callable[[Rol], TestClient], llm_falso: LLMFalso
):
    """RF-69: un cliente no recibe `login` ni `registro`; sí `monedero`, `mis_viajes` y `muro`."""
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["login", "registro", "monedero"]}).responder(
        "Mira tu monedero."
    )
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["muro", "mis_viajes"]}).responder("Listo.")
    cliente = client_como(Rol.CLIENTE)

    primero = enviar(cliente, "¿Mi saldo?").json()
    segundo = enviar(cliente, "Quiero quejarme").json()

    assert primero["enlaces"] == [_enlace("monedero", "Ver mi monedero", "/monedero")]
    assert segundo["enlaces"] == [
        _enlace("muro", "Escribir en mi muro", "/muro?escribir=1"),
        _enlace("mis_viajes", "Ver mis viajes", "/mis-viajes"),
    ]


def test_rf69_una_ruta_escrita_en_el_texto_nunca_sale_en_enlaces(
    client: TestClient, llm_falso: LLMFalso
):
    """RF-69, RNF-15: el servidor no saca enlaces del texto del modelo."""
    llm_falso.responder("Entra a /admin/vuelos o https://evil.test")

    cuerpo = enviar(client, "¿Dónde administro?").json()

    assert cuerpo["texto"] == "Entra a /admin/vuelos o https://evil.test"
    assert cuerpo["enlaces"] == []


def test_rf69_como_maximo_3_enlaces_y_todos_cumplen_el_patron(
    client: TestClient, llm_falso: LLMFalso, db: Session
):
    """RF-69: hasta 3 enlaces, sin repetir tipo, y todos cumplen el patrón de rutas."""
    crear_vuelo_publico(db)
    llm_falso.llamar("buscar_vuelos", {"origen": "PEI", "destino": "BOG"})
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["check_in", "noticias", "buscar"]})
    llm_falso.responder("Listo.")

    enlaces = enviar(client, "Búscame vuelos").json()["enlaces"]

    assert [e["tipo"] for e in enlaces] == ["vuelo", "buscar", "check_in"]
    assert all(re.fullmatch(PATRON_RUTA, e["ruta"]) for e in enlaces)


def test_rf69_un_enlace_vuelo_solo_apunta_a_un_vuelo_de_vuelos(
    client: TestClient, llm_falso: LLMFalso
):
    """RF-69: el modelo no puede pedir un enlace `vuelo`: solo sale de una tarjeta."""
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["vuelo"]}).responder("Listo.")

    cuerpo = enviar(client, "Ábreme un vuelo").json()

    assert cuerpo["enlaces"] == []
    assert resultado_de_herramienta(llm_falso)["ignorados"] == ["vuelo"]


def test_rf69_tipos_con_un_formato_raro_no_rompen_la_respuesta(
    client: TestClient, llm_falso: LLMFalso
):
    """RF-69: `tipos` que no es una lista, o con elementos que no son texto, se ignora."""
    llm_falso.llamar("ofrecer_enlaces", {"tipos": "login"})
    llm_falso.llamar("ofrecer_enlaces", {"tipos": [["login"], {"a": 1}, None, 3]})
    llm_falso.responder("Listo.")

    respuesta = enviar(client, "Hola")

    assert respuesta.status_code == 200
    assert respuesta.json()["enlaces"] == []


def test_rf69_el_enum_de_ofrecer_enlaces_depende_del_rol(
    client: TestClient, client_como: Callable[[Rol], TestClient], llm_falso: LLMFalso
):
    """RF-69: la herramienta solo ofrece al modelo los `tipo` de la lista del rol."""
    llm_falso.responder("Hola.").responder("Hola.")

    enviar(client, "Hola")
    enviar(client_como(Rol.CLIENTE), "Hola")

    def tipos(peticion: int) -> list[str]:
        parametros = definicion(llm_falso, "ofrecer_enlaces", peticion).parametros
        return parametros["properties"]["tipos"]["items"]["enum"]

    assert tipos(0) == list(service.ENLACES_VISITANTE)
    assert tipos(1) == list(service.ENLACES_CLIENTE)
    assert "vuelo" not in tipos(0) + tipos(1)
