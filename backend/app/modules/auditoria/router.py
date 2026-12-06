"""Endpoints de la consulta de auditoría. Contrato: docs/api/iteracion-4.md (HU-50).

La consultan el administrador y el root (Apéndice B). Solo hay GET: ningún endpoint crea, edita
ni borra registros (RNF-16).
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.auth import UsuarioActual, require_role
from app.core.db import DbSession
from app.core.security import Rol
from app.modules.auditoria import service
from app.modules.auditoria.schemas import (
    PaginaAuditoria,
    RegistroAuditoriaSalida,
    UsuarioAuditoria,
)
from app.modules.auditoria.service import AccionAuditada

Auditor = Annotated[UsuarioActual, Depends(require_role(Rol.ADMIN, Rol.ROOT))]
Pagina = Annotated[int, Query(ge=1)]
PorPagina = Annotated[int, Query(ge=1, le=100)]
_FECHA = "Día del registro, en hora de Colombia; ambos extremos incluidos."

router = APIRouter(prefix="/auditoria", tags=["auditoria"])


@router.get("", response_model=PaginaAuditoria)
def listar_auditoria(
    usuario: Auditor,
    db: DbSession,
    usuario_id: Annotated[int | None, Query(ge=1)] = None,
    accion: AccionAuditada | None = None,
    desde: Annotated[date | None, Query(description=_FECHA)] = None,
    hasta: Annotated[date | None, Query(description=_FECHA)] = None,
    pagina: Pagina = 1,
    por_pagina: PorPagina = 20,
) -> PaginaAuditoria:
    """Registros de auditoría, del más reciente al más antiguo, con filtros combinables
    (HU-50, RF-26). Solo lectura (RNF-16)."""
    pagina_auditoria = service.listar(
        db,
        usuario_id=usuario_id,
        accion=accion,
        desde=desde,
        hasta=hasta,
        pagina=pagina,
        por_pagina=por_pagina,
    )
    return PaginaAuditoria(
        items=[_a_registro(registro) for registro in pagina_auditoria.items],
        total=pagina_auditoria.total,
        pagina=pagina_auditoria.pagina,
        por_pagina=pagina_auditoria.por_pagina,
    )


@router.get("/usuarios", response_model=list[UsuarioAuditoria])
def listar_usuarios_auditoria(usuario: Auditor, db: DbSession) -> list[UsuarioAuditoria]:
    """Usuarios con al menos un registro, para el filtro «Usuario» (HU-50)."""
    return [_a_usuario(item) for item in service.listar_usuarios(db)]


def _a_usuario(usuario: service.UsuarioVisto) -> UsuarioAuditoria:
    return UsuarioAuditoria(
        id=usuario.id,
        nombre_usuario=usuario.nombre_usuario,
        nombre=usuario.nombre,
        rol=usuario.rol,
    )


def _a_registro(registro: service.RegistroVisto) -> RegistroAuditoriaSalida:
    return RegistroAuditoriaSalida(
        id=registro.id,
        creado_en=registro.creado_en,
        usuario=_a_usuario(registro.usuario),
        accion=registro.accion,
        entidad=registro.entidad,
        entidad_id=registro.entidad_id,
        objeto=registro.objeto,
        antes=registro.antes,
        despues=registro.despues,
        resumen_antes=registro.resumen_antes,
        resumen_despues=registro.resumen_despues,
    )
