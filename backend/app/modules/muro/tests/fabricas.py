"""Fábricas de las filas del muro para los tests (HU-41 a HU-43)."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import Rol
from app.modules.muro.models import MensajeMuro, RespuestaMuro


def cliente_muro(
    db: Session,
    crear_usuario: Callable[..., Any],
    *,
    nombre_usuario: str = "lauragomez",
    nombres: str = "Laura",
    apellidos: str = "Gómez",
    email: str | None = None,
) -> Any:
    """Cliente con nombres y correo, como los muestra el muro."""
    cliente = crear_usuario(
        Rol.CLIENTE,
        nombre_usuario=nombre_usuario,
        email=email or f"{nombre_usuario}@example.com",
    )
    cliente.nombres = nombres
    cliente.apellidos = apellidos
    db.flush()
    return cliente


def administrador_muro(
    db: Session,
    crear_usuario: Callable[..., Any],
    *,
    nombre_usuario: str = "cruiz",
    nombres: str = "Carlos",
    apellidos: str = "Ruiz",
) -> Any:
    """Administrador con nombre visible para las respuestas."""
    administrador = crear_usuario(Rol.ADMIN, nombre_usuario=nombre_usuario)
    administrador.nombres = nombres
    administrador.apellidos = apellidos
    db.flush()
    return administrador


def mensaje_muro(
    db: Session,
    cliente_id: int,
    *,
    tipo: str = "queja",
    texto: str = "Mi vuelo salió con retraso.",
    creado_en: datetime | None = None,
) -> MensajeMuro:
    """Mensaje del cliente; la hora se puede fijar para probar orden y filtros."""
    mensaje = MensajeMuro(
        cliente_id=cliente_id,
        tipo=tipo,
        texto=texto,
        creado_en=creado_en or datetime.now(UTC),
    )
    db.add(mensaje)
    db.flush()
    return mensaje


def respuesta_muro(
    db: Session,
    mensaje_id: int,
    administrador_id: int,
    *,
    texto: str = "Revisamos el caso.",
    creada_en: datetime | None = None,
) -> RespuestaMuro:
    """Respuesta de un administrador a un mensaje."""
    respuesta = RespuestaMuro(
        mensaje_id=mensaje_id,
        administrador_id=administrador_id,
        texto=texto,
        creada_en=creada_en or datetime.now(UTC),
    )
    db.add(respuesta)
    db.flush()
    return respuesta
