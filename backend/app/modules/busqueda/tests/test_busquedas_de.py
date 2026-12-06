"""RF-29, RF-60: búsquedas del cliente como insumo de la recomendación.

Cada test cita el criterio que cubre. La consulta la usa el módulo de recomendación; aquí se
prueba que devuelve solo las búsquedas del cliente, con sus criterios, y en orden.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import Rol
from app.modules.busqueda import service
from app.modules.busqueda.models import Busqueda

_MOMENTO = datetime(2027, 3, 10, 15, 0, tzinfo=UTC)


def _cliente(
    db: Session,
    crear_usuario: Callable[..., Any],
    *,
    nombre_usuario: str = "lauragomez",
    email: str = "laura@example.com",
) -> Any:
    return crear_usuario(Rol.CLIENTE, nombre_usuario=nombre_usuario, email=email)


def _busqueda(
    db: Session,
    usuario: Any,
    *,
    criterios: dict[str, Any],
    total: int,
    registrada_en: datetime,
) -> Busqueda:
    busqueda = Busqueda(
        usuario_id=usuario.id,
        criterios=criterios,
        total=total,
        registrada_en=registrada_en,
    )
    db.add(busqueda)
    db.commit()
    return busqueda


def test_rf60_busquedas_de_devuelve_las_del_cliente_con_criterios_total_y_fecha(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60: la recomendación recibe las búsquedas del cliente con sus criterios, el total
    de resultados y la fecha, de la más antigua a la más reciente."""
    cliente = _cliente(db, crear_usuario)
    _busqueda(
        db,
        cliente,
        criterios={"origen": "PEI", "destino": "BOG", "orden": "precio"},
        total=8,
        registrada_en=_MOMENTO,
    )
    _busqueda(
        db,
        cliente,
        criterios={"origen": "MDE", "fecha_desde": "2027-04-01", "orden": "salida"},
        total=0,
        registrada_en=_MOMENTO - timedelta(days=2),
    )

    busquedas = service.busquedas_de(db, cliente.id)

    assert [busqueda.criterios for busqueda in busquedas] == [
        {"origen": "MDE", "fecha_desde": "2027-04-01", "orden": "salida"},
        {"origen": "PEI", "destino": "BOG", "orden": "precio"},
    ]
    assert [busqueda.total for busqueda in busquedas] == [0, 8]
    assert [busqueda.registrada_en for busqueda in busquedas] == [
        _MOMENTO - timedelta(days=2),
        _MOMENTO,
    ]


def test_rf60_busquedas_de_nunca_devuelve_las_de_otro_cliente(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60: las búsquedas de otros clientes nunca aparecen."""
    cliente = _cliente(db, crear_usuario)
    otro = _cliente(db, crear_usuario, nombre_usuario="pedrorios", email="pedro@example.com")
    _busqueda(
        db,
        cliente,
        criterios={"origen": "PEI"},
        total=1,
        registrada_en=_MOMENTO,
    )
    _busqueda(
        db,
        otro,
        criterios={"origen": "BOG"},
        total=2,
        registrada_en=_MOMENTO,
    )

    busquedas = service.busquedas_de(db, cliente.id)

    assert len(busquedas) == 1
    assert busquedas[0].criterios == {"origen": "PEI"}


def test_busquedas_de_filtra_por_desde_inclusive(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """Contrato: `desde` filtra por la fecha de registro y deja por fuera las anteriores."""
    cliente = _cliente(db, crear_usuario)
    _busqueda(
        db,
        cliente,
        criterios={"origen": "PEI"},
        total=1,
        registrada_en=_MOMENTO - timedelta(days=10),
    )
    _busqueda(
        db,
        cliente,
        criterios={"origen": "BOG"},
        total=2,
        registrada_en=_MOMENTO,
    )
    _busqueda(
        db,
        cliente,
        criterios={"origen": "MDE"},
        total=3,
        registrada_en=_MOMENTO + timedelta(days=1),
    )

    busquedas = service.busquedas_de(db, cliente.id, desde=_MOMENTO)

    assert [busqueda.criterios["origen"] for busqueda in busquedas] == ["BOG", "MDE"]


def test_busquedas_de_sin_registros_devuelve_lista_vacia(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-60: un cliente sin búsquedas no rompe la recomendación."""
    cliente = _cliente(db, crear_usuario)

    assert service.busquedas_de(db, cliente.id) == []
