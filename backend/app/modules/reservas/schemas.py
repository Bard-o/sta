"""Contrato de reservas, compras y Mis viajes (docs/api/iteracion-2.md, HU-24 a HU-27).

La iteración 3 (docs/api/iteracion-3.md, HU-32 a HU-36) agrega la decisión tras una fuerza mayor,
las cancelaciones y el histórico: los campos nuevos de `Viaje` y sus tiquetes, y los schemas de
la decisión y de la cancelación de una compra.

Una reserva y una compra tienen la misma forma (`Viaje`): uno o dos tramos (ida y regreso,
RF-40) y sus viajeros, cada uno con un tiquete por tramo. La clase va por viajero y por tramo
(RF-33). Los patrones de los datos personales son los de usuarios/schemas.py y
frontend/src/lib/persona.ts (RF-03, RF-31).
"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)
from pydantic_core import PydanticCustomError

TipoDocumento = Literal["CC", "TI", "RC", "CE", "PA"]
Genero = Literal["femenino", "masculino", "otro"]
Clase = Literal["economica", "primera"]
TipoVuelo = Literal["nacional", "internacional"]
EstadoVuelo = Literal["programado", "realizado", "cancelado"]
TipoViaje = Literal["reserva", "compra"]
# Los estados de reservas.models (#138). Reserva: vigente, pagada, vencida, cancelada. Compra:
# pendiente (sillas bloqueadas, sin pagar), vencida (el bloqueo pasó), cancelada (se soltó) y
# activa (pagada). La iteración 3 usa realizada, reembolsada y reubicada.
EstadoViaje = Literal[
    "pendiente",
    "vigente",
    "pagada",
    "vencida",
    "activa",
    "cancelada",
    "realizada",
    "reembolsada",
    "reubicada",
]
EstadoTiquete = Literal[
    "bloqueado",
    "reservado",
    "comprado",
    "pendiente_decision",
    "cancelado",
    "vencido",
    "reembolsado",
    "reubicado",
]
# HU-32, RF-20: catálogo del motivo de una cancelación por fuerza mayor.
MotivoFuerzaMayor = Literal["desastre_natural", "protesta", "huelga", "obstruccion_pista", "otro"]
# HU-33: lo que el cliente elige para cada tiquete afectado.
OpcionDecision = Literal["reembolso", "reubicacion"]
# HU-34: por qué un tiquete no se puede cancelar ahora.
MotivoNoCancelable = Literal["fuera_de_plazo", "checkin", "pendiente_decision"]

PATRON_EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
PATRON_DOCUMENTO = r"^[A-Za-z0-9]{3,20}$"
PATRON_TELEFONO = r"^[0-9 +()-]{7,20}$"
PATRON_NOMBRE_PROPIO = r"^\p{L}[\p{L} '.-]*$"

# Tope técnico de viajeros por solicitud. El de negocio (5 tiquetes activos por vuelo, RF-32) es
# configurable (RNF-23) y lo valida el service con `limite_tiquetes`.
MAX_VIAJEROS_SOLICITUD = 20
# Tope técnico de tiquetes por solicitud de decisión o de cancelación: 20 viajeros × 2 tramos.
MAX_TIQUETES_SOLICITUD = 40

NombrePropio = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=PATRON_NOMBRE_PROPIO
    ),
]


def _con_siete_digitos(telefono: str) -> str:
    # Mismo tipo de error que el patrón, como en usuarios: «El formato no es válido.»
    if sum(caracter.isdigit() for caracter in telefono) < 7:
        raise PydanticCustomError("string_pattern_mismatch", "Debe tener al menos 7 dígitos.")
    return telefono


Telefono = Annotated[
    str,
    StringConstraints(strip_whitespace=True, pattern=PATRON_TELEFONO),
    AfterValidator(_con_siete_digitos),
]


# ---------- Entrada (HU-24 a HU-27) ----------


class TramoViajeEntrada(BaseModel):
    vuelo_id: int = Field(ge=1)


class ViajeroEntrada(BaseModel):
    """RF-31. Todos los datos son obligatorios: así cada viajero recibe el código de reserva."""

    tipo_documento: TipoDocumento
    numero_documento: str = Field(pattern=PATRON_DOCUMENTO)
    nombres: NombrePropio
    apellidos: NombrePropio
    fecha_nacimiento: date = Field(
        description="La edad se calcula a la fecha de salida de cada tramo (RF-35)."
    )
    genero: Genero
    telefono: Telefono
    email: str = Field(max_length=254, pattern=PATRON_EMAIL)
    contacto_nombre: NombrePropio = Field(description="Contacto de emergencia.")
    contacto_telefono: Telefono
    clases: list[Clase] = Field(
        min_length=1, max_length=2, description="Una por tramo, en el orden de `tramos` (RF-33)."
    )


class ViajeEntrada(BaseModel):
    """Cuerpo de POST /reservas y POST /compras (HU-24, HU-25, HU-26)."""

    tramos: list[TramoViajeEntrada] = Field(
        min_length=1,
        max_length=2,
        description="Ida y, en un trayecto completo, regreso (RF-40).",
    )
    viajeros: list[ViajeroEntrada] = Field(min_length=1, max_length=MAX_VIAJEROS_SOLICITUD)


class PagoReservaEntrada(BaseModel):
    """HU-27. Sin `viajero_ids` (o con null) se pagan todos los viajeros que siguen reservados."""

    viajero_ids: (
        Annotated[list[int], Field(min_length=1, max_length=MAX_VIAJEROS_SOLICITUD)] | None
    ) = None


# ---------- Salida ----------


class CiudadViaje(BaseModel):
    codigo: str
    nombre: str
    zona_horaria: str


class VueloViaje(BaseModel):
    id: int
    codigo: str
    tipo: TipoVuelo
    origen: CiudadViaje
    destino: CiudadViaje
    salida: datetime = Field(description="UTC.")
    llegada: datetime = Field(description="UTC.")
    duracion_minutos: int
    estado: EstadoVuelo


class TramoViaje(BaseModel):
    # Los campos con valor por defecto salen requeridos en los tipos del frontend, como en
    # usuarios/schemas.py::UsuarioSalida.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    vuelo: VueloViaje
    orden: int = Field(
        default=0,
        description="0 es la ida y 1 el regreso (RF-40). El vuelo alternativo de una reubicación "
        "hereda el `orden` del tramo que reemplaza (HU-33). Un `Viaje` armado sin `orden` lo "
        "completa con el índice del tramo.",
    )
    reemplaza_tramo: int | None = Field(
        default=None,
        description="Reubicación (HU-33, RF-21): índice del tramo cancelado que este vuelo "
        "alternativo reemplaza. El alternativo va al final de `tramos`: para saber si un tramo "
        "es la ida o el regreso se usa `orden`, no su posición. null en los demás tramos.",
    )


class TiqueteViaje(BaseModel):
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    id: int
    tramo: int = Field(
        description="Índice en `tramos`; ver `TramoViaje.orden` y `reemplaza_tramo`."
    )
    clase: Clase
    silla: str = Field(description="Fila y letra, p. ej. 18C (SUP-26).")
    numero_silla: int
    precio: int = Field(description="Precio congelado al reservar o al iniciar la compra (RF-24).")
    estado: EstadoTiquete
    decidir_hasta: datetime | None = Field(
        default=None,
        description="UTC. Fin del plazo de 48 horas para decidir (HU-33, RF-20). Solo en los "
        "tiquetes que pasaron por una fuerza mayor.",
    )
    cancelado_en: datetime | None = Field(
        default=None,
        description="UTC. Cuándo se canceló, se reembolsó o se reubicó el tiquete (HU-36).",
    )
    valor_reembolsado: int | None = Field(
        default=None,
        description="COP. Lo que se acreditó al monedero; solo en un tiquete reembolsado (HU-36).",
    )
    tiquete_original_id: int | None = Field(
        default=None,
        description="Tiquete nuevo de una reubicación: el tiquete reubicado al que reemplaza "
        "(HU-33, RF-21).",
    )
    checkin: bool = Field(default=False, description="El viajero ya hizo el check-in (HU-37).")


class ViajeroViaje(BaseModel):
    id: int
    tipo_documento: TipoDocumento
    numero_documento: str
    nombres: str
    apellidos: str
    fecha_nacimiento: date
    genero: Genero
    telefono: str
    email: str
    contacto_nombre: str
    contacto_telefono: str
    tiquetes: list[TiqueteViaje] = Field(description="Uno por tramo.")


class AccionesViaje(BaseModel):
    """Lo que el cliente puede hacer ahora con un viaje: la lista de acciones de HU-36.

    El servidor las calcula con la hora de la consulta; la interfaz no repite las reglas.
    """

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    pagar: bool = Field(
        default=False, description="Reserva vigente con `total_pendiente` mayor que 0 (HU-27)."
    )
    cancelar: bool = Field(
        default=False,
        description="Reserva vigente (HU-35), o compra con algún tiquete cancelable ahora (HU-34).",
    )
    cancelar_hasta: datetime | None = Field(
        default=None,
        description="UTC. Reserva: `vence_en`. Compra: el límite más próximo de los tiquetes "
        "cancelables.",
    )
    decidir: bool = Field(
        default=False,
        description="Algún tiquete pendiente de decisión con plazo abierto (HU-33).",
    )
    decidir_hasta: datetime | None = Field(
        default=None, description="UTC. El plazo más próximo de los pendientes de decisión."
    )
    checkin: bool = Field(
        default=False,
        description="Algún tiquete comprado, sin check-in y con la ventana abierta (HU-38).",
    )
    checkin_abre_en: datetime | None = Field(
        default=None,
        description="UTC. Si `checkin` es false y alguno está por abrir: la apertura más próxima.",
    )
    checkin_cierra_en: datetime | None = Field(
        default=None,
        description="UTC. Si `checkin` es false, ninguno está por abrir y alguno cerró sin "
        "check-in en un vuelo programado que no ha llegado: el cierre más reciente (HU-38).",
    )
    cambiar_silla: bool = Field(
        default=False,
        description="Algún tiquete comprado, sin check-in ni cambio usado y antes del cierre del "
        "check-in (HU-39).",
    )


class Viaje(BaseModel):
    """Una reserva o una compra (HU-24 a HU-27, HU-36)."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    id: int
    tipo: TipoViaje
    codigo: str = Field(description="Código de reserva de 6 caracteres; pagar lo conserva (HU-27).")
    estado: EstadoViaje
    reserva_id: int | None = Field(
        description="Compra que viene de pagar una reserva: esa reserva."
    )
    compra_id: int | None = Field(
        description="Reserva pagada, toda o en parte: la compra con sus viajeros pagados."
    )
    creada_en: datetime
    vence_en: datetime | None = Field(
        description="Reserva: su vencimiento. Compra pendiente, vencida o soltada: fin del bloqueo "
        "de 15 minutos. Compra pagada: null."
    )
    pagada_en: datetime | None = Field(description="Último pago de una compra.")
    total: int = Field(
        description="Suma de los precios congelados de los tiquetes que no están `reubicado`: el "
        "valor de un tiquete reubicado pasa al tiquete nuevo y no se cuenta dos veces. Los "
        "cancelados y reembolsados sí cuentan: es lo que se cobró."
    )
    total_pendiente: int = Field(
        description="Lo que falta pagar: tiquetes reservados o bloqueados."
    )
    cancelada_en: datetime | None = Field(
        default=None,
        description="UTC. Cuándo se canceló la reserva o la compra, o se reembolsó (HU-36).",
    )
    total_reembolsado: int = Field(
        default=0, description="COP. Suma de `valor_reembolsado` de sus tiquetes (HU-36, RF-44)."
    )
    acciones: AccionesViaje = Field(default_factory=AccionesViaje)
    tramos: list[TramoViaje]
    viajeros: list[ViajeroViaje]

    @model_validator(mode="after")
    def _completar_orden_de_los_tramos(self) -> "Viaje":
        # Quien arma un `Viaje` sin `orden` (viaje_de, hasta que #183 lo llene) recibe el índice
        # del tramo; el alternativo de una reubicación hereda el orden del tramo que reemplaza.
        for indice, tramo in enumerate(self.tramos):
            if "orden" in tramo.model_fields_set:
                continue
            reemplazado = tramo.reemplaza_tramo
            if reemplazado is not None and 0 <= reemplazado < indice:
                tramo.orden = self.tramos[reemplazado].orden
            else:
                tramo.orden = indice
        return self


