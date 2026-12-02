"""Funciones públicas del check-in (HU-37 a HU-40, RF-49 a RF-53)."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.modules.checkin import service
from app.modules.checkin.tests.fabricas import crear_cambio_de_silla, crear_checkin
from app.modules.reservas import service as reservas_service
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import crear_compra
from app.modules.vuelos.tests.fabricas import crear_vuelo


def _tiquetes(db: Session, crear_usuario: Callable[..., Any], cantidad: int) -> list:
    """Compra pagada de `cantidad` tiquetes en un vuelo programado."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="checkin_funciones")
    vuelo = crear_vuelo(db, salida=SALIDA)
    return tiquetes_de(db, crear_compra(db, cliente.id, vuelo, cantidad=cantidad))


def test_tiquetes_con_checkin_devuelve_solo_los_tiquetes_que_tienen_checkin(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-49: la consulta devuelve solo los tiquetes con check-in, no todos los ids."""
    tiquetes = _tiquetes(db, crear_usuario, 3)
    crear_checkin(db, tiquetes[0].id)
    crear_checkin(db, tiquetes[2].id)

    assert service.tiquetes_con_checkin(db, [tiquete.id for tiquete in tiquetes]) == {
        tiquetes[0].id,
        tiquetes[2].id,
    }


def test_tiquetes_con_checkin_ignora_ids_inexistentes_y_lista_vacia(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-49: un tiquete sin check-in o un id que no existe no aparece."""
    (tiquete,) = _tiquetes(db, crear_usuario, 1)

    assert service.tiquetes_con_checkin(db, []) == set()
    assert service.tiquetes_con_checkin(db, [tiquete.id, 999_999]) == set()


def test_cambio_de_silla_usado_solo_para_el_tiquete_que_cambio(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-53 · SUP-27: solo el tiquete que cambió de silla tiene el cambio usado."""
    tiquete_uno, tiquete_dos = _tiquetes(db, crear_usuario, 2)
    crear_cambio_de_silla(
        db,
        tiquete_uno.id,
        silla_anterior=tiquete_uno.numero_silla,
        silla_nueva=tiquete_uno.numero_silla + 10,
    )

    assert service.cambio_de_silla_usado(db, tiquete_uno.id) is True
    assert service.cambio_de_silla_usado(db, tiquete_dos.id) is False
    assert service.cambio_de_silla_usado(db, 999_999) is False


def test_cambio_de_silla_usado_despues_de_mover_la_silla(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-53 · HU-39: el registro del cambio acompaña al movimiento de silla de reservas."""
    (tiquete,) = _tiquetes(db, crear_usuario, 1)
    silla_anterior = tiquete.numero_silla
    silla_nueva = silla_anterior + 10

    assert service.cambio_de_silla_usado(db, tiquete.id) is False
    reservas_service.cambiar_silla(db, tiquete.id, silla_nueva, ahora=AHORA)
    crear_cambio_de_silla(
        db,
        tiquete.id,
        silla_anterior=silla_anterior,
        silla_nueva=silla_nueva,
    )

    assert service.cambio_de_silla_usado(db, tiquete.id) is True


def test_la_ventana_se_calcula_sobre_la_salida_del_tiquete(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-49: la salida del DTO de reservas es el instante que usa la ventana."""
    (tiquete,) = _tiquetes(db, crear_usuario, 1)
    tiquete = reservas_service.obtener_tiquete(db, tiquete.id)

    ventana = service.ventana_de_checkin(tiquete.salida)

    assert ventana.apertura == tiquete.salida - timedelta(hours=24)
    assert ventana.cierre == tiquete.salida - timedelta(hours=1)
