"""Interfaz pública del módulo reservas. Otros módulos solo llaman a estas funciones.

Aquí viven las reglas de los viajeros (RF-31 a RF-35), la creación de una reserva (HU-24,
RF-36, RF-41 y RF-42), la compra con el monedero (HU-25), el trayecto completo (HU-26), el pago
de una reserva completa o por viajero (HU-27, RF-38), la cancelación de una reserva (HU-35,
RF-44) y de una compra (HU-34, RF-43), Mis viajes (HU-27, RF-45), el vencimiento automático
(RF-37), la anulación al cancelar un vuelo (HU-16), el reembolso común de la fuerza mayor y de
la cancelación de una compra (HU-32 a HU-34, RF-20, RF-24, RF-43 y RF-48), las funciones del
check-in (HU-37 a HU-40, RF-49 a RF-54) y las consultas que usan vuelos, usuarios y carrito.

Ninguna función hace commit: van en la transacción de quien llama.
"""

import random
import re
import secrets
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, distinct, exists, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import constantes_desde_configuracion, get_settings
from app.core.errors import Conflicto, DatosInvalidos, NoAutenticado, NoEncontrado
from app.core.mail import Adjunto, encolar_correo
from app.core.planificador import registrar_tarea
from app.modules.reservas.comprobante import (
    DatosComprobante,
    TiqueteComprobante,
    TramoComprobante,
    ViajeroComprobante,
    generar_comprobante,
)
from app.modules.reservas.models import (
    ESTADOS_TIQUETE_ACTIVOS,
    Clase,
    EstadoTiquete,
    Tiquete,
    Tramo,
    Transaccion,
    Viajero,
)
from app.modules.reservas.schemas import (
    AccionesViaje,
    AlternativaReubicacion,
    CancelacionCompraVistaPrevia,
    CiudadViaje,
    DecisionCompra,
    DecisionTiqueteEntrada,
    EstadoViaje,
    FuerzaMayorVuelo,
    PaginaViajes,
    RegresoDecision,
    TipoViaje,
    TiqueteCancelable,
    TiqueteDecision,
    TiqueteViaje,
    TramoViaje,
    Viaje,
    ViajeEntrada,
    ViajeroViaje,
    VueloViaje,
)
from app.modules.reservas.sillas import SillasInsuficientes, asignar_sillas

# RNF-23: las reglas salen de core/config.py y se leen en cada acceso, no al importar.
# - MAXIMO_TIQUETES_POR_VUELO (RF-32): tiquetes activos de un cliente en un vuelo (5).
# - VIGENCIA_RESERVA (RF-36): la reserva dura 24 horas o hasta el límite de venta del vuelo.
# - BLOQUEO_COMPRA (SUP-15): la compra bloquea las sillas 15 minutos o hasta ese límite.
# Son de solo lectura (asignarlas lanza AttributeError; en tests, `cambiar_reglas`). Dentro de este
# módulo se usa get_settings(): el nombre suelto no existe.
constantes_desde_configuracion(
    __name__,
    MAXIMO_TIQUETES_POR_VUELO="maximo_tiquetes_por_vuelo",
    VIGENCIA_RESERVA="vigencia_reserva",
    BLOQUEO_COMPRA="bloqueo_compra",
)

# RF-37, RNF-18: nombre de la tarea programada que vence las reservas.
NOMBRE_TAREA_VENCER = "reservas.vencer_reservas"
# SUP-15, RNF-18: nombre de la tarea programada que libera los bloqueos de las compras.
NOMBRE_TAREA_LIBERAR = "reservas.liberar_bloqueos"
# RF-20, SUP-04, RNF-18: nombre de la tarea que reembolsa lo que nadie decidió en 48 horas.
NOMBRE_TAREA_REEMBOLSAR = "reservas.reembolsar_sin_decision"

# RF-42, HU-16: las ventas de un vuelo (reservar, comprar, confirmar, pagar) se serializan entre
# sí y con su cancelación y su edición con un lock de asesoría por vuelo. Es la primera clave del
# par; la segunda es el id del vuelo. Orden global de locks, para que nunca haya interbloqueos:
# 1) los locks de asesoría de los vuelos, en orden de id; 2) la fila del vuelo (cancelar, editar);
# 3) las filas de `transacciones`, en orden de id; 4) el lock del monedero del cliente.
_CLAVE_LOCK_VUELOS = 1_240

# RF-39: código alfanumérico de 6 caracteres sin letras ni dígitos que se confunden.
_CODIGO_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODIGO_LARGO = 6
# RF-42: si otra transacción tomó las sillas, se reintenta la asignación en la misma petición.
_INTENTOS_DE_ASIGNACION = 3
# RF-39: índice único del código entre reservas y compras directas (la compra de una reserva,
# HU-27, repite el de su reserva y queda fuera). Si dos peticiones eligen el mismo código, falla.
_RESTRICCION_CODIGO = "uq_transacciones_codigo_sin_reserva"

# RF-24, RF-48: estados que todavía tienen dinero pagado y se pueden reembolsar una sola vez.
# La segunda llamada a `_reembolsar_tiquetes` los encuentra en un estado terminal y no acredita.
_ESTADOS_REEMBOLSABLES: tuple[EstadoTiquete, ...] = ("comprado", "pendiente_decision")

# HU-27: textos de `campos.viajero_ids` al pagar una reserva, tal como los fija el contrato.
_VIAJEROS_NO_PAGABLES = "Elige viajeros de esta reserva que sigan sin pagar."
_MENOR_SOLO_EN_COMPRA = "Paga también a un adulto: un menor no puede quedar solo en la compra."

# HU-34: textos del contrato al cancelar una compra.
_SOLO_COMPRA_PAGADA = "Solo se cancela una compra pagada."
_TIQUETES_NO_CANCELABLES = "Elige tiquetes vigentes de esta compra."
_MENOR_SIN_ADULTO_AL_CANCELAR = "Cancela también a los menores o deja a un adulto en el vuelo."
# HU-34: estados que salen en la vista previa (los vigentes de la compra).
_ESTADOS_VIGENTES_DE_COMPRA: tuple[EstadoTiquete, ...] = ("comprado", "pendiente_decision")

# HU-33: textos de `campos` de la decisión, tal como los fija el contrato.
_TIQUETE_NO_AFECTADO = "Elige un tiquete de esta compra afectado por la cancelación."
_TIQUETE_REPETIDO = "Este tiquete ya está en la lista."
_FALTA_VUELO_REUBICACION = "Elige el vuelo de la reubicación."
_FALTA_REGRESO = "Indica si conservas el regreso."
_ELIGE_ALTERNATIVA = "Elige uno de los vuelos alternativos que te ofrecemos."
_LLEGA_DESPUES_DEL_REGRESO = "Este vuelo llega después de la salida de tu regreso."

# RF-31: mismo patrón que usa el registro de usuarios para el correo.
_PATRON_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_GENEROS = ("femenino", "masculino", "otro")
# La fecha de nacimiento se mide con la fecha local de Colombia, igual que en usuarios.
_ZONA_NEGOCIO = ZoneInfo("America/Bogota")


class LimiteDeTiquetes(Conflicto):
    """RF-32: el cliente ya tiene 5 tiquetes activos en el vuelo."""

    codigo = "limite_tiquetes"
    mensaje = "Un cliente puede tener máximo 5 tiquetes activos en el mismo vuelo."


class ViajeroDuplicado(Conflicto):
    """RF-34: el documento ya tiene un tiquete activo en el vuelo.

    El mensaje no dice quién hizo la otra compra ni a qué transacción pertenece.
    """

    codigo = "viajero_duplicado"
    mensaje = "Uno de los documentos ya tiene un tiquete activo en este vuelo."


class MenorSinAdulto(DatosInvalidos):
    """RF-35: un menor no puede viajar sin un adulto en el mismo vuelo."""

    codigo = "menor_sin_adulto"
    mensaje = "Un menor de edad debe viajar con al menos un adulto en el mismo vuelo."


class VueloNoDisponible(Conflicto):
    """HU-24: el vuelo no existe, está cancelado o ya se realizó."""

    codigo = "vuelo_no_disponible"
    mensaje = "Uno de los vuelos ya no está a la venta."


class FueraDePlazo(Conflicto):
    """SUP-07, RF-36: ya pasó el límite de venta del vuelo."""

    codigo = "fuera_de_plazo"
    mensaje = "La venta del vuelo ya cerró."


class PlazoVencido(Conflicto):
    """SUP-04, HU-33: pasaron las 48 horas y la tarea reembolsó el tiquete."""

    codigo = "plazo_vencido"
    mensaje = "Pasó el plazo de 48 horas para decidir: reembolsamos el tiquete a tu monedero."


class DecisionTomada(Conflicto):
    """HU-33: el tiquete ya se reembolsó o se reubicó en otra petición."""

    codigo = "decision_tomada"
    mensaje = "Ya decidiste sobre este tiquete."


class AlternativaInvalida(DatosInvalidos):
    """SUP-03, HU-33: el vuelo elegido no sirve para reubicar el tiquete."""

    codigo = "alternativa_invalida"
    mensaje = "El vuelo elegido no sirve para reubicar el tiquete."


class RegresoInvalido(DatosInvalidos):
    """RF-28, HU-26: el regreso no sale del destino de la ida o sale antes de su llegada."""

    codigo = "regreso_invalido"
    mensaje = "El regreso debe salir del destino de la ida después de su llegada."


class CompraNoEncontrada(NoEncontrado):
    """HU-25: la compra no existe o es de otro cliente."""

    mensaje = "La compra no existe."


class ReservaNoEncontrada(NoEncontrado):
    """HU-27: la reserva no existe o es de otro cliente."""

    mensaje = "La reserva no existe."


class ReservaNoVigente(Conflicto):
    """HU-27: la reserva venció, se canceló o ya está pagada."""

    codigo = "reserva_no_vigente"
    mensaje = "La reserva ya no está vigente: venció, se canceló o ya está pagada."


class EstadoInvalido(Conflicto):
    """HU-25: confirmar o soltar una compra que ya está pagada."""

    codigo = "estado_invalido"
    mensaje = "La compra ya está pagada."


class BloqueoVencido(Conflicto):
    """SUP-15: el bloqueo de 15 minutos de la compra venció o se soltó."""

    codigo = "bloqueo_vencido"
    mensaje = (
        "Las sillas se liberaron porque pasaron 15 minutos sin confirmar. "
        "Vuelve a empezar la compra."
    )


class SillaOcupada(Conflicto):
    """RF-42, RF-53: otra petición tomó la silla antes."""

    codigo = "silla_ocupada"
    mensaje = "Esa silla ya está ocupada. Elige otra."


class SillaDeOtraClase(DatosInvalidos):
    """RF-53: la silla elegida no pertenece a la clase del tiquete."""

    codigo = "silla_de_otra_clase"
    mensaje = "Elige una silla de la misma clase de tu tiquete."


class TiqueteConCheckin(Conflicto):
    """HU-34, RF-43: un tiquete con check-in no se cancela."""

    codigo = "tiquete_con_checkin"
    mensaje = "Un viajero ya hizo el check-in: su tiquete no se puede cancelar."


class TiqueteNoEncontrado(NoEncontrado):
    """HU-37, RF-49: el tiquete no existe, no está pagado o su vuelo no está programado."""

    mensaje = "El tiquete no existe."


@dataclass(frozen=True)
class ViajeroParaValidar:
    """Datos mínimos de un viajero para aplicar las reglas de RF-31 a RF-35.

    Es un contrato de entrada del service, independiente de los schemas de la API. #118 y
    #124 convierten su `ViajeroEntrada` a esta forma antes de llamar a las reglas.
    """

    tipo_documento: str
    numero_documento: str
    nombres: str
    apellidos: str
    fecha_nacimiento: date | None
    genero: str
    telefono: str
    email: str
    contacto_nombre: str
    contacto_telefono: str


@dataclass(frozen=True)
class OcupacionVuelo:
    vendidas_primera: int = 0
    vendidas_economica: int = 0
    reservadas_primera: int = 0
    reservadas_economica: int = 0
    # Reservas (no sillas) vigentes: las que se anularían al cancelar el vuelo (HU-16).
    reservas_activas: int = 0

    @property
    def tiquetes_vendidos(self) -> int:
        return self.vendidas_primera + self.vendidas_economica


@dataclass(frozen=True)
class PasajeroVuelo:
    nombres: str
    apellidos: str
    clase: Literal["economica", "primera"]
    numero_silla: int


@dataclass(frozen=True)
class FuerzaMayorAplicada:
    """Lo que dejó una cancelación por fuerza mayor en el módulo reservas (HU-32, RF-20)."""

    tiquetes_afectados: int
    reservas_anuladas: int
    decidir_hasta: datetime


@dataclass(frozen=True)
class DecisionAplicada:
    """Resultado de decidir entre reembolso y reubicación (HU-33)."""

    compra: Transaccion
    reembolsado: int


@dataclass(frozen=True)
class TiqueteActivo:
    tipo: Literal["compra", "reserva"]
    codigo_reserva: str | None
    vuelo_id: int
    vuelo_codigo: str
    origen: str
    destino: str
    salida: datetime


@dataclass(frozen=True)
class TiqueteDeViaje:
    """Tiquete pagado de un vuelo programado, para el check-in (HU-37 a HU-40, RF-49 a RF-54).

    Es el contrato de salida del service: `checkin` no importa los modelos ni los schemas de
    reservas. Las fechas van en UTC; el check-in las pasa a la hora local con
    `origen_zona_horaria` y `destino_zona_horaria`.

    `cliente_id` es el cliente que compró (el de la compra). `checkin` lo compara con el usuario
    de la sesión para saber si el tiquete es suyo sin tomar locks (HU-38, HU-39, HU-40).
    """

    id: int
    transaccion_id: int
    codigo: str
    estado: EstadoTiquete
    vuelo_id: int
    vuelo_codigo: str
    origen: str
    origen_zona_horaria: str
    destino: str
    destino_zona_horaria: str
    salida: datetime
    llegada: datetime
    duracion_minutos: int
    clase: Clase
    numero_silla: int
    silla: str
    precio: int
    tipo_documento: str
    numero_documento: str
    nombres: str
    apellidos: str
    email: str
    telefono: str
    cliente_id: int


@dataclass(frozen=True)
class EventoDeCliente:
    """Evento de comportamiento de un cliente para la recomendación (RF-60, HU-44).

    Es una reserva, una compra o una cancelación asociada al cliente. `fecha` es el momento
    del evento en UTC; `salida` es la salida del vuelo, también en UTC, y `antelacion` es
    `salida - fecha`. `origen` y `destino` son códigos de ciudad; `origen_zona_horaria` permite
    calcular la franja horaria en la hora local de la salida.
    """

    tipo: Literal["reserva", "compra", "cancelacion"]
    fecha: datetime
    vuelo_id: int
    vuelo_codigo: str
    origen: str
    destino: str
    origen_zona_horaria: str
    tipo_vuelo: Literal["nacional", "internacional"]
    salida: datetime
    clase: Clase
    cantidad_tiquetes: int
    precio: int
    con_promocion: bool
    antelacion: timedelta


# ---------- Consultas públicas (HU-09, HU-15, HU-16, HU-18, HU-22) ----------


def ocupacion_de_vuelos(db: Session, vuelo_ids: Sequence[int]) -> dict[int, OcupacionVuelo]:
    """Ventas y reservas vigentes por vuelo, en una sola consulta (HU-15, HU-16, HU-18).

    Devuelve una entrada por cada id pedido, aunque no tenga ventas. Los tiquetes
    `bloqueado` y `reservado` cuentan como reservadas; los `comprado`, como vendidas. Los
    cancelados, vencidos, reembolsados y reubicados no ocupan silla (RF-32, RF-34).
    `reservas_activas` cuenta las reservas vigentes y las compras pendientes: ambas impiden
    editar o cancelar el vuelo sin anularlas (HU-15, HU-16).
    """
    if not vuelo_ids:
        return {}

    valores: dict[int, dict[str, int]] = {
        vuelo_id: {
            "vendidas_primera": 0,
            "vendidas_economica": 0,
            "reservadas_primera": 0,
            "reservadas_economica": 0,
            "reservas_activas": 0,
        }
        for vuelo_id in set(vuelo_ids)
    }

    filas = db.execute(
        select(
            Tiquete.vuelo_id,
            Tramo.clase,
            func.count().filter(Tiquete.estado == "comprado").label("vendidas"),
            func.count().filter(Tiquete.estado.in_(("bloqueado", "reservado"))).label("reservadas"),
            func.count(distinct(Tramo.transaccion_id))
            .filter(
                or_(
                    and_(Transaccion.tipo == "reserva", Transaccion.estado == "vigente"),
                    and_(Transaccion.tipo == "compra", Transaccion.estado == "pendiente"),
                )
            )
            .label("reservas_activas"),
        )
        .join(Tramo, Tiquete.tramo_id == Tramo.id)
        .join(Transaccion, Tramo.transaccion_id == Transaccion.id)
        .where(
            Tiquete.vuelo_id.in_(vuelo_ids),
            Tiquete.estado.in_(ESTADOS_TIQUETE_ACTIVOS),
        )
        .group_by(Tiquete.vuelo_id, Tramo.clase)
    ).all()

    for vuelo_id, clase, vendidas, reservadas, reservas_activas in filas:
        acumulado = valores[vuelo_id]
        acumulado[f"vendidas_{clase}"] += vendidas
        acumulado[f"reservadas_{clase}"] += reservadas
        # El conteo se repite en cada clase del mismo vuelo; no se suma dos veces.
        acumulado["reservas_activas"] = max(acumulado["reservas_activas"], reservas_activas)

    return {vuelo_id: OcupacionVuelo(**valores[vuelo_id]) for vuelo_id in set(vuelo_ids)}


