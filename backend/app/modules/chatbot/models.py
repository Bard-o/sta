"""Modelos del chatbot. Solo el límite de mensajes por IP (contrato de la iteración 4).

La conversación vive en el navegador: el servidor no guarda mensajes ni su texto (RNF-15).
"""

from datetime import datetime

from sqlalchemy import DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class MensajeChatbot(Base):
    """Un mensaje recibido por el chatbot, por IP, para el límite de mensajes.

    Registro de eventos de corta vida: sin llave foránea, sin auditoría y sin el texto del
    mensaje. El service guarda la hora explícita (inyectable en los tests) y borra las filas
    que salieron de la ventana.
    """

    __tablename__ = "mensajes_chatbot"
    __table_args__ = (Index("ix_mensajes_chatbot_ip_creado_en", "ip", "creado_en"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ip: Mapped[str] = mapped_column(String(45))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
