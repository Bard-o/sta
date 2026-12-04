"""Endpoints de reservas, compras y Mis viajes. Contrato: docs/api/iteracion-2.md (HU-24 a HU-27)
y docs/api/iteracion-3.md (HU-33 a HU-36).

Reservar (#118), comprar (#124), el trayecto completo (#130), pagar una reserva y Mis viajes
(#131), cancelar una reserva (#181) y una compra (#182) ya están implementados: los endpoints
validan la sesión y el rol, y delegan en el service.

La decisión tras una fuerza mayor (HU-33) ya está implementada: los endpoints validan la sesión,
el rol y el cuerpo, y delegan en el service.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.auth import UsuarioActual, require_role
from app.core.db import DbSession
from app.core.errors import respuestas_error
from app.core.security import Rol
from app.modules.reservas import service
from app.modules.reservas.schemas import (
    CancelacionCompraEntrada,
    CancelacionCompraSalida,
    CancelacionCompraVistaPrevia,
    DecisionCompra,
    DecisionEntrada,
    DecisionSalida,
    EstadoViaje,
    PaginaViajes,
    PagoReservaEntrada,
    PagoReservaSalida,
    TipoViaje,
    Viaje,
    ViajeEntrada,
)

Cliente = Annotated[UsuarioActual, Depends(require_role(Rol.CLIENTE))]
Pagina = Annotated[int, Query(ge=1)]
PorPagina = Annotated[int, Query(ge=1, le=100)]
_FECHA_VIAJE = "Día de salida del primer tramo, en hora de Colombia."

# ---------- Reservas ----------

reservas = APIRouter(prefix="/reservas", tags=["reservas"])


@reservas.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=Viaje,
    responses=respuestas_error(409),
)
def reservar(datos: ViajeEntrada, usuario: Cliente, db: DbSession) -> Viaje:
    """Reserva sin pagar: asigna sillas, congela el precio y fija el vencimiento (HU-24, HU-26)."""
    transaccion = service.crear_reserva(db, usuario.id, datos)
    db.commit()
    return service.viaje_de(db, transaccion)


@reservas.post(
    "/{reserva_id}/pagar",
    response_model=PagoReservaSalida,
    responses=respuestas_error(404, 409),
)
def pagar_reserva(
    reserva_id: int, datos: PagoReservaEntrada, usuario: Cliente, db: DbSession
) -> PagoReservaSalida:
    """Paga la reserva completa o algunos viajeros al precio congelado (HU-27, RF-38)."""
    reserva, compra = service.pagar_reserva(db, usuario.id, reserva_id, datos.viajero_ids)
    db.commit()
    return PagoReservaSalida(
        reserva=service.viaje_de(db, reserva), compra=service.viaje_de(db, compra)
    )


@reservas.get("/{reserva_id}", response_model=Viaje, responses=respuestas_error(404))
def obtener_reserva(reserva_id: int, usuario: Cliente, db: DbSession) -> Viaje:
    """Detalle de una reserva del cliente, en cualquier estado (HU-36)."""
    reserva = service.obtener_reserva(db, usuario.id, reserva_id)
    db.commit()
    return service.viaje_de(db, reserva)


@reservas.post(
    "/{reserva_id}/cancelar",
    response_model=Viaje,
    responses=respuestas_error(404, 409),
)
def cancelar_reserva(reserva_id: int, usuario: Cliente, db: DbSession) -> Viaje:
    """Cancela una reserva vigente y libera las sillas que siguen reservadas (HU-35)."""
    reserva = service.cancelar_reserva(db, usuario.id, reserva_id)
    db.commit()
    return service.viaje_de(db, reserva)


# ---------- Compras ----------

compras = APIRouter(prefix="/compras", tags=["reservas"])


@compras.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=Viaje,
    responses=respuestas_error(409),
)
def iniciar_compra(datos: ViajeEntrada, usuario: Cliente, db: DbSession) -> Viaje:
    """Asigna las sillas y las bloquea 15 minutos mientras el cliente paga (HU-25, SUP-15)."""
    compra = service.crear_compra(db, usuario.id, datos)
    db.commit()
    return service.viaje_de(db, compra)


@compras.get("/{compra_id}", response_model=Viaje, responses=respuestas_error(404))
def obtener_compra(compra_id: int, usuario: Cliente, db: DbSession) -> Viaje:
    """Una compra del cliente, pendiente, vencida, cancelada o activa (HU-25)."""
    compra = service.obtener_compra(db, usuario.id, compra_id)
    db.commit()
    return service.viaje_de(db, compra)


@compras.post(
    "/{compra_id}/confirmar",
    response_model=Viaje,
    responses=respuestas_error(404, 409),
)
def confirmar_compra(compra_id: int, usuario: Cliente, db: DbSession) -> Viaje:
    """Cobra con el monedero, emite los tiquetes y envía el código y el comprobante (HU-25)."""
    compra = service.confirmar_compra(db, usuario.id, compra_id)
    db.commit()
    return service.viaje_de(db, compra)


@compras.delete(
    "/{compra_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=respuestas_error(404, 409),
)
def soltar_compra(compra_id: int, usuario: Cliente, db: DbSession) -> None:
    """Suelta el bloqueo de una compra pendiente y libera sus sillas (HU-25)."""
    service.soltar_compra(db, usuario.id, compra_id)
    db.commit()


@compras.get(
    "/{compra_id}/decision", response_model=DecisionCompra, responses=respuestas_error(404)
)
def obtener_decision(compra_id: int, usuario: Cliente, db: DbSession) -> DecisionCompra:
    """Tiquetes pendientes de decisión, con el motivo, el plazo y las alternativas (HU-33)."""
    return service.obtener_decision(db, usuario.id, compra_id)


@compras.post(
    "/{compra_id}/decision",
    response_model=DecisionSalida,
    responses=respuestas_error(404, 409, 422),
)
def decidir_reembolso_o_reubicacion(
    compra_id: int, datos: DecisionEntrada, usuario: Cliente, db: DbSession
) -> DecisionSalida:
    """Reembolsa o reubica cada tiquete pendiente, todo o nada (HU-33, RF-21, RNF-17)."""
    resultado = service.decidir(db, usuario.id, compra_id, datos.decisiones)
    db.commit()
    return DecisionSalida(
        compra=service.viaje_de(db, resultado.compra),
        reembolsado=resultado.reembolsado,
    )


@compras.get(
    "/{compra_id}/cancelacion",
    response_model=CancelacionCompraVistaPrevia,
    responses=respuestas_error(404, 409),
)
def previsualizar_cancelacion_compra(
    compra_id: int, usuario: Cliente, db: DbSession
) -> CancelacionCompraVistaPrevia:
    """Tiquetes cancelables de una compra pagada, el límite y el valor a reembolsar (HU-34)."""
    return service.previsualizar_cancelacion_compra(db, usuario.id, compra_id)


@compras.post(
    "/{compra_id}/cancelar",
    response_model=CancelacionCompraSalida,
    responses=respuestas_error(404, 409),
)
def cancelar_compra(
    compra_id: int, datos: CancelacionCompraEntrada, usuario: Cliente, db: DbSession
) -> CancelacionCompraSalida:
    """Cancela los tiquetes elegidos y reembolsa su valor, todo o nada (HU-34, RF-43, RNF-17)."""
    resultado = service.cancelar_compra(db, usuario.id, compra_id, datos.tiquete_ids)
    db.commit()
    return CancelacionCompraSalida(
        compra=service.viaje_de(db, resultado.compra),
        tiquetes_cancelados=resultado.tiquetes_cancelados,
        reembolsado=resultado.reembolsado,
    )


# ---------- Mis viajes ----------

mis_viajes = APIRouter(prefix="/mis-viajes", tags=["reservas"])


@mis_viajes.get("", response_model=PaginaViajes)
def listar_mis_viajes(
    usuario: Cliente,
    db: DbSession,
    tipo: Annotated[TipoViaje, Query(description="Pestaña de S19: reserva o compra.")],
    estado: EstadoViaje | None = None,
    desde: Annotated[date | None, Query(description=_FECHA_VIAJE)] = None,
    hasta: Annotated[date | None, Query(description=_FECHA_VIAJE)] = None,
    pagina: Pagina = 1,
    por_pagina: PorPagina = 20,
) -> PaginaViajes:
    """Reservas o compras del cliente, de la más reciente a la más antigua (HU-27, RF-45)."""
    pagina_de_viajes = service.listar_mis_viajes(
        db,
        usuario.id,
        tipo=tipo,
        estado=estado,
        desde=desde,
        hasta=hasta,
        pagina=pagina,
        por_pagina=por_pagina,
    )
    db.commit()  # pudo vencer reservas (estado efectivo), como GET /compras/{id}
    return pagina_de_viajes


router = APIRouter()
router.include_router(reservas)
router.include_router(compras)
router.include_router(mis_viajes)
