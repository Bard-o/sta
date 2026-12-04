"""Ayudas compartidas por los tests del check-in (HU-37, HU-38 y HU-40).

Arman una compra pagada en un vuelo con la ventana pedida y dejan entrar al cliente por la API.
Los tests de servicio usan una hora fija; los de endpoint, una salida relativa a `datetime.now`.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.testing import CONTRASENA_TEST
from app.modules.reservas.tests.apoyo import cliente_verificado
from app.modules.reservas.tests.fabricas import crear_compra
from app.modules.vuelos.tests.fabricas import crear_vuelo

# Hora fija para las pruebas que pasan `ahora=` al service.
AHORA = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
SALIDA = AHORA + timedelta(hours=5)
# Ventana abierta: [salida − 24 h, salida − 1 h).
EN_VENTANA = SALIDA - timedelta(hours=2)

_NOMBRES = count(1)


def compra_de(
    db: Session,
    crear_usuario: Callable[..., Any],
    *,
    cantidad: int = 1,
    salida: datetime | None = None,
    codigo: str | None = None,
    estado: str = "pagada",
    estado_tiquete: str = "comprado",
    nombre_usuario: str | None = None,
    **datos_viajero: Any,
) -> tuple[Any, Any, Any]:
    """Cliente verificado, vuelo y compra pagada de `cantidad` viajeros."""
    nombre = nombre_usuario or f"checkin_api_{next(_NOMBRES)}"
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario=nombre)
    vuelo = crear_vuelo(db, salida=salida or (datetime.now(UTC) + timedelta(hours=5)))
    compra = crear_compra(
        db,
        cliente.id,
        vuelo,
        cantidad=cantidad,
        codigo=codigo,
        estado=estado,
        estado_tiquete=estado_tiquete,
        **datos_viajero,
    )
    return cliente, vuelo, compra


def entrar(client: TestClient, cliente: Any) -> TestClient:
    """Inicia sesión con el cliente y devuelve el mismo TestClient."""
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": cliente.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200, respuesta.text
    return client


def consultar(
    client: TestClient, *, codigo: str | None = None, documento: tuple[str, str] | None = None
) -> dict[str, Any]:
    """POST /checkin/consultas con un cuerpo válido."""
    if codigo is not None:
        cuerpo: dict[str, str] = {"codigo": codigo}
    else:
        assert documento is not None
        cuerpo = {"tipo_documento": documento[0], "numero_documento": documento[1]}
    respuesta = client.post("/api/v1/checkin/consultas", json=cuerpo)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()
