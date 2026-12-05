"""Modelo del muro: la base rechaza el texto vacío, el que pasa de 2000 y el tipo inválido."""

from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.muro.models import MAX_TEXTO_MURO, MensajeMuro, RespuestaMuro
from app.modules.muro.tests.fabricas import administrador_muro, cliente_muro, mensaje_muro


def test_mensaje_rechaza_texto_vacio_en_la_base(db: Session, crear_usuario: Any):
    cliente = cliente_muro(db, crear_usuario)
    db.add(MensajeMuro(cliente_id=cliente.id, tipo="queja", texto="   "))

    with pytest.raises(IntegrityError):
        db.flush()


def test_mensaje_rechaza_texto_de_mas_de_2000_en_la_base(db: Session, crear_usuario: Any):
    cliente = cliente_muro(db, crear_usuario)
    db.add(
        MensajeMuro(
            cliente_id=cliente.id,
            tipo="queja",
            texto="a" * (MAX_TEXTO_MURO + 1),
        )
    )

    with pytest.raises(IntegrityError):
        db.flush()


def test_mensaje_rechaza_un_tipo_fuera_del_contrato(db: Session, crear_usuario: Any):
    cliente = cliente_muro(db, crear_usuario)
    db.add(MensajeMuro(cliente_id=cliente.id, tipo="otro", texto="Hola"))

    with pytest.raises(IntegrityError):
        db.flush()


def test_respuesta_rechaza_texto_vacio_en_la_base(db: Session, crear_usuario: Any):
    cliente = cliente_muro(db, crear_usuario)
    admin = administrador_muro(db, crear_usuario)
    mensaje = mensaje_muro(db, cliente.id)
    db.add(
        RespuestaMuro(
            mensaje_id=mensaje.id,
            administrador_id=admin.id,
            texto=" \n\t ",
        )
    )

    with pytest.raises(IntegrityError):
        db.flush()
