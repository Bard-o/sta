"""Lógica de negocio del check-in (RF-49, RF-52, RF-53, RNF-13).

Las funciones públicas son el contrato que usan los endpoints de #184 y #185 y la cancelación
de compras de #182. Ninguna hace commit: corren dentro de la transacción de quien llama.

La ventana de check-in es pura y no depende de la base. El límite del check-in rápido se guarda
por IP en `consultas_checkin_fallidas`; `registrar_consulta_fallida` borra lo que ya salió de
la ventana antes de insertar el intento nuevo.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import DemasiadosIntentos
from app.modules.checkin.models import CambioDeSilla, Checkin, ConsultaCheckinFallida

# RF-49, SUP-23. Mientras #175 no ponga estas reglas en core/config.py, viven aquí.
HORAS_APERTURA = 24
HORAS_CIERRE = 1

# RNF-13: máximo de consultas fallidas por IP en una ventana deslizante.
MAX_CONSULTAS_FALLIDAS = 10
VENTANA_CONSULTAS = timedelta(minutes=10)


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
    """Ventana de check-in de un vuelo: abre 24 h antes y cierra 1 h antes (RF-49, SUP-23).

    `salida` debe ser una fecha y hora con zona horaria, como las que devuelve `vuelos`.
    """
    _exigir_zona_horaria(salida, "La salida del vuelo")
    return Ventana(
        apertura=salida - timedelta(hours=HORAS_APERTURA),
        cierre=salida - timedelta(hours=HORAS_CIERRE),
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
    if _consultas_en_ventana(db, clave, momento) >= MAX_CONSULTAS_FALLIDAS:
        _lanzar_demasiados_intentos(db, clave, momento)


def registrar_consulta_fallida(db: Session, ip: str, *, ahora: datetime | None = None) -> None:
    """Registra una consulta fallida y borra las que ya salieron de la ventana (RNF-13).

    No hace commit. Quien llama debe confirmar el registro antes de responder el error; si la
    petición se revierte, el intento no se cuenta. Se debe llamar solo después de una búsqueda
    que no encontró tiquetes para check-in.
    """
    momento = _ahora_utc(ahora)
    clave = _clave_de_ip(ip)
    db.execute(
        delete(ConsultaCheckinFallida).where(
            ConsultaCheckinFallida.creado_en <= momento - VENTANA_CONSULTAS
        )
    )
    db.add(ConsultaCheckinFallida(ip=clave, creado_en=momento))
    db.flush()


def _consultas_en_ventana(db: Session, ip: str, ahora: datetime) -> int:
    """Consultas fallidas de la IP dentro de la ventana deslizante."""
    return (
        db.scalar(
            select(func.count())
            .select_from(ConsultaCheckinFallida)
            .where(
                ConsultaCheckinFallida.ip == ip,
                ConsultaCheckinFallida.creado_en > ahora - VENTANA_CONSULTAS,
            )
        )
        or 0
    )


def _lanzar_demasiados_intentos(db: Session, ip: str, ahora: datetime) -> None:
    """429 con los segundos que faltan para que la IP vuelva a poder consultar."""
    primera = db.scalar(
        select(func.min(ConsultaCheckinFallida.creado_en)).where(
            ConsultaCheckinFallida.ip == ip,
            ConsultaCheckinFallida.creado_en > ahora - VENTANA_CONSULTAS,
        )
    )
    if primera is None:
        segundos = int(VENTANA_CONSULTAS.total_seconds())
    else:
        segundos = max(1, math.ceil((primera + VENTANA_CONSULTAS - ahora).total_seconds()))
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
