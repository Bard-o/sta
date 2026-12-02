"""Restricciones de la base de datos del modelo de check-in (RF-52, RF-53)."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.checkin.models import Checkin
from app.modules.checkin.tests.fabricas import crear_cambio_de_silla, crear_checkin
from app.modules.reservas.tests.apoyo import SALIDA, cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import crear_compra
from app.modules.vuelos.tests.fabricas import crear_vuelo

REALIZADO_EN = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def _tiquetes(db: Session, crear_usuario: Callable[..., Any], cantidad: int) -> list:
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_modelos")
    vuelo = crear_vuelo(db, salida=SALIDA)
    return tiquetes_de(db, crear_compra(db, cliente.id, vuelo, cantidad=cantidad))


def test_el_checkin_guarda_la_clave_del_pasabordo_y_la_hora(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-52 · HU-37: el check-in guarda la clave del PDF y la hora para reenviarlo."""
    (tiquete,) = _tiquetes(db, crear_usuario, 1)

    crear_checkin(
        db,
        tiquete.id,
        pasabordo_clave=f"pasabordos/{tiquete.id}",
        realizado_en=REALIZADO_EN,
    )

    guardado = db.scalar(select(Checkin).where(Checkin.tiquete_id == tiquete.id))
    assert guardado is not None
    assert guardado.pasabordo_clave == f"pasabordos/{tiquete.id}"
    assert guardado.realizado_en == REALIZADO_EN


def test_rf53_la_base_rechaza_dos_check_in_del_mismo_tiquete(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-53: el índice único del tiquete impide un segundo check-in."""
    (tiquete,) = _tiquetes(db, crear_usuario, 1)
    crear_checkin(db, tiquete.id, pasabordo_clave="pasabordos/primero")

    with pytest.raises(IntegrityError), db.begin_nested():
        crear_checkin(db, tiquete.id, pasabordo_clave="pasabordos/segundo")


def test_rf53_la_base_rechaza_dos_cambios_de_silla_del_mismo_tiquete(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-53 · SUP-27: el índice único del tiquete impide un segundo cambio."""
    (tiquete,) = _tiquetes(db, crear_usuario, 1)
    crear_cambio_de_silla(
        db,
        tiquete.id,
        silla_anterior=tiquete.numero_silla,
        silla_nueva=tiquete.numero_silla + 1,
    )

    with pytest.raises(IntegrityError), db.begin_nested():
        crear_cambio_de_silla(
            db,
            tiquete.id,
            silla_anterior=tiquete.numero_silla + 1,
            silla_nueva=tiquete.numero_silla + 2,
        )


@pytest.mark.parametrize(
    ("silla_anterior", "silla_nueva"),
    [(0, 10), (10, 0), (10, 10)],
    ids=["anterior_no_positiva", "nueva_no_positiva", "sillas_iguales"],
)
def test_rf53_los_cambios_rechazan_sillas_invalidas(
    db: Session,
    crear_usuario: Callable[..., Any],
    silla_anterior: int,
    silla_nueva: int,
) -> None:
    """RF-53: las sillas son números positivos y un cambio debe mover la silla."""
    (tiquete,) = _tiquetes(db, crear_usuario, 1)

    with pytest.raises(IntegrityError), db.begin_nested():
        crear_cambio_de_silla(
            db,
            tiquete.id,
            silla_anterior=silla_anterior,
            silla_nueva=silla_nueva,
        )


def test_la_clave_del_pasabordo_es_unica(db: Session, crear_usuario: Callable[..., Any]) -> None:
    """RF-52: dos tiquetes no pueden apuntar al mismo PDF."""
    tiquete_uno, tiquete_dos = _tiquetes(db, crear_usuario, 2)
    crear_checkin(db, tiquete_uno.id, pasabordo_clave="pasabordos/mismo")

    with pytest.raises(IntegrityError), db.begin_nested():
        crear_checkin(db, tiquete_dos.id, pasabordo_clave="pasabordos/mismo")


def test_el_cambio_exige_un_tiquete_existente(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-53: un cambio siempre pertenece a un tiquete existente."""
    with pytest.raises(IntegrityError), db.begin_nested():
        crear_cambio_de_silla(db, 999_999, silla_anterior=1, silla_nueva=2)


def test_el_checkin_exige_un_tiquete_existente(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-52: un check-in siempre pertenece a un tiquete existente."""
    with pytest.raises(IntegrityError), db.begin_nested():
        crear_checkin(db, 999_999, pasabordo_clave="pasabordos/huerfano")
