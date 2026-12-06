"""Contrato de la consulta de auditoría (docs/api/iteracion-4.md, HU-50).

Solo lectura (RF-26, RNF-16). `objeto`, `resumen_antes` y `resumen_despues` los arma el backend
al leer, según el catálogo del contrato; `antes` y `despues` son los valores guardados.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.core.security import Rol
from app.modules.auditoria.service import AccionAuditada, EntidadAuditada


class UsuarioAuditoria(BaseModel):
    id: int
    nombre_usuario: str
    nombre: str = Field(
        description="Nombres y apellidos; el nombre de usuario si la cuenta no los tiene."
    )
    rol: Rol


class RegistroAuditoriaSalida(BaseModel):
    id: int
    creado_en: datetime = Field(description="UTC.")
    usuario: UsuarioAuditoria
    accion: AccionAuditada
    entidad: EntidadAuditada
    entidad_id: int
    objeto: str = Field(
        description="Lo que se tocó, para mostrar: «STA-00031», «Muro de Laura Gómez», «jtorres»."
    )
    antes: dict[str, Any] | None = Field(description="Valores anteriores guardados (RF-26).")
    despues: dict[str, Any] | None = Field(description="Valores nuevos guardados (RF-26).")
    resumen_antes: str | None = Field(
        description="«Antes» para mostrar, armado por el backend; null se muestra como «—»."
    )
    resumen_despues: str | None = Field(
        description="«Después» para mostrar, armado por el backend; null se muestra como «—»."
    )


class PaginaAuditoria(BaseModel):
    items: list[RegistroAuditoriaSalida]
    total: int
    pagina: int
    por_pagina: int
