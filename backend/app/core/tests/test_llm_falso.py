"""Fixture `llm_falso` y aislamiento del modelo de lenguaje en los tests (issue #230)."""

import os

import pytest
from pydantic import SecretStr

from app.core import llm
from app.core.config import get_settings
from app.core.llm import completar
from app.core.testing import MODELO_FALSO, LLMFalso, PeticionLLM

BUSCAR = llm.Herramienta("buscar_vuelos", "Busca vuelos.")
RESERVAR = llm.Herramienta("reservar", "Reserva un vuelo.")


def test_rnf26_consume_las_respuestas_en_orden_y_registra_cada_peticion(
    llm_falso: LLMFalso,
) -> None:
    """RNF-26: cada llamada a `completar` saca la siguiente respuesta y queda registrada."""
    llm_falso.llamar("buscar_vuelos", {"origen": "PEI"}).responder("Encontré 3 vuelos.")

    primera = llm.completar(
        [llm.Mensaje.usuario("vuelos a Bogotá")], herramientas=[BUSCAR], max_tokens=100
    )
    assert primera.texto == ""
    assert [(c.id, c.nombre, c.argumentos) for c in primera.llamadas] == [
        ("llamada_1", "buscar_vuelos", {"origen": "PEI"})
    ]
    assert primera.llamadas[0].argumentos_json == '{"origen": "PEI"}'

    segunda = llm.completar(
        [
            llm.Mensaje.usuario("vuelos a Bogotá"),
            primera.como_mensaje(),
            llm.Mensaje.resultado("llamada_1", "[]"),
        ],
        herramientas=[BUSCAR],
        plazo_segundos=7,
    )
    assert segunda.texto == "Encontré 3 vuelos."
    assert segunda.modelo == MODELO_FALSO

    assert len(llm_falso.peticiones) == 2
    assert llm_falso.peticiones[0].max_tokens == 100
    assert llm_falso.peticiones[0].plazo_segundos is None
    assert llm_falso.ultima_peticion.plazo_segundos == 7
    assert llm_falso.ultima_peticion.mensajes[-1].rol == "tool"


def test_rnf26_llamar_varias_arma_varias_llamadas_en_una_respuesta(llm_falso: LLMFalso) -> None:
    """RNF-26: el modelo puede pedir varias herramientas a la vez."""
    llm_falso.llamar_varias(("buscar_vuelos", {"destino": "BOG"}), ("mis_reservas", None))
    respuesta = llm.completar([llm.Mensaje.usuario("hola")])
    assert [(c.id, c.nombre, c.argumentos) for c in respuesta.llamadas] == [
        ("llamada_1", "buscar_vuelos", {"destino": "BOG"}),
        ("llamada_2", "mis_reservas", {}),
    ]


def test_rf71_fallar_lanza_proveedor_no_disponible(llm_falso: LLMFalso) -> None:
    """RF-71: `fallar()` simula que ningún modelo respondió."""
    llm_falso.fallar()
    with pytest.raises(llm.ProveedorNoDisponible):
        llm.completar([llm.Mensaje.usuario("hola")])
    assert len(llm_falso.peticiones) == 1


def test_una_llamada_sin_respuesta_programada_falla_el_test(llm_falso: LLMFalso) -> None:
    """Sin respuesta programada se avisa en lugar de inventar una."""
    llm_falso.responder("una")
    llm.completar([llm.Mensaje.usuario("hola")])
    with pytest.raises(AssertionError, match="la llamada 2 no tiene respuesta programada"):
        llm.completar([llm.Mensaje.usuario("hola")])


def test_programar_acepta_una_funcion_que_ve_la_peticion(llm_falso: LLMFalso) -> None:
    """RNF-26: una respuesta puede depender de lo que se pidió."""
    llm_falso.programar(
        lambda peticion: llm.RespuestaLLM(texto=f"Recibí {len(peticion.mensajes)} mensajes")
    )
    assert llm.completar([llm.Mensaje.usuario("a"), llm.Mensaje.usuario("b")]).texto == (
        "Recibí 2 mensajes"
    )


def test_nombres_de_herramientas_lista_las_que_se_ofrecieron(llm_falso: LLMFalso) -> None:
    """RNF-26: el test puede comprobar qué herramientas vio el modelo."""
    llm_falso.responder("a").responder("b")
    llm.completar([llm.Mensaje.usuario("hola")], herramientas=[BUSCAR, RESERVAR])
    llm.completar([llm.Mensaje.usuario("hola")])
    assert llm_falso.peticiones[0].nombres_de_herramientas == {"buscar_vuelos", "reservar"}
    assert llm_falso.peticiones[1].nombres_de_herramientas == frozenset()
    assert isinstance(llm_falso.ultima_peticion, PeticionLLM)


def test_el_falso_funciona_aunque_el_codigo_importe_completar_por_nombre(
    llm_falso: LLMFalso,
) -> None:
    """RNF-26: `from app.core.llm import completar` también termina en el falso."""
    llm_falso.responder("desde el falso")
    assert completar([llm.Mensaje.usuario("hola")]).texto == "desde el falso"


def test_rf71_sin_llm_falso_completar_no_sale_a_la_red_aunque_el_env_tenga_clave() -> None:
    """RF-71: `_sin_llm_real` borra los LLM_* del .env: sin fixture no hay proveedor."""
    with pytest.raises(llm.ProveedorNoDisponible):
        llm.completar([llm.Mensaje.usuario("hola")])


def test_rnf26_si_se_configurara_un_proveedor_el_test_falla_antes_de_salir_a_la_red(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-26: el transporte de sesión es la última defensa: lanza en vez de abrir un socket."""
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_base_url", "https://proveedor-real.example/v1")
    monkeypatch.setattr(settings, "llm_api_key", SecretStr("sk-prueba-230-no-es-real"))
    monkeypatch.setattr(settings, "llm_modelo", "modelo/real")
    with pytest.raises(AssertionError, match="llm_falso"):
        llm.completar([llm.Mensaje.usuario("hola")])


def test_rnf26_los_tests_no_ven_ninguna_variable_llm_del_entorno() -> None:
    """RNF-26: `_sin_llm_real` quita LLM_* del entorno, para que ningún test lea la clave real."""
    assert [nombre for nombre in os.environ if nombre.startswith("LLM_")] == []
