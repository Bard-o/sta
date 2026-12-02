"""Concurrencia de los registros únicos del check-in (RF-53).

Dos peticiones simultáneas del mismo tiquete compiten por el índice único. Una gana y la otra
recibe la violación de unicidad, así que queda un solo check-in y un solo cambio de silla.
"""

from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import Rol
from app.core.testing import CONTRASENA_TEST, BaseConfirmada
from app.modules.checkin.models import CambioDeSilla, Checkin
from app.modules.checkin.tests.fabricas import crear_cambio_de_silla, crear_checkin
from app.modules.reservas.tests.apoyo import SALIDA, cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import crear_compra
from app.modules.usuarios import service as usuarios_service
from app.modules.vuelos.tests.fabricas import crear_vuelo


def _creador_de_usuarios(sesion: Session) -> Callable[..., Any]:
    """Lo mismo que la fixture `crear_usuario`, con una sesión que confirma de verdad."""

    def _crear(
        rol: Rol = Rol.CLIENTE,
        *,
        nombre_usuario: str | None = None,
        contrasena: str = CONTRASENA_TEST,
        email: str | None = None,
    ) -> Any:
        return usuarios_service.crear_usuario(
            sesion,
            nombre_usuario=nombre_usuario or f"{rol.value}_test",
            contrasena=contrasena,
            rol=rol,
            email=email,
        )

    return _crear


def _tiquete_confirmado(base: BaseConfirmada) -> int:
    """Crea y confirma un tiquete pagado para que los dos hilos lo vean."""
    with base.sesion() as sesion:
        cliente = cliente_verificado(
            sesion,
            _creador_de_usuarios(sesion),
            nombre_usuario="checkin_concurrencia",
        )
        vuelo = crear_vuelo(sesion, salida=SALIDA)
        compra = crear_compra(sesion, cliente.id, vuelo, cantidad=1)
        tiquete_id = tiquetes_de(sesion, compra)[0].id
        sesion.commit()
    return tiquete_id


def _intentar_check_in(tiquete_id: int) -> Callable[[Session], str]:
    def trabajo(sesion: Session) -> str:
        try:
            crear_checkin(sesion, tiquete_id)
            sesion.commit()
        except IntegrityError:
            sesion.rollback()
            return "duplicado"
        return "ok"

    return trabajo


def _intentar_cambio_de_silla(tiquete_id: int) -> Callable[[Session], str]:
    def trabajo(sesion: Session) -> str:
        try:
            crear_cambio_de_silla(
                sesion,
                tiquete_id,
                silla_anterior=1,
                silla_nueva=2,
            )
            sesion.commit()
        except IntegrityError:
            sesion.rollback()
            return "duplicado"
        return "ok"

    return trabajo


def test_rf53_dos_check_in_simultaneos_dejan_un_solo_registro(
    base_confirmada: BaseConfirmada,
) -> None:
    """RF-53: dos check-in simultáneos del mismo tiquete dejan uno solo."""
    tiquete_id = _tiquete_confirmado(base_confirmada)

    resultados = base_confirmada.en_paralelo(
        [_intentar_check_in(tiquete_id), _intentar_check_in(tiquete_id)]
    )

    assert sorted(resultados) == ["duplicado", "ok"]
    with base_confirmada.sesion() as sesion:
        assert (
            sesion.scalar(
                select(func.count()).select_from(Checkin).where(Checkin.tiquete_id == tiquete_id)
            )
            == 1
        )


def test_rf53_dos_cambios_de_silla_simultaneos_dejan_un_solo_registro(
    base_confirmada: BaseConfirmada,
) -> None:
    """RF-53 · SUP-27: dos cambios simultáneos del mismo tiquete dejan uno solo."""
    tiquete_id = _tiquete_confirmado(base_confirmada)

    resultados = base_confirmada.en_paralelo(
        [
            _intentar_cambio_de_silla(tiquete_id),
            _intentar_cambio_de_silla(tiquete_id),
        ]
    )

    assert sorted(resultados) == ["duplicado", "ok"]
    with base_confirmada.sesion() as sesion:
        assert (
            sesion.scalar(
                select(func.count())
                .select_from(CambioDeSilla)
                .where(CambioDeSilla.tiquete_id == tiquete_id)
            )
            == 1
        )
