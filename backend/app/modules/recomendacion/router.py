"""Endpoint de las recomendaciones. Contrato: docs/api/iteracion-4.md (HU-44).

Es un stub: valida la sesión y el rol, y responde NoImplementado (501) hasta el issue #234.
Las recomendaciones son solo del cliente (Apéndice B).
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import UsuarioActual, require_role
from app.core.db import DbSession
from app.core.errors import NoImplementado
from app.core.security import Rol
from app.modules.recomendacion.schemas import RecomendacionesSalida

Cliente = Annotated[UsuarioActual, Depends(require_role(Rol.CLIENTE))]

router = APIRouter(prefix="/recomendaciones", tags=["recomendacion"])


@router.get("", response_model=RecomendacionesSalida)
def obtener_recomendaciones(usuario: Cliente, db: DbSession) -> RecomendacionesSalida:
    """Vuelos recomendados al cliente según su perfil, cada uno con su motivo (HU-44, RF-62).
    Sin historial suficiente no hay recomendaciones (RF-64)."""
    raise NoImplementado()
