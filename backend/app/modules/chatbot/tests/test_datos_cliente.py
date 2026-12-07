"""Datos del cliente en el chatbot (HU-48; RF-62, RF-64, RF-68, RF-69).

`mis_viajes`, `mi_saldo` y `mis_recomendaciones` no reciben argumentos: toman al cliente de la
sesión. Todos los tests usan `llm_falso` (sin red).
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.auth import UsuarioActual
from app.core.security import Rol
from app.core.testing import LLMFalso
from app.modules.chatbot import service
from app.modules.chatbot.schemas import MensajeChatbotEntrada
from app.modules.chatbot.tests.apoyo import (
    HERRAMIENTAS_CLIENTE,
    SALIDA,
    VENCE,
    claves,
    crear_vuelo_publico,
    definicion,
    enviar,
    iniciar_sesion,
    lo_que_puso_el_servidor,
    resultado_de_herramienta,
    sembrar_dos_clientes,
)
from app.modules.recomendacion import service as recomendacion_service
from app.modules.recomendacion.tests.apoyo import AHORA, buscar, cliente, vuelo
from app.modules.reservas.tests.fabricas import crear_reserva, crear_trayecto_completo

FORMATO = "%d/%m/%Y %H:%M"


def _por_codigo(lista: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {viaje["codigo"]: viaje for viaje in lista}


def test_hu48_mi_saldo_es_el_mismo_que_muestra_el_monedero(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: ante «¿cuánto saldo tengo?» responde el mismo saldo que muestra el monedero."""
    datos = sembrar_dos_clientes(db, crear_usuario)
    iniciar_sesion(client, datos.laura)
    llm_falso.llamar("mi_saldo").responder("Tienes $ 200.000 en tu monedero.")

    cuerpo = enviar(client, "¿Cuánto saldo tengo?").json()

    assert client.get("/api/v1/monedero").json()["saldo"] == 200000
    assert resultado_de_herramienta(llm_falso)["saldo"] == service._pesos(200000) == "$ 200.000"
    assert "9.999.000" not in lo_que_puso_el_servidor(llm_falso)
    assert cuerpo["enlaces"] == [
        {"tipo": "monedero", "texto": "Ver mi monedero", "ruta": "/monedero"}
    ]