def eventos_de_cliente(
    db: Session, cliente_id: int, *, desde: datetime | date | None = None
) -> list[EventoDeCliente]:
    """Reservas, compras y cancelaciones del cliente para la recomendación (RF-60, HU-44).

    Un evento por reserva, uno por compra pagada y uno aparte por cada cancelación, con su
    fecha. Cada compra de un trayecto completo genera un evento por vuelo (y por clase, cuando
    el mismo vuelo lleva viajeros en las dos). El precio es el congelado por tiquete, con el
    descuento de la promoción; `con_promocion` compara ese precio con el base del vuelo.
    `desde` filtra por la fecha del evento. No hace commit.

    Las consultas son una para las transacciones del cliente y otra batch para los datos de
    sus vuelos: nunca una por vuelo.
    """
    from app.modules.vuelos import service as vuelos_service

    filas = db.execute(
        select(
            Transaccion.id,
            Transaccion.tipo,
            Transaccion.creado_en,
            Transaccion.pagada_en,
            Tramo.id,
            Tramo.vuelo_id,
            Tramo.clase,
            Tramo.precio,
            Tiquete.estado,
            Tiquete.cancelado_en,
        )
        .join(Tramo, Tramo.transaccion_id == Transaccion.id)
        .join(Tiquete, Tiquete.tramo_id == Tramo.id)
        .where(Transaccion.cliente_id == cliente_id)
        .order_by(Transaccion.id, Tramo.orden, Tramo.clase, Tiquete.id)
    ).all()

    grupos: dict[tuple[int, int], dict[str, Any]] = {}
    for (
        transaccion_id,
        tipo,
        creado_en,
        pagada_en,
        tramo_id,
        vuelo_id,
        clase,
        precio,
        estado_tiquete,
        cancelado_en,
    ) in filas:
        grupo = grupos.setdefault(
            (transaccion_id, tramo_id),
            {
                "tipo": tipo,
                "creado_en": creado_en,
                "pagada_en": pagada_en,
                "vuelo_id": vuelo_id,
                "clase": clase,
                "precio": precio,
                "tiquetes": [],
            },
        )
        grupo["tiquetes"].append((estado_tiquete, cancelado_en))

    datos_de_vuelo = vuelos_service.datos_de_vuelos_evento(
        db, {grupo["vuelo_id"] for grupo in grupos.values()}
    )

    eventos: list[EventoDeCliente] = []
    for grupo in grupos.values():
        datos = datos_de_vuelo.get(grupo["vuelo_id"])
        tiquetes: list[tuple[EstadoTiquete, datetime | None]] = grupo["tiquetes"]
        if datos is None or not tiquetes:
            continue

        # Una reserva pagada completa movió sus tiquetes a la compra: no deja evento propio.
        fecha = grupo["creado_en"] if grupo["tipo"] == "reserva" else grupo["pagada_en"]
        if fecha is None:
            continue
        eventos.append(
            _evento_de_cliente(
                tipo=grupo["tipo"],
                fecha=fecha,
                datos=datos,
                clase=grupo["clase"],
                precio=grupo["precio"],
                cantidad_tiquetes=len(tiquetes),
            )
        )

        cancelaciones: dict[datetime, int] = {}
        for estado_tiquete, cancelado_en in tiquetes:
            if estado_tiquete in ("cancelado", "reembolsado") and cancelado_en is not None:
                cancelaciones[cancelado_en] = cancelaciones.get(cancelado_en, 0) + 1
        for fecha_cancelacion, cantidad in cancelaciones.items():
            eventos.append(
                _evento_de_cliente(
                    tipo="cancelacion",
                    fecha=fecha_cancelacion,
                    datos=datos,
                    clase=grupo["clase"],
                    precio=grupo["precio"],
                    cantidad_tiquetes=cantidad,
                )
            )

    if desde is not None:
        limite = (
            datetime(desde.year, desde.month, desde.day, tzinfo=UTC)
            if isinstance(desde, date) and not isinstance(desde, datetime)
            else desde
        )
        eventos = [evento for evento in eventos if evento.fecha >= limite]

    return sorted(eventos, key=lambda evento: (evento.fecha, evento.vuelo_codigo, evento.clase))


def vuelos_de_cliente(db: Session, cliente_id: int) -> set[int]:
    """Vuelos que el cliente ya reservó o compró y la recomendación excluye (RF-62, HU-44).

    Incluye las reservas vigentes con tiquetes reservados, las compras activas o reubicadas
    con tiquetes comprados o pendientes de decisión, y las compras pendientes cuyo bloqueo de
    pago no ha vencido, con sus tiquetes bloqueados. Las canceladas, vencidas y reembolsadas
    no aparecen, y los vuelos de otros clientes tampoco. No hace commit.
    """
    ahora = datetime.now(UTC)
    return set(
        db.scalars(
            select(Tiquete.vuelo_id)
            .join(Tramo, Tiquete.tramo_id == Tramo.id)
            .join(Transaccion, Tramo.transaccion_id == Transaccion.id)
            .where(
                Transaccion.cliente_id == cliente_id,
                or_(
                    and_(
                        Transaccion.tipo == "reserva",
                        Transaccion.estado == "vigente",
                        Tiquete.estado == "reservado",
                    ),
                    and_(
                        Transaccion.tipo == "compra",
                        Transaccion.estado.in_(("activa", "reubicada")),
                        Tiquete.estado.in_(_ESTADOS_VIGENTES_DE_COMPRA),
                    ),
                    # Mismo criterio que `_bloqueo_vencido`, expresado en SQL: un bloqueo nulo
                    # o ya cumplido no cuenta, aunque la tarea que libera las sillas no haya
                    # corrido todavía.
                    and_(
                        Transaccion.tipo == "compra",
                        Transaccion.estado == "pendiente",
                        Transaccion.bloqueo_hasta.is_not(None),
                        Transaccion.bloqueo_hasta > ahora,
                        Tiquete.estado == "bloqueado",
                    ),
                ),
            )
            .distinct()
        )
    )


def _evento_de_cliente(
    *,
    tipo: Literal["reserva", "compra", "cancelacion"],
    fecha: datetime,
    datos: Any,
    clase: Clase,
    precio: int,
    cantidad_tiquetes: int,
) -> EventoDeCliente:
    """Arma el evento con los datos del vuelo y el precio congelado del tramo (RF-60)."""
    precio_base = datos.precio_economica if clase == "economica" else datos.precio_primera
    return EventoDeCliente(
        tipo=tipo,
        fecha=fecha,
        vuelo_id=datos.id,
        vuelo_codigo=datos.codigo,
        origen=datos.origen,
        destino=datos.destino,
        origen_zona_horaria=datos.origen_zona_horaria,
        tipo_vuelo=datos.tipo,
        salida=datos.salida,
        clase=clase,
        cantidad_tiquetes=cantidad_tiquetes,
        precio=precio,
        con_promocion=precio < precio_base,
        antelacion=datos.salida - fecha,
    )


def bloquear_ventas_de_vuelo(db: Session, vuelo_id: int) -> None:
    """Espera a que terminen las ventas en curso del vuelo y frena las nuevas (HU-16, RF-18).

    Toma el lock de asesoría que comparten reservar, comprar, confirmar y pagar; se suelta al
    terminar la transacción. Vuelos lo pide al cancelar o editar, antes de bloquear la fila del
    vuelo: así lee la ocupación ya confirmada y la venta que esperaba vuelve a leer el vuelo.
    Tomarlo después de la fila interbloquearía con una venta que espera la llave foránea.
    """
    _bloquear_vuelo(db, vuelo_id)


def anular_reservas_de_vuelo(db: Session, vuelo_id: int) -> int:
    """Anula las reservas vigentes y las compras pendientes del vuelo (HU-16).

    Sus tiquetes pasan a `cancelado` (liberan las sillas), encola el correo a cada cliente y
    devuelve cuántas anuló. No hace commit. Es idempotente: la segunda vez no encuentra nada.
    """
    from app.modules.vuelos import service as vuelos_service

    ids = list(
        db.scalars(
            select(Transaccion.id)
            .join(Tramo, Tramo.transaccion_id == Transaccion.id)
            .where(
                Tramo.vuelo_id == vuelo_id,
                or_(
                    and_(Transaccion.tipo == "reserva", Transaccion.estado == "vigente"),
                    and_(Transaccion.tipo == "compra", Transaccion.estado == "pendiente"),
                ),
            )
            .distinct()
        )
    )
    if not ids:
        return 0

    transacciones = list(
        db.scalars(
            select(Transaccion)
            .where(Transaccion.id.in_(ids))
            .order_by(Transaccion.id)
            .with_for_update()
        )
    )
    try:
        codigo_vuelo = vuelos_service.obtener_vuelo_detalle(db, vuelo_id).vuelo.codigo
    except NoEncontrado:
        codigo_vuelo = "el vuelo"

    anuladas = 0
    for transaccion in transacciones:
        # Los ids se eligieron sin lock: una reserva pagada o una compra confirmada mientras
        # tanto (HU-27, HU-25) ya no se anula, o quedaría cancelada con un cobro hecho.
        if not (
            (transaccion.tipo == "reserva" and transaccion.estado == "vigente")
            or (transaccion.tipo == "compra" and transaccion.estado == "pendiente")
        ):
            continue
        transaccion.estado = "cancelada"
        anuladas += 1
        _cambiar_estado_de_tiquetes(db, transaccion.id, "cancelado")
        nombre = "reserva" if transaccion.tipo == "reserva" else "compra"
        _encolar_aviso(
            db,
            transaccion,
            f"Tu {nombre} {transaccion.codigo} se canceló",
            f"Tu {nombre} {transaccion.codigo} se canceló porque el vuelo {codigo_vuelo} "
            "fue cancelado. No se hizo ningún cobro.",
        )
    db.flush()
    return anuladas


# ---------- Reserva (HU-24, RF-36 a RF-42) ----------


def _reembolsar_tiquetes(
    db: Session,
    tiquete_ids: Sequence[int],
    *,
    estado: EstadoTiquete = "reembolsado",
    ahora: datetime | None = None,
) -> int:
    """Devuelve lo pagado por los tiquetes y los deja en `estado` (RF-24, RF-43, RF-48).

    Es el reembolso común de la fuerza mayor (HU-32, HU-33) y de la cancelación de una compra
    (HU-34). Solo procesa tiquetes `comprado` o `pendiente_decision`: los que ya están en un
    estado terminal se omiten, así que repetir la llamada no acredita dos veces (SUP-04).

    El valor es el precio congelado del tramo (`Tramo.precio`), que ya incluye el descuento de
    la promoción (RF-24); no se recalcula. Registra `cancelado_en` y `valor_reembolsado` en
    cada tiquete; el cambio de estado libera su silla y su documento.

    Toma los locks en el orden del contrato: vuelos por id, transacciones por id y, al final,
    el monedero del cliente dentro de `monedero.service.acreditar`. No hace commit.
    """
    from app.modules.monedero import service as monedero_service

    momento = ahora or datetime.now(UTC)
    ids = list(dict.fromkeys(tiquete_ids))
    if not ids:
        return 0

    # 1) Vuelos, en orden de id, antes de bloquear las transacciones.
    vuelo_ids = set(db.scalars(select(Tiquete.vuelo_id).where(Tiquete.id.in_(ids))))
    _bloquear_vuelos(db, vuelo_ids)

    # 2) Transacciones, en orden de id.
    transaccion_ids = set(
        db.scalars(
            select(Tramo.transaccion_id)
            .join(Tiquete, Tiquete.tramo_id == Tramo.id)
            .where(Tiquete.id.in_(ids))
        )
    )
    db.scalars(
        select(Transaccion)
        .where(Transaccion.id.in_(transaccion_ids))
        .order_by(Transaccion.id)
        .with_for_update()
    ).all()

    # 3) Tiquetes bloqueados y sus datos de cobro.
    tiquetes = list(
        db.scalars(
            select(Tiquete).where(Tiquete.id.in_(ids)).order_by(Tiquete.id).with_for_update()
        )
    )
    if not tiquetes:
        return 0

    datos = {
        tiquete_id: (precio, cliente_id, codigo, transaccion_id)
        for tiquete_id, precio, cliente_id, codigo, transaccion_id in db.execute(
            select(
                Tiquete.id,
                Tramo.precio,
                Transaccion.cliente_id,
                Transaccion.codigo,
                Transaccion.id,
            )
            .join(Tramo, Tiquete.tramo_id == Tramo.id)
            .join(Transaccion, Tramo.transaccion_id == Transaccion.id)
            .where(Tiquete.id.in_([tiquete.id for tiquete in tiquetes]))
        )
    }

    totales: dict[int, dict[str, Any]] = {}
    reembolsados = 0
    for tiquete in tiquetes:
        if tiquete.estado not in _ESTADOS_REEMBOLSABLES:
            continue
        precio, cliente_id, codigo, transaccion_id = datos[tiquete.id]
        tiquete.estado = estado
        tiquete.cancelado_en = momento
        tiquete.valor_reembolsado = precio
        reembolsados += 1
        acumulado = totales.setdefault(
            transaccion_id,
            {"cliente_id": cliente_id, "codigo": codigo or "", "valor": 0},
        )
        acumulado["valor"] += precio

    if not totales:
        return 0

    db.flush()
    for acumulado in totales.values():
        monedero_service.acreditar(
            db,
            acumulado["cliente_id"],
            acumulado["valor"],
            referencia=acumulado["codigo"],
        )
    return reembolsados


# ---------- Fuerza mayor (HU-32, RF-20, SUP-04) ----------


def cancelar_por_fuerza_mayor(
    db: Session,
    vuelo_id: int,
    *,
    motivo: str,
    detalle: str | None,
    ahora: datetime | None = None,
) -> FuerzaMayorAplicada:
    """Cancela el vuelo en el lado de los tiquetes y avisa a cada afectado (HU-32, RF-20).

    Pasa los tiquetes `comprado` del vuelo a `pendiente_decision` con
    `decidir_hasta = ahora + 48 h` (sin `cancelado_en`: la hora de la cancelación vive en
    `vuelos`), anula sus reservas vigentes y sus compras sin pagar (les liberan las sillas) y
    encola el aviso al cliente comprador de cada compra y a cada viajero con correo. `motivo` es
    el texto legible del catálogo («Huelga»), para el correo.

    Lo llama `vuelos.service` con la fila del vuelo ya bloqueada y el lock de ventas tomado: así
    ninguna compra se confirma a mitad de camino (RNF-17). No hace commit.
    """
    momento = ahora or datetime.now(UTC)
    reservas_anuladas = anular_reservas_de_vuelo(db, vuelo_id)
    # RF-20, RNF-23: el plazo sale de la configuración, como las demás reglas.
    decidir_hasta = momento + get_settings().plazo_decision_fuerza_mayor

    tiquetes = list(
        db.scalars(
            select(Tiquete)
            .where(Tiquete.vuelo_id == vuelo_id, Tiquete.estado == "comprado")
            .order_by(Tiquete.id)
            .with_for_update()
        )
    )
    for tiquete in tiquetes:
        tiquete.estado = "pendiente_decision"
        tiquete.decidir_hasta = decidir_hasta
    db.flush()

    if tiquetes:
        _avisar_fuerza_mayor(
            db,
            [tiquete.id for tiquete in tiquetes],
            vuelo_id=vuelo_id,
            motivo=motivo,
            detalle=detalle,
            decidir_hasta=decidir_hasta,
        )
    return FuerzaMayorAplicada(
        tiquetes_afectados=len(tiquetes),
        reservas_anuladas=reservas_anuladas,
        decidir_hasta=decidir_hasta,
    )


def reembolsar_sin_decision(db: Session, ahora: datetime) -> int:
    """Tarea `reservas.reembolsar_sin_decision`: reembolsa los plazos vencidos (RF-20, SUP-04).

    Toma los tiquetes `pendiente_decision` con `decidir_hasta ≤ ahora`, los reembolsa con el
    reembolso común (un movimiento por compra, por el precio congelado con su promoción), avisa
    al comprador y guarda el estado de la compra cuando ya no le queda ningún tiquete vigente.
    Es idempotente: la segunda corrida no encuentra tiquetes por reembolsar. Devuelve cuántos
    reembolsó. No hace commit: el planificador confirma o deshace.
    """
    ids = list(
        db.scalars(
            select(Tiquete.id)
            .where(Tiquete.estado == "pendiente_decision", Tiquete.decidir_hasta <= ahora)
            .order_by(Tiquete.id)
        )
    )
    if not ids:
        return 0

    reembolsados = _reembolsar_tiquetes(db, ids, ahora=ahora)
    if not reembolsados:
        return 0

    # Un movimiento por compra: el reembolso común ya juntó los tiquetes de cada una.
    filas = db.execute(
        select(
            Transaccion.id,
            Transaccion.codigo,
            Transaccion.cliente_id,
            func.sum(Tiquete.valor_reembolsado),
        )
        .select_from(Tiquete)
        .join(Tramo, Tiquete.tramo_id == Tramo.id)
        .join(Transaccion, Tramo.transaccion_id == Transaccion.id)
        .where(Tiquete.id.in_(ids), Tiquete.estado == "reembolsado")
        .group_by(Transaccion.id, Transaccion.codigo, Transaccion.cliente_id)
        .order_by(Transaccion.id)
    ).all()
    for transaccion_id, codigo, cliente_id, valor in filas:
        compra = db.get(Transaccion, transaccion_id)
        if compra is not None:
            _recalcular_estado_de_compra(db, compra, ahora)
        correo = _correo_del_cliente(db, cliente_id)
        if correo is None:
            continue
        referencia = f" {codigo}" if codigo else ""
        encolar_correo(
            db,
            correo,
            f"Reembolsamos tu compra{referencia}",
            f"Pasaron las 48 horas para decidir sobre tu compra{referencia}. "
            f"Reembolsamos {_pesos(valor or 0)} a tu monedero; el tiquete quedó reembolsado.",
        )
    return reembolsados


def _avisar_fuerza_mayor(
    db: Session,
    tiquete_ids: Sequence[int],
    *,
    vuelo_id: int,
    motivo: str,
    detalle: str | None,
    decidir_hasta: datetime,
) -> None:
    """Encola el aviso de cancelación al comprador de cada compra y a cada viajero (RF-20).

    Usa el correo de la cuenta del comprador y el de cada viajero del tiquete, con un aviso por
    compra y por dirección: ni el comprador ni un viajero reciben dos veces el aviso de la misma
    compra. No hace commit.
    """
    from app.modules.usuarios import service as usuarios_service
    from app.modules.vuelos import service as vuelos_service

    datos_vuelo = vuelos_service.obtener_vuelo_detalle(db, vuelo_id)
    ruta = f"{datos_vuelo.origen.nombre} → {datos_vuelo.destino.nombre}"
    salida = _fecha_local(datos_vuelo.vuelo.salida, datos_vuelo.origen.zona_horaria)
    # Un aviso por compra y por dirección: el comprador y un viajero con su mismo correo reciben
    # uno solo; dos compras afectadas del mismo cliente reciben uno por cada una.
    enviados: set[tuple[str, int]] = set()

    filas = db.execute(
        select(
            Transaccion.id,
            Transaccion.cliente_id,
            Viajero.nombres,
            Viajero.email,
        )
        .select_from(Tiquete)
        .join(Tramo, Tiquete.tramo_id == Tramo.id)
        .join(Transaccion, Tramo.transaccion_id == Transaccion.id)
        .join(Viajero, Tiquete.viajero_id == Viajero.id)
        .where(Tiquete.id.in_(tiquete_ids))
        .order_by(Tiquete.id)
    ).all()

    def enviar(destinatario: str | None, nombre: str, compra_id: int) -> None:
        if not destinatario or (destinatario, compra_id) in enviados:
            return
        enviados.add((destinatario, compra_id))
        encolar_correo(
            db,
            destinatario,
            f"Tu vuelo {datos_vuelo.vuelo.codigo} se canceló por fuerza mayor",
            _texto_fuerza_mayor(
                nombre=nombre,
                vuelo_codigo=datos_vuelo.vuelo.codigo,
                ruta=ruta,
                salida=salida,
                motivo=motivo,
                detalle=detalle,
                decidir_hasta=decidir_hasta,
                compra_id=compra_id,
            ),
        )

    compradores: dict[int, Any] = {}
    for compra_id, cliente_id, nombres, email in filas:
        if cliente_id not in compradores:
            try:
                compradores[cliente_id] = usuarios_service.obtener_perfil(db, cliente_id)
            except (NoAutenticado, NoEncontrado):
                compradores[cliente_id] = None
        comprador = compradores[cliente_id]
        if comprador is not None:
            enviar(comprador.email, comprador.nombres, compra_id)
        enviar(email, nombres, compra_id)


