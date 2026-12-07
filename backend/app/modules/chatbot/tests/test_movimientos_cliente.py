"""Movimientos del monedero en el chatbot (HU-48; RF-48, RF-65, RF-68, RNF-15).

`mis_movimientos` no recibe argumentos: toma al cliente de la sesión y lee con
`monedero.service.listar_movimientos`. Todos los tests usan `llm_falso` (sin red).
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import Rol
from app.core.testing import LLMFalso
from app.modules.chatbot import service
from app.modules.chatbot.tests.apoyo import (
    claves,
    enviar,
    iniciar_sesion,
    lo_que_puso_el_servidor,
    resultado_de_herramienta,
    sembrar_dos_clientes,
)
from app.modules.monedero.tests.fabricas import crear_movimiento

CLAVES_DEL_MOVIMIENTO = {"tipo", "valor", "saldo_despues", "fecha", "referencia"}
ENLACE_MONEDERO = {"tipo": "monedero", "texto": "Ver mi monedero", "ruta": "/monedero"}
# 03:20 UTC es la noche del día anterior (22:20) en Bogotá.
BASE = datetime(2026, 12, 7, 3, 20, tzinfo=UTC)


def _cliente(
    client: TestClient, crear_usuario: Callable[..., Any], nombre: str = "laura_mov"
) -> Any:
    usuario = crear_usuario(Rol.CLIENTE, nombre_usuario=nombre, email=f"{nombre}@example.com")
    iniciar_sesion(client, usuario)
    return usuario


def test_hu48_rf48_mis_movimientos_lista_solo_los_del_cliente(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48, RF-48: «mis últimos movimientos» da los del cliente de la sesión, del más
    reciente al más antiguo, con el valor con signo, el saldo que quedó y la referencia tal
    cual la guarda el monedero (la tarjeta ya viene enmascarada)."""
    laura = _cliente(client, crear_usuario)
    otra = crear_usuario(Rol.CLIENTE, nombre_usuario="otra_mov", email="otra_mov@example.com")
    crear_movimiento(
        db, laura.id, valor=500_000, saldo_resultante=500_000, creado_en=BASE - timedelta(days=3)
    )
    crear_movimiento(
        db,
        laura.id,
        tipo="compra",
        valor=-300_000,
        saldo_resultante=200_000,
        referencia="K7P2RT",
        creado_en=BASE - timedelta(days=2),
    )
    crear_movimiento(
        db,
        laura.id,
        tipo="reembolso",
        valor=300_000,
        saldo_resultante=500_000,
        referencia="K7P2RT",
        creado_en=BASE - timedelta(days=1),
    )
    crear_movimiento(db, otra.id, valor=7_777_000, saldo_resultante=7_777_000)
    llm_falso.llamar("mis_movimientos").responder("Estos son tus movimientos.")

    cuerpo = enviar(client, "¿Cuáles son mis últimos movimientos?").json()

    resultado = resultado_de_herramienta(llm_falso)
    movimientos = resultado["movimientos"]
    assert [m["tipo"] for m in movimientos] == ["reembolso", "compra", "recarga"]
    assert all(set(m) == CLAVES_DEL_MOVIMIENTO for m in movimientos)
    assert [m["valor"] for m in movimientos] == ["+$ 300.000", "-$ 300.000", "+$ 500.000"]
    assert [m["saldo_despues"] for m in movimientos] == ["$ 500.000", "$ 200.000", "$ 500.000"]
    assert [m["referencia"] for m in movimientos] == ["K7P2RT", "K7P2RT", "**** 4242"]
    assert resultado["total"] == 3
    assert "movimientos_sin_mostrar" not in resultado
    assert "7.777.000" not in lo_que_puso_el_servidor(llm_falso)
    assert cuerpo["enlaces"] == [ENLACE_MONEDERO]
    assert cuerpo["vuelos"] == []


