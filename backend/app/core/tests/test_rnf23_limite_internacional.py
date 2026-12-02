"""RNF-23: con el límite internacional en 4 horas, búsqueda, carrito y reserva dejan de vender
4 horas antes de la salida (issue #175; método de validación del SRS)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.testing import ReglasCambiadas
from app.modules.busqueda import service as busqueda_service
from app.modules.carrito import service as carrito_service
from app.modules.carrito.schemas import SeleccionEntrada
from app.modules.carrito.tests.fabricas import crear_seleccion
from app.modules.reservas import service as reservas_service
from app.modules.reservas.tests.apoyo import cliente_verificado, entrada
from app.modules.vuelos import service as vuelos_service
from app.modules.vuelos.service import FiltrosBusqueda
from app.modules.vuelos.tests.fabricas import crear_vuelo

AHORA = datetime(2027, 3, 1, 15, 0, tzinfo=UTC)
# Entre el límite del SRS (3 h) y el nuevo (4 h): se vende con el uno y no con el otro.
SALIDA = AHORA + timedelta(hours=3, minutes=30)


def _internacional(db: Session) -> Any:
    return crear_vuelo(
        db, origen="PEI", destino="JFK", tipo="internacional", salida=SALIDA, duracion_minutos=330
    )


def _ids_en_la_busqueda(db: Session) -> set[int]:
    pagina = busqueda_service.buscar_vuelos(
        db, FiltrosBusqueda(origen="PEI", destino="JFK"), usuario=None, ahora=AHORA
    )
    return {item.id for item in pagina.items}


def _seleccion(vuelo: Any) -> SeleccionEntrada:
    return SeleccionEntrada.model_validate(
        {"tramos": [{"vuelo_id": vuelo.id, "clase": "economica"}], "viajeros": 1}
    )


def test_rnf23_con_los_valores_del_srs_un_internacional_se_vende_hasta_3_horas_antes(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RNF-23 · RF-43: con el SRS, a 3 h 30 min de la salida el internacional se vende."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_rnf23_srs")
    vuelo = _internacional(db)

    assert vuelos_service.limite_de_venta("internacional", SALIDA) == SALIDA - timedelta(hours=3)
    assert vuelo.id in _ids_en_la_busqueda(db)
    agregada = carrito_service.agregar_seleccion(db, cliente.id, _seleccion(vuelo), ahora=AHORA)
    assert agregada.confirmable is True
    reserva = reservas_service.crear_reserva(db, cliente.id, entrada([vuelo]), ahora=AHORA)
    assert reserva.vence_en == SALIDA - timedelta(hours=3)


def test_rnf23_con_el_limite_internacional_en_4_horas_busqueda_carrito_y_reserva_dejan_de_vender(
    db: Session,
    crear_usuario: Callable[..., Any],
    cambiar_reglas: Callable[..., ReglasCambiadas],
) -> None:
    """RNF-23: con LIMITE_VENTA_INTERNACIONAL_HORAS=4, a 3 h 30 min ya no se vende."""
    cambiar_reglas(limite_venta_internacional_horas=4)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_rnf23_4h")
    vuelo = _internacional(db)

    assert vuelos_service.limite_de_venta("internacional", SALIDA) == SALIDA - timedelta(hours=4)
    # Búsqueda (HU-20).
    assert vuelo.id not in _ids_en_la_busqueda(db)
    # Carrito al agregar (HU-22).
    with pytest.raises(reservas_service.FueraDePlazo) as agregar:
        carrito_service.agregar_seleccion(db, cliente.id, _seleccion(vuelo), ahora=AHORA)
    assert "cierra 4 horas antes de la salida (1 hora si es nacional)" in agregar.value.mensaje
    # Carrito al leer (HU-23).
    crear_seleccion(db, cliente.id, [vuelo])
    seleccion = carrito_service.obtener_carrito(db, cliente.id, ahora=AHORA).selecciones[0]
    assert [aviso.codigo for aviso in seleccion.avisos] == ["fuera_de_plazo"]
    assert seleccion.confirmable is False
    # Reserva (HU-24).
    with pytest.raises(reservas_service.FueraDePlazo) as reservar:
        reservas_service.crear_reserva(db, cliente.id, entrada([vuelo]), ahora=AHORA)
    assert "cierra 4 horas" in reservar.value.mensaje


def test_rnf23_el_limite_internacional_no_cambia_el_nacional(
    cambiar_reglas: Callable[..., ReglasCambiadas],
) -> None:
    """RNF-23: cambiar la regla internacional deja el nacional en 1 hora."""
    cambiar_reglas(limite_venta_internacional_horas=4)
    assert vuelos_service.limite_de_venta("nacional", SALIDA) == SALIDA - timedelta(hours=1)