def _texto_fuerza_mayor(
    *,
    nombre: str,
    vuelo_codigo: str,
    ruta: str,
    salida: str,
    motivo: str,
    detalle: str | None,
    decidir_hasta: datetime,
    compra_id: int,
) -> str:
    """Cuerpo del aviso de fuerza mayor: motivo, plazo y enlace a la decisión (RF-20)."""
    base = get_settings().frontend_url.rstrip("/")
    lineas = [
        f"Hola {nombre}, el vuelo {vuelo_codigo} de {ruta} del {salida} "
        "se canceló por fuerza mayor.",
        "",
        f"Motivo: {motivo}.",
    ]
    if detalle:
        lineas.append(detalle)
    lineas += [
        "",
        "Puedes elegir entre el reembolso total y la reubicación en otro vuelo. Tienes hasta el "
        f"{_fecha_local(decidir_hasta, _ZONA_NEGOCIO.key)} (hora de Colombia).",
        f"Decide en {base}/mis-viajes/compras/{compra_id}/decision",
        "Si no decides a tiempo, te reembolsamos el 100 % de lo pagado a tu monedero.",
    ]
    return "\n".join(lineas)


def _pesos(valor: int) -> str:
    """Formato de dinero del correo: COP con punto de miles (IU-06)."""
    return f"$ {valor:,}".replace(",", ".")


# ---------- Decisión tras una fuerza mayor (HU-33, RF-20, RF-21, RF-48) ----------


def obtener_decision(
    db: Session, usuario_id: int, compra_id: int, *, ahora: datetime | None = None
) -> DecisionCompra:
    """Tiquetes pendientes de decisión con su fuerza mayor y sus alternativas (HU-33).

    Solo lee. Devuelve una lista vacía si la compra ya no tiene tiquetes pendientes dentro del
    plazo (ya se decidió o el plazo venció). Un 404 si la compra no existe, es de otro cliente
    o no está pagada.
    """
    from app.modules.vuelos import service as vuelos_service

    momento = ahora or datetime.now(UTC)
    compra = _compra_del_cliente(db, usuario_id, compra_id, para_actualizar=False)
    if compra.pagada_en is None:
        raise CompraNoEncontrada()

    viaje = _viaje_de(db, compra, {}, ahora=momento)
    ids_de_compra = set(
        db.scalars(
            select(Tiquete.id)
            .join(Tramo, Tiquete.tramo_id == Tramo.id)
            .where(Tramo.transaccion_id == compra.id)
        )
    )
    pendientes = sorted(
        (
            (viajero, tiquete)
            for viajero in viaje.viajeros
            for tiquete in viajero.tiquetes
            if tiquete.id in ids_de_compra
            and tiquete.estado == "pendiente_decision"
            and tiquete.decidir_hasta is not None
            and tiquete.decidir_hasta > momento
        ),
        key=lambda par: par[1].id,
    )
    if not pendientes:
        return DecisionCompra(compra_id=compra.id, codigo=compra.codigo or "", tiquetes=[])

    regresos: dict[int, tuple[TiqueteViaje, VueloViaje]] = {}
    for viajero in viaje.viajeros:
        for tiquete in viajero.tiquetes:
            if tiquete.id not in ids_de_compra or tiquete.estado != "comprado":
                continue
            if viaje.tramos[tiquete.tramo].orden != 1:
                continue
            regresos[viajero.id] = (tiquete, viaje.tramos[tiquete.tramo].vuelo)
            break

    vuelo_ids = {viaje.tramos[tiquete.tramo].vuelo.id for _, tiquete in pendientes}
    fuerzas = vuelos_service.fuerza_mayor_de(db, sorted(vuelo_ids))

    tiquetes: list[TiqueteDecision] = []
    for viajero, tiquete in pendientes:
        vuelo = viaje.tramos[tiquete.tramo].vuelo
        fuerza = fuerzas[vuelo.id]
        regreso = regresos.get(viajero.id)
        alternativas = []
        for detalle in vuelos_service.alternativas_de(db, vuelo.id, tiquete.clase, ahora=momento):
            disponibles = (
                detalle.primera.disponibles
                if tiquete.clase == "primera"
                else detalle.economica.disponibles
            )
            alternativas.append(
                AlternativaReubicacion(
                    vuelo=_vuelo_viaje(detalle),
                    disponibles=disponibles,
                    compatible_con_regreso=(
                        None if regreso is None else detalle.vuelo.llegada < regreso[1].salida
                    ),
                )
            )
        tiquetes.append(
            TiqueteDecision(
                tiquete_id=tiquete.id,
                viajero_id=viajero.id,
                nombres=viajero.nombres,
                apellidos=viajero.apellidos,
                clase=tiquete.clase,
                silla=tiquete.silla,
                numero_silla=tiquete.numero_silla,
                valor_pagado=tiquete.precio,
                vuelo=vuelo,
                fuerza_mayor=FuerzaMayorVuelo(
                    motivo=fuerza.motivo,
                    detalle=fuerza.detalle,
                    cancelado_en=fuerza.cancelado_en,
                ),
                decidir_hasta=tiquete.decidir_hasta,
                regreso=(
                    None
                    if regreso is None
                    else RegresoDecision(
                        tiquete_id=regreso[0].id,
                        vuelo=regreso[1],
                        valor_pagado=regreso[0].precio,
                    )
                ),
                alternativas=alternativas,
            )
        )
    return DecisionCompra(compra_id=compra.id, codigo=compra.codigo or "", tiquetes=tiquetes)


def decidir(
    db: Session,
    usuario_id: int,
    compra_id: int,
    decisiones: Sequence[DecisionTiqueteEntrada],
    *,
    ahora: datetime | None = None,
) -> DecisionAplicada:
    """Reembolsa o reubica cada tiquete pendiente, todo o nada (HU-33, RF-21, RF-42, RNF-17).

    Valida en el orden del contrato: compra (404), tiquetes afectados (422), plazo vencido
    (409), decisión tomada (409), campos obligatorios (422), alternativa inválida (422),
    menores (422), documento duplicado (409) y cupo (409). Los locks se toman en el orden
    global: vuelos por id, compra, tiquetes y monedero. Así una reubicación compite con las
    ventas del vuelo alternativo y la última silla se resuelve con `clase_agotada`, sin perder
    la decisión pendiente del perdedor. No hace commit.
    """
    from app.modules.vuelos import service as vuelos_service

    momento = ahora or datetime.now(UTC)
    compra = _compra_del_cliente(db, usuario_id, compra_id, para_actualizar=False)
    if compra.pagada_en is None:
        raise CompraNoEncontrada()

    # 1) Vuelos, en orden de id: los de la compra y los alternativos pedidos.
    vuelos_a_bloquear = set(_vuelos_de_transaccion(db, compra.id))
    vuelos_a_bloquear.update(
        decision.vuelo_id for decision in decisiones if decision.vuelo_id is not None
    )
    _bloquear_vuelos(db, vuelos_a_bloquear)

    # 2) La fila de la compra y sus tiquetes.
    compra = _compra_del_cliente(db, usuario_id, compra_id, para_actualizar=True)
    if compra.pagada_en is None:
        raise CompraNoEncontrada()
    tiquetes, tramos, viajeros = _tiquetes_para_decidir(db, compra.id)
    por_id = {tiquete.id: tiquete for tiquete in tiquetes}
    regresos = _regresos_comprados(tiquetes, tramos)

    # 3) Tiquetes de esta compra, afectados por la cancelación y sin repetir.
    vistos: set[int] = set()
    for indice, decision in enumerate(decisiones):
        if decision.tiquete_id in vistos:
            raise DatosInvalidos(campos={f"decisiones.{indice}.tiquete_id": _TIQUETE_REPETIDO})
        vistos.add(decision.tiquete_id)
        tiquete = por_id.get(decision.tiquete_id)
        if tiquete is None or tiquete.decidir_hasta is None:
            raise DatosInvalidos(campos={f"decisiones.{indice}.tiquete_id": _TIQUETE_NO_AFECTADO})

    # 4) Plazo vencido, también cuando lo reembolsó la tarea.
    for decision in decisiones:
        tiquete = por_id[decision.tiquete_id]
        if tiquete.estado == "pendiente_decision":
            if tiquete.decidir_hasta is None or tiquete.decidir_hasta <= momento:
                raise PlazoVencido()
        elif (
            tiquete.estado == "reembolsado"
            and tiquete.cancelado_en is not None
            and tiquete.decidir_hasta is not None
            and tiquete.cancelado_en >= tiquete.decidir_hasta
        ):
            raise PlazoVencido()

    # 5) Decisión ya tomada.
    for decision in decisiones:
        if por_id[decision.tiquete_id].estado != "pendiente_decision":
            raise DecisionTomada()

    # 6) Campos obligatorios.
    campos: dict[str, str] = {}
    for indice, decision in enumerate(decisiones):
        tiquete = por_id[decision.tiquete_id]
        tramo = tramos[tiquete.tramo_id]
        regreso = regresos.get(tiquete.viajero_id) if tramo.orden == 1 else None
        if decision.opcion == "reubicacion" and decision.vuelo_id is None:
            campos[f"decisiones.{indice}.vuelo_id"] = _FALTA_VUELO_REUBICACION
        if regreso is not None and decision.conservar_regreso is None:
            campos[f"decisiones.{indice}.conservar_regreso"] = _FALTA_REGRESO
    if campos:
        raise DatosInvalidos(campos=campos)

    # 7) Alternativa válida (estructura, no cupo: el cupo se valida al final).
    detalles: dict[int, Any] = {}
    alternativas: dict[int, Any] = {}
    for indice, decision in enumerate(decisiones):
        if decision.opcion != "reubicacion":
            continue
        tiquete = por_id[decision.tiquete_id]
        tramo = tramos[tiquete.tramo_id]
        cancelado = _detalle_de_vuelo(db, tiquete.vuelo_id, detalles)
        try:
            alternativa = vuelos_service.obtener_vuelo_detalle(db, decision.vuelo_id, ahora=momento)
        except NoEncontrado:
            raise AlternativaInvalida(
                campos={f"decisiones.{indice}.vuelo_id": _ELIGE_ALTERNATIVA}
            ) from None
        if not _es_alternativa(cancelado, alternativa, momento):
            raise AlternativaInvalida(campos={f"decisiones.{indice}.vuelo_id": _ELIGE_ALTERNATIVA})
        regreso = regresos.get(tiquete.viajero_id) if tramo.orden == 1 else None
        if decision.conservar_regreso and regreso is not None:
            salida_regreso = _detalle_de_vuelo(db, regreso.vuelo_id, detalles).vuelo.salida
            if alternativa.vuelo.llegada >= salida_regreso:
                raise AlternativaInvalida(
                    campos={f"decisiones.{indice}.vuelo_id": _LLEGA_DESPUES_DEL_REGRESO}
                )
        alternativas[indice] = alternativa

    # 8) Menores y documento duplicado, por vuelo alternativo.
    _validar_menores_reubicados(db, tiquetes, tramos, viajeros, decisiones, alternativas)
    grupos_documentos: dict[int, list[ViajeroParaValidar]] = {}
    for indice, decision in enumerate(decisiones):
        if decision.opcion != "reubicacion":
            continue
        tiquete = por_id[decision.tiquete_id]
        vuelo_id = alternativas[indice].vuelo.id
        grupos_documentos.setdefault(vuelo_id, []).append(
            _a_viajero_para_validar(viajeros[tiquete.viajero_id])
        )
    for vuelo_id, grupo in grupos_documentos.items():
        validar_documentos_en_vuelo(db, vuelo_id, grupo)

    # 9) Cupo de la clase, con todo el grupo junto.
    grupos_cupo: dict[tuple[int, Clase], int] = {}
    for indice, decision in enumerate(decisiones):
        if decision.opcion != "reubicacion":
            continue
        tiquete = por_id[decision.tiquete_id]
        clave = (alternativas[indice].vuelo.id, tramos[tiquete.tramo_id].clase)
        grupos_cupo[clave] = grupos_cupo.get(clave, 0) + 1
    for (vuelo_id, clase), cantidad in grupos_cupo.items():
        validar_cupo(db, vuelo_id, clase, cantidad)

    # 10) Aplicar: primero las reubicaciones, con una asignación de sillas por vuelo y clase.
    reubicaciones = [
        (
            indice,
            por_id[decision.tiquete_id],
            tramos[por_id[decision.tiquete_id].tramo_id],
            viajeros[por_id[decision.tiquete_id].viajero_id],
            alternativas[indice],
        )
        for indice, decision in enumerate(decisiones)
        if decision.opcion == "reubicacion"
    ]
    for _, tiquete, _, _, _ in reubicaciones:
        tiquete.estado = "reubicado"
        tiquete.cancelado_en = momento

    grupos_sillas: dict[tuple[int, Clase], list[tuple[int, Tiquete, Tramo, Viajero, Any]]] = {}
    for indice, tiquete, tramo, viajero, alternativa in reubicaciones:
        clave = (alternativa.vuelo.id, tramo.clase)
        grupos_sillas.setdefault(clave, []).append((indice, tiquete, tramo, viajero, alternativa))

    sillas_nuevas: dict[int, int] = {}
    for (vuelo_id, clase), grupo in grupos_sillas.items():
        detalle = _detalle_de_vuelo(db, vuelo_id, detalles)
        ocupadas = set(
            db.scalars(
                select(Tiquete.numero_silla).where(
                    Tiquete.vuelo_id == vuelo_id,
                    Tiquete.estado.in_(ESTADOS_TIQUETE_ACTIVOS),
                )
            )
        )
        numeros = asignar_sillas(
            detalle.vuelo.tipo, clase, ocupadas, len(grupo), random.SystemRandom()
        )
        for (indice, tiquete, tramo_origen, viajero, _), numero in zip(grupo, numeros, strict=True):
            tramo_destino = db.scalar(
                select(Tramo).where(
                    Tramo.transaccion_id == compra.id,
                    Tramo.vuelo_id == vuelo_id,
                    Tramo.clase == clase,
                    Tramo.orden == tramo_origen.orden,
                )
            )
            if tramo_destino is None:
                tramo_destino = Tramo(
                    transaccion_id=compra.id,
                    vuelo_id=vuelo_id,
                    clase=clase,
                    precio=tramo_origen.precio,
                    orden=tramo_origen.orden,
                )
                db.add(tramo_destino)
                db.flush()
            db.add(
                Tiquete(
                    tramo_id=tramo_destino.id,
                    viajero_id=viajero.id,
                    vuelo_id=vuelo_id,
                    numero_silla=numero,
                    estado="comprado",
                    tipo_documento=viajero.tipo_documento,
                    numero_documento=viajero.numero_documento,
                    tiquete_original_id=tiquete.id,
                )
            )
            sillas_nuevas[indice] = numero
    db.flush()

    # 11) Reembolsos: la opción de reembolso y los regresos que no se conservan.
    reembolsos: set[int] = set()
    for decision in decisiones:
        tiquete = por_id[decision.tiquete_id]
        tramo = tramos[tiquete.tramo_id]
        if decision.opcion == "reembolso":
            reembolsos.add(tiquete.id)
        regreso = regresos.get(tiquete.viajero_id) if tramo.orden == 1 else None
        if regreso is not None and decision.conservar_regreso is False:
            reembolsos.add(regreso.id)
    if reembolsos:
        _reembolsar_tiquetes(db, sorted(reembolsos), ahora=momento)
    reembolsado = sum(tramos[por_id[tiquete_id].tramo_id].precio for tiquete_id in reembolsos)

    _recalcular_estado_de_compra(db, compra, momento)
    db.flush()
    _avisar_decision(
        db,
        compra,
        momento,
        decisiones=decisiones,
        por_id=por_id,
        tramos=tramos,
        viajeros=viajeros,
        regresos=regresos,
        alternativas=alternativas,
        sillas_nuevas=sillas_nuevas,
        detalles=detalles,
    )
    return DecisionAplicada(compra=compra, reembolsado=reembolsado)


def _tiquetes_para_decidir(
    db: Session, compra_id: int
) -> tuple[list[Tiquete], dict[int, Tramo], dict[int, Viajero]]:
    """Bloquea los tiquetes de la compra en orden de id y devuelve sus tramos y viajeros."""
    ids = list(
        db.scalars(
            select(Tiquete.id)
            .join(Tramo, Tiquete.tramo_id == Tramo.id)
            .where(Tramo.transaccion_id == compra_id)
            .order_by(Tiquete.id)
        )
    )
    if ids:
        db.scalars(
            select(Tiquete).where(Tiquete.id.in_(ids)).order_by(Tiquete.id).with_for_update()
        ).all()
    filas = list(
        db.execute(
            select(Tiquete, Tramo, Viajero)
            .join(Tramo, Tiquete.tramo_id == Tramo.id)
            .join(Viajero, Tiquete.viajero_id == Viajero.id)
            .where(Tramo.transaccion_id == compra_id)
            .order_by(Tiquete.id)
        )
    )
    tiquetes = [fila[0] for fila in filas]
    tramos = {fila[0].tramo_id: fila[1] for fila in filas}
    viajeros = {fila[0].viajero_id: fila[2] for fila in filas}
    return tiquetes, tramos, viajeros


def _regresos_comprados(
    tiquetes: Sequence[Tiquete], tramos: dict[int, Tramo]
) -> dict[int, Tiquete]:
    """Tiquete de regreso `comprado` de cada viajero que todavía tiene uno (SUP-14)."""
    regresos: dict[int, Tiquete] = {}
    for tiquete in tiquetes:
        tramo = tramos.get(tiquete.tramo_id)
        if tramo is not None and tramo.orden == 2 and tiquete.estado == "comprado":
            regresos[tiquete.viajero_id] = tiquete
    return regresos


def _es_alternativa(cancelado: Any, alternativa: Any, momento: datetime) -> bool:
    """SUP-03: misma ruta, salida posterior, programado y todavía a la venta."""
    from app.modules.vuelos import service as vuelos_service

    return (
        alternativa.vuelo.id != cancelado.vuelo.id
        and alternativa.origen.codigo == cancelado.origen.codigo
        and alternativa.destino.codigo == cancelado.destino.codigo
        and alternativa.vuelo.estado == "programado"
        and alternativa.vuelo.salida > cancelado.vuelo.salida
        and momento
        < vuelos_service.limite_de_venta(alternativa.vuelo.tipo, alternativa.vuelo.salida)
    )


def _validar_menores_reubicados(
    db: Session,
    tiquetes: Sequence[Tiquete],
    tramos: dict[int, Tramo],
    viajeros: dict[int, Viajero],
    decisiones: Sequence[DecisionTiqueteEntrada],
    alternativas: dict[int, Any],
) -> None:
    """RF-35 por vuelo alternativo: los menores del grupo necesitan un adulto.

    Cuenta también a los viajeros de la misma compra que ya tienen un tiquete activo en ese
    vuelo (por ejemplo, una reubicación anterior del mismo trayecto).
    """
    reubicados: dict[int, list[ViajeroParaValidar]] = {}
    for indice, decision in enumerate(decisiones):
        if decision.opcion != "reubicacion":
            continue
        tiquete = next(t for t in tiquetes if t.id == decision.tiquete_id)
        vuelo_id = alternativas[indice].vuelo.id
        viajero = viajeros[tiquete.viajero_id]
        reubicados.setdefault(vuelo_id, []).append(_a_viajero_para_validar(viajero))

    for vuelo_id, grupo in reubicados.items():
        for tiquete in tiquetes:
            if tiquete.vuelo_id != vuelo_id or tiquete.estado not in ESTADOS_TIQUETE_ACTIVOS:
                continue
            viajero = viajeros[tiquete.viajero_id]
            clave = (viajero.tipo_documento, viajero.numero_documento)
            if all((v.tipo_documento, v.numero_documento) != clave for v in grupo):
                grupo.append(_a_viajero_para_validar(viajero))
        validar_menores(db, vuelo_id, grupo)


