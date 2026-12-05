"""Lógica de negocio del check-in (RF-49, RF-52, RF-53, RNF-13).

Las funciones públicas son el contrato que usan los endpoints de #184 y #185 y la cancelación
de compras de #182. Ninguna hace commit: corren dentro de la transacción de quien llama.

La ventana de check-in es pura y no depende de la base. El límite del check-in rápido se guarda
por IP en `consultas_checkin_fallidas`; `registrar_consulta_fallida` borra lo que ya salió de
la ventana antes de insertar el intento nuevo.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import jwt
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import archivos
from app.core.config import constantes_desde_configuracion, get_settings
from app.core.errors import (
    Conflicto,
    DatosInvalidos,
    DemasiadosIntentos,
    NoEncontrado,
    SinPermiso,
)
from app.core.mail import Adjunto, encolar_correo
from app.modules.checkin import pasabordo
from app.modules.checkin.models import CambioDeSilla, Checkin, ConsultaCheckinFallida
from app.modules.checkin.schemas import (
    CambioSillaSalida,
    CheckinCompra,
    CheckinSalida,
    CiudadCheckin,
    ConsultaCheckinEntrada,
    ConsultaCheckinSalida,
    EstadoVentana,
    MapaSillas,
    Pasabordo,
    ReenvioPasabordo,
    SillaCabina,
    TiqueteCheckin,
    VentanaCheckin,
    VueloCheckin,
    VueloCheckinTiquetes,
)

# RF-49, SUP-23 y RNF-13: reglas de core/config.py (RNF-23), leídas en cada acceso.
# - HORAS_APERTURA / HORAS_CIERRE: el check-in abre 24 h y cierra 1 h antes de la salida.
# - MAX_CONSULTAS_FALLIDAS / VENTANA_CONSULTAS: 10 consultas fallidas por IP en 10 minutos.
# Son de solo lectura (asignarlas lanza AttributeError; en tests, `cambiar_reglas`). Dentro de este
# módulo se usa get_settings(): el nombre suelto no existe.
constantes_desde_configuracion(
    __name__,
    HORAS_APERTURA="apertura_checkin_horas",
    HORAS_CIERRE="cierre_checkin_horas",
    MAX_CONSULTAS_FALLIDAS="consultas_checkin_fallidas_max",
    VENTANA_CONSULTAS="ventana_consultas_checkin",
)


@dataclass(frozen=True)
class Ventana:
    """Ventana de check-in de un vuelo (RF-49, SUP-23).

    Los bordes son [apertura, cierre): el check-in abre exactamente a la hora de apertura y
    deja de estar disponible al llegar a la hora de cierre.
    """

    apertura: datetime
    cierre: datetime

    def abierta_en(self, ahora: datetime) -> bool:
        """True si `ahora` está dentro de la ventana; los bordes son los del contrato."""
        return self.apertura <= ahora < self.cierre


def ventana_de_checkin(salida: datetime) -> Ventana:
    """Ventana de check-in de un vuelo: por defecto abre 24 h antes y cierra 1 h antes.

    RF-49, SUP-23; los valores salen de la configuración (RNF-23).

    `salida` debe ser una fecha y hora con zona horaria, como las que devuelve `vuelos`.
    """
    _exigir_zona_horaria(salida, "La salida del vuelo")
    reglas = get_settings()
    return Ventana(
        apertura=salida - timedelta(hours=reglas.apertura_checkin_horas),
        cierre=salida - timedelta(hours=reglas.cierre_checkin_horas),
    )


def tiquetes_con_checkin(db: Session, tiquete_ids: Sequence[int]) -> set[int]:
    """Ids de los tiquetes que ya tienen check-in (HU-37, HU-38, RF-49).

    La llama `reservas` para rechazar la cancelación de un tiquete con check-in (HU-34) y para
    las acciones del histórico. No filtra estados: quien llama pasa solo los tiquetes que le
    interesan.
    """
    ids = set(tiquete_ids)
    if not ids:
        return set()
    return set(db.scalars(select(Checkin.tiquete_id).where(Checkin.tiquete_id.in_(ids))))


def cambio_de_silla_usado(db: Session, tiquete_id: int) -> bool:
    """True si el tiquete ya gastó su único cambio de silla (HU-39, RF-53, SUP-27)."""
    return (
        db.scalar(select(CambioDeSilla.id).where(CambioDeSilla.tiquete_id == tiquete_id))
        is not None
    )


def verificar_limite_de_consultas(db: Session, ip: str, *, ahora: datetime | None = None) -> None:
    """Rechaza la consulta si la IP alcanzó el máximo de fallidas en la ventana (RNF-13).

    Lanza `DemasiadosIntentos` (429 `demasiados_intentos`) con `Retry-After`: los segundos que
    faltan para que la fallida más antigua salga de la ventana. Se debe llamar antes de buscar,
    para que la consulta número 11 se rechace sin ejecutar la búsqueda.
    """
    momento = _ahora_utc(ahora)
    clave = _clave_de_ip(ip)
    if _consultas_en_ventana(db, clave, momento) >= get_settings().consultas_checkin_fallidas_max:
        _lanzar_demasiados_intentos(db, clave, momento)


def registrar_consulta_fallida(db: Session, ip: str, *, ahora: datetime | None = None) -> None:
    """Registra una consulta fallida y borra las que ya salieron de la ventana (RNF-13).

    No hace commit. Quien llama debe confirmar el registro antes de responder el error; si la
    petición se revierte, el intento no se cuenta. Se debe llamar solo después de una búsqueda
    que no encontró tiquetes para check-in.
    """
    momento = _ahora_utc(ahora)
    clave = _clave_de_ip(ip)
    ventana = get_settings().ventana_consultas_checkin
    db.execute(
        delete(ConsultaCheckinFallida).where(ConsultaCheckinFallida.creado_en <= momento - ventana)
    )
    db.add(ConsultaCheckinFallida(ip=clave, creado_en=momento))
    db.flush()


def _consultas_en_ventana(db: Session, ip: str, ahora: datetime) -> int:
    """Consultas fallidas de la IP dentro de la ventana deslizante."""
    ventana = get_settings().ventana_consultas_checkin
    return (
        db.scalar(
            select(func.count())
            .select_from(ConsultaCheckinFallida)
            .where(
                ConsultaCheckinFallida.ip == ip,
                ConsultaCheckinFallida.creado_en > ahora - ventana,
            )
        )
        or 0
    )


def _lanzar_demasiados_intentos(db: Session, ip: str, ahora: datetime) -> None:
    """429 con los segundos que faltan para que la IP vuelva a poder consultar."""
    ventana = get_settings().ventana_consultas_checkin
    primera = db.scalar(
        select(func.min(ConsultaCheckinFallida.creado_en)).where(
            ConsultaCheckinFallida.ip == ip,
            ConsultaCheckinFallida.creado_en > ahora - ventana,
        )
    )
    if primera is None:
        segundos = int(ventana.total_seconds())
    else:
        segundos = max(1, math.ceil((primera + ventana - ahora).total_seconds()))
    minutos = max(1, math.ceil(segundos / 60))
    unidad = "minuto" if minutos == 1 else "minutos"
    raise DemasiadosIntentos(
        mensaje=(
            f"Hiciste demasiadas consultas de check-in. Intenta de nuevo en {minutos} {unidad}."
        ),
        headers={"Retry-After": str(segundos)},
    )


def _ahora_utc(ahora: datetime | None) -> datetime:
    momento = ahora or datetime.now(UTC)
    _exigir_zona_horaria(momento, "La hora actual")
    return momento


def _exigir_zona_horaria(momento: datetime, nombre: str) -> None:
    if momento.tzinfo is None or momento.utcoffset() is None:
        raise ValueError(f"{nombre} debe incluir zona horaria.")


def _clave_de_ip(ip: str) -> str:
    if not isinstance(ip, str) or not ip.strip():
        raise ValueError("La IP del cliente no puede estar vacía.")
    return ip.strip()


# ---------- Acceso del check-in rápido (HU-37) ----------

# Decisión 1 del contrato: JWT HS256, `aud="checkin"`, con los tiquetes de la consulta.
MINUTOS_DE_ACCESO = 30
_AUDIENCIA = "checkin"

_MENSAJE_SIN_TIQUETES = (
    "No encontramos tiquetes para hacer el check-in con esos datos. "
    "Revisa el código o el documento."
)
_MENSAJE_ACCESO_VENCIDO = (
    "Tu consulta de check-in venció. Vuelve a buscar con tu código de reserva o tu documento."
)
_MENSAJE_ELIGE = "Elige viajeros de tu consulta con el check-in pendiente."
_MENSAJE_CON_CHECKIN = "Un viajero ya hizo el check-in."
_MENSAJE_SIN_CHECKIN = "Este tiquete todavía no tiene check-in: no hay pasabordo para reenviar."


class SinTiquetesParaCheckin(NoEncontrado):
    """HU-37: la consulta no encontró tiquetes; no revela si el código existe."""

    codigo = "sin_tiquetes_para_checkin"
    mensaje = _MENSAJE_SIN_TIQUETES


class AccesoVencido(SinPermiso):
    """HU-37: el acceso del check-in rápido venció o fue adulterado (403, no 401)."""

    codigo = "acceso_vencido"
    mensaje = _MENSAJE_ACCESO_VENCIDO


class TiqueteConCheckin(Conflicto):
    """RF-49: el viajero ya tiene check-in."""

    codigo = "tiquete_con_checkin"
    mensaje = _MENSAJE_CON_CHECKIN


class CheckinCerrado(Conflicto):
    """RF-49: la ventana del vuelo no está abierta."""

    codigo = "checkin_cerrado"
    mensaje = "El check-in no está abierto."


class SinCheckin(Conflicto):
    """HU-40: se intenta reenviar un pasabordo que todavía no existe."""

    codigo = "sin_checkin"
    mensaje = _MENSAJE_SIN_CHECKIN


def crear_acceso(
    tiquete_ids: Iterable[int], *, ahora: datetime | None = None
) -> tuple[str, datetime]:
    """Entrega el acceso de 30 minutos y su vencimiento (HU-37, decisión 1 del contrato).

    Solo lleva los ids consultados: las confirmaciones y las sillas no pueden tocar otro
    tiquete con este token. No hace commit.
    """
    momento = _ahora_utc(ahora)
    ids = sorted(set(tiquete_ids))
    if not ids:
        raise ValueError("El acceso necesita al menos un tiquete.")
    vence = momento + timedelta(minutes=MINUTOS_DE_ACCESO)
    reglas = get_settings()
    token = jwt.encode(
        {
            "aud": _AUDIENCIA,
            "tiquete_ids": ids,
            "iat": momento,
            "exp": vence,
        },
        reglas.jwt_secret,
        algorithm=reglas.jwt_algorithm,
    )
    return token, vence


def leer_acceso(acceso: str) -> set[int]:
    """Ids de los tiquetes del acceso; `403 acceso_vencido` si venció o no es válido."""
    reglas = get_settings()
    try:
        datos = jwt.decode(
            acceso.strip(),
            reglas.jwt_secret,
            algorithms=[reglas.jwt_algorithm],
            audience=_AUDIENCIA,
            options={"require": ["aud", "exp", "iat", "tiquete_ids"]},
        )
        ids = datos["tiquete_ids"]
        if (
            not isinstance(ids, list)
            or not ids
            or not all(
                isinstance(tiquete_id, int) and not isinstance(tiquete_id, bool) and tiquete_id > 0
                for tiquete_id in ids
            )
        ):
            raise ValueError
        return set(ids)
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise AccesoVencido() from None


# ---------- Consultas del check-in rápido (HU-37) ----------


def consultar_checkin(
    db: Session,
    datos: ConsultaCheckinEntrada,
    ip: str,
    *,
    ahora: datetime | None = None,
) -> ConsultaCheckinSalida | None:
    """Busca los viajeros y entrega el acceso de la consulta (HU-37, RF-49, RF-50, RNF-13).

    Devuelve `None` cuando no hay tiquetes para el check-in; quien llama registra la consulta
    fallida y confirma ese registro antes de responder `404 sin_tiquetes_para_checkin` (el
    service no hace commit). El límite por IP se verifica antes de buscar.
    """
    from app.modules.reservas import service as reservas_service

    momento = _ahora_utc(ahora)
    verificar_limite_de_consultas(db, ip, ahora=momento)

    if datos.codigo is not None:
        tiquetes = reservas_service.tiquetes_por_codigo(db, datos.codigo)
        incluir_codigo = True
    else:
        # El router valida que vengan ambos; si no, no se llega aquí.
        tiquetes = reservas_service.tiquetes_por_documento(
            db, datos.tipo_documento or "", datos.numero_documento or ""
        )
        incluir_codigo = False
        tiquetes = [
            tiquete
            for tiquete in tiquetes
            if ventana_de_checkin(tiquete.salida).abierta_en(momento)
        ]

    if not tiquetes:
        return None

    acceso, vence = crear_acceso((tiquete.id for tiquete in tiquetes), ahora=momento)
    return ConsultaCheckinSalida(
        acceso=acceso,
        acceso_vence_en=vence,
        vuelos=_vuelos_de(db, tiquetes, momento=momento, incluir_codigo=incluir_codigo),
    )


def cambios_de_silla_usados(db: Session, tiquete_ids: Sequence[int]) -> set[int]:
    """Ids que ya gastaron su único cambio de silla, en una sola consulta (HU-39, RF-53)."""
    ids = set(tiquete_ids)
    if not ids:
        return set()
    return set(
        db.scalars(select(CambioDeSilla.tiquete_id).where(CambioDeSilla.tiquete_id.in_(ids)))
    )


# ---------- Mapa y cambio de silla (HU-39) ----------

_MENSAJE_SILLA_CON_CHECKIN = "Este viajero ya hizo el check-in: su silla ya no se cambia."
_MENSAJE_CAMBIO_DE_SILLA_USADO = (
    "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes."
)
_MENSAJE_SILLA_DE_OTRA_CLASE = "Elige una silla de tu clase."


class CambioDeSillaUsado(Conflicto):
    """RF-53, SUP-27: el viajero ya gastó su único cambio de silla del vuelo."""

    codigo = "cambio_de_silla_usado"
    mensaje = _MENSAJE_CAMBIO_DE_SILLA_USADO


def mapa_de_sillas(
    db: Session,
    tiquete_id: int,
    *,
    cliente_id: int | None = None,
    permitidos: set[int] | None = None,
    ahora: datetime | None = None,
) -> MapaSillas:
    """Mapa del vuelo del tiquete con las sillas ocupadas de las dos clases (HU-39, RF-54).

    Autoriza por `permitidos` (los ids del acceso del check-in rápido) o, si no hay acceso, por
    `cliente_id` comparando `TiqueteDeViaje.cliente_id` sin locks. Un tiquete ajeno o inexistente
    responde `404`. El mapa se puede leer aunque el check-in ya esté hecho o la ventana esté
    cerrada: el frontend decide con `checkin` y `ventana`.
    """
    from app.modules.reservas import service as reservas_service

    momento = _ahora_utc(ahora)
    tiquete = _tiquete_de_la_persona(db, tiquete_id, cliente_id=cliente_id, permitidos=permitidos)
    detalle = _detalle_de_vuelo(db, tiquete.vuelo_id, {})
    ocupadas = reservas_service.sillas_ocupadas(db, tiquete.vuelo_id)
    ocupadas.discard(tiquete.numero_silla)
    return MapaSillas(
        tiquete_id=tiquete.id,
        nombres=tiquete.nombres,
        apellidos=tiquete.apellidos,
        vuelo=_vuelo_checkin(detalle),
        clase=tiquete.clase,
        silla_actual=SillaCabina(silla=tiquete.silla, numero_silla=tiquete.numero_silla),
        ocupadas=[_silla_de_cabina(detalle.vuelo, numero) for numero in sorted(ocupadas)],
        cambio_disponible=not cambio_de_silla_usado(db, tiquete.id),
        checkin=bool(tiquetes_con_checkin(db, [tiquete.id])),
        ventana=_ventana_checkin(ventana_de_checkin(tiquete.salida), momento),
    )


def cambiar_silla(
    db: Session,
    tiquete_id: int,
    numero_silla: int,
    *,
    cliente_id: int | None = None,
    permitidos: set[int] | None = None,
    ahora: datetime | None = None,
) -> CambioSillaSalida:
    """Cambia la silla o confirma la actual, en el orden del contrato (HU-39, RF-53).

    Valida el check-in, la ventana y el cambio usado antes de llamar a
    `reservas.service.cambiar_silla`, que hace la validación de clase y la carrera por la silla
    con sus locks. El movimiento y el registro del cambio van en el mismo savepoint: si la base
    rechaza el segundo cambio del tiquete, la silla vuelve a quedar como estaba.
    """
    from app.modules.reservas import service as reservas_service

    momento = _ahora_utc(ahora)
    tiquete = _tiquete_de_la_persona(db, tiquete_id, cliente_id=cliente_id, permitidos=permitidos)
    if tiquete.id in tiquetes_con_checkin(db, [tiquete.id]):
        raise TiqueteConCheckin(_MENSAJE_SILLA_CON_CHECKIN)

    ventana = ventana_de_checkin(tiquete.salida)
    if momento >= ventana.cierre:
        _lanzar_checkin_cerrado(tiquete, ventana, momento)

    cambio_disponible = not cambio_de_silla_usado(db, tiquete.id)
    actual = SillaCabina(silla=tiquete.silla, numero_silla=tiquete.numero_silla)
    if numero_silla == tiquete.numero_silla:
        return CambioSillaSalida(
            tiquete_id=tiquete.id,
            silla=actual,
            cambiada=False,
            cambio_disponible=cambio_disponible,
        )
    if not cambio_disponible:
        raise CambioDeSillaUsado()

    detalle = _detalle_de_vuelo(db, tiquete.vuelo_id, {})
    try:
        with db.begin_nested():
            actualizado = reservas_service.cambiar_silla(
                db, tiquete.id, numero_silla, ahora=momento
            )
            db.add(
                CambioDeSilla(
                    tiquete_id=tiquete.id,
                    silla_anterior=tiquete.numero_silla,
                    silla_nueva=numero_silla,
                    realizado_en=momento,
                )
            )
            db.flush()
    except reservas_service.SillaOcupada:
        silla = _silla_de_cabina(detalle.vuelo, numero_silla)
        raise reservas_service.SillaOcupada(
            mensaje=f"La silla {silla.silla} acaba de ser ocupada por otro viajero. Elige otra."
        ) from None
    except reservas_service.SillaDeOtraClase:
        raise reservas_service.SillaDeOtraClase(
            campos={"numero_silla": _MENSAJE_SILLA_DE_OTRA_CLASE}
        ) from None
    except IntegrityError as error:
        if _restriccion_de(error) == "uq_cambios_de_silla_tiquete_id":
            raise CambioDeSillaUsado() from None
        raise

    return CambioSillaSalida(
        tiquete_id=actualizado.id,
        silla=SillaCabina(silla=actualizado.silla, numero_silla=actualizado.numero_silla),
        cambiada=True,
        cambio_disponible=False,
    )


def _tiquete_de_la_persona(
    db: Session,
    tiquete_id: int,
    *,
    cliente_id: int | None,
    permitidos: set[int] | None,
) -> Any:
    """Tiquete pagado que la persona puede ver: el del acceso o el de su sesión (HU-39)."""
    from app.modules.reservas import service as reservas_service

    tiquete = reservas_service.obtener_tiquete(db, tiquete_id)
    if permitidos is not None:
        if tiquete_id not in permitidos:
            raise NoEncontrado()
    elif cliente_id is None or tiquete.cliente_id != cliente_id:
        raise NoEncontrado()
    return tiquete


def _silla_de_cabina(vuelo: Any, numero_silla: int) -> SillaCabina:
    """Convierte el número interno a fila y letra, con la clase que le toca por capacidad."""
    from app.modules.vuelos import service as vuelos_service

    clase = "primera" if numero_silla <= vuelo.capacidad_primera else "economica"
    return SillaCabina(
        silla=vuelos_service.nombre_de_silla(vuelo.tipo, clase, numero_silla),
        numero_silla=numero_silla,
    )


def _restriccion_de(error: IntegrityError) -> str:
    """Nombre de la restricción que falló, para distinguir el cambio usado de otro error."""
    origen = getattr(error, "orig", None)
    diagnostico = getattr(origen, "diag", None)
    return getattr(diagnostico, "constraint_name", None) or ""


# ---------- Check-in desde la cuenta (HU-38) ----------


def obtener_checkin_de_compra(
    db: Session,
    cliente_id: int,
    compra_id: int,
    *,
    ahora: datetime | None = None,
) -> CheckinCompra:
    """Viajeros pagados de una compra del cliente, con la ventana de cada vuelo (HU-38).

    La propiedad se decide comparando `TiqueteDeViaje.cliente_id`, sin tomar locks de la compra
    (decisión del contrato): así no se cruza con una cancelación simultánea. Una compra que no
    es del cliente o que no tiene tiquetes pagados responde `404 no_encontrado`.
    """
    momento = _ahora_utc(ahora)
    tiquetes = _tiquetes_de_compra_del_cliente(db, cliente_id, compra_id)
    return CheckinCompra(
        compra_id=compra_id,
        codigo=tiquetes[0].codigo,
        vuelos=_vuelos_de(db, tiquetes, momento=momento, incluir_codigo=True),
    )


def hacer_checkin_de_compra(
    db: Session,
    cliente_id: int,
    compra_id: int,
    tiquete_ids: list[int],
    *,
    ahora: datetime | None = None,
) -> CheckinSalida:
    """Hace el check-in de los viajeros elegidos de una compra del cliente (HU-38).

    Valida en el orden del contrato: la compra (404) ya se comprobó al leer sus tiquetes, luego
    los ids (`422`), el check-in existente (`409 tiquete_con_checkin`) y la ventana
    (`409 checkin_cerrado`). Todo o nada (RNF-17).
    """
    momento = _ahora_utc(ahora)
    tiquetes = _tiquetes_de_compra_del_cliente(db, cliente_id, compra_id)
    por_id = {tiquete.id: tiquete for tiquete in tiquetes}
    _validar_seleccion(tiquete_ids, set(por_id))
    elegidos = [por_id[tiquete_id] for tiquete_id in tiquete_ids]
    _validar_estado(db, elegidos, momento)
    return _hacer_checkin(db, elegidos, momento)


# ---------- Confirmación del check-in rápido (HU-37) ----------


def confirmar_checkin(
    db: Session,
    tiquete_ids: list[int],
    permitidos: set[int],
    *,
    ahora: datetime | None = None,
) -> CheckinSalida:
    """Hace el check-in de los viajeros del acceso y entrega sus pasabordos (HU-37, RF-51/52).

    `permitidos` son los ids del acceso. El orden del contrato es `422` (id ajeno o repetido),
    `409 tiquete_con_checkin` y `409 checkin_cerrado`. Todo o nada (RNF-17).
    """
    from app.modules.reservas import service as reservas_service

    momento = _ahora_utc(ahora)
    _validar_seleccion(tiquete_ids, permitidos)
    tiquetes = [reservas_service.obtener_tiquete(db, tiquete_id) for tiquete_id in tiquete_ids]
    _validar_estado(db, tiquetes, momento)
    return _hacer_checkin(db, tiquetes, momento)


# ---------- Reenvío del pasabordo (HU-40) ----------


def reenviar_pasabordo(
    db: Session,
    cliente_id: int,
    tiquete_id: int,
) -> ReenvioPasabordo:
    """Reenvía el PDF guardado al correo del viajero (HU-40, RF-54).

    Se manda el mismo archivo que se generó en el check-in (decisión del contrato): no se vuelve
    a generar. Un tiquete ajeno o inexistente responde `404`; sin check-in, `409 sin_checkin`.
    """
    from app.modules.reservas import service as reservas_service

    tiquete = reservas_service.obtener_tiquete(db, tiquete_id)
    if tiquete.cliente_id != cliente_id:
        raise NoEncontrado()

    checkin = db.scalar(select(Checkin).where(Checkin.tiquete_id == tiquete_id))
    if checkin is None:
        raise SinCheckin()

    contenido = archivos.leer(checkin.pasabordo_clave)
    detalle = _detalle_de_vuelo(db, tiquete.vuelo_id, {})
    _encolar_pasabordo(db, tiquete, detalle, contenido)
    return ReenvioPasabordo(
        tiquete_id=tiquete.id,
        correo_enmascarado=_enmascarar_correo(tiquete.email),
    )


# ---------- Construcción de las respuestas ----------


def _tiquetes_de_compra_del_cliente(db: Session, cliente_id: int, compra_id: int) -> list[Any]:
    """Tiquetes pagados de la compra; `404` si no hay o si alguno es de otro cliente."""
    from app.modules.reservas import service as reservas_service

    tiquetes = reservas_service.tiquetes_de_compra(db, compra_id)
    if not tiquetes or any(tiquete.cliente_id != cliente_id for tiquete in tiquetes):
        raise NoEncontrado()
    return tiquetes


def _vuelos_de(
    db: Session,
    tiquetes: Sequence[Any],
    *,
    momento: datetime,
    incluir_codigo: bool,
) -> list[VueloCheckinTiquetes]:
    """Agrupa por vuelo, ordenado por salida, y arma la ventana de cada uno (HU-37)."""
    con_checkin = tiquetes_con_checkin(db, [tiquete.id for tiquete in tiquetes])
    con_cambio = cambios_de_silla_usados(db, [tiquete.id for tiquete in tiquetes])
    detalles: dict[int, Any] = {}
    grupos: dict[int, tuple[VueloCheckin, VentanaCheckin, list[TiqueteCheckin]]] = {}

    for tiquete in sorted(
        tiquetes,
        key=lambda t: (t.salida, t.vuelo_id, t.numero_silla, t.id),
    ):
        detalle = _detalle_de_vuelo(db, tiquete.vuelo_id, detalles)
        ventana = ventana_de_checkin(tiquete.salida)
        grupo = grupos.get(tiquete.vuelo_id)
        if grupo is None:
            grupo = (
                _vuelo_checkin(detalle),
                _ventana_checkin(ventana, momento),
                [],
            )
            grupos[tiquete.vuelo_id] = grupo
        grupo[2].append(
            _tiquete_checkin(
                tiquete,
                incluir_codigo=incluir_codigo,
                checkin=tiquete.id in con_checkin,
                cambio_usado=tiquete.id in con_cambio,
            )
        )

    return [
        VueloCheckinTiquetes(vuelo=vuelo, ventana=ventana, tiquetes=tiquetes_del_grupo)
        for vuelo, ventana, tiquetes_del_grupo in grupos.values()
    ]


def _validar_seleccion(tiquete_ids: Sequence[int], permitidos: set[int]) -> None:
    """`422` si un id no es de la consulta o de la compra, o si se repite (HU-37, HU-38)."""
    if len(tiquete_ids) != len(set(tiquete_ids)) or any(
        tiquete_id not in permitidos for tiquete_id in tiquete_ids
    ):
        raise DatosInvalidos(campos={"tiquete_ids": _MENSAJE_ELIGE})


def _validar_estado(db: Session, tiquetes: Sequence[Any], momento: datetime) -> None:
    """`409 tiquete_con_checkin` y luego `409 checkin_cerrado`, en ese orden (HU-37, HU-38)."""
    if tiquetes_con_checkin(db, [tiquete.id for tiquete in tiquetes]):
        raise TiqueteConCheckin()
    for tiquete in tiquetes:
        ventana = ventana_de_checkin(tiquete.salida)
        if not ventana.abierta_en(momento):
            _lanzar_checkin_cerrado(tiquete, ventana, momento)


def _lanzar_checkin_cerrado(tiquete: Any, ventana: Ventana, momento: datetime) -> None:
    """`409 checkin_cerrado` con la hora local del origen (IU-05)."""
    if momento < ventana.apertura:
        borde, verbo = ventana.apertura, "abre"
    else:
        borde, verbo = ventana.cierre, "cerró"
    hora = borde.astimezone(ZoneInfo(tiquete.origen_zona_horaria)).strftime("%d/%m/%Y a las %H:%M")
    raise CheckinCerrado(mensaje=f"El check-in de {tiquete.vuelo_codigo} {verbo} el {hora}.")


def _hacer_checkin(db: Session, tiquetes: Sequence[Any], momento: datetime) -> CheckinSalida:
    """Inserta los check-in y solo después genera los PDF y encola los correos.

    El índice único `uq_checkins_tiquete_id` es la compuerta de la carrera: el insert va en un
    savepoint y, si otro proceso ganó, no se escribe ningún archivo ni se encola ningún correo.
    """
    claves = {tiquete.id: f"pasabordos/{tiquete.id}" for tiquete in tiquetes}
    try:
        with db.begin_nested():
            db.add_all(
                Checkin(
                    tiquete_id=tiquete.id,
                    pasabordo_clave=claves[tiquete.id],
                    realizado_en=momento,
                )
                for tiquete in tiquetes
            )
            db.flush()
    except IntegrityError:
        raise TiqueteConCheckin() from None

    detalles: dict[int, Any] = {}
    pasabordos: list[Pasabordo] = []
    for tiquete in tiquetes:
        detalle = _detalle_de_vuelo(db, tiquete.vuelo_id, detalles)
        contenido = pasabordo.generar_pasabordo(_datos_pasabordo(tiquete, detalle, momento))
        archivos.guardar(claves[tiquete.id], contenido)
        _encolar_pasabordo(db, tiquete, detalle, contenido)
        pasabordos.append(
            _pasabordo(
                tiquete,
                detalle,
                momento=momento,
            )
        )
    return CheckinSalida(pasabordos=pasabordos)


def _detalle_de_vuelo(db: Session, vuelo_id: int, cache: dict[int, Any]) -> Any:
    """Detalle público del vuelo, una sola vez por vuelo (códigos, tipo y nombres)."""
    if vuelo_id not in cache:
        from app.modules.vuelos import service as vuelos_service

        cache[vuelo_id] = vuelos_service.obtener_vuelo_detalle(db, vuelo_id)
    return cache[vuelo_id]


def _vuelo_checkin(detalle: Any) -> VueloCheckin:
    return VueloCheckin(
        id=detalle.vuelo.id,
        codigo=detalle.vuelo.codigo,
        tipo=detalle.vuelo.tipo,
        origen=CiudadCheckin(
            codigo=detalle.origen.codigo,
            nombre=detalle.origen.nombre,
            zona_horaria=detalle.origen.zona_horaria,
        ),
        destino=CiudadCheckin(
            codigo=detalle.destino.codigo,
            nombre=detalle.destino.nombre,
            zona_horaria=detalle.destino.zona_horaria,
        ),
        salida=detalle.vuelo.salida,
        llegada=detalle.vuelo.llegada,
        duracion_minutos=detalle.vuelo.duracion_minutos,
    )


def _ventana_checkin(ventana: Ventana, momento: datetime) -> VentanaCheckin:
    return VentanaCheckin(
        abre_en=ventana.apertura,
        cierra_en=ventana.cierre,
        estado=_estado_de_ventana(ventana, momento),
    )


def _estado_de_ventana(ventana: Ventana, momento: datetime) -> EstadoVentana:
    if momento < ventana.apertura:
        return "por_abrir"
    if momento >= ventana.cierre:
        return "cerrada"
    return "abierta"


def _tiquete_checkin(
    tiquete: Any,
    *,
    incluir_codigo: bool,
    checkin: bool,
    cambio_usado: bool,
) -> TiqueteCheckin:
    return TiqueteCheckin(
        id=tiquete.id,
        codigo_reserva=tiquete.codigo if incluir_codigo else None,
        nombres=tiquete.nombres,
        apellidos=tiquete.apellidos,
        tipo_documento=tiquete.tipo_documento,
        documento_enmascarado="****" + tiquete.numero_documento[-4:],
        clase=tiquete.clase,
        silla=tiquete.silla,
        numero_silla=tiquete.numero_silla,
        checkin=checkin,
        cambio_de_silla_usado=cambio_usado,
    )


def _pasabordo(
    tiquete: Any,
    detalle: Any,
    *,
    momento: datetime,
) -> Pasabordo:
    qr = pasabordo.contenido_qr(
        tiquete.codigo,
        tiquete.tipo_documento,
        tiquete.numero_documento,
        detalle.vuelo.codigo,
    )
    return Pasabordo(
        tiquete_id=tiquete.id,
        codigo_reserva=tiquete.codigo,
        nombres=tiquete.nombres,
        apellidos=tiquete.apellidos,
        tipo_documento=tiquete.tipo_documento,
        numero_documento=tiquete.numero_documento,
        vuelo=_vuelo_checkin(detalle),
        clase=tiquete.clase,
        silla=tiquete.silla,
        correo_enmascarado=_enmascarar_correo(tiquete.email),
        qr=qr,
        qr_imagen=pasabordo.imagen_qr(qr),
        checkin_en=momento,
    )


def _datos_pasabordo(tiquete: Any, detalle: Any, momento: datetime) -> pasabordo.DatosPasabordo:
    return pasabordo.DatosPasabordo(
        codigo_reserva=tiquete.codigo,
        nombres=tiquete.nombres,
        apellidos=tiquete.apellidos,
        tipo_documento=tiquete.tipo_documento,
        numero_documento=tiquete.numero_documento,
        vuelo_codigo=detalle.vuelo.codigo,
        origen_codigo=detalle.origen.codigo,
        origen_nombre=detalle.origen.nombre,
        origen_zona_horaria=detalle.origen.zona_horaria,
        destino_codigo=detalle.destino.codigo,
        destino_nombre=detalle.destino.nombre,
        destino_zona_horaria=detalle.destino.zona_horaria,
        salida=detalle.vuelo.salida,
        llegada=detalle.vuelo.llegada,
        duracion_minutos=detalle.vuelo.duracion_minutos,
        clase=tiquete.clase,
        silla=tiquete.silla,
        checkin_en=momento,
    )


def _encolar_pasabordo(db: Session, tiquete: Any, detalle: Any, contenido: bytes) -> None:
    """Encola el correo con el PDF del pasabordo (HU-37, HU-38, HU-40)."""
    asunto = f"Tu pasabordo {tiquete.codigo} - {detalle.vuelo.codigo}"
    texto = (
        f"Hola {tiquete.nombres},\n\n"
        f"Adjuntamos el pasabordo de tu vuelo {detalle.vuelo.codigo} de "
        f"{detalle.origen.nombre} a {detalle.destino.nombre}.\n"
        f"Sale el {_fecha_local(detalle.vuelo.salida, detalle.origen.zona_horaria)} "
        f"y tu silla es {tiquete.silla}.\n\n"
        "Presenta este documento y tu documento de identidad en el aeropuerto.\n\n"
        "AVIANCO"
    )
    encolar_correo(
        db,
        tiquete.email,
        asunto,
        texto,
        adjuntos=[
            Adjunto(
                f"pasabordo-{tiquete.codigo}-{tiquete.numero_documento}.pdf",
                "application/pdf",
                contenido,
            )
        ],
    )


def _fecha_local(momento: datetime, zona_horaria: str) -> str:
    return momento.astimezone(ZoneInfo(zona_horaria)).strftime("%d/%m/%Y a las %H:%M")


def _enmascarar_correo(correo: str) -> str:
    local, _, dominio = correo.partition("@")
    return f"{local[:1]}****@{dominio}"
