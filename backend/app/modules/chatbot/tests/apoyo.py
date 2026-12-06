"""Ayudas de los tests del chatbot."""

from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import column, func, select, table
from sqlalchemy.orm import Session

from app.modules.vuelos.models import Vuelo
from app.modules.vuelos.tests.fabricas import crear_vuelo

RUTA = "/api/v1/chatbot/mensajes"
SALIDA = datetime(2099, 4, 16, 11, 0, tzinfo=UTC)  # 06:00 en Bogotá


def enviar(client: TestClient, mensaje: str, historial: list[dict[str, Any]] | None = None) -> Any:
    cuerpo: dict[str, Any] = {"mensaje": mensaje}
    if historial is not None:
        cuerpo["historial"] = historial
    return client.post(RUTA, json=cuerpo)


def crear_vuelo_publico(db: Session, **cambios: Any) -> Vuelo:
    """Un vuelo programado, a la venta y con la salida el 16/04/2099 (06:00 en Bogotá)."""
    cambios.setdefault("salida", SALIDA)
    return crear_vuelo(db, **cambios)


def contar(db: Session, tabla: str, **filtro: Any) -> int:
    """Filas de una tabla, sin importar el modelo de otro módulo."""
    consulta = select(func.count()).select_from(table(tabla))
    for columna, valor in filtro.items():
        consulta = consulta.where(column(columna) == valor)
    return int(db.execute(consulta).scalar_one())