def _avisar_decision(
    db: Session,
    compra: Transaccion,
    momento: datetime,
    *,
    decisiones: Sequence[DecisionTiqueteEntrada],
    por_id: dict[int, Tiquete],
    tramos: dict[int, Tramo],
    viajeros: dict[int, Viajero],
    regresos: dict[int, Tiquete],
    alternativas: dict[int, Any],
    sillas_nuevas: dict[int, int],
    detalles: dict[int, Any],
) -> None:
    """Encola a cada viajero afectado el detalle de su reembolso o reubicación (RF-21)."""
    from app.modules.vuelos import service as vuelos_service

    codigo = compra.codigo or ""
    destinos: dict[str, dict[str, Any]] = {}

    def agregar(viajero: Viajero, linea: str) -> None:
        entrada = destinos.setdefault(viajero.email, {"nombres": set(), "lineas": []})
        entrada["nombres"].add(viajero.nombres)
        if linea not in entrada["lineas"]:
            entrada["lineas"].append(linea)

    for indice, decision in enumerate(decisiones):
        tiquete = por_id[decision.tiquete_id]
        tramo = tramos[tiquete.tramo_id]
        viajero = viajeros[tiquete.viajero_id]
        detalle_cancelado = _detalle_de_vuelo(db, tiquete.vuelo_id, detalles)
        ruta_cancelada = f"{detalle_cancelado.origen.nombre} → {detalle_cancelado.destino.nombre}"
        salida_cancelada = _fecha_local(
            detalle_cancelado.vuelo.salida, detalle_cancelado.origen.zona_horaria
        )
        if decision.opcion == "reembolso":
            agregar(
                viajero,
                f"Reembolsamos {_pesos(tramo.precio)} a tu monedero por el vuelo "
                f"{detalle_cancelado.vuelo.codigo} de {ruta_cancelada} del {salida_cancelada}.",
            )
        else:
            alternativa = alternativas[indice]
            numero = sillas_nuevas[indice]
            silla = vuelos_service.nombre_de_silla(alternativa.vuelo.tipo, tramo.clase, numero)
            ruta_nueva = f"{alternativa.origen.nombre} → {alternativa.destino.nombre}"
            salida_nueva = _fecha_local(alternativa.vuelo.salida, alternativa.origen.zona_horaria)
            agregar(
                viajero,
                f"Te reubicamos en el vuelo {alternativa.vuelo.codigo} de {ruta_nueva} "
                f"del {salida_nueva}, silla {silla}, sin costo adicional.",
            )
        regreso = regresos.get(tiquete.viajero_id) if tramo.orden == 1 else None
        if regreso is not None:
            detalle_regreso = _detalle_de_vuelo(db, regreso.vuelo_id, detalles)
            if decision.conservar_regreso is False:
                agregar(
                    viajero,
                    f"También reembolsamos tu regreso {detalle_regreso.vuelo.codigo} por "
                    f"{_pesos(tramos[regreso.tramo_id].precio)}.",
                )
            else:
                agregar(
                    viajero,
                    f"Conservas tu regreso {detalle_regreso.vuelo.codigo}.",
                )

    for correo, contenido in destinos.items():
        nombres = ", ".join(sorted(contenido["nombres"]))
        lineas = "\n".join(f"- {linea}" for linea in contenido["lineas"])
        encolar_correo(
            db,
            correo,
            f"Así quedó tu compra {codigo}",
            f"Hola {nombres}, esta es la decisión que tomaste sobre tu compra {codigo}:\n\n"
            f"{lineas}\n\nGracias por volar con AVIANCO.",
        )


def crear_reserva(
    db: Session, usuario_id: int, datos: ViajeEntrada, *, ahora: datetime | None = None
) -> Transaccion:
    """Crea una reserva sin cobrar: asigna sillas, congela el precio y fija el vencimiento.

    Aplica las reglas del contrato en su orden (HU-24): correo verificado, vuelo vendible,
    regreso válido, datos y clases, documento duplicado, menores, límite de 5 y cupo. Las
    asignaciones de un mismo vuelo se serializan con un lock de asesoría y los índices únicos
    parciales de `tiquetes` resuelven la carrera por las últimas sillas (RF-42). No hace
    commit: el endpoint o el test confirman la transacción.
    """
    return _crear_viaje(db, usuario_id, datos, tipo="reserva", ahora=ahora)


def crear_compra(
    db: Session, usuario_id: int, datos: ViajeEntrada, *, ahora: datetime | None = None
) -> Transaccion:
    """Inicia una compra: asigna las sillas, congela el precio y las bloquea 15 minutos.

    Usa las mismas reglas de HU-24 que la reserva (RF-31 a RF-35, RF-41 y RF-42), pero deja
    la compra `pendiente`, sus tiquetes `bloqueado` y `bloqueo_hasta` con el fin de la ventana
    de pago (SUP-15). No cobra ni hace commit.
    """
    return _crear_viaje(db, usuario_id, datos, tipo="compra", ahora=ahora)


def _crear_viaje(
    db: Session,
    usuario_id: int,
    datos: ViajeEntrada,
    *,
    tipo: Literal["compra", "reserva"],
    ahora: datetime | None,
) -> Transaccion:
    """Reglas comunes de reservar y comprar, en el orden del contrato (HU-24 a HU-26)."""
    from app.modules.vuelos import service as vuelos_service

    momento = ahora or datetime.now(UTC)
    _exigir_correo_verificado(db, usuario_id)
    detalles = _bloquear_y_validar_tramos(db, datos, momento)
    _validar_regreso(detalles)
    _validar_clases(datos)
    viajeros = [_a_viajero_para_validar(viajero) for viajero in datos.viajeros]
    validar_viajeros(viajeros, hoy=momento.astimezone(_ZONA_NEGOCIO).date())

    # El contrato fija el orden: primero todos los documentos, luego los menores, el límite y
    # el cupo, aunque haya dos tramos (HU-24, HU-26).
    for detalle in detalles:
        validar_documentos_en_vuelo(db, detalle.vuelo.id, viajeros)
    for detalle in detalles:
        validar_menores(db, detalle.vuelo.id, viajeros)
    for detalle in detalles:
        validar_limite_de_tiquetes(db, usuario_id, detalle.vuelo.id, len(viajeros))
    for indice, detalle in enumerate(detalles):
        for clase in ("primera", "economica"):
            cantidad = sum(1 for viajero in datos.viajeros if viajero.clases[indice] == clase)
            validar_cupo(db, detalle.vuelo.id, clase, cantidad)

    limite_de_venta = min(
        vuelos_service.limite_de_venta(detalle.vuelo.tipo, detalle.vuelo.salida)
        for detalle in detalles
    )
    if tipo == "reserva":
        vence_en: datetime | None = min(momento + get_settings().vigencia_reserva, limite_de_venta)
        bloqueo_hasta = None
        estado = "vigente"
        estado_tiquete: EstadoTiquete = "reservado"
    else:
        vence_en = None
        bloqueo_hasta = min(momento + get_settings().bloqueo_compra, limite_de_venta)
        estado = "pendiente"
        estado_tiquete = "bloqueado"

    return _insertar_transaccion(
        db,
        usuario_id,
        datos,
        detalles,
        momento,
        tipo=tipo,
        estado=estado,
        vence_en=vence_en,
        bloqueo_hasta=bloqueo_hasta,
        estado_tiquete=estado_tiquete,
    )


def viaje_de(db: Session, transaccion: Transaccion, *, ahora: datetime | None = None) -> Viaje:
    """Forma pública de una reserva o compra (HU-24 a HU-27, HU-36).

    La usan los endpoints de reservar, comprar, pagar y el histórico para responder siempre la
    misma forma. `ahora` decide las acciones y el estado efectivo (`realizada`).
    """
    return _viaje_de(db, transaccion, {}, ahora=ahora)


def _viaje_de(
    db: Session,
    transaccion: Transaccion,
    detalles_por_vuelo: dict[int, Any],
    *,
    ahora: datetime | None = None,
    estado_efectivo: EstadoViaje | None = None,
) -> Viaje:
    """Arma el `Viaje`; `detalles_por_vuelo` es un caché del detalle de cada vuelo.

    Una reserva pagada en parte (HU-27) tiene sus tiquetes repartidos: los que siguen
    reservados viven en sus propios tramos y los pagados, en los de su compra, pero todos
    apuntan a los viajeros de la reserva. Por eso se buscan por tramo propio o por viajero
    propio, y la compra de una reserva muestra los viajeros ajenos cuyos tiquetes tiene.

    Una reubicación (HU-33) deja el tiquete original en `reubicado` y crea un tiquete nuevo en
    otro tramo, con `tiquete_original_id`. El vuelo alternativo va **al final** de `tramos` y
    hereda el `orden` del tramo que reemplaza (HU-36); el `tramo` de cada tiquete es el índice
    de su vuelo, no la posición del tramo que lo contiene.
    """
    from app.modules.checkin import service as checkin_service
    from app.modules.vuelos import service as vuelos_service

    if transaccion.creado_en is None:
        db.refresh(transaccion)

    momento = ahora or datetime.now(UTC)

    def detalle_de(vuelo_id: int) -> Any:
        return _detalle_de_vuelo(db, vuelo_id, detalles_por_vuelo)

    tramos = list(
        db.scalars(
            select(Tramo)
            .where(Tramo.transaccion_id == transaccion.id)
            .order_by(Tramo.orden, Tramo.clase)
        )
    )
    propios = list(
        db.scalars(
            select(Viajero).where(Viajero.transaccion_id == transaccion.id).order_by(Viajero.id)
        )
    )
    tramos_por_id = {tramo.id: tramo for tramo in tramos}
    ids_propios_t = set(tramos_por_id)
    condiciones = []
    if tramos_por_id:
        condiciones.append(Tiquete.tramo_id.in_(list(tramos_por_id)))
    if propios:
        condiciones.append(Tiquete.viajero_id.in_([viajero.id for viajero in propios]))
    tiquetes = (
        list(db.scalars(select(Tiquete).where(or_(*condiciones)).order_by(Tiquete.id)))
        if condiciones
        else []
    )

    # Tramos y viajeros ajenos de esos tiquetes: dan la clase, el precio y los datos personales.
    faltan_tramos = {tiquete.tramo_id for tiquete in tiquetes} - set(tramos_por_id)
    if faltan_tramos:
        for tramo in db.scalars(select(Tramo).where(Tramo.id.in_(faltan_tramos))):
            tramos_por_id[tramo.id] = tramo
    ids_propios = {viajero.id for viajero in propios}
    faltan_viajeros = {tiquete.viajero_id for tiquete in tiquetes} - ids_propios
    viajeros = list(propios)
    if faltan_viajeros:
        viajeros += db.scalars(select(Viajero).where(Viajero.id.in_(faltan_viajeros)))
    viajeros.sort(key=lambda viajero: viajero.id)

    # Un tramo de la respuesta por vuelo, aunque haya dos clases en el mismo. Los alternativos
    # de una reubicación van al final y el `orden` del reemplazado es el que cuenta (HU-36).
    alternativos = {
        tiquete.tramo_id for tiquete in tiquetes if tiquete.tiquete_original_id is not None
    }
    tramos_ordenados = sorted(
        tramos_por_id.values(),
        key=lambda tramo: (
            tramo.id in alternativos,
            tramo.orden,
            tramo.clase,
            tramo.id,
        ),
    )
    por_vuelo: dict[int, Tramo] = {}
    for tramo in tramos_ordenados:
        por_vuelo.setdefault(tramo.vuelo_id, tramo)
    tramos_respuesta = list(por_vuelo.values())
    indice_de_vuelo = {tramo.vuelo_id: indice for indice, tramo in enumerate(tramos_respuesta)}
    orden_de_vuelo = {tramo.vuelo_id: tramo.orden - 1 for tramo in tramos_respuesta}
    reemplaza_de_vuelo: dict[int, int] = {}
    tiquetes_por_id = {tiquete.id: tiquete for tiquete in tiquetes}
    for tiquete in tiquetes:
        if tiquete.tiquete_original_id is None:
            continue
        original = tiquetes_por_id.get(tiquete.tiquete_original_id)
        tramo_alternativo = tramos_por_id.get(tiquete.tramo_id)
        if original is None or tramo_alternativo is None:
            continue
        tramo_original = tramos_por_id.get(original.tramo_id)
        if tramo_original is None:
            continue
        indice = indice_de_vuelo.get(tramo_original.vuelo_id)
        if indice is None:
            continue
        reemplaza_de_vuelo[tramo_alternativo.vuelo_id] = indice
        orden_de_vuelo[tramo_alternativo.vuelo_id] = orden_de_vuelo[tramo_original.vuelo_id]

    detalles = {vuelo_id: detalle_de(vuelo_id) for vuelo_id in indice_de_vuelo}
    con_checkin = checkin_service.tiquetes_con_checkin(db, [tiquete.id for tiquete in tiquetes])

    tiquetes_por_viajero: dict[int, list[TiqueteViaje]] = {viajero.id: [] for viajero in viajeros}
    for tiquete in tiquetes:
        tramo = tramos_por_id[tiquete.tramo_id]
        detalle = detalles[tiquete.vuelo_id]
        tiquetes_por_viajero[tiquete.viajero_id].append(
            TiqueteViaje(
                id=tiquete.id,
                tramo=indice_de_vuelo[tiquete.vuelo_id],
                clase=tramo.clase,
                silla=vuelos_service.nombre_de_silla(
                    detalle.vuelo.tipo, tramo.clase, tiquete.numero_silla
                ),
                numero_silla=tiquete.numero_silla,
                precio=tramo.precio,
                estado=tiquete.estado,
                decidir_hasta=tiquete.decidir_hasta,
                cancelado_en=tiquete.cancelado_en,
                valor_reembolsado=tiquete.valor_reembolsado,
                tiquete_original_id=tiquete.tiquete_original_id,
                checkin=tiquete.id in con_checkin,
            )
        )
    for lista in tiquetes_por_viajero.values():
        lista.sort(key=lambda tiquete: tiquete.tramo)

    # B1: el valor de un tiquete reubicado pasa al tiquete nuevo y no se cuenta dos veces.
    total = sum(
        tramos_por_id[tiquete.tramo_id].precio
        for tiquete in tiquetes
        if tiquete.estado != "reubicado"
    )
    total_reembolsado = sum(
        tiquete.valor_reembolsado or 0 for tiquete in tiquetes if tiquete.tramo_id in ids_propios_t
    )
    total_pendiente = sum(
        tramos_por_id[tiquete.tramo_id].precio
        for tiquete in tiquetes
        if tiquete.estado in ("bloqueado", "reservado")
    )

    # HU-24: una reserva vence en `vence_en`; una compra, al final de su bloqueo, salvo que ya
    # esté pagada. El contrato llama `vence_en` a las dos fechas.
    if transaccion.tipo == "reserva":
        vence_en = transaccion.vence_en
    elif transaccion.pagada_en is not None:
        vence_en = None
    else:
        vence_en = transaccion.bloqueo_hasta

    # HU-27: la reserva pagada (toda o en parte) apunta a su compra y la compra, a su reserva.
    compra_id = (
        db.scalar(select(Transaccion.id).where(Transaccion.reserva_id == transaccion.id))
        if transaccion.tipo == "reserva"
        else None
    )

    if estado_efectivo is None:
        estado_efectivo = _estado_efectivo_de_compra(
            db,
            transaccion,
            [(tiquete.estado, tiquete.vuelo_id) for tiquete in tiquetes],
            momento,
            detalles_por_vuelo,
        )
    acciones = _acciones_de(
        db,
        transaccion,
        [tiquete for tiquete in tiquetes if tiquete.tramo_id in ids_propios_t],
        total_pendiente=total_pendiente,
        vence_en=vence_en,
        con_checkin=con_checkin,
        ahora=momento,
        detalles=detalles_por_vuelo,
    )

    return Viaje(
        id=transaccion.id,
        tipo=transaccion.tipo,
        codigo=transaccion.codigo or "",
        estado=estado_efectivo,
        reserva_id=transaccion.reserva_id,
        compra_id=compra_id,
        creada_en=transaccion.creado_en,
        vence_en=vence_en,
        pagada_en=transaccion.pagada_en,
        cancelada_en=transaccion.cancelada_en,
        total=total,
        total_pendiente=total_pendiente,
        total_reembolsado=total_reembolsado,
        acciones=acciones,
        tramos=[
            TramoViaje(
                vuelo=_vuelo_viaje(detalles[tramo.vuelo_id]),
                orden=orden_de_vuelo[tramo.vuelo_id],
                reemplaza_tramo=reemplaza_de_vuelo.get(tramo.vuelo_id),
            )
            for tramo in tramos_respuesta
        ],
        viajeros=[
            ViajeroViaje(
                id=viajero.id,
                tipo_documento=viajero.tipo_documento,
                numero_documento=viajero.numero_documento,
                nombres=viajero.nombres,
                apellidos=viajero.apellidos,
                fecha_nacimiento=viajero.fecha_nacimiento,
                genero=viajero.genero,
                telefono=viajero.telefono,
                email=viajero.email,
                contacto_nombre=viajero.contacto_nombre,
                contacto_telefono=viajero.contacto_telefono,
                tiquetes=tiquetes_por_viajero[viajero.id],
            )
            for viajero in viajeros
        ],
    )


def _estado_efectivo_de_compra(
    db: Session,
    transaccion: Transaccion,
    tiquetes: Sequence[tuple[EstadoTiquete, int]],
    ahora: datetime,
    detalles: dict[int, Any],
) -> EstadoViaje:
    """Estado de una compra pagada con `realizada` calculada al leer (HU-36, RF-21).

    Una compra guardada como `activa` o `reubicada` sigue vigente mientras tenga tiquetes
    `pendiente_decision` o `comprado` cuyo vuelo no ha llegado. Cuando ya no queda ninguno y
    todos los `comprado` son de vuelos que llegaron, el estado efectivo es `realizada`; no se
    guarda, para no sumar una tarea programada más (contrato de la iteración 3).
    """
    if (
        transaccion.tipo != "compra"
        or transaccion.pagada_en is None
        or transaccion.estado not in ("activa", "reubicada")
    ):
        return transaccion.estado

    hay_vigente = False
    llego_alguna = False
    for estado, vuelo_id in tiquetes:
        if estado == "pendiente_decision":
            hay_vigente = True
        elif estado == "comprado":
            vuelo = _detalle_de_vuelo(db, vuelo_id, detalles).vuelo
            if vuelo.estado == "realizado" or vuelo.llegada <= ahora:
                llego_alguna = True
            else:
                hay_vigente = True

    if hay_vigente:
        return "reubicada" if any(estado == "reubicado" for estado, _ in tiquetes) else "activa"
    if llego_alguna:
        return "realizada"
    return transaccion.estado


