"""Ayudante `cambiar_reglas` de core/testing.py (issue #175: RNF-23)."""

from collections.abc import Callable

import pytest

from app.core.config import REGLAS_DE_NEGOCIO, ConfiguracionInvalida, get_settings
from app.core.testing import REGLAS_DEL_SRS, ReglasCambiadas, aplicar_reglas

type Cambiar = Callable[..., ReglasCambiadas]


def test_cambiar_reglas_dura_hasta_el_final_del_test(cambiar_reglas: Cambiar) -> None:
    """RNF-23: sin `with`, el cambio dura hasta que termina el test."""
    cambiar_reglas(limite_venta_internacional_horas=4)
    assert get_settings().limite_venta_internacional_horas == 4


def test_cambiar_reglas_con_with_se_deshace_al_salir(cambiar_reglas: Cambiar) -> None:
    """RNF-23: con `with`, el cambio solo vale dentro del bloque."""
    with cambiar_reglas(limite_venta_internacional_horas=4) as settings:
        assert settings is get_settings()
        assert settings.limite_venta_internacional_horas == 4
    assert get_settings().limite_venta_internacional_horas == 3


def test_cambiar_reglas_se_puede_llamar_varias_veces(cambiar_reglas: Cambiar) -> None:
    """RNF-23: llamadas sucesivas se acumulan y, sobre el mismo campo, gana la última."""
    cambiar_reglas(limite_venta_internacional_horas=4)
    cambiar_reglas(maximo_tiquetes_por_vuelo=2)
    cambiar_reglas(limite_venta_internacional_horas=6)
    assert get_settings().limite_venta_internacional_horas == 6
    assert get_settings().maximo_tiquetes_por_vuelo == 2


def test_aplicar_reglas_lo_deshace_el_monkeypatch() -> None:
    """RNF-23: `aplicar_reglas` se deshace con el monkeypatch que se le pasa."""
    with pytest.MonkeyPatch.context() as mp:
        aplicar_reglas(mp, plazo_decision_fuerza_mayor_horas=1)
        assert get_settings().plazo_decision_fuerza_mayor_horas == 1
    assert (
        get_settings().plazo_decision_fuerza_mayor_horas
        == REGLAS_DEL_SRS["plazo_decision_fuerza_mayor_horas"]
        == 48
    )


def test_cambiar_reglas_rechaza_un_nombre_que_no_es_regla(cambiar_reglas: Cambiar) -> None:
    """RNF-23: un campo de Settings que no es regla, o un nombre mal escrito, lanza TypeError."""
    with pytest.raises(TypeError, match="jwt_secret"):
        cambiar_reglas(jwt_secret="x")
    with pytest.raises(TypeError, match="limite_internacional"):
        cambiar_reglas(limite_internacional=4)


@pytest.mark.parametrize("valor", [0, -4])
def test_cambiar_reglas_rechaza_cero_o_negativo(cambiar_reglas: Cambiar, valor: int) -> None:
    """RNF-23: valida igual que el arranque y no deja el cambio a medias."""
    with pytest.raises(ConfiguracionInvalida, match="LIMITE_VENTA_INTERNACIONAL_HORAS"):
        cambiar_reglas(limite_venta_internacional_horas=valor)
    assert get_settings().limite_venta_internacional_horas == 3


def test_cambiar_reglas_rechaza_una_ventana_de_checkin_vacia(cambiar_reglas: Cambiar) -> None:
    """RF-49: cerrar el check-in 24 h antes, igual que abre, deja la ventana vacía."""
    with pytest.raises(ConfiguracionInvalida):
        cambiar_reglas(cierre_checkin_horas=24)
    assert get_settings().cierre_checkin_horas == 1


def test_los_tests_parten_de_los_valores_del_srs() -> None:
    """RNF-23: `_reglas_del_srs` fija los valores del SRS aunque el .env cambie alguna regla."""
    actuales = {campo: getattr(get_settings(), campo) for campo in REGLAS_DE_NEGOCIO}
    assert actuales == REGLAS_DEL_SRS
