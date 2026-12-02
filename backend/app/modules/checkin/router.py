"""Endpoints del check-in. Contrato: docs/api/iteracion-3.md (HU-37 a HU-40).

Son stubs: validan la sesión, el rol y el cuerpo, y responden NoImplementado (501). Los
implementan #184 (consultas, confirmaciones, check-in de la compra y reenvío) y #185 (sillas).

Las reglas de rol van en dependencias para que el 403 salga antes que el 422 del cuerpo.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Header

from app.core.auth import UsuarioActual, UsuarioOpcional, require_role
from app.core.db import DbSession
from app.core.errors import (
    DatosInvalidos,
    NoAutenticado,
    NoImplementado,
    SinPermiso,
    respuestas_error,
)
from app.core.security import Rol
from app.modules.checkin.schemas import (
    CambioSillaEntrada,
    CambioSillaSalida,
    CheckinCompra,
    CheckinEntrada,
    CheckinSalida,
    ConsultaCheckinEntrada,
    ConsultaCheckinSalida,
    MapaSillas,
    ReenvioPasabordo,
)

ENCABEZADO_ACCESO = "X-Acceso-Checkin"

Cliente = Annotated[UsuarioActual, Depends(require_role(Rol.CLIENTE))]


def visitante_o_cliente(usuario: UsuarioOpcional) -> UsuarioActual | None:
    """Apéndice B: el check-in rápido es del visitante y del cliente; admin y root, 403."""
    if usuario is not None and usuario.rol != Rol.CLIENTE:
        raise SinPermiso()
    return usuario


VisitanteOCliente = Annotated[UsuarioActual | None, Depends(visitante_o_cliente)]

Acceso = Annotated[
    str,
    Header(
        alias=ENCABEZADO_ACCESO,
        description="Acceso que entrega POST /checkin/consultas (vale 30 minutos).",
    ),
]


@dataclass(frozen=True)
class AccesoViajero:
    """Quién llama: el cliente con sesión, el viajero con el acceso de su consulta, o ambos."""

    usuario: UsuarioActual | None
    acceso: str | None


def viajero_o_cliente(
    usuario: VisitanteOCliente,
    acceso: Annotated[
        str | None,
        Header(
            alias=ENCABEZADO_ACCESO,
            description="Acceso de POST /checkin/consultas. Si llega, manda sobre la sesión.",
        ),
    ] = None,
) -> AccesoViajero:
    """Sillas (HU-39): el cliente con sesión o el viajero con el acceso; sin ninguno, 401."""
    if usuario is None and acceso is None:
        raise NoAutenticado()
    return AccesoViajero(usuario, acceso)


Viajero = Annotated[AccesoViajero, Depends(viajero_o_cliente)]

router = APIRouter(prefix="/checkin", tags=["checkin"])


@router.post(
    "/consultas",
    response_model=ConsultaCheckinSalida,
    responses=respuestas_error(404, 429),
)
def consultar_checkin(
    datos: ConsultaCheckinEntrada, usuario: VisitanteOCliente, db: DbSession
) -> ConsultaCheckinSalida:
    """Busca los viajeros del check-in rápido con el código o el documento (HU-37, RF-49).

    Entrega el `acceso` de 30 minutos. Límite de intentos fallidos por IP (RNF-13).
    """
    campos: dict[str, str] = {}
    if datos.codigo is not None:
        if datos.tipo_documento is not None or datos.numero_documento is not None:
            campos["codigo"] = "Usa el código de reserva o el documento, no los dos."
    elif datos.tipo_documento is None and datos.numero_documento is None:
        campos["codigo"] = "Escribe tu código de reserva o tu documento."
    elif datos.tipo_documento is None:
        campos["tipo_documento"] = "Elige el tipo de documento."
    elif datos.numero_documento is None:
        campos["numero_documento"] = "Escribe el número de documento."
    if campos:
        raise DatosInvalidos(campos=campos)
    raise NoImplementado()


@router.post(
    "/confirmaciones",
    response_model=CheckinSalida,
    responses=respuestas_error(404, 409),
)
def confirmar_checkin(
    datos: CheckinEntrada, usuario: VisitanteOCliente, acceso: Acceso, db: DbSession
) -> CheckinSalida:
    """Hace el check-in de los viajeros elegidos y entrega sus pasabordos (HU-37, RF-51, RF-52)."""
    raise NoImplementado()


@router.get(
    "/compras/{compra_id}",
    response_model=CheckinCompra,
    responses=respuestas_error(404),
)
def obtener_checkin_compra(compra_id: int, usuario: Cliente, db: DbSession) -> CheckinCompra:
    """Viajeros de una compra pagada, con la ventana del check-in de cada vuelo (HU-38)."""
    raise NoImplementado()


@router.post(
    "/compras/{compra_id}",
    response_model=CheckinSalida,
    responses=respuestas_error(404, 409),
)
def hacer_checkin_compra(
    compra_id: int, datos: CheckinEntrada, usuario: Cliente, db: DbSession
) -> CheckinSalida:
    """Hace el check-in de los viajeros elegidos de una compra del cliente (HU-38, RF-51)."""
    raise NoImplementado()


@router.post(
    "/tiquetes/{tiquete_id}/reenviar",
    response_model=ReenvioPasabordo,
    responses=respuestas_error(404, 409),
)
def reenviar_pasabordo(tiquete_id: int, usuario: Cliente, db: DbSession) -> ReenvioPasabordo:
    """Reenvía el pasabordo al correo del viajero con check-in hecho (HU-40, RF-54)."""
    raise NoImplementado()


@router.get(
    "/tiquetes/{tiquete_id}/sillas",
    response_model=MapaSillas,
    responses=respuestas_error(404),
)
def obtener_mapa_sillas(tiquete_id: int, quien: Viajero, db: DbSession) -> MapaSillas:
    """Mapa de sillas del vuelo del tiquete, con las ocupadas de las dos clases (HU-39)."""
    raise NoImplementado()


@router.post(
    "/tiquetes/{tiquete_id}/silla",
    response_model=CambioSillaSalida,
    responses=respuestas_error(404, 409),
)
def cambiar_silla(
    tiquete_id: int, datos: CambioSillaEntrada, quien: Viajero, db: DbSession
) -> CambioSillaSalida:
    """Cambia la silla dentro de la clase o confirma la actual, sin gastar el cambio (HU-39)."""
    raise NoImplementado()