def _acciones_de(
    db: Session,
    transaccion: Transaccion,
    tiquetes: Sequence[Tiquete],
    *,
    total_pendiente: int,
    vence_en: datetime | None,
    con_checkin: set[int],
    ahora: datetime,
    detalles: dict[int, Any],
) -> AccionesViaje:
    """Acciones disponibles del viaje con la hora de la consulta (HU-36, HU-27, HU-33 a HU-39).

    Las reglas no se repiten en la interfaz: pagar y cancelar una reserva vigente; cancelar una
    compra antes del límite de venta y sin check-in; decidir mientras el plazo de 48 horas siga
    abierto; hacer check-in dentro de su ventana y cambiar de silla antes de que cierre. Fuera de
    la ventana, la apertura más próxima o, si ninguna está por abrir, el cierre más reciente
    (HU-38).
    """
    from app.modules.checkin import service as checkin_service
    from app.modules.vuelos import service as vuelos_service

    if transaccion.tipo == "reserva":
        vigente = transaccion.estado == "vigente"
        return AccionesViaje(
            pagar=vigente and total_pendiente > 0,
            cancelar=vigente,
            cancelar_hasta=vence_en if vigente else None,
        )

    limites_de_cancelacion: list[datetime] = []
    plazos_de_decision: list[datetime] = []
    aperturas_de_checkin: list[datetime] = []
    cierres_de_checkin: list[datetime] = []
    puede_checkin = False
    puede_cambiar_silla = False
    for tiquete in tiquetes:
        if tiquete.estado == "pendiente_decision":
            if tiquete.decidir_hasta is not None:
                plazos_de_decision.append(tiquete.decidir_hasta)
            continue
        if tiquete.estado != "comprado":
            continue

        vuelo = _detalle_de_vuelo(db, tiquete.vuelo_id, detalles).vuelo
        hecho = tiquete.id in con_checkin
        limite = vuelos_service.limite_de_venta(vuelo.tipo, vuelo.salida)
        if not hecho and ahora < limite:
            limites_de_cancelacion.append(limite)

        ventana = checkin_service.ventana_de_checkin(vuelo.salida)
        if not hecho:
            if ventana.abierta_en(ahora):
                puede_checkin = True
            elif ahora < ventana.apertura:
                aperturas_de_checkin.append(ventana.apertura)
            elif vuelo.estado == "programado" and ahora < vuelo.llegada:
                # HU-38: cerró sin check-in y el vuelo no ha llegado: S19 muestra hasta cuándo pudo.
                cierres_de_checkin.append(ventana.cierre)
            if ahora < ventana.cierre and not checkin_service.cambio_de_silla_usado(db, tiquete.id):
                puede_cambiar_silla = True

    decide = any(plazo > ahora for plazo in plazos_de_decision)
    return AccionesViaje(
        pagar=False,
        cancelar=bool(limites_de_cancelacion),
        cancelar_hasta=min(limites_de_cancelacion) if limites_de_cancelacion else None,
        decidir=decide,
        decidir_hasta=(
            min(plazo for plazo in plazos_de_decision if plazo > ahora) if decide else None
        ),
        checkin=puede_checkin,
        checkin_abre_en=(
            None if puede_checkin else min(aperturas_de_checkin) if aperturas_de_checkin else None
        ),
        checkin_cierra_en=(
            max(cierres_de_checkin)
            if cierres_de_checkin and not puede_checkin and not aperturas_de_checkin
            else None
        ),
        cambiar_silla=puede_cambiar_silla,
    )


def _tiquetes_por_transaccion(
    db: Session, transacciones: Sequence[int]
) -> dict[int, list[tuple[EstadoTiquete, int]]]:
    """Estados y vuelos de los tiquetes de cada transacción, en una sola consulta (HU-36)."""
    resultado: dict[int, list[tuple[EstadoTiquete, int]]] = {
        transaccion_id: [] for transaccion_id in transacciones
    }
    if not transacciones:
        return resultado
    filas = db.execute(
        select(Tramo.transaccion_id, Tiquete.estado, Tiquete.vuelo_id)
        .join(Tiquete, Tiquete.tramo_id == Tramo.id)
        .where(Tramo.transaccion_id.in_(transacciones))
    )
    for transaccion_id, estado, vuelo_id in filas:
        resultado[transaccion_id].append((estado, vuelo_id))
    return resultado


def vencer_reservas(db: Session, ahora: datetime) -> int:
    """Vence las reservas cuyo plazo pasó (RF-37, RNF-18).

    Las deja `vencida`, pasa sus tiquetes a `vencido` (liberan las sillas) y encola el correo
    al cliente. Procesa todo lo vencido hasta `ahora`, es idempotente y no hace commit: la
    ejecuta el planificador cada minuto. En una reserva pagada en parte solo vencen los
    tiquetes que siguen reservados: los pagados ya viven en su compra (HU-27).
    """
    return _vencer_reservas(db, ahora)


def _vencer_reservas(db: Session, ahora: datetime, *, cliente_id: int | None = None) -> int:
    """`vencer_reservas`, opcionalmente solo las de un cliente (estado efectivo de Mis viajes)."""
    consulta = select(Transaccion).where(
        Transaccion.tipo == "reserva",
        Transaccion.estado == "vigente",
        Transaccion.vence_en <= ahora,
    )
    if cliente_id is not None:
        consulta = consulta.where(Transaccion.cliente_id == cliente_id)
    reservas = list(db.scalars(consulta.order_by(Transaccion.id).with_for_update(skip_locked=True)))
    for reserva in reservas:
        reserva.estado = "vencida"
        _cambiar_estado_de_tiquetes(db, reserva.id, "vencido")
        _encolar_aviso(
            db,
            reserva,
            f"Tu reserva {reserva.codigo} venció",
            f"Tu reserva {reserva.codigo} venció y las sillas quedaron libres. "
            "Si todavía quieres viajar, vuelve a reservar.",
        )
    db.flush()
    return len(reservas)


# ---------- Pago de una reserva (HU-27, RF-38, RF-39) ----------


def pagar_reserva(
    db: Session,
    usuario_id: int,
    reserva_id: int,
    viajero_ids: Sequence[int] | None = None,
    *,
    ahora: datetime | None = None,
) -> tuple[Transaccion, Transaccion]:
    """Paga la reserva completa o algunos viajeros al precio congelado (HU-27, RF-38, RF-39).

    Devuelve `(reserva, compra)`. La primera vez crea la compra con el mismo código; los pagos
    siguientes le agregan tiquetes. Los tiquetes pagados pasan a los tramos de la compra con su
    silla; los demás siguen reservados con el mismo vencimiento. Débito, tiquetes, correos y
    promociones agotadas van en una sola transacción (RNF-17). No hace commit.

    Valida en el orden del contrato: reserva del cliente (404), correo verificado (403), reserva
    vigente (409), viajeros que siguen sin pagar (422), menores con un adulto en la compra (422)
    y saldo (409). Hasta el débito no se escribe nada. Como al confirmar una compra, toma el
    lock de ventas de sus vuelos antes que la fila de la reserva (HU-16).
    """
    from app.modules.monedero import service as monedero_service
    from app.modules.vuelos import service as vuelos_service

    momento = ahora or datetime.now(UTC)
    # Orden global de locks (`_CLAVE_LOCK_VUELOS`): los vuelos antes que la fila de la reserva.
    vuelo_ids = _vuelos_de_transaccion(db, reserva_id)
    _bloquear_vuelos(db, vuelo_ids)
    reserva = _reserva_del_cliente(db, usuario_id, reserva_id)
    _exigir_correo_verificado(db, usuario_id)

    # Estado efectivo: una reserva con el plazo pasado ya venció aunque el planificador no corra.
    if reserva.estado != "vigente" or reserva.vence_en is None or reserva.vence_en <= momento:
        raise ReservaNoVigente()
    _exigir_vuelos_programados(db, vuelo_ids, momento)

    tramos = {
        tramo.id: tramo
        for tramo in db.scalars(select(Tramo).where(Tramo.transaccion_id == reserva.id))
    }
    pendientes: dict[int, list[Tiquete]] = {}
    for tiquete in db.scalars(
        select(Tiquete)
        .where(Tiquete.tramo_id.in_(list(tramos)), Tiquete.estado == "reservado")
        .order_by(Tiquete.id)
    ):
        pendientes.setdefault(tiquete.viajero_id, []).append(tiquete)
    if not pendientes:
        raise ReservaNoVigente()

    elegidos = sorted(pendientes) if viajero_ids is None else list(viajero_ids)
    if (
        not elegidos
        or len(set(elegidos)) != len(elegidos)
        or any(viajero_id not in pendientes for viajero_id in elegidos)
    ):
        raise DatosInvalidos(campos={"viajero_ids": _VIAJEROS_NO_PAGABLES})

    _validar_menores_del_pago(db, reserva, elegidos)

    tiquetes = [tiquete for viajero_id in elegidos for tiquete in pendientes[viajero_id]]
    total = sum(tramos[tiquete.tramo_id].precio for tiquete in tiquetes)
    monedero_service.debitar(db, usuario_id, total, referencia=reserva.codigo or "")

    compra = _compra_de_reserva(db, reserva)
    compra.pagada_en = momento
    db.flush()
    _mover_a_la_compra(db, compra, tramos, tiquetes)
    # La compra pudo quedar `cancelada` si se cancelaron los tiquetes ya pagados (HU-34).
    _recalcular_estado_de_compra(db, compra, momento)
    if len(elegidos) == len(pendientes):
        reserva.estado = "pagada"
    db.flush()

    _enviar_correos_de_compra(db, compra, momento, viajero_ids=set(elegidos))
    for vuelo_id in _vuelos_de_transaccion(db, compra.id):
        vuelos_service.marcar_promociones_agotadas(db, vuelo_id, ahora=momento)
    db.flush()
    return reserva, compra


def _reserva_del_cliente(db: Session, usuario_id: int, reserva_id: int) -> Transaccion:
    """Reserva del cliente con lock; 404 si no existe, es de otro o es una compra."""
    reserva = db.scalar(
        select(Transaccion)
        .where(
            Transaccion.id == reserva_id,
            Transaccion.cliente_id == usuario_id,
            Transaccion.tipo == "reserva",
        )
        .with_for_update()
    )
    if reserva is None:
        raise ReservaNoEncontrada()
    return reserva


def _validar_menores_del_pago(db: Session, reserva: Transaccion, elegidos: Sequence[int]) -> None:
    """RF-35: un menor que se paga necesita un adulto en la compra de la reserva.

    El adulto puede estar ya pagado o pagarse en esta misma operación; se revisa en cada vuelo
    de la reserva, porque la edad se mide el día de la salida.
    """
    grupo = db.scalars(
        select(Viajero)
        .where(
            Viajero.transaccion_id == reserva.id,
            or_(
                Viajero.id.in_(list(elegidos)),
                exists().where(Tiquete.viajero_id == Viajero.id, Tiquete.estado == "comprado"),
            ),
        )
        .order_by(Viajero.id)
    ).all()
    viajeros = [_a_viajero_para_validar(viajero) for viajero in grupo]
    for vuelo_id in _vuelos_de_transaccion(db, reserva.id):
        try:
            validar_menores(db, vuelo_id, viajeros)
        except MenorSinAdulto:
            raise MenorSinAdulto(campos={"viajero_ids": _MENOR_SOLO_EN_COMPRA}) from None


def _compra_de_reserva(db: Session, reserva: Transaccion) -> Transaccion:
    """La compra de la reserva; la primera vez se crea con el mismo código (HU-27)."""
    compra = db.scalar(
        select(Transaccion).where(Transaccion.reserva_id == reserva.id).with_for_update()
    )
    if compra is None:
        compra = Transaccion(
            cliente_id=reserva.cliente_id,
            tipo="compra",
            estado="activa",
            codigo=reserva.codigo,
            reserva_id=reserva.id,
        )
        db.add(compra)
        db.flush()
    return compra


def _mover_a_la_compra(
    db: Session, compra: Transaccion, tramos: dict[int, Tramo], tiquetes: Sequence[Tiquete]
) -> None:
    """Pasa los tiquetes pagados al tramo copiado de la compra y los deja `comprado`.

    Cada tramo de la compra copia el vuelo, la clase, el precio congelado y el orden del tramo
    original (uno por orden y clase, reutilizado en los pagos siguientes). El tiquete conserva
    su id, su silla y su viajero, así que los índices únicos de silla y documento no cambian.
    """
    copias = {
        (tramo.orden, tramo.clase): tramo
        for tramo in db.scalars(select(Tramo).where(Tramo.transaccion_id == compra.id))
    }
    for tiquete in tiquetes:
        original = tramos[tiquete.tramo_id]
        copia = copias.get((original.orden, original.clase))
        if copia is None:
            copia = Tramo(
                transaccion_id=compra.id,
                vuelo_id=original.vuelo_id,
                clase=original.clase,
                precio=original.precio,
                orden=original.orden,
            )
            db.add(copia)
            db.flush()
            copias[(original.orden, original.clase)] = copia
        tiquete.tramo_id = copia.id
        tiquete.estado = "comprado"
    db.flush()


# ---------- Cancelación de una reserva (HU-35, RF-44) ----------


def cancelar_reserva(
    db: Session, usuario_id: int, reserva_id: int, *, ahora: datetime | None = None
) -> Transaccion:
    """Cancela una reserva vigente y libera las sillas que siguen reservadas (HU-35, RF-44, SUP-08).

    Tiene el mismo efecto que dejarla vencer: los tiquetes `reservado` pasan a `cancelado` (con
    `cancelado_en`) y la reserva a `cancelada` con `cancelada_en`. No mueve el monedero. En una
    reserva pagada en parte (HU-27) solo se cancelan los viajeros sin pagar; su compra no cambia.
    Toma los locks como `pagar_reserva` (vuelos y luego la fila de la reserva), así que cancelar y
    pagar a la vez se serializan y la segunda recibe `reserva_no_vigente`. No exige el correo
    verificado. No hace commit.
    """
    momento = ahora or datetime.now(UTC)
    # Mismo orden de locks que `pagar_reserva` (`_CLAVE_LOCK_VUELOS`).
    _bloquear_vuelos(db, _vuelos_de_transaccion(db, reserva_id))
    reserva = _reserva_del_cliente(db, usuario_id, reserva_id)
    # Estado efectivo: una reserva con el plazo pasado ya venció aunque el planificador no corra.
    if reserva.estado != "vigente" or reserva.vence_en is None or reserva.vence_en <= momento:
        raise ReservaNoVigente()
    tramos = select(Tramo.id).where(Tramo.transaccion_id == reserva.id)
    db.execute(
        update(Tiquete)
        .where(Tiquete.tramo_id.in_(tramos), Tiquete.estado == "reservado")
        .values(estado="cancelado", cancelado_en=momento)
    )
    reserva.estado = "cancelada"
    reserva.cancelada_en = momento
    db.flush()
    return reserva


# ---------- Cancelación de una compra (HU-34, RF-43) ----------


@dataclass(frozen=True)
class CompraCancelada:
    """Resultado de cancelar tiquetes de una compra (HU-34)."""

    compra: Transaccion
    tiquetes_cancelados: list[int]  # incluye los regresos arrastrados, por id
    reembolsado: int  # COP acreditados en esta operación


@dataclass(frozen=True)
class _TiqueteEnCancelacion:
    """Un tiquete vigente de una compra con lo que decide si se cancela (HU-34).

    Es la única fuente de la vista previa y de la validación del POST, así lo que se muestra es
    lo que se acredita.
    """

    tiquete_id: int
    viajero_id: int
    nombres: str
    apellidos: str
    menor: bool
    tramo: int  # índice en `Viaje.tramos`
    es_ida: bool  # `Viaje.tramos[tramo].orden == 0`
    es_regreso: bool  # `Viaje.tramos[tramo].orden == 1`
    vuelo_id: int
    vuelo_codigo: str
    zona_origen: str
    clase: Clase
    silla: str
    valor: int  # precio congelado (RF-24, RF-43)
    estado: EstadoTiquete
    checkin: bool
    cancelar_hasta: datetime
    motivo_no_cancelable: Literal["fuera_de_plazo", "checkin", "pendiente_decision"] | None
    arrastra: tuple[int, ...]


def cancelar_compra(
    db: Session,
    usuario_id: int,
    compra_id: int,
    tiquete_ids: Sequence[int],
    *,
    ahora: datetime | None = None,
) -> CompraCancelada:
    """Cancela tiquetes de una compra pagada y reembolsa lo pagado al monedero (HU-34, RF-43,
    RF-48, SUP-14, SUP-16, RNF-17).

    Agrega el regreso de cada ida (SUP-14) y valida en el orden del contrato: compra del
    cliente (404), pagada (409), tiquetes vigentes de esta compra (422), check-in (409), plazo
    de `vuelos.service.limite_de_venta` (409) y menores (422). Todo o nada. Toma los locks como
    `confirmar_compra`: vuelos, la fila de la compra y, en el reembolso común, los tiquetes y el
    monedero. Dos cancelaciones simultáneas se serializan y la segunda encuentra los tiquetes ya
    cancelados (422): nunca se reembolsa dos veces. No hace commit.
    """
    momento = ahora or datetime.now(UTC)
    # Orden global de locks (`_CLAVE_LOCK_VUELOS`): los vuelos antes que la fila de la compra.
    _bloquear_vuelos(db, _vuelos_de_transaccion(db, compra_id))
    compra = _compra_del_cliente(db, usuario_id, compra_id, para_actualizar=True)
    if compra.pagada_en is None:
        raise EstadoInvalido(_SOLO_COMPRA_PAGADA)

    _, tiquetes = _analizar_cancelacion(db, compra, momento, pedidos=tiquete_ids)
    por_id = {t.tiquete_id: t for t in tiquetes}
    pedidos = list(dict.fromkeys(tiquete_ids))
    if any(i not in por_id or por_id[i].estado != "comprado" for i in pedidos):
        raise DatosInvalidos(campos={"tiquete_ids": _TIQUETES_NO_CANCELABLES})
    seleccion = sorted({*pedidos, *(i for p in pedidos for i in por_id[p].arrastra)})

    if any(por_id[i].checkin for i in seleccion):
        raise TiqueteConCheckin()
    cerrados = [por_id[i] for i in seleccion if momento >= por_id[i].cancelar_hasta]
    if cerrados:
        raise _cancelacion_cerrada(min(cerrados, key=lambda t: (t.cancelar_hasta, t.tiquete_id)))

    # RF-35, por vuelo y dentro de esta compra: no puede quedar un menor sin un adulto.
    for vuelo_id in {por_id[i].vuelo_id for i in seleccion}:
        quedan = [
            t
            for t in tiquetes
            if t.vuelo_id == vuelo_id and t.estado == "comprado" and t.tiquete_id not in seleccion
        ]
        if any(t.menor for t in quedan) and not any(not t.menor for t in quedan):
            raise MenorSinAdulto(campos={"tiquete_ids": _MENOR_SIN_ADULTO_AL_CANCELAR})

    # Reentra en los locks ya tomados y acredita un solo movimiento por compra.
    if _reembolsar_tiquetes(db, seleccion, estado="cancelado", ahora=momento) != len(seleccion):
        raise AssertionError("Con los locks tomados, todos los tiquetes deben reembolsarse.")
    reembolsado = sum(por_id[i].valor for i in seleccion)
    _recalcular_estado_de_compra(db, compra, momento)
    db.flush()
    return CompraCancelada(compra, seleccion, reembolsado)