def test_hu48_mis_viajes_da_el_vencimiento_en_hora_de_colombia(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: ante «¿cuándo vence mi reserva?» da la fecha y la hora de Colombia."""
    datos = sembrar_dos_clientes(db, crear_usuario)
    iniciar_sesion(client, datos.laura)
    llm_falso.llamar("mis_viajes").responder("Tu reserva vence pronto.")

    cuerpo = enviar(client, "¿Cuándo vence mi reserva?").json()

    reserva = _por_codigo(resultado_de_herramienta(llm_falso)["reservas"])["H4N8WQ"]
    esperado = VENCE.astimezone(service.ZONA_COLOMBIA).strftime(FORMATO)
    assert reserva["vence"] == esperado
    assert esperado.endswith("22:20")
    assert reserva["vence"] != VENCE.strftime(FORMATO)  # no es la hora UTC
    assert reserva["estado"].startswith("vigente")
    assert cuerpo["enlaces"] == [
        {"tipo": "mis_viajes", "texto": "Ver mis viajes", "ruta": "/mis-viajes"}
    ]


def test_hu48_rf68_mis_viajes_trae_codigo_tipo_estado_ruta_y_salida(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48, RF-68: código, tipo, estado, ruta y salida de cada reserva y compra."""
    datos = sembrar_dos_clientes(db, crear_usuario)
    ida = crear_vuelo_publico(db, destino="CLO")
    regreso = crear_vuelo_publico(
        db, origen="CLO", destino="PEI", salida=SALIDA + timedelta(days=3)
    )
    completa = crear_trayecto_completo(db, datos.laura.id, ida, regreso, estado="activa")
    completa.codigo = "T8YZ3Q"
    completa.pagada_en = datetime.now(UTC) - timedelta(hours=1)
    db.flush()
    iniciar_sesion(client, datos.laura)
    llm_falso.llamar("mis_viajes").responder("Estos son tus viajes.")

    enviar(client, "¿Qué viajes tengo?")

    resultado = resultado_de_herramienta(llm_falso)
    reservas = _por_codigo(resultado["reservas"])
    compras = _por_codigo(resultado["compras"])
    assert reservas["H4N8WQ"]["tipo"] == "reserva"
    assert set(compras) == {"T8YZ3Q", "K7P2RT"}
    assert compras["K7P2RT"]["tipo"] == "compra"
    assert compras["K7P2RT"]["estado"] == "activa (pagada)"
    ruta = compras["K7P2RT"]["vuelos"][0]["ruta"]
    assert "(PEI) →" in ruta and "(MDE)" in ruta
    assert compras["K7P2RT"]["vuelos"][0]["salida"] == SALIDA.astimezone(
        service.ZONA_COLOMBIA
    ).strftime(FORMATO)
    assert [t["trayecto"] for t in compras["T8YZ3Q"]["vuelos"]] == ["ida", "regreso"]
    assert all("vence" not in compra for compra in compras.values())


def test_hu48_una_reserva_vencida_se_informa_vencida(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: una reserva con el plazo pasado se informa como vencida, con cuándo venció."""
    laura = crear_usuario(Rol.CLIENTE, nombre_usuario="laura_chat")
    crear_reserva(
        db, laura.id, crear_vuelo_publico(db), vence_en=datetime.now(UTC) - timedelta(hours=1)
    )
    iniciar_sesion(client, laura)
    llm_falso.llamar("mis_viajes").responder("Tu reserva venció.")

    enviar(client, "¿Cuándo vence mi reserva?")

    reserva = resultado_de_herramienta(llm_falso)["reservas"][0]
    assert reserva["estado"] == "vencida"
    assert "vencio" in reserva
    assert "vence" not in reserva


def test_hu48_sin_viajes_mis_viajes_lo_dice_y_no_agrega_enlace(
    client: TestClient, llm_falso: LLMFalso, crear_usuario: Callable[..., Any]
):
    """HU-48: sin reservas ni compras, la herramienta lo dice y no hay enlace a Mis viajes."""
    iniciar_sesion(client, crear_usuario(Rol.CLIENTE, nombre_usuario="sin_viajes"))
    llm_falso.llamar("mis_viajes").responder("No tienes reservas ni compras.")

    cuerpo = enviar(client, "¿Qué viajes tengo?").json()

    resultado = resultado_de_herramienta(llm_falso)
    assert resultado["reservas"] == []
    assert resultado["compras"] == []
    assert cuerpo["enlaces"] == []


def test_hu48_mis_viajes_muestra_hasta_10_de_cada_tipo(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: el modelo ve las 10 reservas más recientes y cuántas quedaron sin mostrar."""
    laura = crear_usuario(Rol.CLIENTE, nombre_usuario="laura_chat")
    publico = crear_vuelo_publico(db)
    for _ in range(11):
        crear_reserva(db, laura.id, publico)
    iniciar_sesion(client, laura)
    llm_falso.llamar("mis_viajes").responder("Tienes varias reservas.")

    enviar(client, "¿Qué reservas tengo?")

    resultado = resultado_de_herramienta(llm_falso)
    assert len(resultado["reservas"]) == 10
    assert resultado["reservas_sin_mostrar"] == 1


def test_hu48_rf62_mis_recomendaciones_da_las_tarjetas_de_s29_con_su_motivo(
    db: Session, llm_falso: LLMFalso, crear_usuario: Callable[..., Any]
):
    """HU-48, RF-62: las tarjetas son las mismas que recomienda el módulo, con su motivo."""
    cli = cliente(crear_usuario)
    for _ in range(3):
        buscar(db, cli, origen="PEI", destino="BOG")
    vuelo(db, dias=3)
    vuelo(db, dias=4)
    llm_falso.llamar("mis_recomendaciones").responder("Te recomiendo estos.")

    r = service.responder(
        db,
        MensajeChatbotEntrada(mensaje="¿Qué me recomiendas?"),
        UsuarioActual(id=cli.id, nombre_usuario=cli.nombre_usuario, rol=Rol.CLIENTE),
        ahora=AHORA,
    )

    esperado = recomendacion_service.recomendaciones_de(db, cli.id, ahora=AHORA).recomendaciones
    assert esperado
    assert [v.id for v in r.respuesta.vuelos] == [x.vuelo_id for x in esperado]
    for tarjeta, reco in zip(r.respuesta.vuelos, esperado, strict=True):
        assert tarjeta.precio_vigente == reco.precio_vigente
        assert tarjeta.precio_base == reco.precio_base
        assert tarjeta.disponibles == reco.disponibles
    resultado = resultado_de_herramienta(llm_falso)
    for visto, reco in zip(resultado["recomendaciones"], esperado, strict=True):
        assert visto["motivo"] == reco.motivo
    assert r.respuesta.enlaces[0].ruta == f"/vuelos/{esperado[0].vuelo_id}"
    assert not claves(resultado) & {"id", "vuelo_id"}


def test_hu48_rf64_sin_historial_mis_recomendaciones_ofrece_buscar(
    client: TestClient, llm_falso: LLMFalso, crear_usuario: Callable[..., Any]
):
    """HU-48, RF-64: sin historial no hay recomendaciones; se invita a buscar vuelos."""
    iniciar_sesion(client, crear_usuario(Rol.CLIENTE, nombre_usuario="cliente_nuevo"))
    llm_falso.llamar("mis_recomendaciones").responder("Aún no tengo recomendaciones para ti.")

    cuerpo = enviar(client, "¿Qué me recomiendas?").json()

    assert resultado_de_herramienta(llm_falso)["recomendaciones"] == []
    assert cuerpo["vuelos"] == []
    assert cuerpo["enlaces"] == [{"tipo": "buscar", "texto": "Buscar vuelos", "ruta": "/buscar"}]


def test_rf69_las_herramientas_del_cliente_no_reciben_argumentos(
    client: TestClient, llm_falso: LLMFalso, crear_usuario: Callable[..., Any]
):
    """HU-48, RF-69: ninguna herramienta del cliente tiene parámetros: no hay dónde pasar un id."""
    iniciar_sesion(client, crear_usuario(Rol.CLIENTE, nombre_usuario="cliente_a"))
    llm_falso.responder("Hola.")

    enviar(client, "Hola")

    for nombre in HERRAMIENTAS_CLIENTE:
        assert definicion(llm_falso, nombre).parametros == {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        }
    assert set(service.HERRAMIENTAS_DEL_CLIENTE) == HERRAMIENTAS_CLIENTE


def test_hu48_rf69_las_instrucciones_del_cliente_explican_sus_datos_y_la_negativa(
    client: TestClient,
    client_como: Callable[[Rol], TestClient],
    llm_falso: LLMFalso,
):
    """HU-48, RF-69: el prompt del cliente trae la sección de sus datos y la negativa; el del
    visitante no la lleva."""
    llm_falso.responder("Hola.").responder("Hola.")

    enviar(client, "Hola")
    enviar(client_como(Rol.CLIENTE), "Hola")

    visitante, cliente_ = (p.mensajes[0].contenido for p in llm_falso.peticiones)
    assert "Datos de la persona" not in visitante
    assert "Datos de la persona" in cliente_
    assert "no puedes mostrar información de otras personas" in cliente_
    assert "en hora de Colombia" in cliente_
