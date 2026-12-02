"""Concurrencia al cancelar una reserva o una compra (HU-34, HU-35, HU-27, RNF-17).

Cada prueba fuerza el orden con los ayudantes de `test_concurrencia_cancelacion.py`: la primera
operación toma sus locks sin confirmar, la segunda corre en otro hilo hasta esperarlos y solo
entonces la primera confirma. La fixture `base_confirmada` borra lo confirmado al terminar.
"""

from collections import Counter
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.testing import BaseConfirmada
from app.modules.monedero import service as monedero_service
from app.modules.monedero.tests.fabricas import crear_movimiento
from app.modules.reservas import service
from app.modules.reservas.models import Tiquete, Transaccion, Viajero
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado, entrada, viajero
from app.modules.reservas.tests.test_concurrencia_cancelacion import (  # ayudantes compartidos
    PRECIO,
    SALDO,
    _creador,
    _en_orden,
    _intentar,
    _movimientos,
)
from app.modules.vuelos.models import Vuelo
from app.modules.vuelos.tests.fabricas import crear_vuelo

Operacion = Callable[[Session], Any]


def _cliente_con_saldo(sesion: Session, nombre: str, saldo: int = SALDO) -> int:
    cliente = cliente_verificado(sesion, _creador(sesion), nombre_usuario=f"viaje_{nombre}")
    crear_movimiento(sesion, cliente.id, valor=saldo, saldo_resultante=saldo)
    sesion.commit()
    return cliente.id


def _reservar(sesion: Session, cliente_id: int, vuelo: Vuelo, documento: str) -> int:
    """Reserva de un viajero en económica, confirmada."""
    cuerpo = entrada([vuelo], [viajero(documento)])
    reserva = service.crear_reserva(sesion, cliente_id, cuerpo, ahora=AHORA)
    sesion.commit()
    return reserva.id


def _pagar(cliente_id: int, reserva_id: int) -> Operacion:
    return lambda sesion: service.pagar_reserva(sesion, cliente_id, reserva_id, ahora=AHORA)


def _cancelar(cliente_id: int, reserva_id: int) -> Operacion:
    return lambda sesion: service.cancelar_reserva(sesion, cliente_id, reserva_id, ahora=AHORA)


def _compra_de(sesion: Session, reserva_id: int) -> Transaccion | None:
    return sesion.scalar(select(Transaccion).where(Transaccion.reserva_id == reserva_id))


def _tiquetes_de_reserva(sesion: Session, reserva_id: int) -> list[str]:
    """Estados de los tiquetes del viajero de la reserva, estén en la reserva o en su compra."""
    return [
        estado
        for (estado,) in sesion.execute(
            select(Tiquete.estado)
            .join(Viajero, Tiquete.viajero_id == Viajero.id)
            .where(Viajero.transaccion_id == reserva_id)
            .order_by(Tiquete.id)
        )
    ]


def test_hu35_pagar_primero_hace_que_cancelar_responda_reserva_no_vigente(
    base_confirmada: BaseConfirmada,
) -> None:
    """HU-35 · HU-27 · RNF-17: si el pago va primero, cancelar espera, ve la reserva `pagada` y

    responde `reserva_no_vigente`: la compra queda activa con su tiquete y el cobro hecho.
    """
    with base_confirmada.sesion() as sesion:
        vuelo = crear_vuelo(sesion, salida=SALIDA)
        cliente = _cliente_con_saldo(sesion, "paga_antes")
        reserva = _reservar(sesion, cliente, vuelo, "1020400001")

    codigo = _en_orden(base_confirmada, _pagar(cliente, reserva), _cancelar(cliente, reserva))

    assert codigo == "reserva_no_vigente"
    with base_confirmada.sesion() as sesion:
        assert sesion.get_one(Transaccion, reserva).estado == "pagada"
        compra = _compra_de(sesion, reserva)
        assert compra is not None
        assert compra.estado == "activa"
        assert _tiquetes_de_reserva(sesion, reserva) == ["comprado"]
        assert monedero_service.saldo_de(sesion, cliente) == SALDO - PRECIO


def test_hu35_cancelar_primero_hace_que_pagar_responda_reserva_no_vigente(
    base_confirmada: BaseConfirmada,
) -> None:
    """HU-35 · HU-27 · RNF-17: si la cancelación va primero, pagar espera, ve la reserva

    `cancelada` y responde `reserva_no_vigente` sin cobrar ni crear la compra.
    """
    with base_confirmada.sesion() as sesion:
        vuelo = crear_vuelo(sesion, salida=SALIDA)
        cliente = _cliente_con_saldo(sesion, "cancela_antes")
        reserva = _reservar(sesion, cliente, vuelo, "1020400002")

    codigo = _en_orden(base_confirmada, _cancelar(cliente, reserva), _pagar(cliente, reserva))

    assert codigo == "reserva_no_vigente"
    with base_confirmada.sesion() as sesion:
        assert sesion.get_one(Transaccion, reserva).estado == "cancelada"
        assert _compra_de(sesion, reserva) is None
        assert _tiquetes_de_reserva(sesion, reserva) == ["cancelado"]
        assert _movimientos(sesion, cliente) == [("recarga", SALDO)]


def test_hu35_cancelar_y_pagar_a_la_vez_gana_una_sola(base_confirmada: BaseConfirmada) -> None:
    """HU-35 · RNF-17: cancelar y pagar la misma reserva a la vez deja una sola ganadora y la

    otra recibe `reserva_no_vigente`; el estado final nunca queda mezclado.
    """
    with base_confirmada.sesion() as sesion:
        vuelo = crear_vuelo(sesion, salida=SALIDA)
        cliente = _cliente_con_saldo(sesion, "a_la_vez", saldo=5_000_000)
        reservas = [_reservar(sesion, cliente, vuelo, f"10204001{i}") for i in range(5)]

    for reserva in reservas:
        codigos = base_confirmada.en_paralelo(
            [
                lambda sesion, r=reserva: _intentar(_pagar(cliente, r), sesion),
                lambda sesion, r=reserva: _intentar(_cancelar(cliente, r), sesion),
            ]
        )

        assert sorted(codigos, key=str) == [None, "reserva_no_vigente"]
        with base_confirmada.sesion() as sesion:
            estado = sesion.get_one(Transaccion, reserva).estado
            compra = _compra_de(sesion, reserva)
            if estado == "pagada":
                assert compra is not None
                assert _tiquetes_de_reserva(sesion, reserva) == ["comprado"]
            else:
                assert estado == "cancelada"
                assert compra is None
                assert _tiquetes_de_reserva(sesion, reserva) == ["cancelado"]
    with base_confirmada.sesion() as sesion:
        pagadas = sum(1 for r in reservas if sesion.get_one(Transaccion, r).estado == "pagada")
        assert monedero_service.saldo_de(sesion, cliente) == 5_000_000 - pagadas * PRECIO
        assert Counter(tipo for tipo, _ in _movimientos(sesion, cliente))["compra"] == pagadas