def previsualizar_cancelacion_compra(
    db: Session, usuario_id: int, compra_id: int, *, ahora: datetime | None = None
) -> CancelacionCompraVistaPrevia:
    """Vista previa del diálogo S20 (HU-34): tiquetes vigentes, límite, valor y arrastre.

    Solo lee, sin locks. 404 si la compra no es del cliente; `estado_invalido` si no está pagada.
    Usa las mismas reglas que `cancelar_compra`, así que lo que muestra es lo que se acredita.
    """
    momento = ahora or datetime.now(UTC)
    compra = _compra_del_cliente(db, usuario_id, compra_id, para_actualizar=False)
    if compra.pagada_en is None:
        raise EstadoInvalido(_SOLO_COMPRA_PAGADA)
    viaje, tiquetes = _analizar_cancelacion(db, compra, momento)
    cancelables = [t.cancelar_hasta for t in tiquetes if t.motivo_no_cancelable is None]
    return CancelacionCompraVistaPrevia(
        compra_id=compra.id,
        codigo=compra.codigo or "",
        tramos=viaje.tramos,
        cancelar_hasta=min(cancelables) if cancelables else None,
        tiquetes=[
            TiqueteCancelable(
                tiquete_id=t.tiquete_id,
                viajero_id=t.viajero_id,
                nombres=t.nombres,
                apellidos=t.apellidos,
                menor=t.menor,
                tramo=t.tramo,
                clase=t.clase,
                silla=t.silla,
                valor=t.valor,
                cancelar_hasta=t.cancelar_hasta,
                cancelable=t.motivo_no_cancelable is None,
                motivo_no_cancelable=t.motivo_no_cancelable,
                arrastra=list(t.arrastra),
            )
            for t in tiquetes
        ],
    )


def _analizar_cancelacion(
    db: Session,
    compra: Transaccion,
    momento: datetime,
    *,
    pedidos: Sequence[int] | None = None,
) -> tuple[Viaje, list[_TiqueteEnCancelacion]]:
    """Los tiquetes vigentes de la compra con su plazo, su check-in, su arrastre y su motivo.

    El motivo por el que no se cancela es el primero que aplica: `pendiente_decision`,
    `checkin`, `fuera_de_plazo`. Devuelve también el `Viaje`, para reutilizar sus tramos.

    Con `pedidos` (al cancelar), bloquea con FOR UPDATE, en orden de id, esos tiquetes y los
    regresos que arrastran antes de consultar el check-in: un check-in que confirma a la vez
    se serializa con la cancelación y esta lo ve (orden de locks: vuelos, compra, tiquetes).
    """
    from app.modules.checkin import service as checkin_service
    from app.modules.vuelos import service as vuelos_service

    viaje = _viaje_de(db, compra, {}, ahora=momento)
    vigentes = [
        (viajero, tiquete)
        for viajero in viaje.viajeros
        for tiquete in viajero.tiquetes
        if tiquete.estado in _ESTADOS_VIGENTES_DE_COMPRA
    ]
    regresos: dict[int, list[int]] = {}
    for viajero, tiquete in vigentes:
        if viaje.tramos[tiquete.tramo].orden == 1 and tiquete.estado == "comprado":
            regresos.setdefault(viajero.id, []).append(tiquete.id)
    if pedidos is not None:
        a_bloquear = {t.id for _, t in vigentes if t.id in set(pedidos)}
        a_bloquear |= {
            i
            for viajero, tiquete in vigentes
            if tiquete.id in a_bloquear and viaje.tramos[tiquete.tramo].orden == 0
            for i in regresos.get(viajero.id, [])
        }
        if a_bloquear:
            db.scalars(
                select(Tiquete.id)
                .where(Tiquete.id.in_(a_bloquear))
                .order_by(Tiquete.id)
                .with_for_update()
            ).all()
    con_checkin = checkin_service.tiquetes_con_checkin(db, [t.id for _, t in vigentes])

    resultado: list[_TiqueteEnCancelacion] = []
    for viajero, tiquete in sorted(vigentes, key=lambda par: par[1].id):
        vuelo = viaje.tramos[tiquete.tramo].vuelo
        orden = viaje.tramos[tiquete.tramo].orden
        local = vuelo.salida.astimezone(ZoneInfo(vuelo.origen.zona_horaria)).date()
        cancelar_hasta = vuelos_service.limite_de_venta(vuelo.tipo, vuelo.salida)
        if tiquete.estado == "pendiente_decision":
            motivo = "pendiente_decision"
        elif tiquete.id in con_checkin:
            motivo = "checkin"
        elif momento >= cancelar_hasta:
            motivo = "fuera_de_plazo"
        else:
            motivo = None
        resultado.append(
            _TiqueteEnCancelacion(
                tiquete_id=tiquete.id,
                viajero_id=viajero.id,
                nombres=viajero.nombres,
                apellidos=viajero.apellidos,
                menor=_edad_en(viajero.fecha_nacimiento, local) < 18,
                tramo=tiquete.tramo,
                es_ida=orden == 0,
                es_regreso=orden == 1,
                vuelo_id=vuelo.id,
                vuelo_codigo=vuelo.codigo,
                zona_origen=vuelo.origen.zona_horaria,
                clase=tiquete.clase,
                silla=tiquete.silla,
                valor=tiquete.precio,
                estado=tiquete.estado,
                checkin=tiquete.id in con_checkin,
                cancelar_hasta=cancelar_hasta,
                motivo_no_cancelable=motivo,
                arrastra=tuple(sorted(regresos.get(viajero.id, []))) if orden == 0 else (),
            )
        )
    return viaje, resultado


def _cancelacion_cerrada(tiquete: _TiqueteEnCancelacion) -> FueraDePlazo:
    """409 `fuera_de_plazo`: las horas salen de la configuración, como en la venta (RNF-23)."""
    reglas = get_settings()
    local = tiquete.cancelar_hasta.astimezone(ZoneInfo(tiquete.zona_origen))
    return FueraDePlazo(
        f"La cancelación de {tiquete.vuelo_codigo} cerró el {local:%d/%m/%Y} a las {local:%H:%M}: "
        f"se cancela hasta {_en_horas(reglas.limite_venta_nacional_horas)} antes de la salida "
        f"({_en_horas(reglas.limite_venta_internacional_horas)} si es internacional)."
    )


def _recalcular_estado_de_compra(db: Session, compra: Transaccion, momento: datetime) -> None:
    """Estado guardado de una compra pagada según sus tiquetes (contrato de la iteración 3).

    Con tiquetes vigentes (`comprado` o `pendiente_decision`): `reubicada` si alguno se reubicó,
    si no `activa`, y sin `cancelada_en` (HU-27: pagar de nuevo reactiva la compra). Sin vigentes:
    `reembolsada` si todos terminaron `reembolsado`, si no `cancelada`; en ambos casos guarda
    `cancelada_en` la primera vez. `realizada` no se guarda:
    se calcula al leer. Una compra sin pagar no se toca. No hace commit.
    """
    if compra.pagada_en is None:
        return
    estados = list(
        db.scalars(
            select(Tiquete.estado)
            .join(Tramo, Tiquete.tramo_id == Tramo.id)
            .where(Tramo.transaccion_id == compra.id)
        )
    )
    if any(estado in _ESTADOS_VIGENTES_DE_COMPRA for estado in estados):
        compra.estado = "reubicada" if "reubicado" in estados else "activa"
        compra.cancelada_en = None  # volvió a tener tiquetes vigentes (HU-27 tras cancelar)
    else:
        compra.estado = (
            "reembolsada" if estados and set(estados) == {"reembolsado"} else "cancelada"
        )
        if compra.cancelada_en is None:
            compra.cancelada_en = momento
    db.flush()


# ---------- Mis viajes (HU-27, HU-36, RF-45) ----------


def obtener_reserva(
    db: Session, usuario_id: int, reserva_id: int, *, ahora: datetime | None = None
) -> Transaccion:
    """Detalle de una reserva del cliente, en cualquier estado (HU-36).

    Aplica el vencimiento efectivo antes de leerla, como `listar_mis_viajes`, para que una
    reserva con el plazo pasado se informe vencida aunque la tarea no haya corrido. Responde
    404 si no existe, es de otro cliente o es una compra.
    """
    momento = ahora or datetime.now(UTC)
    _vencer_reservas(db, momento, cliente_id=usuario_id)
    return _reserva_del_cliente(db, usuario_id, reserva_id)


def listar_mis_viajes(
    db: Session,
    usuario_id: int,
    *,
    tipo: TipoViaje,
    estado: EstadoViaje | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    pagina: int = 1,
    por_pagina: int = 20,
    ahora: datetime | None = None,
) -> PaginaViajes:
    """Reservas o compras del cliente, de la más reciente a la más antigua (HU-27, HU-36, RF-45).

    `desde` y `hasta` filtran por el día de salida del primer tramo en hora de Colombia, ambos
    incluidos. Las compras sin pagar no se listan. Una reserva con el plazo pasado se vence
    antes de listar, para informar su estado efectivo. En las compras, `estado` filtra por el
    estado efectivo, que incluye `realizada` calculada al leer (HU-36). No hace commit.
    """
    if desde is not None and hasta is not None and hasta < desde:
        raise DatosInvalidos(
            "Revisa los rangos marcados.",
            codigo="rango_invalido",
            campos={"hasta": "La fecha final no puede ser anterior a la inicial."},
        )

    momento = ahora or datetime.now(UTC)
    if tipo == "reserva":
        _vencer_reservas(db, momento, cliente_id=usuario_id)

    consulta = select(Transaccion).where(
        Transaccion.cliente_id == usuario_id, Transaccion.tipo == tipo
    )
    if tipo == "compra":
        # Las compras sin pagar no son parte del histórico.
        consulta = consulta.where(Transaccion.pagada_en.is_not(None))
    elif estado is not None:
        consulta = consulta.where(Transaccion.estado == estado)
    transacciones = list(
        db.scalars(consulta.order_by(Transaccion.creado_en.desc(), Transaccion.id.desc()))
    )

    detalles: dict[int, Any] = {}
    estados_efectivos: dict[int, EstadoViaje] = {}
    if tipo == "compra" and transacciones:
        # `realizada` no se guarda: hay que calcularla antes de filtrar y de paginar.
        tiquetes_por_transaccion = _tiquetes_por_transaccion(
            db, [transaccion.id for transaccion in transacciones]
        )
        estados_efectivos = {
            transaccion.id: _estado_efectivo_de_compra(
                db,
                transaccion,
                tiquetes_por_transaccion[transaccion.id],
                momento,
                detalles,
            )
            for transaccion in transacciones
        }
        if estado is not None:
            transacciones = [
                transaccion
                for transaccion in transacciones
                if estados_efectivos[transaccion.id] == estado
            ]

    ids = [transaccion.id for transaccion in transacciones]
    if (desde is not None or hasta is not None) and ids:
        primer_vuelo = {
            transaccion_id: vuelo_id
            for transaccion_id, vuelo_id in db.execute(
                select(Tramo.transaccion_id, Tramo.vuelo_id)
                .where(Tramo.transaccion_id.in_(ids), Tramo.orden == 1)
                .distinct()
            )
        }
        ids = [
            transaccion_id
            for transaccion_id in ids
            if transaccion_id in primer_vuelo
            and _sale_entre(db, primer_vuelo[transaccion_id], detalles, desde, hasta)
        ]

    inicio = (pagina - 1) * por_pagina
    ids_de_la_pagina = ids[inicio : inicio + por_pagina]
    por_id = {transaccion.id: transaccion for transaccion in transacciones}
    return PaginaViajes(
        items=[
            _viaje_de(
                db,
                por_id[viaje_id],
                detalles,
                ahora=momento,
                estado_efectivo=estados_efectivos.get(viaje_id),
            )
            for viaje_id in ids_de_la_pagina
        ],
        total=len(ids),
        pagina=pagina,
        por_pagina=por_pagina,
    )


def _sale_entre(
    db: Session,
    vuelo_id: int,
    detalles: dict[int, Any],
    desde: date | None,
    hasta: date | None,
) -> bool:
    """El día de salida del vuelo en hora de Colombia cae entre `desde` y `hasta` (inclusive)."""
    salida = _detalle_de_vuelo(db, vuelo_id, detalles).vuelo.salida
    dia = salida.astimezone(_ZONA_NEGOCIO).date()
    return (desde is None or dia >= desde) and (hasta is None or dia <= hasta)


def _detalle_de_vuelo(db: Session, vuelo_id: int, detalles: dict[int, Any]) -> Any:
    """Detalle público del vuelo; `detalles` guarda lo ya consultado para no repetirlo."""
    from app.modules.vuelos import service as vuelos_service

    detalle = detalles.get(vuelo_id)
    if detalle is None:
        detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo_id)
        detalles[vuelo_id] = detalle
    return detalle


# ---------- Compra (HU-25, RF-39 a RF-42, SUP-15) ----------


def obtener_compra(
    db: Session, usuario_id: int, compra_id: int, *, ahora: datetime | None = None
) -> Transaccion:
    """Una compra del cliente en su estado efectivo (HU-25).

    Si el bloqueo ya venció, la deja `vencida` y sus tiquetes `vencido` antes de responder:
    el contrato informa el vencimiento a su hora aunque el planificador no haya corrido.
    """
    momento = ahora or datetime.now(UTC)
    compra = _compra_del_cliente(db, usuario_id, compra_id, para_actualizar=True)
    if compra.estado == "pendiente" and _bloqueo_vencido(compra, momento):
        _vencer_compra(db, compra)
        db.flush()
    return compra


def confirmar_compra(
    db: Session, usuario_id: int, compra_id: int, *, ahora: datetime | None = None
) -> Transaccion:
    """Cobra la compra con el monedero y emite los tiquetes (HU-25, RNF-17).

    Todo ocurre en la transacción de quien llama: el débito, los tiquetes, el estado, los
    correos y las promociones agotadas. Si algo falla no queda nada. Los bloqueos vigentes
    impiden que otra petición tome las sillas, así que aquí no se reasignan. Toma el lock de
    ventas de sus vuelos antes que la fila de la compra: una cancelación del vuelo en curso
    termina primero y deja la compra `cancelada` (HU-16).
    """
    from app.modules.monedero import service as monedero_service
    from app.modules.vuelos import service as vuelos_service

    momento = ahora or datetime.now(UTC)
    # Orden global de locks (`_CLAVE_LOCK_VUELOS`): los vuelos van antes que la fila de la
    # compra. Los tramos nunca cambian de vuelo, así que se leen sin lock; una compra que no
    # existe no tiene vuelos y responde 404 abajo.
    vuelo_ids = _vuelos_de_transaccion(db, compra_id)
    _bloquear_vuelos(db, vuelo_ids)
    compra = _compra_del_cliente(db, usuario_id, compra_id, para_actualizar=True)
    _exigir_correo_verificado(db, usuario_id)

    if compra.estado == "activa":
        raise EstadoInvalido()
    if compra.estado != "pendiente" or _bloqueo_vencido(compra, momento):
        raise BloqueoVencido(_mensaje_bloqueo_vencido())
    _exigir_vuelos_programados(db, vuelo_ids, momento)

    total = _total_pendiente(db, compra)
    if total <= 0:
        raise EstadoInvalido()
    codigo = compra.codigo or ""
    monedero_service.debitar(db, usuario_id, total, referencia=codigo)

    _cambiar_estado_de_tiquetes(db, compra.id, "comprado")
    compra.estado = "activa"
    compra.pagada_en = momento
    db.flush()

    _enviar_correos_de_compra(db, compra, momento)
    for vuelo_id in vuelo_ids:
        vuelos_service.marcar_promociones_agotadas(db, vuelo_id, ahora=momento)
    db.flush()
    return compra


def soltar_compra(
    db: Session, usuario_id: int, compra_id: int, *, ahora: datetime | None = None
) -> None:
    """Suelta el bloqueo de una compra pendiente y libera sus sillas (HU-25).

    Una compra ya cancelada o vencida responde sin cambios; una pagada es `estado_invalido`.
    No hace commit: el endpoint confirma.
    """
    momento = ahora or datetime.now(UTC)
    compra = _compra_del_cliente(db, usuario_id, compra_id, para_actualizar=True)
    if compra.estado == "activa":
        raise EstadoInvalido()
    if compra.estado == "pendiente":
        if _bloqueo_vencido(compra, momento):
            _vencer_compra(db, compra)
        else:
            compra.estado = "cancelada"
            _cambiar_estado_de_tiquetes(db, compra.id, "cancelado")
        db.flush()
    elif compra.estado not in ("cancelada", "vencida"):
        raise EstadoInvalido()


def liberar_bloqueos(db: Session, ahora: datetime) -> int:
    """Vence las compras cuyo bloqueo de 15 minutos pasó y libera sus sillas (SUP-15).

    Procesa todo lo vencido hasta `ahora`, es idempotente y no hace commit: la ejecuta el
    planificador cada minuto, también al arrancar el servidor (RNF-18).
    """
    compras = list(
        db.scalars(
            select(Transaccion)
            .where(
                Transaccion.tipo == "compra",
                Transaccion.estado == "pendiente",
                Transaccion.bloqueo_hasta <= ahora,
            )
            .order_by(Transaccion.id)
            .with_for_update(skip_locked=True)
        )
    )
    for compra in compras:
        _vencer_compra(db, compra)
    db.flush()
    return len(compras)


def _compra_del_cliente(
    db: Session, usuario_id: int, compra_id: int, *, para_actualizar: bool
) -> Transaccion:
    """Compra del cliente; 404 si no existe, es de otro o es una reserva."""
    consulta = select(Transaccion).where(
        Transaccion.id == compra_id,
        Transaccion.cliente_id == usuario_id,
        Transaccion.tipo == "compra",
    )
    if para_actualizar:
        consulta = consulta.with_for_update()
    compra = db.scalar(consulta)
    if compra is None:
        raise CompraNoEncontrada()
    return compra


def _bloqueo_vencido(compra: Transaccion, ahora: datetime) -> bool:
    return compra.bloqueo_hasta is None or compra.bloqueo_hasta <= ahora


def _vencer_compra(db: Session, compra: Transaccion) -> None:
    compra.estado = "vencida"
    _cambiar_estado_de_tiquetes(db, compra.id, "vencido")


def _total_pendiente(db: Session, compra: Transaccion) -> int:
    """Suma de los precios congelados de los tiquetes que todavía se deben cobrar."""
    total = db.scalar(
        select(func.coalesce(func.sum(Tramo.precio), 0))
        .join(Tiquete, Tiquete.tramo_id == Tramo.id)
        .where(
            Tramo.transaccion_id == compra.id,
            Tiquete.estado.in_(("bloqueado", "reservado")),
        )
    )
    return int(total or 0)


