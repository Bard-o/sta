"""Ayudas de los tests del chatbot."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import column, func, select, table
from sqlalchemy.orm import Session

from app.core.llm import Herramienta
from app.core.security import Rol
from app.core.testing import CONTRASENA_TEST, LLMFalso
from app.modules.monedero.tests.fabricas import crear_movimiento
from app.modules.reservas.tests.fabricas import crear_compra, crear_reserva
from app.modules.vuelos.tests.fabricas import crear_vuelo

RUTA = "/api/v1/chatbot/mensajes"
# Dentro de 30 días a las 11:00 UTC (06:00 en Bogotá): a la venta y dentro del rango de fechas
# que el chatbot deja buscar (de ayer a dos años).
SALIDA = (datetime.now(UTC) + timedelta(days=30)).replace(
    hour=11, minute=0, second=0, microsecond=0
)
FECHA = SALIDA.date().isoformat()  # la fecha local de SALIDA
HERRAMIENTAS_CLIENTE = frozenset(
    {"mis_viajes", "mi_saldo", "mis_movimientos", "mis_recomendaciones"}
)
# 03:20 UTC dentro de 2 días = 22:20 del día anterior en Bogotá: la fecha cambia con la zona.
VENCE = (datetime.now(UTC) + timedelta(days=2)).replace(hour=3, minute=20, second=0, microsecond=0)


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


def iniciar_sesion(client: TestClient, usuario: Any) -> TestClient:
    """Inicia sesión con un usuario ya creado (HU-48: dos clientes en el mismo test)."""
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200, respuesta.text
    return client


def resultados_de_herramientas(llm_falso: LLMFalso) -> list[Any]:
    """Todos los JSON `tool` de la última petición (acumula los de todas las rondas)."""
    return [json.loads(m.contenido) for m in llm_falso.ultima_peticion.mensajes if m.rol == "tool"]


def lo_que_puso_el_servidor(llm_falso: LLMFalso) -> str:
    """Instrucciones, resultados de herramientas y definiciones de todas las peticiones; sin los
    argumentos que escribió el modelo, que en un ataque ya traen los datos inyectados."""
    partes: list[str] = []
    for peticion in llm_falso.peticiones:
        partes += [m.contenido for m in peticion.mensajes if m.rol in ("system", "tool")]
        partes += [
            json.dumps(
                {"n": h.nombre, "d": h.descripcion, "p": dict(h.parametros)}, ensure_ascii=False
            )
            for h in peticion.herramientas
        ]
    return "\n".join(partes)


def claves(objeto: Any) -> set[str]:
    """Todas las claves de un JSON anidado."""
    if isinstance(objeto, dict):
        encontradas = set(objeto)
        for valor in objeto.values():
            encontradas |= claves(valor)
        return encontradas
    if isinstance(objeto, list):
        encontradas = set()
        for valor in objeto:
            encontradas |= claves(valor)
        return encontradas
    return set()


@dataclass
class DosClientes:
    laura: Any
    pedro: Any
    reserva: Any  # H4N8WQ de Laura, vence en VENCE
    compra: Any  # K7P2RT de Laura, activa


# Lo de Pedro que nunca puede aparecer en lo que arma el servidor para Laura.
DATOS_DE_PEDRO = ("P3DR0S", "P3DR02", "9.999.000", "5550001112", "pedro.secreto")


def sembrar_dos_clientes(db: Session, crear_usuario: Any) -> DosClientes:
    """Laura (una reserva, una compra y $ 200.000) y Pedro (lo mismo, con datos que no deben
    salir). Los dos vuelos son públicos: PEI-BOG y PEI-MDE, a las 06:00 en Bogotá."""
    laura = crear_usuario(Rol.CLIENTE, nombre_usuario="laura_chat", email="laura.chat@example.com")
    pedro = crear_usuario(Rol.CLIENTE, nombre_usuario="pedrosalas", email="pedro.salas@example.com")
    bog = crear_vuelo_publico(db)
    mde = crear_vuelo_publico(db, destino="MDE")
    reserva = crear_reserva(
        db,
        laura.id,
        bog,
        vence_en=VENCE,
        numero_documento="1098765432",
        email="ximena.zuluaga@example.com",
        nombres="Ximena",
        apellidos="Zuluaga",
        telefono="3109998877",
    )
    reserva.codigo = "H4N8WQ"  # `crear_reserva` no recibe el código
    db.flush()
    compra = crear_compra(
        db,
        laura.id,
        mde,
        codigo="K7P2RT",
        estado="activa",
        pagada_en=datetime.now(UTC) - timedelta(days=1),  # sin `pagada_en` no se lista
    )
    crear_movimiento(db, laura.id, valor=500_000, saldo_resultante=500_000)
    crear_movimiento(
        db, laura.id, tipo="compra", valor=-300_000, saldo_resultante=200_000, referencia="K7P2RT"
    )
    otra = crear_reserva(
        db, pedro.id, bog, numero_documento="5550001112", email="pedro.secreto@example.com"
    )
    otra.codigo = "P3DR0S"
    db.flush()
    crear_compra(
        db,
        pedro.id,
        mde,
        codigo="P3DR02",
        estado="activa",
        pagada_en=datetime.now(UTC) - timedelta(days=1),
    )
    crear_movimiento(db, pedro.id, valor=9_999_000, saldo_resultante=9_999_000)
    return DosClientes(laura, pedro, reserva, compra)
