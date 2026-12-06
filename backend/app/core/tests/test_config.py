"""Reglas de negocio en la configuración (issue #175: RNF-23)."""

import sys
import types
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from app.core.config import (
    REGLAS_DE_NEGOCIO,
    ConfiguracionInvalida,
    Settings,
    cargar_configuracion,
    constantes_desde_configuracion,
    get_settings,
)
from app.core.testing import ReglasCambiadas
from app.modules.carrito import service as carrito_service
from app.modules.checkin import service as checkin_service
from app.modules.reservas import service as reservas_service
from app.modules.vuelos import service as vuelos_service

# RNF-23 · Apéndice C del SRS y reglas de la iteración 4 (SUP-33, SUP-34, contrato #229).
# Si se agrega una regla, se agrega aquí.
APENDICE_C = {
    "vigencia_reserva_horas": 24,
    "limite_venta_nacional_horas": 1,
    "limite_venta_internacional_horas": 3,
    "maximo_tiquetes_por_vuelo": 5,
    "bloqueo_compra_minutos": 15,
    "apertura_checkin_horas": 24,
    "cierre_checkin_horas": 1,
    "plazo_decision_fuerza_mayor_horas": 48,
    "consultas_checkin_fallidas_max": 10,
    "consultas_checkin_ventana_minutos": 10,
    "recomendaciones_max": 4,
    "recomendaciones_min_reservas": 1,
    "recomendaciones_min_busquedas": 3,
    "chatbot_mensajes_max": 30,
    "chatbot_mensajes_ventana_minutos": 10,
}

SALIDA = datetime(2027, 3, 1, 15, 0, tzinfo=UTC)


