"""Adaptador del modelo de lenguaje (issue #230: RNF-26, RF-71, RNF-15).

Ninguna prueba sale a la red: un httpx.MockTransport reemplaza al proveedor, salvo la que usa un
socket local que acepta y nunca responde.
"""

import json
import logging
import socket
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core import llm
from app.core.config import get_settings

CLAVE = "sk-prueba-230-no-es-real"
BASE = "https://llm.test/api/v1"
PRINCIPAL = "principal/modelo"
RESPALDOS = ("respaldo/uno", "respaldo/dos")
EXTRA = {"reasoning": {"enabled": False}}

Manejador = Callable[[httpx.Request], httpx.Response]


def ok(
    texto: str = "Hola",
    modelo: str | None = None,
    usage: dict[str, Any] | None = None,
    **mensaje: Any,
) -> httpx.Response:
    cuerpo: dict[str, Any] = {"choices": [{"message": {"role": "assistant", "content": texto}}]}
    cuerpo["choices"][0]["message"].update(mensaje)
    if modelo is not None:
        cuerpo["model"] = modelo
    if usage is not None:
        cuerpo["usage"] = usage
    return httpx.Response(200, json=cuerpo)


def modelo_de(peticion: httpx.Request) -> str:
    return json.loads(peticion.content)["model"]


def cuerpo_de(peticion: httpx.Request) -> dict[str, Any]:
    return json.loads(peticion.content)


class Servidor:
    """Proveedor simulado: cada modelo responde lo que diga `por_modelo`; el resto, un texto."""

    def __init__(self) -> None:
        self.peticiones: list[httpx.Request] = []
        self.por_modelo: dict[str, Manejador] = {}

    def __call__(self, peticion: httpx.Request) -> httpx.Response:
        self.peticiones.append(peticion)
        manejador = self.por_modelo.get(modelo_de(peticion))
        return manejador(peticion) if manejador else ok("Hola")

    @property
    def modelos(self) -> list[str]:
        return [modelo_de(p) for p in self.peticiones]


@pytest.fixture(autouse=True)
def _logger_activo() -> None:
    # alembic/env.py llama a logging.config.fileConfig al migrar y apaga los loggers que ya
    # existían (por eso test_mail.py y test_planificador.py hacen lo mismo).
    llm.logger.disabled = False


@pytest.fixture
def configurado(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_base_url", BASE)
    monkeypatch.setattr(settings, "llm_api_key", SecretStr(CLAVE))
    monkeypatch.setattr(settings, "llm_modelo", PRINCIPAL)
    monkeypatch.setattr(settings, "llm_modelos_respaldo", RESPALDOS)
    monkeypatch.setattr(settings, "llm_parametros_extra", EXTRA)


@pytest.fixture
def servidor(configurado: None, monkeypatch: pytest.MonkeyPatch) -> Servidor:
    simulado = Servidor()
    monkeypatch.setattr(llm, "_transporte", httpx.MockTransport(simulado))
    return simulado


def pregunta(texto: str = "hola") -> list[llm.Mensaje]:
    return [llm.Mensaje.usuario(texto)]


def test_rnf26_la_peticion_va_al_endpoint_compatible_con_openai(servidor: Servidor) -> None:
    """RNF-26: POST {base}/chat/completions con la clave, el modelo, los mensajes y las tools."""
    servidor.por_modelo[PRINCIPAL] = lambda _: ok(
        "Hola, soy el asistente",
        modelo="proveedor/modelo-exacto",
        usage={"prompt_tokens": 12, "completion_tokens": 5, "cost": 0.0001},
    )
    herramienta = llm.Herramienta(
        "buscar_vuelos",
        "Busca vuelos.",
        {"type": "object", "properties": {"origen": {"type": "string"}}},
    )

    respuesta = llm.completar(
        [llm.Mensaje.sistema("Eres un asistente."), llm.Mensaje.usuario("hola")],
        herramientas=[herramienta],
    )

    assert len(servidor.peticiones) == 1
    peticion = servidor.peticiones[0]
    assert peticion.method == "POST"
    assert str(peticion.url) == f"{BASE}/chat/completions"
    assert peticion.headers["Authorization"] == f"Bearer {CLAVE}"
    assert cuerpo_de(peticion) == {
        "model": PRINCIPAL,
        "messages": [
            {"role": "system", "content": "Eres un asistente."},
            {"role": "user", "content": "hola"},
        ],
        "max_tokens": 600,
        "reasoning": {"enabled": False},
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "buscar_vuelos",
                    "description": "Busca vuelos.",
                    "parameters": {
                        "type": "object",
                        "properties": {"origen": {"type": "string"}},
                    },
                },
            }
        ],
    }
    assert respuesta == llm.RespuestaLLM(
        texto="Hola, soy el asistente",
        modelo="proveedor/modelo-exacto",
        tokens_entrada=12,
        tokens_salida=5,
        costo_usd=0.0001,
    )


