"""HU-33 · HU-36: `TramoViaje.orden` dice si un tramo es la ida (0) o el regreso (1), aunque la
reubicación agregue un vuelo alternativo al final de `tramos`."""

from datetime import UTC, datetime

from app.modules.reservas.schemas import CiudadViaje, TramoViaje, Viaje, VueloViaje


def _vuelo(vuelo_id: int) -> VueloViaje:
    ciudad = CiudadViaje(codigo="PEI", nombre="Pereira", zona_horaria="America/Bogota")
    momento = datetime(2027, 4, 15, 11, 0, tzinfo=UTC)
    return VueloViaje(
        id=vuelo_id,
        codigo=f"STA-{vuelo_id:05d}",
        tipo="nacional",
        origen=ciudad,
        destino=ciudad,
        salida=momento,
        llegada=momento,
        duracion_minutos=45,
        estado="programado",
    )


def _viaje(tramos: list[TramoViaje]) -> Viaje:
    return Viaje(
        id=1,
        tipo="compra",
        codigo="ABC234",
        estado="activa",
        reserva_id=None,
        compra_id=None,
        creada_en=datetime(2026, 12, 1, tzinfo=UTC),
        vence_en=None,
        pagada_en=None,
        total=0,
        total_pendiente=0,
        tramos=tramos,
        viajeros=[],
    )


def test_un_viaje_sin_orden_lo_recibe_del_indice_del_tramo():
    """`viaje_de` arma los tramos sin `orden`: ida 0 y regreso 1."""
    viaje = _viaje([TramoViaje(vuelo=_vuelo(1)), TramoViaje(vuelo=_vuelo(2))])

    assert [tramo.orden for tramo in viaje.tramos] == [0, 1]


def test_el_vuelo_alternativo_hereda_el_orden_del_tramo_que_reemplaza():
    """HU-33: el alternativo va al final de `tramos` y conserva el orden del reemplazado."""
    viaje = _viaje(
        [
            TramoViaje(vuelo=_vuelo(1)),
            TramoViaje(vuelo=_vuelo(2)),
            TramoViaje(vuelo=_vuelo(3), reemplaza_tramo=0),
        ]
    )

    assert [tramo.orden for tramo in viaje.tramos] == [0, 1, 0]


def test_un_orden_explicito_se_conserva():
    viaje = _viaje([TramoViaje(vuelo=_vuelo(1), orden=1)])

    assert viaje.tramos[0].orden == 1
