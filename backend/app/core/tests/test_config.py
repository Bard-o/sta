"""Reglas de negocio en la configuración (issue #175: RNF-23)."""

import sys
import types
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import (
    REGLAS_DE_NEGOCIO,
    ConfiguracionInvalida,
    cargar_configuracion,
    constantes_desde_configuracion,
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