def test_rnf26_max_tokens_de_la_llamada_manda_sobre_el_de_la_configuracion(
    servidor: Servidor,
) -> None:
    """RNF-26: `max_tokens` de `completar` reemplaza a LLM_MAX_TOKENS."""
    llm.completar(pregunta(), max_tokens=50)
    assert cuerpo_de(servidor.peticiones[0])["max_tokens"] == 50


@pytest.mark.parametrize("campo", ["llm_base_url", "llm_api_key", "llm_modelo"])
def test_rf71_sin_configuracion_lanza_proveedor_no_disponible_sin_salir_a_la_red(
    servidor: Servidor, monkeypatch: pytest.MonkeyPatch, campo: str
) -> None:
    """RF-71: sin URL, clave o modelo el chatbot no está disponible y no hay peticiones."""
    monkeypatch.setattr(get_settings(), campo, None)
    with pytest.raises(llm.ProveedorNoDisponible) as error:
        llm.completar(pregunta())
    assert "LLM_API_KEY" in error.value.motivo
    assert servidor.peticiones == []


def test_rf71_un_429_del_principal_usa_el_respaldo(servidor: Servidor) -> None:
    """RF-71: si el principal responde 429, se usa el siguiente modelo y la respuesta llega."""
    servidor.por_modelo[PRINCIPAL] = lambda _: httpx.Response(429, json={"error": "cupo"})
    respuesta = llm.completar(pregunta())
    assert servidor.modelos == [PRINCIPAL, "respaldo/uno"]
    assert respuesta.texto == "Hola"
    assert respuesta.modelo == "respaldo/uno"


def _lanza(excepcion: type[httpx.HTTPError]) -> Manejador:
    def _manejador(peticion: httpx.Request) -> httpx.Response:
        raise excepcion("simulado", request=peticion)

    return _manejador


@pytest.mark.parametrize(
    "fallo",
    [
        pytest.param(lambda _: httpx.Response(500), id="http-500"),
        pytest.param(lambda _: httpx.Response(502), id="http-502"),
        pytest.param(lambda _: httpx.Response(503), id="http-503"),
        pytest.param(lambda _: httpx.Response(402), id="http-402-sin-credito"),
        pytest.param(lambda _: httpx.Response(404), id="http-404-modelo-retirado"),
        pytest.param(lambda _: httpx.Response(400), id="http-400"),
        pytest.param(_lanza(httpx.ReadTimeout), id="tiempo-agotado"),
        pytest.param(_lanza(httpx.ConnectError), id="error-de-conexion"),
        pytest.param(lambda _: ok(""), id="contenido-vacio"),
        pytest.param(lambda _: ok(None, reasoning="pienso un rato"), id="solo-razonamiento"),
        pytest.param(lambda _: httpx.Response(200, json={"error": {"code": 1}}), id="sin-choices"),
        pytest.param(lambda _: httpx.Response(200, content=b"<html>"), id="no-es-json"),
    ],
)
def test_rf71_cada_falla_del_principal_pasa_al_siguiente_modelo(
    servidor: Servidor, fallo: Manejador
) -> None:
    """RF-71: 429, 5xx, otro error HTTP, tiempo agotado, conexión o respuesta vacía → respaldo."""
    servidor.por_modelo[PRINCIPAL] = fallo
    respuesta = llm.completar(pregunta())
    assert servidor.modelos == [PRINCIPAL, "respaldo/uno"]
    assert respuesta.modelo == "respaldo/uno"


