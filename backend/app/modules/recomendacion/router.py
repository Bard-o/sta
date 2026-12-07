"""Endpoint de las recomendaciones. Contrato: docs/api/iteracion-4.md (HU-44).

Solo del cliente (Apéndice B): el visitante recibe 401 y el administrador y el root 403
`sin_permiso`, desde la dependencia de rol. La lógica vive en service.py; aquí se confirma el
perfil recalculado (interno, no cambia nada visible) y se da forma a la respuesta.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.auth import UsuarioActual, require_role
from app.core.db import DbSession
from app.core.security import Rol
from app.modules.recomendacion import service
from app.modules.recomendacion.schemas import (
    CiudadRecomendacion,
    Recomendacion,
    RecomendacionesSalida,
    VueloRecomendado,
)

Cliente = Annotated[UsuarioActual, Depends(require_role(Rol.CLIENTE))]

router = APIRouter(prefix="/recomendaciones", tags=["recomendacion"])


@router.get("", response_model=RecomendacionesSalida)
def obtener_recomendaciones(usuario: Cliente, db: DbSession) -> RecomendacionesSalida:
    """Vuelos recomendados al cliente según su perfil, cada uno con su motivo (HU-44, RF-62).
    Sin historial suficiente no hay recomendaciones (RF-64)."""
    resultado = service.recomendaciones_de(db, usuario.id)
    db.commit()  # guarda el perfil recalculado (contrato de HU-44)
    return RecomendacionesSalida(
        estado=resultado.estado,
        recomendaciones=[_a_recomendacion(r) for r in resultado.recomendaciones],
    )


def _a_recomendacion(r: service.VueloRecomendado) -> Recomendacion:
    return Recomendacion(
        vuelo=VueloRecomendado(
            id=r.vuelo_id,
            codigo=r.codigo,
            tipo=r.tipo,
            origen=CiudadRecomendacion(
                codigo=r.origen, nombre=r.origen_nombre, zona_horaria=r.origen_zona_horaria
            ),
            destino=CiudadRecomendacion(
                codigo=r.destino, nombre=r.destino_nombre, zona_horaria=r.destino_zona_horaria
            ),
            salida=r.salida,
        ),
        clase=r.clase,
        precio_base=r.precio_base,
        precio_vigente=r.precio_vigente,
        porcentaje_descuento=r.porcentaje_descuento,
        dimension=r.dimension,
        motivo=r.motivo,
    )
