"""Modelos del muro de mensajes por cliente (RF-57 a RF-59, HU-41 a HU-43).

Cada mensaje es un hilo nuevo del cliente; las respuestas son de los administradores. Ninguno
se edita ni se borra: no hay columnas de borrado lógico ni endpoints de escritura sobre ellos.

El estado `respondido` no se guarda: se deriva de que el mensaje tenga al menos una respuesta
(RF-58). Así no puede quedar un mensaje marcado como respondido sin una respuesta que lo
respalde.

El texto se guarda tal cual, sin escapar ni recortar; la interfaz lo muestra siempre como texto
(RNF-11). La base solo rechaza el vacío, el de puros espacios y el que pasa de 2000 caracteres.
"""

from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

TipoMensajeMuro = Literal["peticion", "queja", "reclamo", "felicitacion"]

MAX_TEXTO_MURO = 2000


class MensajeMuro(Base):
    """Mensaje publicado por un cliente en su muro privado (HU-41, RF-57)."""

    __tablename__ = "mensajes_muro"
    __table_args__ = (
        CheckConstraint("texto ~ '\\S'", name="texto_no_vacio"),
        CheckConstraint(
            f"char_length(texto) <= {MAX_TEXTO_MURO}",
            name="texto_maximo",
        ),
        Index("ix_mensajes_muro_cliente_id_creado_en", "cliente_id", "creado_en"),
        Index("ix_mensajes_muro_creado_en", "creado_en"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Una llave foránea hacia otro módulo se declara con el nombre de su tabla (AGENTS.md).
    cliente_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    tipo: Mapped[TipoMensajeMuro] = mapped_column(
        Enum(
            "peticion",
            "queja",
            "reclamo",
            "felicitacion",
            name="tipo_mensaje_muro",
            native_enum=False,
            length=12,
            create_constraint=True,
        )
    )
    texto: Mapped[str] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )


class RespuestaMuro(Base):
    """Respuesta de un administrador a un mensaje del muro (HU-43, RF-58).

    El nombre del administrador no se copia: se resuelve al leer con
    `usuarios.service.nombres_de_usuarios`, como pide el contrato.
    """

    __tablename__ = "respuestas_muro"
    __table_args__ = (
        CheckConstraint("texto ~ '\\S'", name="texto_no_vacio"),
        CheckConstraint(
            f"char_length(texto) <= {MAX_TEXTO_MURO}",
            name="texto_maximo",
        ),
        Index("ix_respuestas_muro_mensaje_id_creada_en", "mensaje_id", "creada_en"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    mensaje_id: Mapped[int] = mapped_column(ForeignKey("mensajes_muro.id", ondelete="CASCADE"))
    administrador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    texto: Mapped[str] = mapped_column(Text)
    creada_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
    )
