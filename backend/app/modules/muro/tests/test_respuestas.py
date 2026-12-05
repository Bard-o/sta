"""HU-43, RF-58: respuestas de los administradores, auditoría y aviso por correo."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import CorreoEnCola
from app.core.errors import NoEncontrado
from app.core.mail import enviar_pendientes
from app.core.testing import SmtpFalso
from app.modules.auditoria.models import RegistroAuditoria
from app.modules.muro import schemas, service
from app.modules.muro.tests.fabricas import (
    administrador_muro,
    cliente_muro,
    mensaje_muro,
)


def test_hu43_responder_agrega_la_respuesta_con_autor_y_fecha(db: Session, crear_usuario: Any):
    """HU-43: la respuesta conserva su autor y deja el mensaje como respondido."""
    cliente = cliente_muro(db, crear_usuario, nombre_usuario="lauragomez")
    admin = administrador_muro(
        db, crear_usuario, nombre_usuario="mlopez", nombres="María", apellidos="López"
    )
    mensaje = mensaje_muro(db, cliente.id)

    actualizado = service.responder_mensaje(
        db,
        mensaje.id,
        admin.id,
        schemas.RespuestaMuroEntrada(texto="Revisamos el caso y te escribimos."),
    )

    assert actualizado.id == mensaje.id
    assert actualizado.estado == "respondido"
    assert len(actualizado.respuestas) == 1
    respuesta = actualizado.respuestas[0]
    assert respuesta.texto == "Revisamos el caso y te escribimos."
    assert respuesta.administrador.id == admin.id
    assert respuesta.administrador.nombre == "María López"
    assert respuesta.creada_en.tzinfo is not None


def test_hu43_dos_administradores_quedan_registrados_en_el_hilo(db: Session, crear_usuario: Any):
    """HU-43: un mensaje ya respondido recibe otra respuesta sin perder la autoría anterior."""
    cliente = cliente_muro(db, crear_usuario)
    maria = administrador_muro(
        db, crear_usuario, nombre_usuario="mlopez", nombres="María", apellidos="López"
    )
    carlos = administrador_muro(
        db, crear_usuario, nombre_usuario="cruiz", nombres="Carlos", apellidos="Ruiz"
    )
    mensaje = mensaje_muro(db, cliente.id)

    service.responder_mensaje(
        db, mensaje.id, maria.id, schemas.RespuestaMuroEntrada(texto="Primera respuesta")
    )
    actualizado = service.responder_mensaje(
        db, mensaje.id, carlos.id, schemas.RespuestaMuroEntrada(texto="Segunda respuesta")
    )

    assert [respuesta.texto for respuesta in actualizado.respuestas] == [
        "Primera respuesta",
        "Segunda respuesta",
    ]
    assert [respuesta.administrador.nombre for respuesta in actualizado.respuestas] == [
        "María López",
        "Carlos Ruiz",
    ]


def test_hu43_cada_respuesta_queda_en_auditoria(db: Session, crear_usuario: Any):
    """HU-43, RF-26: cada respuesta deja un registro con su administrador y su texto."""
    cliente = cliente_muro(db, crear_usuario)
    admin = administrador_muro(db, crear_usuario)
    mensaje = mensaje_muro(db, cliente.id)

    service.responder_mensaje(
        db, mensaje.id, admin.id, schemas.RespuestaMuroEntrada(texto="Respuesta auditada")
    )

    registros = db.scalars(
        select(RegistroAuditoria).where(
            RegistroAuditoria.accion == "muro.responder",
            RegistroAuditoria.entidad == "mensaje_muro",
            RegistroAuditoria.entidad_id == mensaje.id,
        )
    ).all()
    assert len(registros) == 1
    assert registros[0].usuario_id == admin.id
    assert registros[0].despues is not None
    assert registros[0].despues["texto"] == "Respuesta auditada"
    assert isinstance(registros[0].despues["respuesta_id"], int)


def test_hu43_el_aviso_al_cliente_escapa_el_html(
    db: Session, crear_usuario: Any, smtp_falso: SmtpFalso
):
    """HU-43, RNF-11: el correo sale al cliente y el HTML de la respuesta no se interpreta."""
    cliente = cliente_muro(
        db, crear_usuario, nombre_usuario="lauragomez", email="laura@example.com"
    )
    admin = administrador_muro(db, crear_usuario)
    mensaje = mensaje_muro(db, cliente.id, texto="<script>alert(1)</script>")

    service.responder_mensaje(
        db,
        mensaje.id,
        admin.id,
        schemas.RespuestaMuroEntrada(texto="<b>Ya lo revisamos</b>"),
    )

    correo = db.scalars(select(CorreoEnCola)).one()
    assert correo.destinatario == "laura@example.com"
    assert correo.asunto == "Respondieron en tu muro"
    assert "<b>Ya lo revisamos</b>" in correo.texto
    assert "<b>Ya lo revisamos</b>" not in (correo.html or "")
    assert "&lt;b&gt;Ya lo revisamos&lt;/b&gt;" in (correo.html or "")

    enviados = enviar_pendientes(db, datetime.now(UTC) + timedelta(minutes=1))

    assert enviados == 1
    assert len(smtp_falso.enviados) == 1
    assert smtp_falso.enviados[0]["To"] == "laura@example.com"


def test_hu43_responder_un_mensaje_inexistente_responde_404(db: Session, crear_usuario: Any):
    """HU-43: el mensaje debe existir."""
    admin = administrador_muro(db, crear_usuario)

    with pytest.raises(NoEncontrado) as error:
        service.responder_mensaje(db, 999_999, admin.id, schemas.RespuestaMuroEntrada(texto="Hola"))

    assert error.value.mensaje == "El mensaje no existe."