@pytest.mark.parametrize("estado", [401, 403])
def test_rf71_una_clave_rechazada_se_detiene_tras_una_sola_peticion(
    servidor: Servidor, estado: int
) -> None:
    """RF-71: con 401 o 403 la clave no sirve para ningún modelo: no se prueban los respaldos."""
    servidor.por_modelo[PRINCIPAL] = lambda _: httpx.Response(estado, json={"error": CLAVE})
    with pytest.raises(llm.ProveedorNoDisponible) as error:
        llm.completar(pregunta())
    assert len(servidor.peticiones) == 1
    assert "LLM_API_KEY" in error.value.motivo
    assert [i.motivo for i in error.value.intentos] == [f"HTTP {estado}"]


def test_rf71_si_nadie_responde_lanza_con_el_motivo_de_cada_modelo(servidor: Servidor) -> None:
    """RF-71: sin respuesta de ningún modelo, `intentos` los lista en orden con su motivo."""
    servidor.por_modelo[PRINCIPAL] = lambda _: httpx.Response(503)
    servidor.por_modelo["respaldo/uno"] = lambda _: httpx.Response(429)
    servidor.por_modelo["respaldo/dos"] = _lanza(httpx.ReadTimeout)
    with pytest.raises(llm.ProveedorNoDisponible) as error:
        llm.completar(pregunta())
    assert [(i.modelo, i.motivo) for i in error.value.intentos] == [
        (PRINCIPAL, "HTTP 503"),
        ("respaldo/uno", "HTTP 429"),
        ("respaldo/dos", "tiempo agotado"),
    ]


