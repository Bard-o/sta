"""Concurrencia del cambio de silla con hilos y conexiones reales (RF-42, RF-53).

Dos viajeros intentan al mismo tiempo la misma silla libre. El lock de asesoría del vuelo los
serializa y el índice único parcial deja ganar a uno solo; el otro recibe `silla_ocupada` sin
perder la suya.
"""

from collections import Counter
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import Rol
from app.core.testing import CONTRASENA_TEST, BaseConfirmada
from app.modules.reservas import service
from app.modules.reservas.models import Tiquete
from app.modules.reservas.tests import fabricas
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado, tiquetes_de
from app.modules.usuarios import service as usuarios_service
from app.modules.vuelos.tests.fabricas import crear_vuelo


def _crear_usuario(sesion: Session) -> Callable[..., Any]:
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
            nombre_usuario=nombre_usuario or "cliente_silla",
            contrasena=contrasena,
            rol=rol,
            email=email,
        )

    return _crear


def test_rf42_dos_cambios_simultaneos_a_la_misma_silla(
    base_confirmada: BaseConfirmada,
) -> None:
    """RF-42 · RF-53: de dos cambios simultáneos a la misma silla, uno gana y el otro recibe
    `silla_ocupada`; el perdedor conserva la silla que tenía."""
    silla_objetivo = 100
    with base_confirmada.sesion() as sesion:
        cliente = cliente_verificado(
            sesion, _crear_usuario(sesion), nombre_usuario="silla_concurrente"
        )
        vuelo = crear_vuelo(sesion, salida=SALIDA)
        tiquete_a = tiquetes_de(
            sesion, fabricas.crear_compra(sesion, cliente.id, vuelo, cantidad=1)
        )[0]
        tiquete_b = tiquetes_de(
            sesion, fabricas.crear_compra(sesion, cliente.id, vuelo, cantidad=1)
        )[0]
        ids = (tiquete_a.id, tiquete_b.id)
        sillas_originales = {tiquete_a.numero_silla, tiquete_b.numero_silla}
        sesion.commit()

    def intentar(tiquete_id: int) -> Callable[[Session], str | None]:
        def trabajo(sesion: Session) -> str | None:
            try:
                service.cambiar_silla(sesion, tiquete_id, silla_objetivo, ahora=AHORA)
                sesion.commit()
            except AppError as error:
                sesion.rollback()
                return error.codigo
            return None

        return trabajo

    resultados = base_confirmada.en_paralelo([intentar(ids[0]), intentar(ids[1])])

    assert Counter(resultados) == Counter([None, "silla_ocupada"])
    with base_confirmada.sesion() as sesion:
        sillas = dict(
            sesion.execute(
                select(Tiquete.id, Tiquete.numero_silla).where(Tiquete.id.in_(ids))
            ).all()
        )
        assert list(sillas.values()).count(silla_objetivo) == 1
        assert set(sillas.values()) & sillas_originales