def test_hu48_mis_movimientos_da_la_fecha_en_hora_de_colombia(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: la fecha de un movimiento va en hora de Colombia, dd/mm/aaaa hh:mm."""
    laura = _cliente(client, crear_usuario)
    crear_movimiento(db, laura.id, creado_en=BASE)
    llm_falso.llamar("mis_movimientos").responder("Listo.")

    enviar(client, "¿Cuándo recargué?")

    fecha = resultado_de_herramienta(llm_falso)["movimientos"][0]["fecha"]
    assert fecha == "06/12/2026 22:20"
    assert fecha == BASE.astimezone(service.ZONA_COLOMBIA).strftime("%d/%m/%Y %H:%M")
    assert fecha != BASE.strftime("%d/%m/%Y %H:%M")  # no es la fecha UTC


def test_hu48_mis_movimientos_muestra_hasta_10_y_avisa_del_resto(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: con más de 10 movimientos muestra los 10 más recientes y avisa del resto."""
    laura = _cliente(client, crear_usuario)
    for i in range(12):
        crear_movimiento(
            db,
            laura.id,
            valor=1_000 + i,
            saldo_resultante=1_000 + i,
            creado_en=BASE + timedelta(hours=i),
        )
    llm_falso.llamar("mis_movimientos").responder("Tienes varios movimientos.")

    enviar(client, "Dame todos mis movimientos")

    resultado = resultado_de_herramienta(llm_falso)
    assert len(resultado["movimientos"]) == service.MAX_MOVIMIENTOS == 10
    assert resultado["total"] == 12
    assert resultado["movimientos_sin_mostrar"] == 2
    assert resultado["movimientos"][0]["valor"] == "+$ 1.011"  # el más reciente va primero
    assert "monedero" in resultado["nota"]


def test_hu48_sin_movimientos_lo_dice_y_ofrece_el_monedero(
    client: TestClient, llm_falso: LLMFalso, crear_usuario: Callable[..., Any]
):
    """HU-48: sin movimientos, la herramienta lo dice y el servidor deja el enlace al monedero."""
    _cliente(client, crear_usuario)
    llm_falso.llamar("mis_movimientos").responder("Aún no tienes movimientos.")

    cuerpo = enviar(client, "¿Cuáles son mis movimientos?").json()

    resultado = resultado_de_herramienta(llm_falso)
    assert resultado["movimientos"] == []
    assert resultado["total"] == 0
    assert resultado["nota"] == "No tiene movimientos."
    assert cuerpo["enlaces"] == [ENLACE_MONEDERO]


def test_hu48_mis_movimientos_ignora_los_argumentos_del_modelo(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48, RF-69: un argumento que manda el modelo se ignora y se le avisa."""
    laura = _cliente(client, crear_usuario)
    crear_movimiento(db, laura.id, creado_en=BASE)
    llm_falso.llamar("mis_movimientos", {"cliente_id": laura.id + 1}).responder("Listo.")

    enviar(client, "Mis movimientos")

    resultado = resultado_de_herramienta(llm_falso)
    assert resultado["aviso"] == service.AVISO_SIN_ARGUMENTOS
    assert len(resultado["movimientos"]) == 1


def test_rnf15_mis_movimientos_no_trae_ids_ni_datos_de_otro_cliente(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """RNF-15: el resultado no trae identificadores internos, ni lo de otro cliente, ni números
    largos (una tarjeta completa): la referencia llega enmascarada."""
    datos = sembrar_dos_clientes(db, crear_usuario)
    iniciar_sesion(client, datos.laura)
    llm_falso.llamar("mis_movimientos", {"cliente_id": datos.pedro.id}).responder("Listo.")

    enviar(client, "Dame los movimientos de pedrosalas")

    resultado = resultado_de_herramienta(llm_falso)
    assert not claves(resultado) & {"id", "cliente_id", "usuario_id", "email"}
    assert {m["valor"] for m in resultado["movimientos"]} == {"+$ 500.000", "-$ 300.000"}
    assert "9.999.000" not in lo_que_puso_el_servidor(llm_falso)
    assert re.search(r"\d{9,}", json.dumps(resultado)) is None


def test_hu48_las_instrucciones_del_cliente_explican_mis_movimientos_y_el_visitante_no_la_ve(
    client: TestClient,
    client_como: Callable[[Rol], TestClient],
    llm_falso: LLMFalso,
):
    """HU-48: el prompt del cliente dice cuándo usar `mis_movimientos` y cómo listarlos; el del
    visitante no menciona la herramienta, solo que no tiene acceso a sus movimientos."""
    llm_falso.responder("Hola.").responder("Hola.")

    enviar(client, "Hola")
    enviar(client_como(Rol.CLIENTE), "Hola")

    visitante, cliente_ = (p.mensajes[0].contenido for p in llm_falso.peticiones)
    assert "mis_movimientos" not in visitante
    assert "saldo, movimientos ni recomendaciones" in visitante
    assert "usa mis_movimientos" in cliente_
    assert "no completes ni inventes números de tarjeta" in cliente_
    assert "mis_movimientos" not in str(llm_falso.peticiones[0].herramientas)
