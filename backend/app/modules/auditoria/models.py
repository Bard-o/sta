"""Modelo del registro de auditoría (RF-26, RNF-16)."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class RegistroAuditoria(Base):
    """Acción administrativa registrada. No se edita ni se borra."""

    __tablename__ = "auditoria"
    __table_args__ = (
        Index("ix_auditoria_usuario_id", "usuario_id"),
        Index("ix_auditoria_accion", "accion"),
        Index("ix_auditoria_creado_en_id", "creado_en", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Una llave foránea hacia otro módulo se declara con el nombre de su tabla (AGENTS.md).
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="RESTRICT"))
    accion: Mapped[str] = mapped_column(String(40))
    entidad: Mapped[str] = mapped_column(String(20))
    entidad_id: Mapped[int] = mapped_column(Integer)
    # none_as_null: sin valores, la columna queda en NULL de SQL y no en el JSON `null`.
    antes: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    despues: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
