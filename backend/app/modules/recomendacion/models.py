"""Modelo del perfil de preferencias de la recomendación (RF-61, HU-44).

Un perfil por cliente con los pesos aprendidos de sus reservas, compras, cancelaciones y
búsquedas (RF-60). Solo lo escribe `recomendacion.service`: al leer, si hay eventos nuevos o
tiene más de 24 horas, y la tarea `recomendacion.actualizar_perfiles`.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class PerfilRecomendacion(Base):
    """Perfil de un cliente. `pesos` lleva las dimensiones categóricas (destino, ruta, origen,
    franja, dia_semana, clase) con su peso; `firma` resume los eventos y búsquedas con que se
    calculó, para saber si hay eventos nuevos."""

    __tablename__ = "perfiles_recomendacion"
    __table_args__ = (
        CheckConstraint("sensibilidad_precio BETWEEN 0 AND 1", name="sensibilidad_valida"),
        CheckConstraint("reservas_y_compras >= 0 AND busquedas >= 0", name="conteos_validos"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Llave foránea hacia otro módulo por nombre de tabla (AGENTS.md).
    cliente_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), unique=True
    )
    pesos: Mapped[dict[str, Any]] = mapped_column(JSONB)
    sensibilidad_precio: Mapped[float] = mapped_column(Float)
    antelacion_dias: Mapped[float | None] = mapped_column(Float)
    reservas_y_compras: Mapped[int] = mapped_column(Integer)
    busquedas: Mapped[int] = mapped_column(Integer)
    firma: Mapped[str] = mapped_column(String(64))
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