def test_rf71_el_presupuesto_de_15_segundos_incluye_los_respaldos(
    servidor: Servidor, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-71: cada modelo recibe solo el tiempo que queda; con el plazo agotado no se prueba más."""
    reloj = [1000.0]
    monkeypatch.setattr(llm, "_monotonico", lambda: reloj[0])

    def _lento(peticion: httpx.Request) -> httpx.Response:
        reloj[0] += 8
        raise httpx.ReadTimeout("simulado", request=peticion)

    for modelo in (PRINCIPAL, *RESPALDOS):
        servidor.por_modelo[modelo] = _lento

    with pytest.raises(llm.ProveedorNoDisponible):
        llm.completar(pregunta())

    assert [p.extensions["timeout"]["read"] for p in servidor.peticiones] == [15, 7]
    assert servidor.modelos == [PRINCIPAL, "respaldo/uno"]


def test_rf71_un_plazo_agotado_no_hace_peticiones(servidor: Servidor) -> None:
    """RF-71: con `plazo_segundos` en 0 no se intenta nada."""
    with pytest.raises(llm.ProveedorNoDisponible):
        llm.completar(pregunta(), plazo_segundos=0)
    assert servidor.peticiones == []


def test_rf71_el_plazo_de_la_llamada_nunca_supera_el_de_la_configuracion(
    servidor: Servidor, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-71: `plazo_segundos=60` se recorta a LLM_TIMEOUT_SEGUNDOS (15); uno menor se respeta."""
    monkeypatch.setattr(llm, "_monotonico", lambda: 1000.0)
    llm.completar(pregunta(), plazo_segundos=60)
    llm.completar(pregunta(), plazo_segundos=4)
    lecturas = [p.extensions["timeout"]["read"] for p in servidor.peticiones]
    assert lecturas == [15, 4]
    assert servidor.peticiones[0].extensions["timeout"]["connect"] == 5


def test_rf71_un_proveedor_que_no_responde_lanza_dentro_del_plazo(
    configurado: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RF-71: con un servidor real que acepta la conexión y nunca contesta, no se cuelga."""
    with socket.create_server(("127.0.0.1", 0)) as mudo:
        puerto = mudo.getsockname()[1]
        monkeypatch.setattr(llm, "_transporte", None)
        monkeypatch.setattr(get_settings(), "llm_base_url", f"http://127.0.0.1:{puerto}/v1")
        inicio = time.monotonic()
        with pytest.raises(llm.ProveedorNoDisponible) as error:
            llm.completar(pregunta(), plazo_segundos=1.5)
        duracion = time.monotonic() - inicio
    assert duracion < 3
    assert error.value.intentos[0].motivo == "tiempo agotado"


def _llamada(
    id_: str | None, nombre: str, argumentos: Any, *, tipo: str = "function"
) -> dict[str, Any]:
    llamada: dict[str, Any] = {
        "type": tipo,
        "function": {"name": nombre, "arguments": argumentos},
    }
    if id_ is not None:
        llamada["id"] = id_
    return llamada


def test_rnf26_lee_las_llamadas_a_herramientas_y_las_devuelve_en_la_siguiente_ronda(
    servidor: Servidor,
) -> None:
    """RNF-26: las llamadas se leen con id, nombre y argumentos, y vuelven al proveedor."""
    servidor.por_modelo[PRINCIPAL] = lambda _: ok(
        None,
        tool_calls=[
            _llamada("call_1", "buscar_vuelos", '{"origen": "PEI", "destino": "BOG"}'),
            _llamada("call_2", "ver_noticias", {"limite": 3}),
            _llamada(None, "mis_reservas", "{esto no es json"),
            _llamada("call_4", "consultar", "[1, 2]"),
        ],
    )

    respuesta = llm.completar(pregunta("quiero volar"))

    assert respuesta.texto == ""
    assert [(c.id, c.nombre, c.argumentos) for c in respuesta.llamadas] == [
        ("call_1", "buscar_vuelos", {"origen": "PEI", "destino": "BOG"}),
        ("call_2", "ver_noticias", {"limite": 3}),
        ("llamada_3", "mis_reservas", {}),
        ("call_4", "consultar", {}),
    ]
    assert respuesta.llamadas[0].argumentos_json == '{"origen": "PEI", "destino": "BOG"}'
    assert respuesta.llamadas[1].argumentos_json == '{"limite": 3}'
    assert respuesta.llamadas[2].argumentos_json == "{esto no es json"

    historial = [
        *pregunta("quiero volar"),
        respuesta.como_mensaje(),
        llm.Mensaje.resultado("call_1", '{"vuelos": []}'),
    ]
    servidor.por_modelo[PRINCIPAL] = lambda _: ok("No hay vuelos.")
    final = llm.completar(historial)

    assert final.texto == "No hay vuelos."
    mensajes = cuerpo_de(servidor.peticiones[1])["messages"]
    assert mensajes[1]["role"] == "assistant"
    assert mensajes[1]["content"] is None
    assert mensajes[1]["tool_calls"][0] == {
        "id": "call_1",
        "type": "function",
        "function": {
            "name": "buscar_vuelos",
            "arguments": '{"origen": "PEI", "destino": "BOG"}',
        },
    }
    assert mensajes[2] == {"role": "tool", "tool_call_id": "call_1", "content": '{"vuelos": []}'}


def test_rnf26_los_parametros_extra_llegan_en_cada_peticion_tambien_la_del_respaldo(
    servidor: Servidor,
) -> None:
    """RNF-26: LLM_PARAMETROS_EXTRA va en todas las peticiones (Nemotron sin razonamiento)."""
    servidor.por_modelo[PRINCIPAL] = lambda _: httpx.Response(429)
    servidor.por_modelo["respaldo/uno"] = lambda _: httpx.Response(500)
    llm.completar(pregunta())
    assert servidor.modelos == [PRINCIPAL, "respaldo/uno", "respaldo/dos"]
    assert [cuerpo_de(p)["reasoning"] for p in servidor.peticiones] == [EXTRA["reasoning"]] * 3


@pytest.mark.parametrize(
    "respuesta",
    [
        pytest.param(lambda _: ok("Hola"), id="exito"),
        pytest.param(lambda _: httpx.Response(401, json={"error": CLAVE}), id="401"),
        pytest.param(lambda _: httpx.Response(500, text=f"fallo con {CLAVE}"), id="500"),
    ],
)
def test_rnf26_la_clave_no_aparece_en_logs_ni_en_errores(
    servidor: Servidor,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    respuesta: Manejador,
) -> None:
    """RNF-26: ni en logs, ni en stderr, ni en la excepción, aunque el proveedor la repita."""
    for modelo in (PRINCIPAL, *RESPALDOS):
        servidor.por_modelo[modelo] = respuesta
    caplog.set_level(logging.DEBUG)

    try:
        llm.completar(pregunta())
        visto = ""
    except llm.ProveedorNoDisponible as exc:
        visto = f"{exc!s} {exc!r} {exc.motivo} {exc.intentos!r}"

    salida = capsys.readouterr()
    assert CLAVE not in caplog.text
    assert CLAVE not in salida.out + salida.err
    assert CLAVE not in visto


def test_rnf15_el_texto_del_usuario_no_se_registra(
    servidor: Servidor,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """RNF-15: el contenido de los mensajes y de la respuesta no queda en el log."""
    servidor.por_modelo[PRINCIPAL] = lambda _: httpx.Response(500)
    servidor.por_modelo["respaldo/uno"] = lambda _: ok("Tu documento queda confirmado")
    caplog.set_level(logging.DEBUG)

    llm.completar(pregunta("mi documento es 1088123456"))

    salida = capsys.readouterr()
    for texto in (caplog.text, salida.out, salida.err):
        assert "1088123456" not in texto
        assert "queda confirmado" not in texto
    assert "respaldo/uno" in caplog.text


def test_rnf26_el_log_registra_el_modelo_los_tokens_y_el_costo(
    servidor: Servidor, caplog: pytest.LogCaptureFixture
) -> None:
    """RNF-26: el éxito deja en el log modelo, tokens y costo; sin `usage`, «no informado»."""
    caplog.set_level(logging.INFO, logger=llm.logger.name)
    servidor.por_modelo[PRINCIPAL] = lambda _: ok(
        usage={"prompt_tokens": 12, "completion_tokens": 5, "cost": 0.0001}
    )
    llm.completar(pregunta())
    registro = caplog.records[-1].getMessage()
    assert PRINCIPAL in registro
    assert "12 de entrada y 5 de salida" in registro
    assert "US$ 0.000100" in registro

    servidor.por_modelo[PRINCIPAL] = lambda _: ok()
    llm.completar(pregunta())
    registro = caplog.records[-1].getMessage()
    assert "costo: no informado" in registro
    assert "sin dato de entrada y sin dato de salida" in registro


def test_el_log_del_exito_sale_por_stderr_aunque_nadie_configure_logging(
    servidor: Servidor, capsys: pytest.CaptureFixture[str]
) -> None:
    """RNF-26: el adaptador trae su propio manejador, así que se ve en `docker compose logs`."""
    llm.completar(pregunta())
    assert "Modelo de lenguaje: respondió" in capsys.readouterr().err


def test_rnf26_los_tokens_y_el_costo_invalidos_se_ignoran(servidor: Servidor) -> None:
    """RNF-26: solo se aceptan enteros para los tokens y un número para el costo."""
    servidor.por_modelo[PRINCIPAL] = lambda _: ok(
        usage={"prompt_tokens": "12", "completion_tokens": True, "cost": "gratis"}
    )
    respuesta = llm.completar(pregunta())
    assert (respuesta.tokens_entrada, respuesta.tokens_salida, respuesta.costo_usd) == (
        None,
        None,
        None,
    )


def test_un_respaldo_igual_al_principal_no_se_repite(
    servidor: Servidor, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RNF-26: el mismo modelo no se prueba dos veces."""
    monkeypatch.setattr(get_settings(), "llm_modelos_respaldo", (PRINCIPAL, "respaldo/uno"))
    servidor.por_modelo[PRINCIPAL] = lambda _: httpx.Response(500)
    servidor.por_modelo["respaldo/uno"] = lambda _: httpx.Response(500)
    with pytest.raises(llm.ProveedorNoDisponible):
        llm.completar(pregunta())
    assert servidor.modelos == [PRINCIPAL, "respaldo/uno"]


def test_el_contenido_como_lista_de_partes_se_une(servidor: Servidor) -> None:
    """RNF-26: algunos proveedores devuelven `content` como lista de partes de texto."""
    servidor.por_modelo[PRINCIPAL] = lambda _: ok(
        [{"type": "text", "text": "Hola, "}, {"type": "text", "text": "mundo "}]
    )
    assert llm.completar(pregunta()).texto == "Hola, mundo"


def test_completar_sin_mensajes_lanza_value_error(servidor: Servidor) -> None:
    """RNF-26: pedir una respuesta sin ningún mensaje es un error de programación."""
    with pytest.raises(ValueError, match="al menos un mensaje"):
        llm.completar([])
    assert servidor.peticiones == []


def test_un_mensaje_de_resultado_exige_el_id_de_la_llamada() -> None:
    """RNF-26: un mensaje `tool` sin `llamada_id` no se puede armar."""
    with pytest.raises(ValueError, match="llamada_id"):
        llm.Mensaje("tool", "x")
    with pytest.raises(ValueError, match="assistant"):
        llm.Mensaje("user", "x", llamadas=(llm.LlamadaHerramienta("1", "f", {}, "{}"),))