def _vuelos_de_transaccion(db: Session, transaccion_id: int) -> list[int]:
    return list(
        db.scalars(
            select(Tramo.vuelo_id)
            .where(Tramo.transaccion_id == transaccion_id)
            .distinct()
            .order_by(Tramo.vuelo_id)
        )
    )


def _enviar_correos_de_compra(
    db: Session,
    compra: Transaccion,
    momento: datetime,
    *,
    viajero_ids: Collection[int] | None = None,
) -> None:
    """Encola el código a cada viajero y el comprobante PDF al comprador (RF-39, HU-25).

    Con `viajero_ids` solo se incluyen esos viajeros: al pagar una reserva (HU-27) la compra
    puede tener viajeros de pagos anteriores y el correo y el comprobante son de lo pagado ahora.
    """
    from app.modules.usuarios import service as usuarios_service

    codigo = compra.codigo or ""
    viaje = viaje_de(db, compra, ahora=momento)
    if viajero_ids is not None:
        viaje = viaje.model_copy(
            update={
                "viajeros": [viajero for viajero in viaje.viajeros if viajero.id in viajero_ids]
            }
        )
    for viajero in viaje.viajeros:
        encolar_correo(
            db,
            viajero.email,
            f"Tu compra {codigo} está confirmada",
            _texto_para_viajero(viaje, viajero, codigo),
        )

    comprador = usuarios_service.obtener_perfil(db, compra.cliente_id)
    datos = _datos_de_comprobante(viaje, comprador, momento)
    encolar_correo(
        db,
        comprador.email,
        f"Comprobante de compra {codigo}",
        f"Gracias por comprar con AVIANCO. Adjuntamos el comprobante de tu compra {codigo}.",
        adjuntos=[
            Adjunto(
                f"comprobante-{codigo}.pdf",
                "application/pdf",
                generar_comprobante(datos),
            )
        ],
    )


def _texto_para_viajero(viaje: Viaje, viajero: ViajeroViaje, codigo: str) -> str:
    """Texto del correo de confirmación, con el código, cada vuelo y su silla."""
    lineas = [
        f"Hola {viajero.nombres}, tu compra {codigo} está confirmada.",
        "",
    ]
    for tiquete in viajero.tiquetes:
        vuelo = viaje.tramos[tiquete.tramo].vuelo
        salida = _fecha_local(vuelo.salida, vuelo.origen.zona_horaria)
        lineas.append(
            f"Vuelo {vuelo.codigo}: {vuelo.origen.nombre} → {vuelo.destino.nombre}, "
            f"{salida} (hora local), clase {tiquete.clase}, silla {tiquete.silla}."
        )
    lineas += ["", "Presenta este código en el aeropuerto. ¡Buen viaje!"]
    return "\n".join(lineas)


def _datos_de_comprobante(viaje: Viaje, comprador: object, momento: datetime) -> DatosComprobante:
    """Adapta la respuesta pública del viaje a los datos del comprobante (HU-25)."""
    tramos = tuple(
        TramoComprobante(
            vuelo_codigo=tramo.vuelo.codigo,
            origen=tramo.vuelo.origen.nombre,
            destino=tramo.vuelo.destino.nombre,
            salida=tramo.vuelo.salida,
            zona_origen=tramo.vuelo.origen.zona_horaria,
            llegada=tramo.vuelo.llegada,
            zona_destino=tramo.vuelo.destino.zona_horaria,
        )
        for tramo in viaje.tramos
    )
    viajeros = tuple(
        ViajeroComprobante(
            nombres=viajero.nombres,
            apellidos=viajero.apellidos,
            tipo_documento=viajero.tipo_documento,
            numero_documento=viajero.numero_documento,
            tiquetes=tuple(
                TiqueteComprobante(
                    tramo=tiquete.tramo,
                    clase=tiquete.clase,
                    silla=tiquete.silla,
                    precio=tiquete.precio,
                )
                for tiquete in viajero.tiquetes
            ),
        )
        for viajero in viaje.viajeros
    )
    return DatosComprobante(
        codigo=viaje.codigo,
        comprador=f"{comprador.nombres} {comprador.apellidos}",
        pagado_en=momento,
        tramos=tramos,
        viajeros=viajeros,
        total=sum(tiquete.precio for viajero in viaje.viajeros for tiquete in viajero.tiquetes),
    )


def _fecha_local(momento: datetime, zona: str) -> str:
    """IU-05: fecha y hora en la zona del origen, en formato de 24 horas."""
    return f"{momento.astimezone(ZoneInfo(zona)):%d/%m/%Y %H:%M}"


def pasajeros_de_vuelo(db: Session, vuelo_id: int) -> list[PasajeroVuelo]:
    """Viajeros con tiquete comprado en el vuelo, con su clase y silla (HU-18).

    Solo incluye tiquetes `comprado`: una reserva o un bloqueo todavía no es un pasajero.
    """
    filas = db.execute(
        select(Viajero.nombres, Viajero.apellidos, Tramo.clase, Tiquete.numero_silla)
        .join(Tramo, Tiquete.tramo_id == Tramo.id)
        .join(Viajero, Tiquete.viajero_id == Viajero.id)
        .where(Tiquete.vuelo_id == vuelo_id, Tiquete.estado == "comprado")
        .order_by(Tiquete.numero_silla)
    ).all()
    return [
        PasajeroVuelo(
            nombres=nombres,
            apellidos=apellidos,
            clase=clase,
            numero_silla=numero_silla,
        )
        for nombres, apellidos, clase, numero_silla in filas
    ]


def tiquetes_activos_en_vuelo(db: Session, usuario_id: int, vuelo_id: int) -> int:
    """Tiquetes activos de un cliente en un vuelo (RF-32, HU-22).

    Es la cuenta que usa el carrito para el límite de 5; suma compras y reservas y excluye
    los tiquetes cancelados o vencidos.
    """
    return (
        db.scalar(
            select(func.count(Tiquete.id))
            .join(Tramo, Tiquete.tramo_id == Tramo.id)
            .join(Transaccion, Tramo.transaccion_id == Transaccion.id)
            .where(
                Transaccion.cliente_id == usuario_id,
                Tiquete.vuelo_id == vuelo_id,
                Tiquete.estado.in_(ESTADOS_TIQUETE_ACTIVOS),
            )
        )
        or 0
    )


def tiquetes_activos_futuros_de_cliente(db: Session, usuario_id: int) -> list[TiqueteActivo]:
    """Compras y reservas activas del cliente en vuelos que no han salido (HU-09).

    Devuelve una entrada por transacción y vuelo, no una por tiquete: para bloquear la
    desactivación de la cuenta basta saber que el cliente tiene un viaje pendiente.
    """
    # `vuelos.service` importa este módulo; se importa dentro de la función para no cerrar el
    # ciclo durante la carga inicial de `vuelos` (RF-18).
    from app.modules.vuelos import service as vuelos_service

    ahora = datetime.now(UTC)
    filas = db.execute(
        select(
            Tiquete.vuelo_id,
            Transaccion.id,
            Transaccion.tipo,
            Transaccion.codigo,
        )
        .join(Tramo, Tiquete.tramo_id == Tramo.id)
        .join(Transaccion, Tramo.transaccion_id == Transaccion.id)
        .where(
            Transaccion.cliente_id == usuario_id,
            Tiquete.estado.in_(ESTADOS_TIQUETE_ACTIVOS),
        )
        .order_by(Transaccion.id, Tiquete.vuelo_id)
    ).all()

    vistos: set[tuple[int, int]] = set()
    detalles: dict[int, vuelos_service.VueloDetalleGestion] = {}
    activos: list[TiqueteActivo] = []
    for vuelo_id, transaccion_id, tipo, codigo in filas:
        clave = (transaccion_id, vuelo_id)
        if clave in vistos:
            continue
        vistos.add(clave)

        detalle = detalles.get(vuelo_id)
        if detalle is None:
            detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo_id)
            detalles[vuelo_id] = detalle
        if detalle.vuelo.salida <= ahora:
            continue

        activos.append(
            TiqueteActivo(
                tipo=tipo,
                codigo_reserva=codigo,
                vuelo_id=vuelo_id,
                vuelo_codigo=detalle.vuelo.codigo,
                origen=detalle.origen.nombre,
                destino=detalle.destino.nombre,
                salida=detalle.vuelo.salida,
            )
        )

    activos.sort(key=lambda tiquete: (tiquete.salida, tiquete.vuelo_id, tiquete.tipo))
    return activos


# ---------- Check-in (HU-37 a HU-40, RF-49 a RF-54) ----------


def tiquetes_por_codigo(db: Session, codigo: str) -> list[TiqueteDeViaje]:
    """Tiquetes pagados de una reserva o compra, por su código (HU-37, RF-49).

    Un código de una reserva pagada devuelve los tiquetes de su compra. Los tiquetes sin pagar,
    cancelados, vencidos, reembolsados, reubicados o pendientes de decisión no salen, ni los de
    vuelos cancelados o realizados.
    """
    return _tiquetes_pagados(db, func.upper(Transaccion.codigo) == _normalizar_documento(codigo))


def tiquetes_por_documento(
    db: Session, tipo_documento: str, numero_documento: str
) -> list[TiqueteDeViaje]:
    """Tiquetes pagados de un viajero, por su documento (HU-37, RF-49)."""
    return _tiquetes_pagados(
        db,
        func.upper(Tiquete.tipo_documento) == _normalizar_documento(tipo_documento),
        func.upper(Tiquete.numero_documento) == _normalizar_documento(numero_documento),
    )


def tiquetes_de_compra(db: Session, compra_id: int) -> list[TiqueteDeViaje]:
    """Tiquetes pagados de una compra, para el check-in desde la cuenta (HU-37, RF-49)."""
    return _tiquetes_pagados(db, Tramo.transaccion_id == compra_id)


def obtener_tiquete(db: Session, tiquete_id: int) -> TiqueteDeViaje:
    """Un tiquete pagado de un vuelo programado (HU-37, RF-49).

    Lanza `TiqueteNoEncontrado` si no existe, si no está pagado o si su vuelo ya no está
    programado. El endpoint decide si además pertenece al cliente que lo pide, comparando
    `cliente_id`.
    """
    tiquetes = _tiquetes_pagados(db, Tiquete.id == tiquete_id)
    if not tiquetes:
        raise TiqueteNoEncontrado()
    return tiquetes[0]


def sillas_ocupadas(db: Session, vuelo_id: int) -> set[int]:
    """Números internos de las sillas ocupadas del vuelo (HU-39, RF-54).

    Incluye bloqueos y reservas, no solo ventas: una silla retenida tampoco se puede elegir.
    Los estados terminales ya liberaron su silla.
    """
    return set(
        db.scalars(
            select(Tiquete.numero_silla).where(
                Tiquete.vuelo_id == vuelo_id,
                Tiquete.estado.in_(ESTADOS_TIQUETE_ACTIVOS),
            )
        )
    )


def cambiar_silla(
    db: Session, tiquete_id: int, numero_silla: int, *, ahora: datetime | None = None
) -> TiqueteDeViaje:
    """Mueve un tiquete pagado a otra silla libre de su clase (RF-53, RF-54).

    Solo tiquetes `comprado` de vuelos `programado`. Confirmar la misma silla no hace nada.
    El lock de asesoría del vuelo serializa los cambios con las ventas; el índice único
    `uq_tiquetes_vuelo_silla_activa` decide la carrera. Si otro tomó la silla, lanza
    `SillaOcupada` y el savepoint deja el tiquete como estaba. No hace commit.
    """
    from app.modules.vuelos import service as vuelos_service

    momento = ahora or datetime.now(UTC)
    vuelo_id = db.scalar(select(Tiquete.vuelo_id).where(Tiquete.id == tiquete_id))
    if vuelo_id is None:
        raise TiqueteNoEncontrado()
    _bloquear_vuelo(db, vuelo_id)

    tiquete = db.scalar(select(Tiquete).where(Tiquete.id == tiquete_id).with_for_update())
    if tiquete is None or tiquete.estado != "comprado":
        raise TiqueteNoEncontrado()
    tramo = db.get(Tramo, tiquete.tramo_id)
    if tramo is None:
        raise TiqueteNoEncontrado()
    try:
        detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo_id, ahora=momento)
    except NoEncontrado:
        raise TiqueteNoEncontrado() from None
    if detalle.vuelo.estado != "programado":
        raise TiqueteNoEncontrado()
    _validar_silla_de_la_clase(detalle.vuelo, tramo.clase, numero_silla)

    if numero_silla != tiquete.numero_silla:
        try:
            with db.begin_nested():
                tiquete.numero_silla = numero_silla
                db.flush()
        except IntegrityError as error:
            if _restriccion_de(error) == "uq_tiquetes_vuelo_silla_activa":
                raise SillaOcupada() from None
            raise

    return obtener_tiquete(db, tiquete_id)


def _tiquetes_pagados(db: Session, *condiciones: Any) -> list[TiqueteDeViaje]:
    """Tiquetes `comprado` de vuelos `programado` que cumplen las condiciones.

    Las consultas del check-in no muestran reservas sin pagar, estados terminales ni vuelos
    cancelados o realizados (HU-37, RF-49). El detalle de cada vuelo se consulta una vez.
    """
    from app.modules.vuelos import service as vuelos_service

    filas = db.execute(
        select(Tiquete, Tramo, Viajero, Transaccion)
        .join(Tramo, Tiquete.tramo_id == Tramo.id)
        .join(Viajero, Tiquete.viajero_id == Viajero.id)
        .join(Transaccion, Tramo.transaccion_id == Transaccion.id)
        .where(Tiquete.estado == "comprado", *condiciones)
        .order_by(Tiquete.vuelo_id, Tiquete.numero_silla, Tiquete.id)
    ).all()

    detalles: dict[int, Any] = {}
    tiquetes: list[TiqueteDeViaje] = []
    for tiquete, tramo, viajero, transaccion in filas:
        if tiquete.vuelo_id not in detalles:
            try:
                detalles[tiquete.vuelo_id] = vuelos_service.obtener_vuelo_detalle(
                    db, tiquete.vuelo_id
                )
            except NoEncontrado:
                detalles[tiquete.vuelo_id] = None
        detalle = detalles[tiquete.vuelo_id]
        if detalle is None or detalle.vuelo.estado != "programado":
            continue
        tiquetes.append(_a_tiquete_de_viaje(tiquete, tramo, viajero, transaccion, detalle))
    return tiquetes


def _a_tiquete_de_viaje(
    tiquete: Tiquete,
    tramo: Tramo,
    viajero: Viajero,
    transaccion: Transaccion,
    detalle: Any,
) -> TiqueteDeViaje:
    """Forma pública del tiquete para el check-in, sin exponer los modelos."""
    from app.modules.vuelos import service as vuelos_service

    return TiqueteDeViaje(
        id=tiquete.id,
        transaccion_id=transaccion.id,
        codigo=transaccion.codigo or "",
        estado=tiquete.estado,
        vuelo_id=tiquete.vuelo_id,
        vuelo_codigo=detalle.vuelo.codigo,
        origen=detalle.origen.nombre,
        origen_zona_horaria=detalle.origen.zona_horaria,
        destino=detalle.destino.nombre,
        destino_zona_horaria=detalle.destino.zona_horaria,
        salida=detalle.vuelo.salida,
        llegada=detalle.vuelo.llegada,
        duracion_minutos=detalle.vuelo.duracion_minutos,
        clase=tramo.clase,
        numero_silla=tiquete.numero_silla,
        silla=vuelos_service.nombre_de_silla(detalle.vuelo.tipo, tramo.clase, tiquete.numero_silla),
        precio=tramo.precio,
        tipo_documento=viajero.tipo_documento,
        numero_documento=viajero.numero_documento,
        nombres=viajero.nombres,
        apellidos=viajero.apellidos,
        email=viajero.email,
        telefono=viajero.telefono,
        cliente_id=transaccion.cliente_id,
    )


def _validar_silla_de_la_clase(vuelo: Any, clase: Clase, numero_silla: int) -> None:
    """RF-53: la silla nueva debe estar en la misma clase del tiquete (Apéndice A)."""
    if clase == "primera":
        valida = 1 <= numero_silla <= vuelo.capacidad_primera
    else:
        valida = (
            vuelo.capacidad_primera
            < numero_silla
            <= vuelo.capacidad_primera + vuelo.capacidad_economica
        )
    if not valida:
        raise SillaDeOtraClase()


# ---------- Reglas de los viajeros (RF-31 a RF-35) ----------


def validar_viajeros(viajeros: Sequence[ViajeroParaValidar], *, hoy: date | None = None) -> None:
    """RF-31: rechaza campos obligatorios vacíos y correos con formato inválido.

    El error lleva la ruta de cada viajero (`viajeros.0.email`) para que el frontend marque
    el campo correcto. La fecha de nacimiento se valida con
    `usuarios.service.validar_fecha_nacimiento` y se reubica en el campo del viajero.
    """
    # Import diferido: usuarios.service importa este módulo al cargarse (ver docstring).
    from app.modules.usuarios import service as usuarios_service

    if not viajeros:
        raise DatosInvalidos(campos={"viajeros": "Debe incluir al menos un viajero."})

    fecha_de_hoy = hoy or _hoy_colombia()
    campos: dict[str, str] = {}
    obligatorios = (
        "tipo_documento",
        "numero_documento",
        "nombres",
        "apellidos",
        "telefono",
        "email",
        "contacto_nombre",
        "contacto_telefono",
    )

    for indice, viajero in enumerate(viajeros):
        for nombre_campo in obligatorios:
            valor = getattr(viajero, nombre_campo, None)
            if not isinstance(valor, str) or not valor.strip():
                campos[f"viajeros.{indice}.{nombre_campo}"] = "Este campo es obligatorio."

        if (
            isinstance(viajero.email, str)
            and viajero.email.strip()
            and _PATRON_EMAIL.fullmatch(viajero.email.strip()) is None
        ):
            campos[f"viajeros.{indice}.email"] = "El formato no es válido."

        if not isinstance(viajero.genero, str) or not viajero.genero.strip():
            campos[f"viajeros.{indice}.genero"] = "Este campo es obligatorio."
        elif viajero.genero not in _GENEROS:
            campos[f"viajeros.{indice}.genero"] = "No es una opción válida."

        fecha = viajero.fecha_nacimiento
        if not isinstance(fecha, date):
            campos[f"viajeros.{indice}.fecha_nacimiento"] = "Este campo es obligatorio."
            continue
        try:
            usuarios_service.validar_fecha_nacimiento(fecha, fecha_de_hoy)
        except DatosInvalidos as error:
            mensaje = (error.campos or {}).get("fecha_nacimiento", error.mensaje)
            campos[f"viajeros.{indice}.fecha_nacimiento"] = mensaje

    if campos:
        raise DatosInvalidos(campos=campos)


def validar_limite_de_tiquetes(db: Session, usuario_id: int, vuelo_id: int, cantidad: int) -> None:
    """RF-32: un cliente no puede superar 5 tiquetes activos en un vuelo.

    `cantidad` son los tiquetes nuevos que se quieren agregar. Un tiquete cancelado o
    vencido no cuenta, así que el cliente puede volver a comprar después de cancelar.
    """
    if cantidad <= 0:
        return
    activos = tiquetes_activos_en_vuelo(db, usuario_id, vuelo_id)
    maximo = get_settings().maximo_tiquetes_por_vuelo
    if activos + cantidad > maximo:
        raise LimiteDeTiquetes(
            f"Un cliente puede tener máximo {maximo} tiquetes activos en el mismo vuelo."
        )


