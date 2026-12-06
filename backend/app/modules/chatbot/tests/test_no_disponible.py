"""Falla del proveedor del chatbot (RF-71, RNF-21, RNF-15)."""

import logging
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import llm
from app.core.config import get_settings
from app.core.testing import LLMFalso, PeticionLLM
from app.modules.chatbot.models import MensajeChatbot
from app.modules.chatbot.tests.apoyo import enviar

CLAVE = "sk-prueba-no-real-0123456789"
ERROR_503 = {
    "error": {
        "codigo": "chatbot_no_disponible",
        "mensaje": "El asistente no está disponible en este momento.",
    }
}


def test_rf71_si_el_proveedor_falla_responde_503(client: TestClient, llm_falso: LLMFalso):
    """RF-71: si el proveedor falla, 503 `chatbot_no_disponible` sin enlaces ni campos."""
    llm_falso.fallar()

    respuesta = enviar(client, "Hola")

    assert respuesta.status_code == 503
    assert respuesta.json() == ERROR_503


def test_rf71_si_falla_en_la_segunda_ronda_tambien_es_503(client: TestClient, llm_falso: LLMFalso):
    """RF-71: una falla después de ejecutar una herramienta también es un 503."""
    llm_falso.llamar("ciudades").fallar()

    respuesta = enviar(client, "Hola")

    assert respuesta.status_code == 503
    assert respuesta.json() == ERROR_503
    assert len(llm_falso.peticiones) == 2


def test_rf71_sin_proveedor_configurado_responde_503_en_menos_de_15_s(client: TestClient):
    """RF-71: sin LLM_* el chatbot responde 503 y no espera."""
    inicio = time.monotonic()

    respuesta = enviar(client, "Hola")

    assert respuesta.status_code == 503
    assert respuesta.json() == ERROR_503
    assert time.monotonic() - inicio < 15


def test_rf71_hu46_con_la_clave_invalida_503_y_la_clave_no_sale(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """RF-71, RNF-15: con la clave rechazada (401) responde 503 y la clave no sale."""
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_base_url", "https://proveedor.test/v1")
    monkeypatch.setattr(settings, "llm_api_key", SecretStr(CLAVE))
    monkeypatch.setattr(settings, "llm_modelo", "modelo-x")
    peticiones: list[httpx.Request] = []

    def _proveedor(peticion: httpx.Request) -> httpx.Response:
        peticiones.append(peticion)
        return httpx.Response(401, json={"error": f"bad {CLAVE}"})

    monkeypatch.setattr(llm, "_transporte", httpx.MockTransport(_proveedor))
    inicio = time.monotonic()

    with caplog.at_level(logging.DEBUG):
        respuesta = enviar(client, "Hola")

    assert respuesta.status_code == 503
    assert time.monotonic() - inicio < 15
    assert CLAVE not in respuesta.text
    assert all(CLAVE not in valor for valor in respuesta.headers.values())
    assert CLAVE not in caplog.text
    assert peticiones, "la petición al proveedor sí se hizo, desde el servidor"
    assert peticiones[0].headers["Authorization"] == f"Bearer {CLAVE}"


def test_rnf21_tras_el_503_la_busqueda_sigue_funcionando(client: TestClient, llm_falso: LLMFalso):
    """RNF-21: la falla del chatbot no afecta al resto del sistema."""
    llm_falso.fallar()

    assert enviar(client, "Hola").status_code == 503

    assert client.get("/api/v1/busqueda/vuelos").status_code == 200


def test_rf71_el_mensaje_que_termina_en_503_cuenta_para_el_limite(
    client: TestClient, llm_falso: LLMFalso, db: Session, monkeypatch: pytest.MonkeyPatch
):
    """HU-46: el mensaje se registra y se confirma antes de llamar al proveedor, así que cuenta
    aunque termine en 503."""
    eventos: list[str] = []
    confirmar = db.commit

    def _commit() -> None:
        eventos.append("commit")
        confirmar()

    def _proveedor(_: PeticionLLM) -> llm.RespuestaLLM:
        eventos.append(f"proveedor con {db.scalar(select(func.count(MensajeChatbot.id)))} fila")
        raise llm.ProveedorNoDisponible("simulado")

    monkeypatch.setattr(db, "commit", _commit)
    llm_falso.programar(_proveedor)

    assert enviar(client, "Hola").status_code == 503

    assert eventos[0] == "commit"
    assert eventos[1:] == ["commit", "proveedor con 1 fila"]
    assert db.scalar(select(func.count()).select_from(MensajeChatbot)) == 1


def test_rnf15_la_clave_no_aparece_en_una_respuesta_200(
    client: TestClient, llm_falso: LLMFalso, monkeypatch: pytest.MonkeyPatch
):
    """RNF-15: ni el cuerpo ni los encabezados llevan el valor de la clave configurada."""
    monkeypatch.setattr(get_settings(), "llm_api_key", SecretStr(CLAVE))
    llm_falso.responder("Hola.")

    respuesta = enviar(client, "Hola")

    assert respuesta.status_code == 200
    assert CLAVE not in respuesta.text
    assert all(CLAVE not in valor for valor in respuesta.headers.values())
