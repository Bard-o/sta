"""Ventana de check-in (RF-49, SUP-23)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.modules.checkin.service import ventana_de_checkin

SALIDA = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)


def test_rf49_la_ventana_abre_24_horas_antes_y_cierra_1_hora_antes() -> None:
    """RF-49 · SUP-23: un vuelo que sale el 10/12 a las 08:00 tiene check-in desde el 09/12
    a las 08:00 hasta el 10/12 a las 07:00."""
    ventana = ventana_de_checkin(SALIDA)

    assert ventana.apertura == datetime(2026, 12, 9, 8, 0, tzinfo=UTC)
    assert ventana.cierre == datetime(2026, 12, 10, 7, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("desplazamiento", "abierta"),
    [
        (timedelta(hours=-24, seconds=-1), False),
        (timedelta(hours=-24), True),
        (timedelta(hours=-1, seconds=-1), True),
        (timedelta(hours=-1), False),
    ],
    ids=["antes_de_abrir", "en_la_apertura", "antes_del_cierre", "en_el_cierre"],
)
def test_rf49_los_bordes_de_la_ventana_son_los_del_contrato(
    desplazamiento: timedelta, abierta: bool
) -> None:
    """RF-49: los bordes son [apertura, cierre): el cierre exacto ya no admite check-in."""
    ventana = ventana_de_checkin(SALIDA)

    assert ventana.abierta_en(SALIDA + desplazamiento) is abierta


def test_rf49_una_salida_sin_zona_horaria_es_un_error_de_programacion() -> None:
    """RF-49: la salida de un vuelo siempre trae zona horaria; una fecha naive es un error."""
    with pytest.raises(ValueError):
        ventana_de_checkin(datetime(2026, 12, 10, 8, 0))
