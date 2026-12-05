"""Concurrencia de la reubicación por la última silla (HU-33, RF-41, RF-42, RNF-17).

Dos clientes deciden a la vez por el único puesto que queda del mismo vuelo alternativo. Los
locks de asesoría del vuelo serializan la validación de cupo y la asignación; uno gana y el otro
recibe `clase_agotada` sin perder su decisión pendiente. Usa `base_confirmada`, que da sesiones
que confirman de verdad.
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import Rol
from app.core.testing import CONTRASENA_TEST, BaseConfirmada
from app.modules.reservas import service
from app.modules.reservas.models import Tiquete, Transaccion
from app.modules.reservas.schemas import DecisionTiqueteEntrada
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado
from app.modules.reservas.tests.fabricas import crear_compra
from app.modules.usuarios import service as usuarios_service
from app.modules.vuelos.tests.fabricas import crear_vuelo

PLAZO = timedelta(hours=48)


def _creador(sesion: Session) -> Callable[..., Any]:
    """`crear_usuario` sobre una sesión que confirma de verdad."""

    def _crear(
        rol: Rol = Rol.CLIENTE,
        *,
        nombre_usuario: str,
        contrasena: str = CONTRASENA_TEST,
        email: str | None = None,
    ) -> Any:
        return usuarios_service.crear_usuario(
            sesion, nombre_usuario=nombre_usuario, contrasena=contrasena, rol=rol, email=email
        )

    return _crear


def _cancelar(vuelo: Any) -> None:
    vuelo.estado = "cancelado"
    vuelo.motivo_cancelacion = "huelga"
    vuelo.detalle_cancelacion = "Paro de controladores aéreos."
    vuelo.cancelado_en = AHORA


def _escenario(base: BaseConfirmada) -> tuple[int, int, int, int, int, int, int]:
    """Dos compras con un tiquete pendiente cada una y un solo puesto alternativo."""
    with base.sesion() as sesion:
        crear = _creador(sesion)
        cliente1 = cliente_verificado(sesion, crear, nombre_usuario="conc_decision_1")
        cliente2 = cliente_verificado(sesion, crear, nombre_usuario="conc_decision_2")
        ida1 = crear_vuelo(sesion, salida=SALIDA)
        ida2 = crear_vuelo(sesion, salida=SALIDA + timedelta(hours=1))
        alternativa = crear_vuelo(
            sesion,
            salida=SALIDA + timedelta(days=1),
            capacidad_primera=1,
            capacidad_economica=1,
        )
        _cancelar(ida1)
        _cancelar(ida2)
        compra1 = crear_compra(sesion, cliente1.id, ida1, pagada_en=AHORA, estado="activa")
        compra2 = crear_compra(sesion, cliente2.id, ida2, pagada_en=AHORA, estado="activa")
        tiquete1 = sesion.scalars(select(Tiquete).where(Tiquete.vuelo_id == ida1.id)).one()
        tiquete2 = sesion.scalars(select(Tiquete).where(Tiquete.vuelo_id == ida2.id)).one()
        tiquete1.estado = "pendiente_decision"
        tiquete1.decidir_hasta = AHORA + PLAZO
        tiquete2.estado = "pendiente_decision"
        tiquete2.decidir_hasta = AHORA + PLAZO
        sesion.commit()
        return (
            cliente1.id,
            cliente2.id,
            compra1.id,
            compra2.id,
            tiquete1.id,
            tiquete2.id,
            alternativa.id,
        )


def _decidir(
    cliente_id: int, compra_id: int, tiquete_id: int, vuelo_id: int
) -> Callable[[Session], str | None]:
    def _trabajo(sesion: Session) -> str | None:
        try:
            service.decidir(
                sesion,
                cliente_id,
                compra_id,
                [
                    DecisionTiqueteEntrada(
                        tiquete_id=tiquete_id,
                        opcion="reubicacion",
                        vuelo_id=vuelo_id,
                    )
                ],
                ahora=AHORA,
            )
            sesion.commit()
        except AppError as error:
            sesion.rollback()
            return error.codigo
        return None

    return _trabajo


def test_hu33_dos_reubicaciones_por_la_ultima_silla(base_confirmada: BaseConfirmada) -> None:
    """HU-33 · RF-41 · RNF-17: una reubicación gana la silla y la otra responde
    `clase_agotada`; el tiquete perdedor sigue pendiente y no se reembolsa nada."""
    (
        cliente1,
        cliente2,
        compra1,
        compra2,
        tiquete1,
        tiquete2,
        alternativa,
    ) = _escenario(base_confirmada)

    resultados = base_confirmada.en_paralelo(
        [
            _decidir(cliente1, compra1, tiquete1, alternativa),
            _decidir(cliente2, compra2, tiquete2, alternativa),
        ]
    )

    assert set(resultados) == {None, "clase_agotada"}
    with base_confirmada.sesion() as sesion:
        activos = list(
            sesion.scalars(
                select(Tiquete).where(
                    Tiquete.vuelo_id == alternativa,
                    Tiquete.estado == "comprado",
                )
            )
        )
        originales = list(
            sesion.scalars(select(Tiquete).where(Tiquete.id.in_([tiquete1, tiquete2])))
        )
        compras = {
            compra.id: compra.estado
            for compra in sesion.scalars(
                select(Transaccion).where(Transaccion.id.in_([compra1, compra2]))
            )
        }
        assert len(activos) == 1
        assert sorted(t.estado for t in originales) == ["pendiente_decision", "reubicado"]
        assert sorted(compras.values()) == ["activa", "reubicada"]
