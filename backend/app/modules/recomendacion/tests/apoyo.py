"""Apoyo de los tests de recomendación: un reloj fijo y atajos para sembrar historial real."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import UsuarioActual
from app.core.security import Rol
from app.modules.busqueda import service as busqueda_service
from app.modules.recomendacion.models import PerfilRecomendacion
from app.modules.reservas.models import Tiquete, Tramo
from app.modules.reservas.tests.fabricas import crear_compra, crear_reserva
from app.modules.vuelos.tests.fabricas import crear_vuelo

AHORA = datetime(2027, 3, 1, 15, 0, tzinfo=UTC)  # lunes, 10:00 en Bogotá


def cliente(crear_usuario: Any, nombre: str = "cliente_reco") -> Any:
    return crear_usuario(Rol.CLIENTE, nombre_usuario=nombre, email=f"{nombre}@example.com")


def buscar(
    db: Session,
    cli: Any,
    *,
    momento: datetime = AHORA - timedelta(days=1),
    orden: Any = "precio",  # el orden por defecto de GET /busqueda
    **filtros: Any,
) -> None:
    """Registra una búsqueda real del cliente (RF-29) con registrada_en = momento."""
    busqueda_service.buscar_vuelos(
        db,
        busqueda_service.FiltrosBusqueda(**filtros),
        usuario=UsuarioActual(id=cli.id, nombre_usuario=cli.nombre_usuario, rol=Rol.CLIENTE),
        orden=orden,
        ahora=momento,
    )


def vuelo(
    db: Session,
    *,
    origen: str = "PEI",
    destino: str = "BOG",
    salida: datetime | None = None,
    dias: int = 10,
    **cambios: Any,
) -> Any:
    return crear_vuelo(
        db,
        origen=origen,
        destino=destino,
        salida=salida or AHORA + timedelta(days=dias),
        **cambios,
    )


def comprar(
    db: Session,
    cli: Any,
    v: Any,
    *,
    pagada_en: datetime = AHORA - timedelta(days=2),
    clase: Any = "economica",
) -> Any:
    return crear_compra(db, cli.id, v, clase=clase, estado="activa", pagada_en=pagada_en)


def reservar(
    db: Session,
    cli: Any,
    v: Any,
    *,
    creado_en: datetime = AHORA - timedelta(days=2),
    clase: Any = "economica",
) -> Any:
    reserva = crear_reserva(db, cli.id, v, clase=clase, vence_en=AHORA + timedelta(days=1))
    reserva.creado_en = creado_en
    db.flush()
    return reserva


def fila_de_perfil(db: Session, cliente_id: int) -> PerfilRecomendacion | None:
    db.expire_all()
    return db.scalar(
        select(PerfilRecomendacion).where(PerfilRecomendacion.cliente_id == cliente_id)
    )


def cancelar_tiquetes(db: Session, compra: Any, cantidad: int, *, momento: datetime) -> None:
    """Cancela `cantidad` tiquetes de la compra, cada uno con su fecha: un evento por fecha."""
    tiquetes = db.scalars(
        select(Tiquete)
        .join(Tramo, Tramo.id == Tiquete.tramo_id)
        .where(Tramo.transaccion_id == compra.id)
        .order_by(Tiquete.id)
        .limit(cantidad)
    ).all()
    for i, tiquete in enumerate(tiquetes):
        tiquete.estado = "cancelado"
        tiquete.cancelado_en = momento + timedelta(minutes=i)
    db.flush()