class PaginaViajes(BaseModel):
    items: list[Viaje]
    total: int
    pagina: int
    por_pagina: int


class PagoReservaSalida(BaseModel):
    """HU-27: la reserva con sus viajeros pendientes y la compra con los pagados."""

    reserva: Viaje
    compra: Viaje


# ---------- Decisión tras una fuerza mayor (HU-33) ----------


class FuerzaMayorVuelo(BaseModel):
    """Por qué se canceló el vuelo (RF-20). El motivo no está en `VueloDetalle`."""

    motivo: MotivoFuerzaMayor
    detalle: str | None
    cancelado_en: datetime = Field(description="UTC.")


class AlternativaReubicacion(BaseModel):
    vuelo: VueloViaje
    disponibles: int = Field(description="Sillas libres en la clase del tiquete.")
    compatible_con_regreso: bool | None = Field(
        description="Solo en una ida con regreso: la alternativa llega antes de la salida del "
        "regreso. null si el tiquete no tiene regreso."
    )


class RegresoDecision(BaseModel):
    tiquete_id: int
    vuelo: VueloViaje
    valor_pagado: int = Field(description="COP.")


class TiqueteDecision(BaseModel):
    tiquete_id: int
    viajero_id: int
    nombres: str
    apellidos: str
    clase: Clase
    silla: str
    numero_silla: int
    valor_pagado: int = Field(description="COP: el precio congelado, lo que se reembolsa (RF-24).")
    vuelo: VueloViaje = Field(description="El vuelo cancelado.")
    fuerza_mayor: FuerzaMayorVuelo
    decidir_hasta: datetime = Field(description="UTC.")
    regreso: RegresoDecision | None = Field(
        description="Si el tiquete es la ida de un trayecto completo: el regreso (SUP-14)."
    )
    alternativas: list[AlternativaReubicacion] = Field(
        description="Misma ruta, salida posterior, a la venta y con cupo en la clase (RF-21)."
    )


