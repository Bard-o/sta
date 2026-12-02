"""Contrato del muro y de la bandeja de muros (docs/api/iteracion-3.md, HU-41 a HU-43).

El texto se guarda tal cual, sin escapar ni recortar: la interfaz lo muestra siempre como texto
(RNF-11). Solo se rechaza el texto vacío o de puros espacios y el que pasa de 2000 caracteres.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from pydantic_core import PydanticCustomError

TipoMensaje = Literal["peticion", "queja", "reclamo", "felicitacion"]
# `respondido`: al menos una respuesta de un administrador (RF-58).
EstadoMensaje = Literal["sin_responder", "respondido"]

MAX_TEXTO_MURO = 2000


def _con_texto(valor: str) -> str:
    # Mismo tipo de error que un campo faltante: «Este campo es obligatorio.»
    if not valor.strip():
        raise PydanticCustomError("missing", "Escribe el mensaje.")
    return valor


TextoMuro = Annotated[
    str,
    StringConstraints(max_length=MAX_TEXTO_MURO),
    AfterValidator(_con_texto),
]


# ---------- Entrada ----------


class MensajeMuroEntrada(BaseModel):
    """HU-41, RF-57."""

    tipo: TipoMensaje
    texto: TextoMuro


class RespuestaMuroEntrada(BaseModel):
    """HU-43, RF-58. Las mismas reglas de texto que el mensaje."""

    texto: TextoMuro


# ---------- Salida ----------


class AutorRespuesta(BaseModel):
    id: int
    nombre: str = Field(description="Nombre del administrador que respondió.")


class RespuestaMuro(BaseModel):
    id: int
    texto: str
    creada_en: datetime = Field(description="UTC.")
    administrador: AutorRespuesta


class MensajeMuro(BaseModel):
    id: int
    tipo: TipoMensaje
    texto: str
    creado_en: datetime = Field(description="UTC.")
    estado: EstadoMensaje
    respuestas: list[RespuestaMuro] = Field(
        description="Todas las respuestas de los administradores, de la más antigua a la más "
        "reciente (RF-58)."
    )


class PaginaMensajesMuro(BaseModel):
    items: list[MensajeMuro]
    total: int
    pagina: int
    por_pagina: int


class ClienteMuro(BaseModel):
    id: int
    nombre: str
    nombre_usuario: str


class MensajeBandeja(MensajeMuro):
    cliente: ClienteMuro


class PaginaBandejaMuros(BaseModel):
    items: list[MensajeBandeja]
    total: int
    pagina: int
    por_pagina: int
    sin_responder: int = Field(
        description="Mensajes sin responder que cumplen los filtros de cliente y de fecha, "
        "sin importar `estado` (HU-42)."
    )


class MuroDeCliente(BaseModel):
    cliente: ClienteMuro
    items: list[MensajeMuro]
    total: int
    pagina: int
    por_pagina: int
