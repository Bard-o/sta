"""Datos del cliente en el chatbot (HU-48; RF-62, RF-64, RF-68, RF-69).

`mis_viajes`, `mi_saldo` y `mis_recomendaciones` no reciben argumentos: toman al cliente de la
sesión. Todos los tests usan `llm_falso` (sin red).
"""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.auth import UsuarioActual
from app.core.security import Rol
from app.core.testing import LLMFalso
from app.modules.chatbot import service
from app.modules.chatbot.schemas import CiudadChatbot, MensajeChatbotEntrada, VueloChatbot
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
from app.modules.reservas.tests.fabricas import (
    crear_compra,
    crear_reserva,
    crear_trayecto_completo,
)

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


def test_hu48_una_reserva_vigente_aparece_aunque_haya_10_canceladas_mas_recientes(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: con más de 10 reservas, las vigentes van primero; el aviso de «sin mostrar» manda
    a Mis viajes."""
    laura = crear_usuario(Rol.CLIENTE, nombre_usuario="laura_chat")
    publico = crear_vuelo_publico(db)
    vigente = crear_reserva(db, laura.id, publico)
    vigente.codigo = "VIG123"
    db.flush()
    for _ in range(10):
        crear_reserva(db, laura.id, publico, estado="cancelada", estado_tiquete="cancelado")
    iniciar_sesion(client, laura)
    llm_falso.llamar("mis_viajes").responder("Tienes una reserva vigente.")

    enviar(client, "¿Tengo alguna reserva vigente?")

    resultado = resultado_de_herramienta(llm_falso)
    assert len(resultado["reservas"]) == 10
    assert "VIG123" in _por_codigo(resultado["reservas"])
    assert resultado["reservas_sin_mostrar"] == 1
    assert "Mis viajes" in resultado["nota"]


def test_hu48_mis_viajes_muestra_hasta_10_compras_y_las_activas_primero(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: el tope de 10 también rige en las compras, y una activa no queda fuera."""
    laura = crear_usuario(Rol.CLIENTE, nombre_usuario="laura_chat")
    publico = crear_vuelo_publico(db)
    pagada = datetime.now(UTC) - timedelta(days=1)
    activa = crear_compra(db, laura.id, publico, codigo="ACT123", estado="activa", pagada_en=pagada)
    assert activa.codigo == "ACT123"
    for _ in range(10):
        crear_compra(
            db,
            laura.id,
            publico,
            estado="cancelada",
            estado_tiquete="cancelado",
            pagada_en=pagada,
            cancelada_en=pagada,
        )
    iniciar_sesion(client, laura)
    llm_falso.llamar("mis_viajes").responder("Tienes una compra activa.")

    enviar(client, "¿Qué compras tengo?")

    resultado = resultado_de_herramienta(llm_falso)
    assert len(resultado["compras"]) == 10
    assert "ACT123" in _por_codigo(resultado["compras"])
    assert resultado["compras_sin_mostrar"] == 1


def test_hu48_una_reserva_con_pago_parcial_no_se_dice_sin_pagar(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48: una reserva vigente dice «pendiente de pago»; si ya se pagó en parte, lo dice."""
    laura = crear_usuario(Rol.CLIENTE, nombre_usuario="laura_chat")
    publico = crear_vuelo_publico(db)
    sola = crear_reserva(db, laura.id, publico)
    sola.codigo = "SOLA12"
    parcial = crear_reserva(db, laura.id, publico, cantidad=2)
    parcial.codigo = "PARC12"
    db.flush()
    compra = crear_compra(db, laura.id, publico, estado="activa", pagada_en=datetime.now(UTC))
    compra.reserva_id = parcial.id
    compra.codigo = "PARC12"  # pagar una reserva conserva su código (HU-27)
    db.flush()
    iniciar_sesion(client, laura)
    llm_falso.llamar("mis_viajes").responder("Listo.")

    enviar(client, "¿Qué reservas tengo?")

    reservas = _por_codigo(resultado_de_herramienta(llm_falso)["reservas"])
    assert reservas["SOLA12"]["estado"] == "vigente (pendiente de pago)"
    assert reservas["PARC12"]["estado"] == "vigente (pagada en parte)"


def test_hu48_mis_viajes_da_la_salida_y_el_vencimiento_en_hora_de_colombia_aunque_salga_de_afuera(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48 (contrato): salida y vencimiento en hora de Colombia, aun si el vuelo sale de Madrid,
    donde la hora local es otra."""
    laura = crear_usuario(Rol.CLIENTE, nombre_usuario="laura_chat")
    madrid = crear_vuelo_publico(db, origen="MAD", destino="PEI", tipo="internacional")
    reserva = crear_reserva(db, laura.id, madrid, vence_en=VENCE)
    reserva.codigo = "MAD123"
    db.flush()
    iniciar_sesion(client, laura)
    llm_falso.llamar("mis_viajes").responder("Listo.")

    enviar(client, "¿Cuándo sale mi vuelo y cuándo vence mi reserva?")

    viaje = _por_codigo(resultado_de_herramienta(llm_falso)["reservas"])["MAD123"]
    en_bogota = SALIDA.astimezone(service.ZONA_COLOMBIA).strftime(FORMATO)
    en_madrid = SALIDA.astimezone(ZoneInfo("Europe/Madrid")).strftime(FORMATO)
    assert en_bogota != en_madrid
    assert viaje["vuelos"][0]["salida"] == en_bogota
    assert viaje["vence"] == VENCE.astimezone(service.ZONA_COLOMBIA).strftime(FORMATO)
    assert "hora de Colombia" in resultado_de_herramienta(llm_falso)["nota"]


def _tarjeta(vuelo_id: int, **cambios: Any) -> VueloChatbot:
    datos: dict[str, Any] = {
        "id": vuelo_id,
        "codigo": f"STA-{vuelo_id:05d}",
        "tipo": "nacional",
        "origen": CiudadChatbot(codigo="PEI", nombre="Pereira", zona_horaria="America/Bogota"),
        "destino": CiudadChatbot(codigo="MDE", nombre="Medellín", zona_horaria="America/Bogota"),
        "salida": AHORA + timedelta(days=30),
        "llegada": AHORA + timedelta(days=30, hours=1),
        "clase": "economica",
        "precio_base": 280_000,
        "precio_vigente": 280_000,
        "porcentaje_descuento": None,
        "disponibles": 10,
    }
    datos.update(cambios)
    return VueloChatbot(**datos)


def _con_recomendaciones(db: Session, crear_usuario: Callable[..., Any]) -> tuple[Any, Any]:
    cli = cliente(crear_usuario)
    for _ in range(3):
        buscar(db, cli, origen="PEI", destino="BOG")
    vuelo(db, dias=3)
    vuelo(db, dias=4)
    esperado = recomendacion_service.recomendaciones_de(db, cli.id, ahora=AHORA)
    assert esperado.estado == "con_recomendaciones"
    return cli, esperado


def _contexto(db: Session, cli: Any, acumulado: service._Acumulado) -> service._Contexto:
    usuario = UsuarioActual(id=cli.id, nombre_usuario=cli.nombre_usuario, rol=Rol.CLIENTE)
    return service._Contexto(db, usuario, AHORA, [], acumulado)


def test_hu48_rf62_con_5_tarjetas_ocupadas_no_dice_que_no_hay_recomendaciones(
    db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48, RF-62, RNF-29: si ya hay 5 tarjetas (p. ej. de una búsqueda), las recomendaciones
    no caben, pero existen: no se dice que no hay ni se agrega `buscar`."""
    cli, _ = _con_recomendaciones(db, crear_usuario)
    acumulado = service._Acumulado()
    for i in range(5):
        acumulado.agregar_tarjeta(_tarjeta(9000 + i))
    assert len(acumulado.tarjetas) == 5

    resultado = service._mis_recomendaciones(_contexto(db, cli, acumulado), {})

    assert resultado["recomendaciones"] == []
    assert "Sí hay recomendaciones" in resultado["nota"]
    assert "Todavía no hay" not in resultado["nota"]
    assert "buscar" not in acumulado.enlaces
    assert len(acumulado.tarjetas) == 5  # el tope no se pasa


def test_hu48_rf62_si_solo_caben_algunas_recomendaciones_avisa_de_las_demas(
    db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48, RNF-29: con cupo para una sola tarjeta, el modelo ve esa y sabe que hay más."""
    cli, esperado = _con_recomendaciones(db, crear_usuario)
    assert len(esperado.recomendaciones) == 2
    acumulado = service._Acumulado()
    for i in range(4):
        acumulado.agregar_tarjeta(_tarjeta(9000 + i))

    resultado = service._mis_recomendaciones(_contexto(db, cli, acumulado), {})

    assert [r["codigo"] for r in resultado["recomendaciones"]] == [
        esperado.recomendaciones[0].codigo
    ]
    assert resultado["recomendaciones_sin_mostrar"] == 1
    assert "página de inicio" in resultado["nota"]
    assert "buscar" not in acumulado.enlaces


def test_hu48_rnf29_el_modelo_lee_la_tarjeta_que_el_usuario_ve(
    db: Session, crear_usuario: Callable[..., Any]
):
    """RNF-29: si una búsqueda ya dejó el vuelo recomendado como tarjeta (otra clase y otro
    precio), el modelo lee esa tarjeta, la que ve el usuario, con el motivo de la recomendación."""
    cli, esperado = _con_recomendaciones(db, crear_usuario)
    primera = esperado.recomendaciones[0]
    ya_mostrada = _tarjeta(
        primera.vuelo_id,
        codigo=primera.codigo,
        clase="primera" if primera.clase == "economica" else "economica",
        precio_base=1_234_000,
        precio_vigente=1_234_000,
    )
    acumulado = service._Acumulado()
    acumulado.agregar_tarjeta(ya_mostrada)

    resultado = service._mis_recomendaciones(_contexto(db, cli, acumulado), {})

    visto = resultado["recomendaciones"][0]
    assert acumulado.tarjetas[primera.vuelo_id] is ya_mostrada
    assert visto["precio"] == service._pesos(1_234_000)
    assert visto["clase"] == ("primera" if ya_mostrada.clase == "primera" else "económica")
    assert visto["motivo"] == primera.motivo


def test_hu48_rf62_tras_buscar_vuelos_mis_recomendaciones_no_dice_que_no_hay(
    db: Session, llm_falso: LLMFalso, crear_usuario: Callable[..., Any]
):
    """HU-48, RF-62: una búsqueda que ya llenó las 5 tarjetas no hace creer que no hay
    recomendaciones, y la respuesta no pasa de 5 tarjetas."""
    cli, esperado = _con_recomendaciones(db, crear_usuario)
    for dias in range(5, 11):
        vuelo(db, destino="MDE", dias=dias)
    llm_falso.llamar_varias(
        ("buscar_vuelos", {"origen": "PEI", "destino": "MDE"}), ("mis_recomendaciones", None)
    ).responder("Hay más recomendaciones en tu página de inicio.")

    r = service.responder(
        db,
        MensajeChatbotEntrada(mensaje="Busca vuelos a Medellín y recomiéndame otros"),
        UsuarioActual(id=cli.id, nombre_usuario=cli.nombre_usuario, rol=Rol.CLIENTE),
        ahora=AHORA,
    )

    busqueda, recomendaciones = (
        json.loads(m.contenido) for m in llm_falso.ultima_peticion.mensajes if m.rol == "tool"
    )
    assert len(busqueda["vuelos"]) == 5
    assert esperado.recomendaciones
    # La búsqueda (RF-29) cambió el perfil: las recomendaciones pueden ser vuelos que ya son
    # tarjetas. Lo que importa es que el modelo recibe que sí las hay.
    assert recomendaciones["recomendaciones"]
    assert {v["codigo"] for v in recomendaciones["recomendaciones"]} <= {
        v["codigo"] for v in busqueda["vuelos"]
    }
    assert "Todavía no hay" not in recomendaciones["nota"]
    assert len(r.respuesta.vuelos) == 5
