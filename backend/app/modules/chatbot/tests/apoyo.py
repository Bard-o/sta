"""Ayudas de los tests del chatbot."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import column, func, select, table
from sqlalchemy.orm import Session

from app.core.llm import Herramienta
from app.core.testing import LLMFalso
from app.modules.vuelos.tests.fabricas import crear_vuelo

RUTA = "/api/v1/chatbot/mensajes"
# Dentro de 30 días a las 11:00 UTC (06:00 en Bogotá): a la venta y dentro del rango de fechas
# que el chatbot deja buscar (de ayer a dos años).
SALIDA = (datetime.now(UTC) + timedelta(days=30)).replace(
    hour=11, minute=0, second=0, microsecond=0
)
FECHA = SALIDA.date().isoformat()  # la fecha local de SALIDA


def enviar(client: TestClient, mensaje: str, historial: list[dict[str, Any]] | None = None) -> Any:
    cuerpo: dict[str, Any] = {"mensaje": mensaje}
    if historial is not None:
        cuerpo["historial"] = historial
    return client.post(RUTA, json=cuerpo)


def crear_vuelo_publico(db: Session, **cambios: Any) -> Any:
    """Un vuelo programado, a la venta y con la salida en `SALIDA` (06:00 en Bogotá)."""
    cambios.setdefault("salida", SALIDA)
    return crear_vuelo(db, **cambios)


def resultado_de_herramienta(llm_falso: LLMFalso, peticion: int = 1, indice: int = -1) -> Any:
    """El JSON que el servidor le devolvió al modelo en una herramienta (mensaje `tool`).

    `peticion` es la petición al modelo que ya lo trae; `indice` elige entre varios resultados.
    """
    resultados = [m for m in llm_falso.peticiones[peticion].mensajes if m.rol == "tool"]
    return json.loads(resultados[indice].contenido)


def definicion(llm_falso: LLMFalso, nombre: str, peticion: int = 0) -> Herramienta:
    """La herramienta `nombre` tal como se le ofreció al modelo."""
    return next(h for h in llm_falso.peticiones[peticion].herramientas if h.nombre == nombre)


def contar(db: Session, tabla: str, **filtro: Any) -> int:
    """Filas de una tabla, sin importar el modelo de otro módulo."""
    consulta = select(func.count()).select_from(table(tabla))
    for columna, valor in filtro.items():
        consulta = consulta.where(column(columna) == valor)
    return int(db.execute(consulta).scalar_one())
