"""HU-42, RF-58 y RF-59: bandeja de muros, filtros y muro de un cliente."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.errors import DatosInvalidos, NoEncontrado
from app.modules.muro import service
from app.modules.muro.tests.fabricas import (
    administrador_muro,
    cliente_muro,
    mensaje_muro,
    respuesta_muro,
)


def test_hu42_los_pendientes_van_primero_y_luego_el_mas_reciente(db: Session, crear_usuario: Any):
    """HU-42: la bandeja prioriza los sin responder; dentro de cada grupo, el más reciente."""
    laura = cliente_muro(db, crear_usuario, nombre_usuario="lauragomez")
    carlos = cliente_muro(
        db, crear_usuario, nombre_usuario="carlosgomez", nombres="Carlos", apellidos="Gómez"
    )
    admin = administrador_muro(db, crear_usuario)
    ahora = datetime(2026, 10, 3, 12, tzinfo=UTC)
    respondido = mensaje_muro(
        db, laura.id, texto="Respondido", creado_en=ahora - timedelta(hours=3)
    )
    pendiente_viejo = mensaje_muro(
        db, laura.id, texto="Pendiente viejo", creado_en=ahora - timedelta(hours=2)
    )
    pendiente_nuevo = mensaje_muro(
        db, carlos.id, texto="Pendiente nuevo", creado_en=ahora - timedelta(hours=1)
    )
    respuesta = respuesta_muro(db, respondido.id, admin.id, texto="Ya lo revisamos")

    bandeja = service.listar_bandeja(db)

    assert [item.id for item in bandeja.items] == [
        pendiente_nuevo.id,
        pendiente_viejo.id,
        respondido.id,
    ]
    assert bandeja.total == 3
    assert bandeja.sin_responder == 2
    assert bandeja.items[0].cliente.nombre == "Carlos Gómez"
    assert bandeja.items[0].cliente.nombre_usuario == "carlosgomez"
    assert bandeja.items[2].estado == "respondido"
    assert [item.id for item in bandeja.items[2].respuestas] == [respuesta.id]


def test_hu42_el_filtro_de_estado_no_cambia_el_contador_sin_responder(
    db: Session, crear_usuario: Any
):
    """HU-42: `sin_responder` cuenta los pendientes aunque se pida ver los respondidos."""
    cliente = cliente_muro(db, crear_usuario)
    admin = administrador_muro(db, crear_usuario)
    pendiente_1 = mensaje_muro(db, cliente.id, texto="Pendiente 1")
    pendiente_2 = mensaje_muro(db, cliente.id, texto="Pendiente 2")
    respondido = mensaje_muro(db, cliente.id, texto="Respondido")
    respuesta_muro(db, respondido.id, admin.id)

    bandeja = service.listar_bandeja(db, estado="respondido")

    assert [item.id for item in bandeja.items] == [respondido.id]
    assert bandeja.total == 1
    assert bandeja.sin_responder == 2
    assert {pendiente_1.id, pendiente_2.id}.isdisjoint(item.id for item in bandeja.items)


def test_hu42_filtra_por_cliente_y_por_dia_en_hora_de_colombia(db: Session, crear_usuario: Any):
    """HU-42: `desde` y `hasta` son días completos de Colombia, no de UTC."""
    laura = cliente_muro(db, crear_usuario, nombre_usuario="lauragomez")
    carlos = cliente_muro(
        db, crear_usuario, nombre_usuario="carlosgomez", nombres="Carlos", apellidos="Gómez"
    )
    # 2026-10-01 04:00Z es el 30 de septiembre a las 23:00 en Colombia.
    de_laura = mensaje_muro(
        db, laura.id, texto="Tarde del 30", creado_en=datetime(2026, 10, 1, 4, tzinfo=UTC)
    )
    de_carlos = mensaje_muro(
        db, carlos.id, texto="Madrugada del 1", creado_en=datetime(2026, 10, 1, 6, tzinfo=UTC)
    )

    por_dia = service.listar_bandeja(db, desde=date(2026, 10, 1), hasta=date(2026, 10, 1))
    por_cliente = service.listar_bandeja(db, cliente_id=laura.id)
    dia_anterior = service.listar_bandeja(db, hasta=date(2026, 9, 30))

    assert [item.id for item in por_dia.items] == [de_carlos.id]
    assert [item.id for item in por_cliente.items] == [de_laura.id]
    assert [item.id for item in dia_anterior.items] == [de_laura.id]


def test_hu42_un_rango_de_fechas_invertido_responde_422(db: Session):
    """HU-42: `hasta` no puede ser anterior a `desde`."""
    with pytest.raises(DatosInvalidos) as error:
        service.listar_bandeja(db, desde=date(2026, 10, 2), hasta=date(2026, 10, 1))

    assert error.value.codigo == "rango_invalido"
    assert "hasta" in (error.value.campos or {})


def test_hu42_el_administrador_ve_el_muro_de_un_cliente(db: Session, crear_usuario: Any):
    """HU-42: el detalle de un cliente trae su nombre y todos sus mensajes."""
    laura = cliente_muro(db, crear_usuario, nombre_usuario="lauragomez")
    mensaje = mensaje_muro(db, laura.id, texto="Mi reclamo")

    muro = service.obtener_muro_de_cliente(db, laura.id)

    assert muro.cliente.id == laura.id
    assert muro.cliente.nombre == "Laura Gómez"
    assert muro.cliente.nombre_usuario == "lauragomez"
    assert [item.id for item in muro.items] == [mensaje.id]
    assert muro.total == 1


def test_hu42_un_cliente_inexistente_o_que_no_es_cliente_responde_404(
    db: Session, crear_usuario: Any
):
    """HU-42: un id que no existe o que es de un administrador no revela nada."""
    admin = administrador_muro(db, crear_usuario)

    with pytest.raises(NoEncontrado) as inexistente:
        service.obtener_muro_de_cliente(db, 999_999)
    with pytest.raises(NoEncontrado) as no_es_cliente:
        service.obtener_muro_de_cliente(db, admin.id)

    assert inexistente.value.mensaje == "El cliente no existe."
    assert no_es_cliente.value.mensaje == "El cliente no existe."


def test_hu50_clientes_de_mensajes_devuelve_el_cliente_de_cada_mensaje(
    db: Session, crear_usuario: Any
):
    """HU-50: mensaje -> cliente dueño; un id que no existe no aparece y sin ids no consulta."""
    laura = cliente_muro(db, crear_usuario, nombre_usuario="lauragomez")
    pedro = cliente_muro(db, crear_usuario, nombre_usuario="pedrosalas")
    de_laura = mensaje_muro(db, laura.id)
    de_pedro = mensaje_muro(db, pedro.id)

    assert service.clientes_de_mensajes(db, [de_laura.id, de_pedro.id, 999_999]) == {
        de_laura.id: laura.id,
        de_pedro.id: pedro.id,
    }
    assert service.clientes_de_mensajes(db, []) == {}
