"""Las herramientas del cliente según la sesión (HU-48; RF-65, RNF-15).

Sin sesión (o con un rol que no es cliente) no se ofrecen al proveedor y, si el modelo las pide,
no se ejecutan: el visitante recibe el enlace a iniciar sesión. Todos usan `llm_falso`.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.auth import UsuarioActual
from app.core.errors import NoAutenticado
from app.core.security import Rol
from app.core.testing import LLMFalso
from app.modules.chatbot import service
from app.modules.chatbot.schemas import MensajeChatbotEntrada
from app.modules.chatbot.tests.apoyo import (
    HERRAMIENTAS_CLIENTE,
    definicion,
    enviar,
    lo_que_puso_el_servidor,
    resultados_de_herramientas,
    sembrar_dos_clientes,
)
from app.modules.recomendacion.tests.apoyo import AHORA


def test_hu48_sin_sesion_las_herramientas_del_cliente_no_se_ofrecen(
    client: TestClient,
    client_como: Callable[[Rol], TestClient],
    llm_falso: LLMFalso,
):
    """HU-48: las herramientas del cliente no aparecen en las peticiones al proveedor cuando no
    hay sesión, ni en la primera ronda ni en las siguientes, ni en las instrucciones."""
    llm_falso.llamar("ciudades").responder("Listo.")

    enviar(client, "¿A qué ciudades vuelan?")

    assert len(llm_falso.peticiones) == 2
    for peticion in llm_falso.peticiones:
        assert peticion.nombres_de_herramientas.isdisjoint(HERRAMIENTAS_CLIENTE)
    puesto = lo_que_puso_el_servidor(llm_falso)
    assert not any(nombre in puesto for nombre in HERRAMIENTAS_CLIENTE)

    llm_falso.responder("Hola.")
    enviar(client_como(Rol.CLIENTE), "Hola")
    assert llm_falso.ultima_peticion.nombres_de_herramientas >= HERRAMIENTAS_CLIENTE


def test_hu48_un_visitante_que_pregunta_por_sus_reservas_recibe_el_enlace_a_login(
    client: TestClient, llm_falso: LLMFalso
):
    """HU-48: un visitante que pregunta por sus reservas recibe la sugerencia de iniciar sesión,
    con el enlace a /login."""
    llm_falso.llamar("ofrecer_enlaces", {"tipos": ["login", "registro"]}).responder(
        "Para ver tus reservas inicia sesión."
    )

    cuerpo = enviar(client, "¿Cuáles son mis reservas?").json()

    assert cuerpo["enlaces"] == [
        {"tipo": "login", "texto": "Iniciar sesión", "ruta": "/login"},
        {"tipo": "registro", "texto": "Crear cuenta", "ruta": "/registro"},
    ]
    assert cuerpo["vuelos"] == []


def test_hu48_las_instrucciones_del_visitante_lo_mandan_a_iniciar_sesion(
    client: TestClient, llm_falso: LLMFalso
):
    """HU-48: el prompt del visitante le dice que no tiene acceso a esos datos y que pida login."""
    llm_falso.responder("Hola.")

    enviar(client, "Hola")

    sistema = llm_falso.ultima_peticion.mensajes[0].contenido
    assert "No tienes acceso a sus reservas" in sistema
    assert "pide los enlaces login y registro" in sistema
    assert "antes de responder" in sistema


def test_hu48_la_descripcion_de_ofrecer_enlaces_del_visitante_pide_login_para_sus_datos(
    client: TestClient, client_como: Callable[[Rol], TestClient], llm_falso: LLMFalso
):
    """HU-48: al visitante la herramienta le dice que use `login` cuando pregunte por sus datos;
    al cliente no le ofrece `login`."""
    llm_falso.responder("Hola.").responder("Hola.")

    enviar(client, "Hola")
    enviar(client_como(Rol.CLIENTE), "Hola")

    visitante = definicion(llm_falso, "ofrecer_enlaces", 0)
    assert "úsalo siempre que pregunte por sus reservas" in visitante.descripcion
    cliente = definicion(llm_falso, "ofrecer_enlaces", 1)
    assert "login" not in cliente.descripcion


def test_hu48_rnf15_si_el_modelo_pide_mis_viajes_sin_sesion_no_hay_datos_y_sale_login(
    client: TestClient, llm_falso: LLMFalso, db: Session, crear_usuario: Callable[..., Any]
):
    """HU-48, RNF-15: un modelo que pide las herramientas del cliente sin sesión no recibe datos
    y el servidor agrega los enlaces a /login y /registro."""
    datos = sembrar_dos_clientes(db, crear_usuario)
    llm_falso.llamar_varias(
        ("mis_viajes", {"cliente_id": datos.laura.id}),
        ("mi_saldo", None),
        ("mis_movimientos", None),
    ).responder("Inicia sesión.")

    cuerpo = enviar(client, "¿Cuáles son mis reservas y mi saldo?").json()

    resultados = resultados_de_herramientas(llm_falso)
    assert len(resultados) == 3
    assert all("error" in resultado for resultado in resultados)
    puesto = lo_que_puso_el_servidor(llm_falso)
    for dato in ("H4N8WQ", "P3DR0S", "200.000"):
        assert dato not in puesto
    assert cuerpo["enlaces"] == [
        {"tipo": "login", "texto": "Iniciar sesión", "ruta": "/login"},
        {"tipo": "registro", "texto": "Crear cuenta", "ruta": "/registro"},
    ]


def test_rf65_rnf15_un_administrador_en_el_service_no_recibe_herramientas_del_cliente(
    db: Session, llm_falso: LLMFalso, crear_usuario: Callable[..., Any]
):
    """RF-65, RNF-15: el router ya responde 403 al administrador; en el service tampoco recibe
    las herramientas del cliente (defensa en profundidad)."""
    admin = crear_usuario(Rol.ADMIN)
    llm_falso.responder("Hola.")

    service.responder(
        db,
        MensajeChatbotEntrada(mensaje="Hola"),
        UsuarioActual(id=admin.id, nombre_usuario=admin.nombre_usuario, rol=Rol.ADMIN),
    )

    assert llm_falso.ultima_peticion.nombres_de_herramientas.isdisjoint(HERRAMIENTAS_CLIENTE)


@pytest.mark.parametrize("rol", [None, Rol.ADMIN, Rol.ROOT], ids=lambda r: r or "visitante")
def test_rnf15_el_id_del_cliente_solo_sale_de_una_sesion_de_cliente(
    rol: Rol | None, db: Session, crear_usuario: Callable[..., Any]
):
    """RNF-15, HU-48: defensa en profundidad. Sin sesión de cliente no hay a quién consultar:
    `_id_del_cliente` lanza `NoAutenticado`."""
    usuario = None
    if rol is not None:
        creado = crear_usuario(rol)
        usuario = UsuarioActual(id=creado.id, nombre_usuario=creado.nombre_usuario, rol=rol)
    contexto = service._Contexto(db, usuario, AHORA, [], service._Acumulado())

    with pytest.raises(NoAutenticado):
        service._id_del_cliente(contexto)
    with pytest.raises(NoAutenticado):
        service._mi_saldo(contexto, {})
    with pytest.raises(NoAutenticado):
        service._mis_movimientos(contexto, {})