class DecisionCompra(BaseModel):
    compra_id: int
    codigo: str
    tiquetes: list[TiqueteDecision] = Field(description="Solo los pendientes dentro del plazo.")


class DecisionTiqueteEntrada(BaseModel):
    tiquete_id: int = Field(ge=1)
    opcion: OpcionDecision
    vuelo_id: int | None = Field(
        default=None, ge=1, description="Obligatorio con la reubicación: el vuelo alternativo."
    )
    conservar_regreso: bool | None = Field(
        default=None,
        description="Obligatorio en la ida de un trayecto completo, con cualquier opción (HU-33).",
    )


class DecisionEntrada(BaseModel):
    decisiones: list[DecisionTiqueteEntrada] = Field(
        min_length=1, max_length=MAX_TIQUETES_SOLICITUD
    )


class DecisionSalida(BaseModel):
    compra: Viaje
    reembolsado: int = Field(description="COP acreditados al monedero en esta decisión.")


# ---------- Cancelación de una compra (HU-34) ----------


class TiqueteCancelable(BaseModel):
    tiquete_id: int
    viajero_id: int
    nombres: str
    apellidos: str
    menor: bool = Field(description="Menor de 18 años a la salida de su vuelo (RF-35).")
    tramo: int = Field(
        description="Índice en `tramos`; ver `TramoViaje.orden` y `reemplaza_tramo`."
    )
    clase: Clase
    silla: str
    valor: int = Field(description="COP: lo que se reembolsa, el precio congelado (RF-43).")
    cancelar_hasta: datetime = Field(
        description="UTC. El límite de venta del vuelo: 1 hora antes de la salida (3 horas si es "
        "internacional)."
    )
    cancelable: bool
    motivo_no_cancelable: MotivoNoCancelable | None
    arrastra: list[int] = Field(
        description="Ids de los tiquetes que se cancelan con este: el regreso de una ida (SUP-14)."
    )


class CancelacionCompraVistaPrevia(BaseModel):
    compra_id: int
    codigo: str
    tramos: list[TramoViaje]
    cancelar_hasta: datetime | None = Field(
        description="UTC. El límite más próximo de los tiquetes cancelables; null si no hay."
    )
    tiquetes: list[TiqueteCancelable]


class CancelacionCompraEntrada(BaseModel):
    tiquete_ids: list[Annotated[int, Field(ge=1)]] = Field(
        min_length=1, max_length=MAX_TIQUETES_SOLICITUD
    )


class CancelacionCompraSalida(BaseModel):
    compra: Viaje
    tiquetes_cancelados: list[int] = Field(description="Incluye los regresos arrastrados.")
    reembolsado: int = Field(description="COP acreditados al monedero.")
