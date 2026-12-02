"""Fábricas de las filas propias del módulo check-in para los tests.

Para los tiquetes se reutilizan `reservas.tests.fabricas` y `vuelos.tests.fabricas`; aquí solo
se crean los check-in, los cambios de silla y las consultas fallidas.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.modules.checkin.models import CambioDeSilla, Checkin, ConsultaCheckinFallida


def crear_checkin(
    db: Session,
    tiquete_id: int,
    *,
    pasabordo_clave: str | None = None,
    realizado_en: datetime | None = None,
) -> Checkin:
    """Check-in de un tiquete con la clave del pasabordo y la hora indicadas."""
    checkin = Checkin(
        tiquete_id=tiquete_id,
        pasabordo_clave=pasabordo_clave or f"pasabordos/{tiquete_id}",
        realizado_en=realizado_en or datetime.now(UTC),
    )
    db.add(checkin)
    db.flush()
    return checkin


def crear_cambio_de_silla(
    db: Session,
    tiquete_id: int,
    *,
    silla_anterior: int,
    silla_nueva: int,
    realizado_en: datetime | None = None,
) -> CambioDeSilla:
    """Cambio de silla de un tiquete; falla si el tiquete ya tiene otro."""
    cambio = CambioDeSilla(
        tiquete_id=tiquete_id,
        silla_anterior=silla_anterior,
        silla_nueva=silla_nueva,
        realizado_en=realizado_en or datetime.now(UTC),
    )
    db.add(cambio)
    db.flush()
    return cambio


def crear_consulta_fallida(
    db: Session,
    ip: str = "203.0.113.10",
    *,
    ahora: datetime | None = None,
) -> ConsultaCheckinFallida:
    """Consulta fallida de una IP en el momento indicado."""
    consulta = ConsultaCheckinFallida(ip=ip, creado_en=ahora or datetime.now(UTC))
    db.add(consulta)
    db.flush()
    return consulta