@pytest.fixture
def sin_reglas_en_el_entorno(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Quita del entorno las reglas que el .env del contenedor pudiera definir."""
    for campo in REGLAS_DE_NEGOCIO:
        monkeypatch.delenv(campo.upper(), raising=False)
    for campo in Settings.model_fields:
        if campo.startswith("llm_"):
            monkeypatch.delenv(campo.upper(), raising=False)
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    return monkeypatch


def test_rnf23_sin_nada_en_el_env_cada_regla_vale_lo_del_srs(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RNF-23: sin variables en el entorno, cada regla vale lo del Apéndice C del SRS."""
    s = cargar_configuracion()
    assert {campo: getattr(s, campo) for campo in REGLAS_DE_NEGOCIO} == APENDICE_C
    assert set(REGLAS_DE_NEGOCIO) == set(APENDICE_C)
    assert s.vigencia_reserva == timedelta(hours=24)
    assert s.bloqueo_compra == timedelta(minutes=15)
    assert s.ventana_consultas_checkin == timedelta(minutes=10)
    assert s.plazo_decision_fuerza_mayor == timedelta(hours=48)
    assert s.ventana_mensajes_chatbot == timedelta(minutes=10)
    assert s.forwarded_allow_ips == "127.0.0.1"


def test_rnf23_una_regla_se_cambia_en_el_env(sin_reglas_en_el_entorno: pytest.MonkeyPatch) -> None:
    """RNF-23: una variable del .env cambia la regla sin tocar código."""
    sin_reglas_en_el_entorno.setenv("LIMITE_VENTA_INTERNACIONAL_HORAS", "4")
    assert cargar_configuracion().limite_venta_internacional_horas == 4


@pytest.mark.parametrize("campo", REGLAS_DE_NEGOCIO)
@pytest.mark.parametrize("valor", ["0", "-1"])
def test_rnf23_un_valor_cero_o_negativo_detiene_el_arranque_y_nombra_la_variable(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch, campo: str, valor: str
) -> None:
    """RNF-23: cero o negativo falla el arranque y el mensaje dice qué variable corregir."""
    sin_reglas_en_el_entorno.setenv(campo.upper(), valor)
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_configuracion()
    assert f"{campo.upper()}: debe ser un entero mayor que 0." in str(error.value)


def test_rnf23_un_valor_que_no_es_entero_nombra_la_variable(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RNF-23: un texto en lugar de un entero también detiene el arranque."""
    sin_reglas_en_el_entorno.setenv("MAXIMO_TIQUETES_POR_VUELO", "cinco")
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_configuracion()
    assert "MAXIMO_TIQUETES_POR_VUELO: debe ser un número entero." in str(error.value)


def test_rf49_la_apertura_del_checkin_debe_ser_mayor_que_el_cierre(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RF-49: si la apertura no es mayor que el cierre, la ventana queda vacía."""
    sin_reglas_en_el_entorno.setenv("APERTURA_CHECKIN_HORAS", "2")
    sin_reglas_en_el_entorno.setenv("CIERRE_CHECKIN_HORAS", "2")
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_configuracion()
    assert "APERTURA_CHECKIN_HORAS" in str(error.value)
    assert "CIERRE_CHECKIN_HORAS" in str(error.value)


def test_rnf13_forwarded_allow_ips_acepta_ips_y_redes(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RNF-13: la lista de proxies acepta IP sueltas y redes."""
    sin_reglas_en_el_entorno.setenv("FORWARDED_ALLOW_IPS", "172.28.0.128/25, 127.0.0.1, ::1")
    assert cargar_configuracion().forwarded_allow_ips == "172.28.0.128/25, 127.0.0.1, ::1"


@pytest.mark.parametrize("valor", ["frontend", "172.28.0.130/25", ""])
def test_rnf13_forwarded_allow_ips_invalido_detiene_el_arranque(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch, valor: str
) -> None:
    """RNF-13: un nombre, una red mal escrita o un vacío no son proxies válidos."""
    sin_reglas_en_el_entorno.setenv("FORWARDED_ALLOW_IPS", valor)
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_configuracion()
    assert "FORWARDED_ALLOW_IPS:" in str(error.value)


def test_el_mensaje_no_muestra_el_valor(sin_reglas_en_el_entorno: pytest.MonkeyPatch) -> None:
    """RNF-23: el error nombra la variable pero no repite su valor."""
    sin_reglas_en_el_entorno.setenv("LIMITE_VENTA_NACIONAL_HORAS", "-987")
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_configuracion()
    assert "-987" not in str(error.value)


def test_rnf26_sin_variables_llm_el_backend_arranca_sin_proveedor(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RNF-26, RF-71: sin LLM_* el backend arranca y el chatbot queda «no disponible»."""
    s = cargar_configuracion()
    assert s.llm_configurado is False
    assert s.llm_modelos == ()
    assert s.llm_timeout_segundos == 15
    assert s.llm_max_tokens == 600
    assert s.llm_parametros_extra == {}


def test_rnf26_lee_el_proveedor_del_env(sin_reglas_en_el_entorno: pytest.MonkeyPatch) -> None:
    """RNF-26: proveedor, clave, modelos y parámetros extra salen del .env."""
    entorno = sin_reglas_en_el_entorno
    entorno.setenv("LLM_BASE_URL", "https://llm.test/api/v1/")
    entorno.setenv("LLM_API_KEY", "sk-prueba-230-no-es-real")
    entorno.setenv("LLM_MODELO", "principal/modelo")
    entorno.setenv("LLM_MODELOS_RESPALDO", " principal/modelo, respaldo/uno ,, respaldo/dos ")
    entorno.setenv("LLM_PARAMETROS_EXTRA", '{"reasoning": {"enabled": false}}')
    entorno.setenv("LLM_TIMEOUT_SEGUNDOS", "10")
    entorno.setenv("LLM_MAX_TOKENS", "300")
    s = cargar_configuracion()
    assert s.llm_configurado is True
    assert s.llm_base_url == "https://llm.test/api/v1"
    assert s.llm_api_key is not None
    assert s.llm_api_key.get_secret_value() == "sk-prueba-230-no-es-real"
    assert s.llm_modelos == ("principal/modelo", "respaldo/uno", "respaldo/dos")
    assert s.llm_parametros_extra == {"reasoning": {"enabled": False}}
    assert (s.llm_timeout_segundos, s.llm_max_tokens) == (10, 300)


def test_rnf26_los_respaldos_aceptan_lista_json(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RNF-26: LLM_MODELOS_RESPALDO también se puede escribir como lista JSON."""
    sin_reglas_en_el_entorno.setenv("LLM_MODELO", "principal/modelo")
    sin_reglas_en_el_entorno.setenv("LLM_MODELOS_RESPALDO", '["a/uno:free", "b/dos"]')
    assert cargar_configuracion().llm_modelos == ("principal/modelo", "a/uno:free", "b/dos")


def test_rnf26_sin_modelo_principal_los_respaldos_solos_no_se_usan(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RNF-26, RF-71: sin LLM_MODELO no hay modelo que probar, ni siquiera los respaldos."""
    sin_reglas_en_el_entorno.setenv("LLM_MODELOS_RESPALDO", "a/uno,b/dos")
    s = cargar_configuracion()
    assert s.llm_modelos == ()
    assert s.llm_configurado is False


def test_rnf26_variables_vacias_cuentan_como_sin_configurar(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RNF-26, RF-71: `LLM_API_KEY=` vacía (como en .env.example) es «sin configurar»."""
    entorno = sin_reglas_en_el_entorno
    entorno.setenv("LLM_BASE_URL", "https://llm.test/v1")
    entorno.setenv("LLM_API_KEY", "   ")
    entorno.setenv("LLM_MODELO", "")
    entorno.setenv("LLM_MODELOS_RESPALDO", "")
    entorno.setenv("LLM_PARAMETROS_EXTRA", "")
    s = cargar_configuracion()
    assert s.llm_api_key is None
    assert s.llm_modelo is None
    assert s.llm_modelos_respaldo == ()
    assert s.llm_parametros_extra == {}
    assert s.llm_configurado is False


@pytest.mark.parametrize(
    ("variable", "valor"),
    [
        ("LLM_BASE_URL", "openrouter.ai/api/v1"),
        ("LLM_BASE_URL", "ftp://x"),
        ("LLM_BASE_URL", "https://usuario:clave@openrouter.ai/api/v1"),
        ("LLM_BASE_URL", "https://usuario@openrouter.ai/api/v1"),
        ("LLM_BASE_URL", "https://openrouter.ai/api/v1?clave=abc"),
        ("LLM_BASE_URL", "https://openrouter.ai/api/v1#parte"),
        ("LLM_BASE_URL", "https://openrouter.ai:puerto/api/v1"),
        ("LLM_BASE_URL", "http://openrouter.ai/api/v1"),
        ("LLM_BASE_URL", "http://10.0.0.5:8000/v1"),
        ("LLM_MODELO", "dos palabras"),
        ("LLM_PARAMETROS_EXTRA", "{no json"),
        ("LLM_PARAMETROS_EXTRA", "[1, 2]"),
        ("LLM_PARAMETROS_EXTRA", '{"model": "x"}'),
        ("LLM_MODELOS_RESPALDO", "a b"),
        ("LLM_MODELOS_RESPALDO", "[1, 2]"),
        ("LLM_MODELOS_RESPALDO", "[sin cerrar"),
        ("LLM_TIMEOUT_SEGUNDOS", "0"),
        ("LLM_MAX_TOKENS", "-5"),
    ],
)
def test_rnf26_un_valor_llm_invalido_detiene_el_arranque_y_nombra_la_variable(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch, variable: str, valor: str
) -> None:
    """RNF-26, RNF-23: un LLM_* inválido falla el arranque y dice cuál corregir."""
    sin_reglas_en_el_entorno.setenv(variable, valor)
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_configuracion()
    assert f"- {variable}: " in str(error.value)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434/v1",
        "http://127.0.0.1:8080/v1",
        "http://[::1]:8080/v1",
        "http://host.docker.internal:11434/v1/",
        "http://ollama:11434/v1",
        "https://llm.test/api/v1",
        "HTTPS://llm.test/api/v1",
    ],
)
def test_rnf26_http_solo_se_admite_hacia_la_propia_maquina_o_compose(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch, url: str
) -> None:
    """RNF-26: sin cifrar solo hacia la propia máquina o compose; el resto exige https."""
    sin_reglas_en_el_entorno.setenv("LLM_BASE_URL", url)
    assert cargar_configuracion().llm_base_url == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        "https://usuario:clave-secreta-230@openrouter.ai/api/v1",
        "http://openrouter.ai/api/v1?key=clave-secreta-230",
    ],
)
def test_rnf26_el_error_de_la_url_no_repite_su_valor(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch, url: str
) -> None:
    """RNF-26: una URL con credenciales no se muestra en el mensaje del arranque."""
    sin_reglas_en_el_entorno.setenv("LLM_BASE_URL", url)
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_configuracion()
    assert "clave-secreta-230" not in str(error.value)
    assert "LLM_BASE_URL" in str(error.value)


def test_rnf26_la_clave_no_aparece_en_repr_ni_en_errores(
    sin_reglas_en_el_entorno: pytest.MonkeyPatch,
) -> None:
    """RNF-26: la clave del proveedor no sale en repr, str, JSON ni en un error de arranque."""
    clave = "sk-prueba-230-no-es-real"
    sin_reglas_en_el_entorno.setenv("LLM_API_KEY", clave)
    s = cargar_configuracion()
    assert clave not in repr(s)
    assert clave not in str(s)
    assert clave not in s.model_dump_json()
    sin_reglas_en_el_entorno.setenv("LLM_TIMEOUT_SEGUNDOS", "0")
    with pytest.raises(ConfiguracionInvalida) as error:
        cargar_configuracion()
    assert clave not in str(error.value)


def test_rnf23_cambiar_reglas_conserva_la_configuracion_del_llm(
    cambiar_reglas: Callable[..., ReglasCambiadas], monkeypatch: pytest.MonkeyPatch
) -> None:
    """RNF-23, RNF-26: cambiar una regla revalida toda la configuración sin perder el LLM."""
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_api_key", SecretStr("sk-prueba-230-no-es-real"))
    monkeypatch.setattr(settings, "llm_modelo", "principal/modelo")
    monkeypatch.setattr(settings, "llm_modelos_respaldo", ("respaldo/uno",))
    monkeypatch.setattr(settings, "llm_parametros_extra", {"reasoning": {"enabled": False}})
    cambiar_reglas(chatbot_mensajes_max=5)
    assert settings.chatbot_mensajes_max == 5
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "sk-prueba-230-no-es-real"
    assert settings.llm_modelos_respaldo == ("respaldo/uno",)
    assert settings.llm_parametros_extra == {"reasoning": {"enabled": False}}


def test_rnf23_ventana_de_mensajes_del_chatbot(
    cambiar_reglas: Callable[..., ReglasCambiadas],
) -> None:
    """RNF-23: la ventana de mensajes del chatbot sale de los minutos configurados."""
    assert get_settings().ventana_mensajes_chatbot == timedelta(minutes=10)
    with cambiar_reglas(chatbot_mensajes_ventana_minutos=3) as settings:
        assert settings.ventana_mensajes_chatbot == timedelta(minutes=3)


def test_constantes_desde_configuracion_rechaza_un_atributo_que_settings_no_tiene() -> None:
    """RNF-23: un nombre mal escrito falla al importar el módulo, no al usarlo."""
    with pytest.raises(ValueError, match="no_existe"):
        constantes_desde_configuracion("x", ALGO="no_existe")


def _constantes() -> dict[str, object]:
    return {
        "reservas.MAXIMO_TIQUETES_POR_VUELO": reservas_service.MAXIMO_TIQUETES_POR_VUELO,
        "reservas.VIGENCIA_RESERVA": reservas_service.VIGENCIA_RESERVA,
        "reservas.BLOQUEO_COMPRA": reservas_service.BLOQUEO_COMPRA,
        "carrito.MAXIMO_TIQUETES_POR_VUELO": carrito_service.MAXIMO_TIQUETES_POR_VUELO,
        "carrito.VIGENCIA_RESERVA": carrito_service.VIGENCIA_RESERVA,
        "checkin.HORAS_APERTURA": checkin_service.HORAS_APERTURA,
        "checkin.HORAS_CIERRE": checkin_service.HORAS_CIERRE,
        "checkin.MAX_CONSULTAS_FALLIDAS": checkin_service.MAX_CONSULTAS_FALLIDAS,
        "checkin.VENTANA_CONSULTAS": checkin_service.VENTANA_CONSULTAS,
    }


def test_rnf23_las_constantes_de_los_modulos_valen_lo_del_srs() -> None:
    """RNF-23: las constantes con nombre de cada módulo parten de los valores del SRS."""
    assert _constantes() == {
        "reservas.MAXIMO_TIQUETES_POR_VUELO": 5,
        "reservas.VIGENCIA_RESERVA": timedelta(hours=24),
        "reservas.BLOQUEO_COMPRA": timedelta(minutes=15),
        "carrito.MAXIMO_TIQUETES_POR_VUELO": 5,
        "carrito.VIGENCIA_RESERVA": timedelta(hours=24),
        "checkin.HORAS_APERTURA": 24,
        "checkin.HORAS_CIERRE": 1,
        "checkin.MAX_CONSULTAS_FALLIDAS": 10,
        "checkin.VENTANA_CONSULTAS": timedelta(minutes=10),
    }


def test_rnf23_las_constantes_de_los_modulos_se_leen_en_cada_acceso(
    cambiar_reglas: Callable[..., ReglasCambiadas],
) -> None:
    """RNF-23: un cambio de regla se ve en las constantes y en las funciones sin reimportar."""
    cambiar_reglas(
        maximo_tiquetes_por_vuelo=7,
        vigencia_reserva_horas=2,
        bloqueo_compra_minutos=5,
        apertura_checkin_horas=30,
        cierre_checkin_horas=2,
        consultas_checkin_fallidas_max=3,
        consultas_checkin_ventana_minutos=20,
    )
    assert _constantes() == {
        "reservas.MAXIMO_TIQUETES_POR_VUELO": 7,
        "reservas.VIGENCIA_RESERVA": timedelta(hours=2),
        "reservas.BLOQUEO_COMPRA": timedelta(minutes=5),
        "carrito.MAXIMO_TIQUETES_POR_VUELO": 7,
        "carrito.VIGENCIA_RESERVA": timedelta(hours=2),
        "checkin.HORAS_APERTURA": 30,
        "checkin.HORAS_CIERRE": 2,
        "checkin.MAX_CONSULTAS_FALLIDAS": 3,
        "checkin.VENTANA_CONSULTAS": timedelta(minutes=20),
    }
    ventana = checkin_service.ventana_de_checkin(SALIDA)
    assert ventana.apertura == SALIDA - timedelta(hours=30)
    assert ventana.cierre == SALIDA - timedelta(hours=2)
    assert vuelos_service.limite_de_venta("nacional", SALIDA) == SALIDA - timedelta(hours=1)


def test_rnf23_asignar_una_constante_de_regla_lanza_y_apunta_a_cambiar_reglas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-23: parchear la constante no cambiaría el comportamiento; se rechaza con una pista."""
    with pytest.raises(AttributeError, match="cambiar_reglas"):
        monkeypatch.setattr(reservas_service, "VIGENCIA_RESERVA", timedelta(hours=1))
    with pytest.raises(AttributeError, match="cambiar_reglas"):
        monkeypatch.setattr(checkin_service, "MAX_CONSULTAS_FALLIDAS", 1)
    with pytest.raises(AttributeError, match="vigencia_reserva"):
        carrito_service.VIGENCIA_RESERVA = timedelta(hours=1)
    with pytest.raises(AttributeError, match="cambiar_reglas"):
        del reservas_service.BLOQUEO_COMPRA


def test_rnf23_tras_rechazar_la_asignacion_la_constante_sigue_la_configuracion(
    cambiar_reglas: Callable[..., ReglasCambiadas], monkeypatch: pytest.MonkeyPatch
) -> None:
    """RNF-23: el intento fallido no deja un valor viejo congelado en el módulo."""
    with pytest.raises(AttributeError):
        monkeypatch.setattr(reservas_service, "MAXIMO_TIQUETES_POR_VUELO", 9)
    with cambiar_reglas(maximo_tiquetes_por_vuelo=6):
        assert reservas_service.MAXIMO_TIQUETES_POR_VUELO == 6
    assert reservas_service.MAXIMO_TIQUETES_POR_VUELO == 5
    assert "MAXIMO_TIQUETES_POR_VUELO" not in vars(reservas_service)


def test_rnf23_el_resto_del_modulo_sigue_siendo_asignable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-23: solo las constantes de regla son de solo lectura; lo demás se parchea igual."""
    monkeypatch.setattr(reservas_service, "NOMBRE_TAREA_VENCER", "otro.nombre")
    assert reservas_service.NOMBRE_TAREA_VENCER == "otro.nombre"


def test_rnf23_constantes_desde_configuracion_en_un_modulo_nuevo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RNF-23: el ayudante sirve para cualquier módulo (p. ej. el de #180)."""
    modulo = types.ModuleType("modulo_de_prueba_rnf23")
    monkeypatch.setitem(sys.modules, modulo.__name__, modulo)
    nombre = "PLAZO"
    constantes_desde_configuracion(modulo.__name__, **{nombre: "plazo_decision_fuerza_mayor"})
    assert getattr(modulo, nombre) == timedelta(hours=48)
    with pytest.raises(AttributeError, match="plazo_decision_fuerza_mayor"):
        setattr(modulo, nombre, timedelta(hours=1))


def test_un_nombre_que_no_es_regla_sigue_sin_existir() -> None:
    """RNF-23: el `__getattr__` de módulo solo expone las constantes declaradas."""
    assert not hasattr(reservas_service, "NO_EXISTE")
    assert not hasattr(checkin_service, "VIGENCIA_RESERVA")
