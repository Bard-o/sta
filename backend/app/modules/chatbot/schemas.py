"""Contrato del chatbot (docs/api/iteracion-4.md, HU-46 a HU-49).

La conversación la guarda el navegador y llega en `historial`, que el servidor trata como no
confiable. Los topes son técnicos y fijos (OpenAPI necesita valores estáticos); el límite de
mensajes por IP es configurable y vive en core (#230). El texto del asistente se muestra como
texto plano (RNF-11); `vuelos` y `enlaces` los arma el servidor, nunca el modelo (RNF-29).
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, field_validator
from pydantic_core import PydanticCustomError

MAX_MENSAJE = 500
MAX_TEXTO_HISTORIAL = 2000
MAX_HISTORIAL = 20  # 10 turnos: una pregunta y una respuesta por turno
MAX_CARACTERES_HISTORIAL = 8000  # suma de los textos de todas las entradas
MAX_VUELOS = 5
MAX_ENLACES = 3

# Lista de rutas permitidas (docs/api/iteracion-4.md, HU-46): el servidor arma cada `ruta`.
PATRON_RUTA = (
    r"^/(buscar(\?(origen|destino|fecha_desde|fecha_hasta|clase)=[A-Za-z0-9-]+"
    r"(&(origen|destino|fecha_desde|fecha_hasta|clase)=[A-Za-z0-9-]+)*)?"
    r"|vuelos/[1-9][0-9]*|check-in|noticias|mis-viajes|monedero|muro\?escribir=1|registro|login)$"
)

Clase = Literal["economica", "primera"]
TipoVuelo = Literal["nacional", "internacional"]
RolMensaje = Literal["usuario", "asistente"]
TipoEnlace = Literal[
    "buscar",
    "vuelo",
    "check_in",
    "noticias",
    "mis_viajes",
    "monedero",
    "muro",
    "registro",
    "login",
]


def _con_texto(valor: str) -> str:
    # Mismo tipo de error que un campo faltante: «Este campo es obligatorio.»
    if not valor.strip():
        raise PydanticCustomError("missing", "Este campo es obligatorio.")
    return valor


MensajeNuevo = Annotated[str, StringConstraints(max_length=MAX_MENSAJE), AfterValidator(_con_texto)]
TextoHistorial = Annotated[
    str, StringConstraints(max_length=MAX_TEXTO_HISTORIAL), AfterValidator(_con_texto)
]


# ---------- Entrada ----------


class MensajeHistorial(BaseModel):
    rol: RolMensaje
    texto: TextoHistorial
    vuelo_ids: list[Annotated[int, Field(ge=1)]] = Field(
        default_factory=list,
        max_length=MAX_VUELOS,
        description="En una respuesta del asistente, los ids de las tarjetas que mostró. El "
        "servidor los relee del sistema y solo usa los vuelos públicos (programados, con salida "
        "futura y a la venta); en un mensaje del usuario se ignoran.",
    )


class MensajeChatbotEntrada(BaseModel):
    """HU-46 a HU-49, RF-66."""

    mensaje: MensajeNuevo
    historial: list[MensajeHistorial] = Field(
        default_factory=list,
        max_length=MAX_HISTORIAL,
        description="Las últimas 20 entradas de la conversación (10 turnos), de la más antigua "
        "a la más reciente. Los textos suman hasta 8000 caracteres.",
    )

    @field_validator("historial")
    @classmethod
    def _historial_no_excede_el_tope(
        cls, historial: list[MensajeHistorial]
    ) -> list[MensajeHistorial]:
        # Mismo tipo de error que un texto largo: «Es demasiado largo.»
        if sum(len(m.texto) for m in historial) > MAX_CARACTERES_HISTORIAL:
            raise PydanticCustomError("string_too_long", "Es demasiado largo.")
        return historial


# ---------- Salida ----------


class CiudadChatbot(BaseModel):
    codigo: str
    nombre: str
    zona_horaria: str


class VueloChatbot(BaseModel):
    id: int
    codigo: str
    tipo: TipoVuelo
    origen: CiudadChatbot
    destino: CiudadChatbot
    salida: datetime = Field(description="UTC.")
    llegada: datetime = Field(description="UTC.")
    clase: Clase
    precio_base: int = Field(description="COP, sin promoción.")
    precio_vigente: int = Field(description="COP, con la promoción vigente si la hay (RF-24).")
    porcentaje_descuento: int | None
    disponibles: int = Field(description="Sillas libres en `clase`.")


class EnlaceChatbot(BaseModel):
    tipo: TipoEnlace
    texto: str = Field(description="Texto del enlace, p. ej. «Abrir STA-00131 para reservar».")
    ruta: str = Field(
        pattern=PATRON_RUTA,
        description="Ruta interna de la lista permitida, armada por el servidor; nunca una URL "
        "externa.",
    )


class RespuestaChatbot(BaseModel):
    texto: str = Field(
        min_length=1,
        max_length=MAX_TEXTO_HISTORIAL,
        description="Texto del asistente, de 1 a 2000 caracteres: el mismo tope que una entrada "
        "del historial, que el navegador reenvía. El servidor recorta a 2000 y, si el modelo no "
        "da texto, pone uno fijo. Se muestra como texto plano, nunca como HTML ni Markdown "
        "(RNF-11).",
    )
    vuelos: list[VueloChatbot] = Field(
        max_length=MAX_VUELOS,
        description="Hasta 5 tarjetas, solo de vuelos que devolvió una herramienta (RNF-29).",
    )
    enlaces: list[EnlaceChatbot] = Field(
        max_length=MAX_ENLACES,
        description="Hasta 3 enlaces internos de la lista permitida. Un enlace `vuelo` solo "
        "apunta a un vuelo de `vuelos`.",
    )