def validar_cupo(db: Session, vuelo_id: int, clase: Clase, cantidad: int) -> None:
    """RF-33: valida la disponibilidad solo en la clase elegida.

    Si primera está agotada se rechaza aunque económica tenga sillas. `cantidad` es el total
    de viajeros nuevos de esa clase en el vuelo.
    """
    if cantidad <= 0:
        return
    from app.modules.vuelos import service as vuelos_service

    detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo_id)
    disponibles = (
        detalle.primera.disponibles if clase == "primera" else detalle.economica.disponibles
    )
    if cantidad > disponibles:
        raise SillasInsuficientes()


def validar_documentos_en_vuelo(
    db: Session, vuelo_id: int, viajeros: Sequence[ViajeroParaValidar]
) -> None:
    """RF-34: ningún documento puede tener dos tiquetes activos en el mismo vuelo.

    Compara contra los tiquetes activos de todos los clientes y contra los documentos
    repetidos en la misma solicitud. El mensaje no revela quién hizo la otra compra.
    """
    if not viajeros:
        return

    documentos = [
        (
            indice,
            _normalizar_documento(viajero.tipo_documento),
            _normalizar_documento(viajero.numero_documento),
        )
        for indice, viajero in enumerate(viajeros)
    ]
    existentes = {
        (_normalizar_documento(tipo), _normalizar_documento(numero))
        for tipo, numero in db.execute(
            select(Tiquete.tipo_documento, Tiquete.numero_documento).where(
                Tiquete.vuelo_id == vuelo_id,
                Tiquete.estado.in_(ESTADOS_TIQUETE_ACTIVOS),
            )
        ).all()
    }

    vistos: set[tuple[str, str]] = set()
    campos: dict[str, str] = {}
    for indice, tipo, numero in documentos:
        if not tipo or not numero:
            # El campo vacío lo reporta `validar_viajeros` con su propia ruta.
            continue
        clave = (tipo, numero)
        if clave in existentes or clave in vistos:
            campos[f"viajeros.{indice}.numero_documento"] = (
                "Este documento ya tiene un tiquete activo en este vuelo."
            )
        vistos.add(clave)

    if campos:
        raise ViajeroDuplicado(campos=campos)


def validar_menores(db: Session, vuelo_id: int, viajeros: Sequence[ViajeroParaValidar]) -> None:
    """RF-35: un menor solo puede viajar si hay un adulto en el mismo vuelo.

    La edad se calcula a la fecha de salida en la hora local del origen, no a la fecha de la
    compra. Un viajero que cumple 18 años el día del vuelo ya es adulto.
    """
    if not viajeros:
        return
    from app.modules.vuelos import service as vuelos_service

    detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo_id)
    fecha_salida = detalle.vuelo.salida.astimezone(ZoneInfo(detalle.origen.zona_horaria)).date()

    adultos = 0
    menores: list[int] = []
    for indice, viajero in enumerate(viajeros):
        fecha = viajero.fecha_nacimiento
        if not isinstance(fecha, date):
            # `validar_viajeros` ya reporta la fecha faltante.
            continue
        if _edad_en(fecha, fecha_salida) >= 18:
            adultos += 1
        else:
            menores.append(indice)

    if menores and adultos == 0:
        mensaje = "Un menor de edad debe viajar con al menos un adulto en el mismo vuelo."
        raise MenorSinAdulto(
            campos={f"viajeros.{indice}.fecha_nacimiento": mensaje for indice in menores}
        )


def _hoy_colombia() -> date:
    """Fecha local de Colombia para validar la fecha de nacimiento (SUP-32, SUP-43)."""
    return datetime.now(UTC).astimezone(_ZONA_NEGOCIO).date()


def _edad_en(fecha_nacimiento: date, fecha: date) -> int:
    """Edad cumplida a `fecha`, con el cumpleaños como límite (RF-35)."""
    return (
        fecha.year
        - fecha_nacimiento.year
        - ((fecha.month, fecha.day) < (fecha_nacimiento.month, fecha_nacimiento.day))
    )


def _normalizar_documento(valor: str) -> str:
    """Normaliza tipo y número para comparar documentos sin distinguir mayúsculas."""
    return valor.strip().upper()


# ---------- Auxiliares de la reserva (HU-24) ----------


def _exigir_correo_verificado(db: Session, usuario_id: int) -> None:
    """HU-02: reservar o comprar exige el correo de la cuenta verificado."""
    from app.modules.usuarios import service as usuarios_service

    perfil = usuarios_service.obtener_perfil(db, usuario_id)
    if not perfil.email_verificado:
        raise usuarios_service.CorreoNoVerificado("Verifica tu correo para reservar o comprar.")


def _validar_clases(datos: ViajeEntrada) -> None:
    """RF-33: cada viajero trae una clase por tramo, en el orden de `tramos`."""
    campos = {
        f"viajeros.{indice}.clases": "Debe traer una clase por cada tramo."
        for indice, viajero in enumerate(datos.viajeros)
        if len(viajero.clases) != len(datos.tramos)
    }
    if campos:
        raise DatosInvalidos(campos=campos)


def _a_viajero_para_validar(viajero: object) -> ViajeroParaValidar:
    """Convierte el `ViajeroEntrada` de la API en la forma de entrada del service."""
    return ViajeroParaValidar(
        tipo_documento=viajero.tipo_documento,
        numero_documento=viajero.numero_documento,
        nombres=viajero.nombres,
        apellidos=viajero.apellidos,
        fecha_nacimiento=viajero.fecha_nacimiento,
        genero=viajero.genero,
        telefono=viajero.telefono,
        email=viajero.email,
        contacto_nombre=viajero.contacto_nombre,
        contacto_telefono=viajero.contacto_telefono,
    )


def _bloquear_vuelo(db: Session, vuelo_id: int) -> None:
    """Serializa las ventas del vuelo con un lock de asesoría (RF-42, HU-16).

    No bloquea la fila de `vuelos`, que es de otro módulo: las ventas compiten entre sí por las
    sillas y con la cancelación y la edición del vuelo, que toman este mismo lock antes que la
    fila (`bloquear_ventas_de_vuelo`). El lock se libera al terminar la transacción.
    """
    db.execute(
        text("SELECT pg_advisory_xact_lock(:clave, :vuelo_id)"),
        {"clave": _CLAVE_LOCK_VUELOS, "vuelo_id": vuelo_id},
    )


def _bloquear_vuelos(db: Session, vuelo_ids: Collection[int]) -> None:
    """Locks de asesoría de varios vuelos, en orden de id (ver `_CLAVE_LOCK_VUELOS`).

    El orden fijo evita que dos ventas con los mismos dos vuelos se esperen la una a la otra.
    """
    for vuelo_id in sorted(set(vuelo_ids)):
        _bloquear_vuelo(db, vuelo_id)


def _exigir_vuelos_programados(db: Session, vuelo_ids: Sequence[int], momento: datetime) -> None:
    """HU-16: no se cobra una venta abierta de un vuelo que ya no está programado.

    Se llama con los locks de los vuelos tomados. La cancelación anula lo pendiente bajo el
    mismo lock, así que solo atrapa datos que quedaron inconsistentes antes de este cambio.
    """
    from app.modules.vuelos import service as vuelos_service

    for vuelo_id in vuelo_ids:
        try:
            detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo_id, ahora=momento)
        except NoEncontrado:
            raise VueloNoDisponible() from None
        if detalle.vuelo.estado != "programado":
            raise VueloNoDisponible()


def _bloquear_y_validar_tramos(db: Session, datos: ViajeEntrada, momento: datetime) -> list:
    """Bloquea los vuelos en orden de id y valida que se vendan (HU-24).

    El vuelo se lee después del lock: si una cancelación lo tenía, ya confirmó y aquí se ve
    `cancelado` (HU-16).
    """
    from app.modules.vuelos import service as vuelos_service

    _bloquear_vuelos(db, [tramo.vuelo_id for tramo in datos.tramos])

    detalles = []
    for indice, tramo in enumerate(datos.tramos):
        try:
            detalle = vuelos_service.obtener_vuelo_detalle(db, tramo.vuelo_id, ahora=momento)
        except NoEncontrado:
            raise _vuelo_no_disponible(indice) from None
        if detalle.vuelo.estado != "programado":
            raise _vuelo_no_disponible(indice)
        if momento >= vuelos_service.limite_de_venta(detalle.vuelo.tipo, detalle.vuelo.salida):
            raise _fuera_de_plazo(indice, detalle.vuelo)
        detalles.append(detalle)
    return detalles


def _vuelo_no_disponible(indice: int) -> VueloNoDisponible:
    return VueloNoDisponible(
        campos={f"tramos.{indice}.vuelo_id": "El vuelo no existe o ya no está programado."}
    )


def _fuera_de_plazo(indice: int, vuelo: object) -> FueraDePlazo:
    reglas = get_settings()
    horas = {
        "nacional": reglas.limite_venta_nacional_horas,
        "internacional": reglas.limite_venta_internacional_horas,
    }
    otro = "internacional" if vuelo.tipo == "nacional" else "nacional"
    return FueraDePlazo(
        f"La venta de {vuelo.codigo} ya cerró: cierra {_en_horas(horas[vuelo.tipo])} antes "
        f"de la salida ({_en_horas(horas[otro])} si es {otro}).",
        campos={f"tramos.{indice}.vuelo_id": "Ya no se puede reservar ni comprar."},
    )


def _en_horas(horas: int) -> str:
    return f"{horas} hora" if horas == 1 else f"{horas} horas"


def _mensaje_bloqueo_vencido() -> str:
    minutos = get_settings().bloqueo_compra_minutos
    return (
        f"Las sillas se liberaron porque pasaron {minutos} "
        f"{'minuto' if minutos == 1 else 'minutos'} sin confirmar. Vuelve a empezar la compra."
    )


def _validar_regreso(detalles: list) -> None:
    """RF-28: el regreso sale del destino de la ida, estrictamente después de su llegada y es

    otro vuelo. La comparación es estricta (`<=`) como en la búsqueda de regresos (HU-21): no se
    puede abordar un vuelo en el mismo instante en que aterriza el de ida.
    """
    if len(detalles) != 2:
        return
    ida, regreso = detalles
    if (
        regreso.vuelo.id == ida.vuelo.id
        or regreso.vuelo.origen_codigo != ida.vuelo.destino_codigo
        or regreso.vuelo.salida <= ida.vuelo.llegada
    ):
        raise RegresoInvalido(
            f"El regreso debe salir de {ida.destino.nombre} después de la llegada de la ida.",
            campos={"tramos.1.vuelo_id": "Elige un regreso que salga después de tu llegada."},
        )


def _insertar_transaccion(
    db: Session,
    usuario_id: int,
    datos: ViajeEntrada,
    detalles: list,
    momento: datetime,
    *,
    tipo: Literal["compra", "reserva"],
    estado: str,
    vence_en: datetime | None,
    bloqueo_hasta: datetime | None,
    estado_tiquete: EstadoTiquete,
) -> Transaccion:
    """Crea la transacción y reintenta la asignación si otra petición tomó las sillas (RF-42)."""
    for intento in range(_INTENTOS_DE_ASIGNACION):
        try:
            with db.begin_nested():
                transaccion = _crear_transaccion(
                    db,
                    usuario_id,
                    datos,
                    detalles,
                    momento,
                    tipo=tipo,
                    estado=estado,
                    vence_en=vence_en,
                    bloqueo_hasta=bloqueo_hasta,
                    estado_tiquete=estado_tiquete,
                )
            return transaccion
        except IntegrityError as error:
            restriccion = _restriccion_de(error)
            if restriccion == "uq_tiquetes_vuelo_documento_activo":
                # Otra petición tomó el documento: se vuelve a validar para llenar `campos`.
                viajeros = [_a_viajero_para_validar(viajero) for viajero in datos.viajeros]
                for detalle in detalles:
                    validar_documentos_en_vuelo(db, detalle.vuelo.id, viajeros)
                raise ViajeroDuplicado() from None
            if restriccion == _RESTRICCION_CODIGO:
                # Colisión de código (1 en mil millones): se genera otro en el siguiente intento.
                if intento == _INTENTOS_DE_ASIGNACION - 1:
                    raise
                continue
            if (
                restriccion != "uq_tiquetes_vuelo_silla_activa"
                or intento == _INTENTOS_DE_ASIGNACION - 1
            ):
                raise
    raise AssertionError("No se pudo crear el viaje.")


def _crear_transaccion(
    db: Session,
    usuario_id: int,
    datos: ViajeEntrada,
    detalles: list,
    momento: datetime,
    *,
    tipo: Literal["compra", "reserva"],
    estado: str,
    vence_en: datetime | None,
    bloqueo_hasta: datetime | None,
    estado_tiquete: EstadoTiquete,
) -> Transaccion:
    from app.modules.vuelos import service as vuelos_service

    transaccion = Transaccion(
        cliente_id=usuario_id,
        tipo=tipo,
        estado=estado,
        codigo=_nuevo_codigo(db),
        vence_en=vence_en,
        bloqueo_hasta=bloqueo_hasta,
    )
    db.add(transaccion)
    db.flush()

    tramos: dict[tuple[int, Clase], Tramo] = {}
    for indice, detalle in enumerate(detalles):
        for clase in ("primera", "economica"):
            if not any(viajero.clases[indice] == clase for viajero in datos.viajeros):
                continue
            tramo = Tramo(
                transaccion_id=transaccion.id,
                vuelo_id=detalle.vuelo.id,
                clase=clase,
                precio=vuelos_service.precio_vigente(
                    db, detalle.vuelo.id, clase, ahora=momento
                ).precio,
                orden=indice + 1,
            )
            db.add(tramo)
            db.flush()
            tramos[(indice, clase)] = tramo

    sillas: list[dict[int, int]] = [{} for _ in datos.viajeros]
    for indice, detalle in enumerate(detalles):
        for clase in ("primera", "economica"):
            indices = [
                i for i, viajero in enumerate(datos.viajeros) if viajero.clases[indice] == clase
            ]
            if not indices:
                continue
            ocupadas = set(
                db.scalars(
                    select(Tiquete.numero_silla).where(
                        Tiquete.vuelo_id == detalle.vuelo.id,
                        Tiquete.estado.in_(ESTADOS_TIQUETE_ACTIVOS),
                    )
                )
            )
            numeros = asignar_sillas(
                detalle.vuelo.tipo, clase, ocupadas, len(indices), random.SystemRandom()
            )
            for posicion, numero in zip(indices, numeros, strict=True):
                sillas[posicion][indice] = numero

    for posicion, datos_viajero in enumerate(datos.viajeros):
        viajero = Viajero(
            transaccion_id=transaccion.id,
            tipo_documento=datos_viajero.tipo_documento,
            numero_documento=datos_viajero.numero_documento,
            nombres=datos_viajero.nombres,
            apellidos=datos_viajero.apellidos,
            fecha_nacimiento=datos_viajero.fecha_nacimiento,
            genero=datos_viajero.genero,
            telefono=datos_viajero.telefono,
            email=datos_viajero.email,
            contacto_nombre=datos_viajero.contacto_nombre,
            contacto_telefono=datos_viajero.contacto_telefono,
        )
        db.add(viajero)
        db.flush()
        for indice in range(len(detalles)):
            clase = datos_viajero.clases[indice]
            tramo = tramos[(indice, clase)]
            db.add(
                Tiquete(
                    tramo_id=tramo.id,
                    viajero_id=viajero.id,
                    vuelo_id=tramo.vuelo_id,
                    numero_silla=sillas[posicion][indice],
                    estado=estado_tiquete,
                    tipo_documento=viajero.tipo_documento,
                    numero_documento=viajero.numero_documento,
                )
            )
    db.flush()
    return transaccion


def _nuevo_codigo(db: Session) -> str:
    """RF-39: código alfanumérico único de 6 caracteres; se genera al reservar o comprar."""
    while True:
        codigo = "".join(secrets.choice(_CODIGO_ALFABETO) for _ in range(_CODIGO_LARGO))
        if db.scalar(select(Transaccion.id).where(Transaccion.codigo == codigo)) is None:
            return codigo


def _restriccion_de(error: IntegrityError) -> str:
    """Nombre de la restricción que falló, para distinguir una silla de un documento."""
    origen = getattr(error, "orig", None)
    diagnostico = getattr(origen, "diag", None)
    return getattr(diagnostico, "constraint_name", None) or ""


def _cambiar_estado_de_tiquetes(db: Session, transaccion_id: int, estado: EstadoTiquete) -> None:
    """Pasa todos los tiquetes de la transacción a `estado` (libera sillas o documentos)."""
    tramos = select(Tramo.id).where(Tramo.transaccion_id == transaccion_id)
    db.execute(update(Tiquete).where(Tiquete.tramo_id.in_(tramos)).values(estado=estado))


def _encolar_aviso(db: Session, transaccion: Transaccion, asunto: str, texto: str) -> None:
    """Encola un correo al cliente de la transacción, si la cuenta todavía existe."""
    correo = _correo_del_cliente(db, transaccion.cliente_id)
    if correo is not None:
        encolar_correo(db, correo, asunto, texto)


def _correo_del_cliente(db: Session, cliente_id: int) -> str | None:
    from app.modules.usuarios import service as usuarios_service

    try:
        return usuarios_service.obtener_perfil(db, cliente_id).email
    except (NoAutenticado, NoEncontrado):
        return None


def _vuelo_viaje(detalle: object) -> VueloViaje:
    """Forma pública del vuelo dentro de una reserva o compra."""
    vuelo = detalle.vuelo
    return VueloViaje(
        id=vuelo.id,
        codigo=vuelo.codigo,
        tipo=vuelo.tipo,
        origen=CiudadViaje(
            codigo=detalle.origen.codigo,
            nombre=detalle.origen.nombre,
            zona_horaria=detalle.origen.zona_horaria,
        ),
        destino=CiudadViaje(
            codigo=detalle.destino.codigo,
            nombre=detalle.destino.nombre,
            zona_horaria=detalle.destino.zona_horaria,
        ),
        salida=vuelo.salida,
        llegada=vuelo.llegada,
        duracion_minutos=vuelo.duracion_minutos,
        estado=vuelo.estado,
    )


# RF-37, RNF-18: el planificador vence las reservas cada minuto, también al arrancar.
registrar_tarea(NOMBRE_TAREA_VENCER, vencer_reservas, cada=timedelta(minutes=1))

# SUP-15, RNF-18: libera los bloqueos de las compras cada minuto, también al arrancar.
registrar_tarea(NOMBRE_TAREA_LIBERAR, liberar_bloqueos, cada=timedelta(minutes=1))

# RF-20, SUP-04, RNF-18: reembolsa lo que nadie decidió a tiempo, cada minuto desde el arranque.
registrar_tarea(NOMBRE_TAREA_REEMBOLSAR, reembolsar_sin_decision, cada=timedelta(minutes=1))
