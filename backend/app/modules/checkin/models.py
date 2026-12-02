"""Modelos del módulo check-in (RF-49, RF-52, RF-53, RNF-13).

El check-in y el cambio de silla se guardan por tiquete con una restricción única: la base de
datos rechaza dos check-in o dos cambios del mismo tiquete aunque lleguen al mismo tiempo
(RF-53). El pasabordo no se guarda en la base: `pasabordo_clave` apunta al PDF que vive en
`app.core.archivos`, para que HU-40 reenvíe exactamente el mismo archivo (RF-52).

Las consultas fallidas del check-in rápido se registran por IP para aplicar el límite de
RNF-13. Son eventos de corta vida: el service borra las que ya salieron de la ventana.
"""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin


class Checkin(TimestampMixin, Base):
    """Check-in de un tiquete (HU-37, HU-38, RF-52).

    `realizado_en` es la hora del check-in en UTC; `pasabordo_clave` es la clave del PDF
    guardado con `app.core.archivos`. La clave se guarda para que el reenvío de HU-40 use el
    mismo archivo, sin volver a generarlo.

    El índice único sobre `tiquete_id` impide dos check-in del mismo tiquete (RF-53). La base
    lo hace valer aunque dos peticiones lleguen a la vez.
    """

    __tablename__ = "checkins"
    __table_args__ = (
        UniqueConstraint("tiquete_id", name="uq_checkins_tiquete_id"),
        UniqueConstraint("pasabordo_clave", name="uq_checkins_pasabordo_clave"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tiquete_id: Mapped[int] = mapped_column(ForeignKey("tiquetes.id", ondelete="CASCADE"))
    pasabordo_clave: Mapped[str] = mapped_column(String(255))
    realizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CambioDeSilla(TimestampMixin, Base):
    """Cambio de silla de un tiquete (HU-39, RF-53, SUP-27).

    Solo se registra cuando el viajero cambia de silla; confirmar la silla actual no consume
    el cambio y no crea una fila. Las sillas son los números internos de SUP-26 (1 a 150 o
    1 a 250); la capa que muestra el mapa los convierte a fila y letra.

    El índice único sobre `tiquete_id` implementa “un cambio por viajero y por vuelo”: la base
    ya impide dos tiquetes activos del mismo documento en un vuelo.
    """

    __tablename__ = "cambios_de_silla"
    __table_args__ = (
        UniqueConstraint("tiquete_id", name="uq_cambios_de_silla_tiquete_id"),
        CheckConstraint("silla_anterior > 0", name="silla_anterior_positiva"),
        CheckConstraint("silla_nueva > 0", name="silla_nueva_positiva"),
        CheckConstraint("silla_anterior <> silla_nueva", name="sillas_distintas"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tiquete_id: Mapped[int] = mapped_column(ForeignKey("tiquetes.id", ondelete="CASCADE"))
    silla_anterior: Mapped[int] = mapped_column(Integer)
    silla_nueva: Mapped[int] = mapped_column(Integer)
    realizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConsultaCheckinFallida(Base):
    """Consulta fallida del check-in rápido por IP (RNF-13).

    Es un registro de eventos, no una entidad del negocio: no lleva auditoría ni llave foránea.
    El service guarda la hora explícitamente para poder inyectarla en los tests y borra las
    filas que ya salieron de la ventana de 10 minutos.
    """

    __tablename__ = "consultas_checkin_fallidas"
    __table_args__ = (
        Index(
            "ix_consultas_checkin_fallidas_ip_creado_en",
            "ip",
            "creado_en",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ip: Mapped[str] = mapped_column(String(45))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
