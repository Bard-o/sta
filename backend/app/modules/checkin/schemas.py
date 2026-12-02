"""Contrato del check-in (docs/api/iteracion-3.md, HU-37 a HU-40).

El módulo no importa los schemas de otros módulos: `TipoDocumento`, `Clase`, `TipoVuelo` y
`PATRON_DOCUMENTO` se duplican aquí, con los mismos valores que en reservas/schemas.py.

Horas en UTC (RF-15). Las sillas llevan `silla` («12C») y `numero_silla` (58): la entrada del
cambio usa `numero_silla` (SUP-26). El documento solo va completo en el `Pasabordo` (RF-52); las
consultas lo devuelven enmascarado (`****5921`).
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

TipoDocumento = Literal["CC", "TI", "RC", "CE", "PA"]
Clase = Literal["economica", "primera"]
TipoVuelo = Literal["nacional", "internacional"]
# Ventana de check-in [salida − 24 h, salida − 1 h) (RF-49, RF-50): antes de abrir, abierta o
# cerrada.
EstadoVentana = Literal["por_abrir", "abierta", "cerrada"]

PATRON_DOCUMENTO = r"^[A-Za-z0-9]{3,20}$"
# Tope técnico de tiquetes por solicitud: 20 viajeros × 2 tramos.
MAX_TIQUETES_SOLICITUD = 40


# ---------- Consulta del check-in rápido (HU-37) ----------


class ConsultaCheckinEntrada(BaseModel):
    """Con el código de reserva, o con el tipo y el número de documento; nunca los dos (RF-49)."""

    codigo: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9]{6}$",
        description="Código de reserva de 6 caracteres.",
    )
    tipo_documento: TipoDocumento | None = None
    numero_documento: str | None = Field(default=None, pattern=PATRON_DOCUMENTO)


class CiudadCheckin(BaseModel):
    codigo: str
    nombre: str
    zona_horaria: str


class VueloCheckin(BaseModel):
    id: int
    codigo: str
    tipo: TipoVuelo
    origen: CiudadCheckin
    destino: CiudadCheckin
    salida: datetime = Field(description="UTC.")
    llegada: datetime = Field(description="UTC.")
    duracion_minutos: int


class VentanaCheckin(BaseModel):
    abre_en: datetime = Field(description="UTC. 24 horas antes de la salida (RF-49).")
    cierra_en: datetime = Field(description="UTC. 1 hora antes de la salida (RF-49).")
    estado: EstadoVentana = Field(description="Calculado con la hora de la consulta.")


class SillaCabina(BaseModel):
    silla: str = Field(description="Fila y letra, p. ej. 12C (SUP-26).")
    numero_silla: int


class TiqueteCheckin(BaseModel):
    id: int
    codigo_reserva: str | None = Field(
        description="Solo en la consulta por código, donde el viajero ya lo escribió. La consulta "
        "por documento lo devuelve `null`: el documento no debe revelar el código de otra compra "
        "(RNF-11)."
    )
    nombres: str
    apellidos: str
    tipo_documento: TipoDocumento
    documento_enmascarado: str = Field(description="Solo los últimos 4 caracteres: ****5921.")
    clase: Clase
    silla: str
    numero_silla: int
    checkin: bool = Field(description="El viajero ya hizo el check-in (RF-51).")
    cambio_de_silla_usado: bool = Field(
        description="Ya usó el único cambio de silla de este vuelo (RF-53)."
    )


class VueloCheckinTiquetes(BaseModel):
    vuelo: VueloCheckin
    ventana: VentanaCheckin
    tiquetes: list[TiqueteCheckin]


class ConsultaCheckinSalida(BaseModel):
    acceso: str = Field(
        description="Token firmado de 30 minutos: va en el encabezado `X-Acceso-Checkin` de "
        "las confirmaciones y de las sillas. Solo alcanza los tiquetes de esta consulta."
    )
    acceso_vence_en: datetime = Field(description="UTC.")
    vuelos: list[VueloCheckinTiquetes] = Field(
        description="Por vuelo, ordenados por salida; por código, un vuelo por tramo."
    )


# ---------- Check-in desde la cuenta y confirmación (HU-37, HU-38) ----------


class CheckinCompra(BaseModel):
    compra_id: int
    codigo: str
    vuelos: list[VueloCheckinTiquetes] = Field(description="Los tiquetes pagados de la compra.")


class CheckinEntrada(BaseModel):
    tiquete_ids: list[Annotated[int, Field(ge=1)]] = Field(
        min_length=1,
        max_length=MAX_TIQUETES_SOLICITUD,
        description="Viajeros que hacen el check-in; todos o ninguno (RNF-17).",
    )


class Pasabordo(BaseModel):
    """Los datos del pasabordo (RF-52). El mismo contenido va en el PDF del correo."""

    tiquete_id: int
    codigo_reserva: str
    nombres: str
    apellidos: str
    tipo_documento: TipoDocumento
    numero_documento: str
    vuelo: VueloCheckin
    clase: Clase
    silla: str
    correo_enmascarado: str = Field(description="Adónde se envió el PDF: l****@correo.co.")
    qr: str = Field(
        description="Contenido exacto del QR: CODIGO|TIPO_DOCUMENTO|NUMERO_DOCUMENTO|CODIGO_VUELO, "
        "en mayúsculas y sin espacios."
    )
    qr_imagen: str = Field(description="URI de datos del QR, para `<img src>`.")
    checkin_en: datetime = Field(description="UTC.")


class CheckinSalida(BaseModel):
    pasabordos: list[Pasabordo]


class ReenvioPasabordo(BaseModel):
    tiquete_id: int
    correo_enmascarado: str


# ---------- Silla (HU-39) ----------


class MapaSillas(BaseModel):
    tiquete_id: int
    nombres: str
    apellidos: str
    vuelo: VueloCheckin
    clase: Clase
    silla_actual: SillaCabina
    ocupadas: list[SillaCabina] = Field(
        description="Las sillas ocupadas de las dos clases, sin la actual."
    )
    cambio_disponible: bool = Field(description="Aún no usó el cambio de silla (RF-53).")
    checkin: bool
    ventana: VentanaCheckin


class CambioSillaEntrada(BaseModel):
    numero_silla: int = Field(ge=1, le=250)


class CambioSillaSalida(BaseModel):
    tiquete_id: int
    silla: SillaCabina
    cambiada: bool = Field(description="False si se confirmó la silla actual (SUP-27).")
    cambio_disponible: bool
