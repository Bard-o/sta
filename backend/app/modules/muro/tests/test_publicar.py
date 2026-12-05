"""HU-41, RF-57: el cliente publica en su muro y solo ve sus propios mensajes."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.modules.muro import schemas, service
from app.modules.muro.models import MensajeMuro
from app.modules.muro.tests.fabricas import cliente_muro, mensaje_muro


def test_hu41_publicar_guarda_el_mensaje_con_su_fecha_y_estado(db: Session, crear_usuario: Any):
    """HU-41: el mensaje nace sin responder y con su fecha en UTC."""
    cliente = cliente_muro(db, crear_usuario)

    mensaje = service.publicar_mensaje(
        db,
        cliente.id,
        schemas.MensajeMuroEntrada(
            tipo="reclamo",
            texto="Mi vuelo STA-00012 salió con 40 minutos de retraso.",
        ),
    )

    assert mensaje.id is not None
    assert mensaje.tipo == "reclamo"
    assert mensaje.estado == "sin_responder"
    assert mensaje.respuestas == []
    assert mensaje.creado_en.tzinfo is not None

    fila = db.get(MensajeMuro, mensaje.id)
    assert fila is not None
    assert fila.cliente_id == cliente.id
    assert fila.texto == "Mi vuelo STA-00012 salió con 40 minutos de retraso."


def test_hu41_el_texto_con_html_y_espacios_se_guarda_tal_cual(db: Session, crear_usuario: Any):
    """HU-41, RNF-11: no se escapa, no se recorta y no se elimina el HTML."""
    cliente = cliente_muro(db, crear_usuario)
    texto = "  <b>Hola</b> & <script>alert(1)</script>\n"

    mensaje = service.publicar_mensaje(
        db,
        cliente.id,
        schemas.MensajeMuroEntrada(tipo="peticion", texto=texto),
    )

    assert mensaje.texto == texto
    assert db.get(MensajeMuro, mensaje.id).texto == texto


def test_hu41_el_muro_solo_trae_los_mensajes_del_cliente(db: Session, crear_usuario: Any):
    """HU-41: cada cliente ve su muro y no el de los demás."""
    laura = cliente_muro(db, crear_usuario, nombre_usuario="lauragomez")
    carlos = cliente_muro(
        db, crear_usuario, nombre_usuario="carlosgomez", nombres="Carlos", apellidos="Gómez"
    )
    mensaje_laura = mensaje_muro(db, laura.id, texto="Mensaje de Laura")
    mensaje_carlos = mensaje_muro(db, carlos.id, texto="Mensaje de Carlos")

    muro_laura = service.obtener_muro(db, laura.id)

    assert muro_laura.total == 1
    assert [item.id for item in muro_laura.items] == [mensaje_laura.id]
    assert mensaje_carlos.id not in [item.id for item in muro_laura.items]


def test_hu41_el_muro_ordena_del_mas_reciente_al_mas_antiguo_y_pagina(
    db: Session, crear_usuario: Any
):
    """HU-41: el más reciente primero y la paginación conserva el total."""
    cliente = cliente_muro(db, crear_usuario)
    ahora = datetime.now(UTC)
    primero = mensaje_muro(db, cliente.id, texto="Primero", creado_en=ahora - timedelta(days=2))
    segundo = mensaje_muro(db, cliente.id, texto="Segundo", creado_en=ahora - timedelta(days=1))
    tercero = mensaje_muro(db, cliente.id, texto="Tercero", creado_en=ahora)

    pagina_1 = service.obtener_muro(db, cliente.id, pagina=1, por_pagina=2)
    pagina_2 = service.obtener_muro(db, cliente.id, pagina=2, por_pagina=2)

    assert [item.id for item in pagina_1.items] == [tercero.id, segundo.id]
    assert [item.id for item in pagina_2.items] == [primero.id]
    assert pagina_1.total == 3
    assert pagina_2.total == 3
    assert pagina_1.pagina == 1
    assert pagina_2.pagina == 2
