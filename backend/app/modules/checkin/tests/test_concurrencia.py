"""Concurrencia de los registros únicos del check-in (RF-53).

Dos peticiones simultáneas del mismo tiquete compiten por el índice único. Una gana y la otra
recibe la violación de unicidad, así que queda un solo check-in y un solo cambio de silla.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import AdjuntoEnCola, CorreoEnCola
from app.core.security import Rol
from app.core.testing import CONTRASENA_TEST, BaseConfirmada
from app.modules.checkin import service
from app.modules.checkin.models import CambioDeSilla, Checkin
from app.modules.checkin.tests.fabricas import crear_cambio_de_silla, crear_checkin
from app.modules.reservas import service as reservas_service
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
        compra = crear_compra(sesion, cliente.id, vuelo, cantidad=1, codigo="CONC12")
        tiquete_id = tiquetes_de(sesion, compra)[0].id
        sesion.commit()
    return tiquete_id


def _compra_confirmada(
    base: BaseConfirmada, *, cantidad: int = 1, codigo: str = "CONC56"
) -> tuple[int, list[int]]:
    """Cliente y tiquetes pagados, confirmados para que los dos hilos los vean."""
    with base.sesion() as sesion:
        cliente = cliente_verificado(
            sesion,
            _creador_de_usuarios(sesion),
            nombre_usuario="checkin_concurrencia",
        )
        vuelo = crear_vuelo(sesion, salida=SALIDA)
        compra = crear_compra(sesion, cliente.id, vuelo, cantidad=cantidad, codigo=codigo)
        tiquete_ids = [tiquete.id for tiquete in tiquetes_de(sesion, compra)]
        sesion.commit()
    return cliente.id, tiquete_ids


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


def _intentar_cambio_de_la_persona(
    tiquete_id: int, cliente_id: int, numero_silla: int, ahora: datetime
) -> Callable[[Session], str]:
    def trabajo(sesion: Session) -> str:
        try:
            service.cambiar_silla(
                sesion,
                tiquete_id,
                numero_silla,
                cliente_id=cliente_id,
                ahora=ahora,
            )
            sesion.commit()
        except reservas_service.SillaOcupada:
            sesion.rollback()
            return "ocupada"
        except service.CambioDeSillaUsado:
            sesion.rollback()
            return "usado"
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


def test_hu37_dos_confirmaciones_simultaneas_dejan_un_checkin_y_un_correo(
    base_confirmada: BaseConfirmada,
) -> None:
    """HU-37 · RNF-17: dos confirmaciones simultáneas dejan un check-in y un solo correo.

    La compuerta es el índice único de `checkins`; el perdedor no alcanza a generar ni guardar
    el PDF, así que el archivo del ganador no se pisa.
    """
    tiquete_id = _tiquete_confirmado(base_confirmada)
    ahora = SALIDA - timedelta(hours=2)

    def trabajo(sesion: Session) -> str:
        try:
            service.confirmar_checkin(sesion, [tiquete_id], {tiquete_id}, ahora=ahora)
            sesion.commit()
        except service.TiqueteConCheckin:
            sesion.rollback()
            return "duplicado"
        return "ok"

    resultados = base_confirmada.en_paralelo([trabajo, trabajo])

    assert sorted(resultados) == ["duplicado", "ok"]
    with base_confirmada.sesion() as sesion:
        assert (
            sesion.scalar(
                select(func.count()).select_from(Checkin).where(Checkin.tiquete_id == tiquete_id)
            )
            == 1
        )
        assert sesion.scalar(select(func.count()).select_from(CorreoEnCola)) == 1
        assert sesion.scalar(select(func.count()).select_from(AdjuntoEnCola)) == 1


def test_rnf17_dos_peticiones_simultaneas_por_la_misma_silla_solo_una_gana(
    base_confirmada: BaseConfirmada,
) -> None:
    """RNF-17 · HU-39: dos viajeros que eligen la misma silla; uno la gana y el otro conserva
    su silla y su cambio."""
    cliente_id, [tiquete_uno, tiquete_dos] = _compra_confirmada(
        base_confirmada, cantidad=2, codigo="CONC34"
    )
    ahora = SALIDA - timedelta(hours=2)

    resultados = base_confirmada.en_paralelo(
        [
            _intentar_cambio_de_la_persona(tiquete_uno, cliente_id, 41, ahora),
            _intentar_cambio_de_la_persona(tiquete_dos, cliente_id, 41, ahora),
        ]
    )

    assert sorted(resultados) == ["ocupada", "ok"]
    ganador = tiquete_uno if resultados[0] == "ok" else tiquete_dos
    perdedor = tiquete_dos if resultados[0] == "ok" else tiquete_uno
    with base_confirmada.sesion() as sesion:
        assert reservas_service.obtener_tiquete(sesion, ganador).numero_silla == 41
        assert reservas_service.obtener_tiquete(sesion, perdedor).numero_silla in (26, 27)
        assert service.cambio_de_silla_usado(sesion, ganador) is True
        assert service.cambio_de_silla_usado(sesion, perdedor) is False
        assert sesion.scalar(select(func.count()).select_from(CambioDeSilla)) == 1


def test_rf53_dos_cambios_simultaneos_del_mismo_tiquete_responden_cambio_de_silla_usado(
    base_confirmada: BaseConfirmada,
) -> None:
    """RF-53 · HU-39: si el mismo tiquete intenta dos cambios a la vez, uno gana y el otro
    recibe `cambio_de_silla_usado` sin dejar la silla a medio mover."""
    cliente_id, [tiquete_id] = _compra_confirmada(base_confirmada, cantidad=1, codigo="CONC56")
    ahora = SALIDA - timedelta(hours=2)

    resultados = base_confirmada.en_paralelo(
        [
            _intentar_cambio_de_la_persona(tiquete_id, cliente_id, 41, ahora),
            _intentar_cambio_de_la_persona(tiquete_id, cliente_id, 42, ahora),
        ]
    )

    assert sorted(resultados) == ["ok", "usado"]
    silla_ganadora = 41 if resultados[0] == "ok" else 42
    with base_confirmada.sesion() as sesion:
        assert reservas_service.obtener_tiquete(sesion, tiquete_id).numero_silla == silla_ganadora
        assert sesion.scalar(select(func.count()).select_from(CambioDeSilla)) == 1
