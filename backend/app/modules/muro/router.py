"""Endpoints del muro y de la bandeja de muros. Contrato: docs/api/iteracion-3.md (HU-41 a HU-43).

El muro es del cliente (Apéndice B); la bandeja es solo del administrador. El router valida la
sesión, el rol y el cuerpo; la lógica vive en `service.py`.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.auth import UsuarioActual, require_role
from app.core.db import DbSession
from app.core.errors import respuestas_error
from app.core.security import Rol
from app.modules.muro import service
from app.modules.muro.schemas import (
    EstadoMensaje,
    MensajeMuro,
    MensajeMuroEntrada,
    MuroDeCliente,
    PaginaBandejaMuros,
    PaginaMensajesMuro,
    RespuestaMuroEntrada,
)

Cliente = Annotated[UsuarioActual, Depends(require_role(Rol.CLIENTE))]
Admin = Annotated[UsuarioActual, Depends(require_role(Rol.ADMIN))]
Pagina = Annotated[int, Query(ge=1)]
PorPagina = Annotated[int, Query(ge=1, le=100)]
_FECHA_MURO = "Día del mensaje, en hora de Colombia."

# ---------- Muro del cliente (HU-41) ----------

muro = APIRouter(prefix="/muro", tags=["muro"])


@muro.get("", response_model=PaginaMensajesMuro)
def obtener_muro(
    usuario: Cliente, db: DbSession, pagina: Pagina = 1, por_pagina: PorPagina = 20
) -> PaginaMensajesMuro:
    """Mensajes del cliente con sus respuestas, del más reciente al más antiguo (HU-41)."""
    return service.obtener_muro(db, usuario.id, pagina=pagina, por_pagina=por_pagina)


@muro.post(
    "/mensajes",
    status_code=status.HTTP_201_CREATED,
    response_model=MensajeMuro,
)
def publicar_mensaje(datos: MensajeMuroEntrada, usuario: Cliente, db: DbSession) -> MensajeMuro:
    """Publica una petición, queja, reclamo o felicitación en el muro del cliente (HU-41)."""
    mensaje = service.publicar_mensaje(db, usuario.id, datos)
    db.commit()
    return mensaje


# ---------- Bandeja de los administradores (HU-42, HU-43) ----------

muros = APIRouter(prefix="/muros", tags=["muro"])


@muros.get(
    "/mensajes",
    response_model=PaginaBandejaMuros,
)
def listar_bandeja_muros(
    usuario: Admin,
    db: DbSession,
    estado: EstadoMensaje | None = None,
    cliente_id: Annotated[int | None, Query(ge=1)] = None,
    desde: Annotated[date | None, Query(description=_FECHA_MURO)] = None,
    hasta: Annotated[date | None, Query(description=_FECHA_MURO)] = None,
    pagina: Pagina = 1,
    por_pagina: PorPagina = 20,
) -> PaginaBandejaMuros:
    """Mensajes de todos los clientes: primero los sin responder, luego el más reciente (HU-42)."""
    return service.listar_bandeja(
        db,
        estado=estado,
        cliente_id=cliente_id,
        desde=desde,
        hasta=hasta,
        pagina=pagina,
        por_pagina=por_pagina,
    )


@muros.get(
    "/clientes/{cliente_id}",
    response_model=MuroDeCliente,
    responses=respuestas_error(404),
)
def obtener_muro_cliente(
    cliente_id: int,
    usuario: Admin,
    db: DbSession,
    pagina: Pagina = 1,
    por_pagina: PorPagina = 20,
) -> MuroDeCliente:
    """Muro completo de un cliente, del más reciente al más antiguo (HU-42, RF-58)."""
    return service.obtener_muro_de_cliente(db, cliente_id, pagina=pagina, por_pagina=por_pagina)


@muros.post(
    "/mensajes/{mensaje_id}/respuestas",
    status_code=status.HTTP_201_CREATED,
    response_model=MensajeMuro,
    responses=respuestas_error(404),
)
def responder_mensaje(
    mensaje_id: int, datos: RespuestaMuroEntrada, usuario: Admin, db: DbSession
) -> MensajeMuro:
    """Responde un mensaje del muro; uno ya respondido recibe otra respuesta (HU-43, RF-58)."""
    mensaje = service.responder_mensaje(db, mensaje_id, usuario.id, datos)
    db.commit()
    return mensaje


router = APIRouter()
router.include_router(muro)
router.include_router(muros)
