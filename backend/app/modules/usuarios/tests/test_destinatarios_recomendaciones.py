"""HU-45, RF-63: destinatarios del correo semanal de recomendaciones.

Cada test cita el criterio que cubre. La tarea que envía el correo vive en `recomendacion`
(#237); aquí se prueba la lista que consulta y el registro del último envío.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import Rol
from app.modules.usuarios import service
from app.modules.usuarios.models import Usuario

AHORA = datetime(2027, 3, 10, 15, 0, tzinfo=UTC)
DIAS = 7


def _cliente(
    db: Session,
    crear_usuario: Callable[..., Any],
    *,
    nombre_usuario: str,
    email: str,
    rol: Rol = Rol.CLIENTE,
    verificado: bool = True,
    activo: bool = True,
    recomendaciones: bool = True,
    ultimo_correo: datetime | None = None,
) -> Usuario:
    usuario = crear_usuario(rol, nombre_usuario=nombre_usuario, email=email, activo=activo)
    usuario.email_verificado = verificado
    usuario.nombres = nombre_usuario.capitalize()
    usuario.suscrito_recomendaciones = recomendaciones
    usuario.ultimo_correo_recomendaciones_en = ultimo_correo
    db.commit()
    return usuario


def test_rf63_incluye_clientes_activos_verificados_y_con_la_preferencia_activa(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-63: reciben el correo los clientes elegibles, con su correo y su nombre."""
    laura = _cliente(db, crear_usuario, nombre_usuario="lauragomez", email="laura@example.com")
    pedro = _cliente(db, crear_usuario, nombre_usuario="pedrorios", email="pedro@example.com")

    destinatarios = service.destinatarios_recomendaciones(db, AHORA)

    assert [destinatario.usuario_id for destinatario in destinatarios] == [laura.id, pedro.id]
    assert [destinatario.email for destinatario in destinatarios] == [
        "laura@example.com",
        "pedro@example.com",
    ]
    assert [destinatario.nombres for destinatario in destinatarios] == ["Lauragomez", "Pedrorios"]


def test_rf63_excluye_quien_desactivo_la_preferencia(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-63: un cliente que desactivó el correo no vuelve a ser destinatario."""
    activo = _cliente(db, crear_usuario, nombre_usuario="activo", email="activo@example.com")
    _cliente(
        db,
        crear_usuario,
        nombre_usuario="apagado",
        email="apagado@example.com",
        recomendaciones=False,
    )

    destinatarios = service.destinatarios_recomendaciones(db, AHORA)

    assert [destinatario.usuario_id for destinatario in destinatarios] == [activo.id]


def test_rf63_excluye_sin_verificar_inactivos_y_staff(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-63: solo clientes activos y con el correo verificado; el staff no recibe el correo."""
    activo = _cliente(db, crear_usuario, nombre_usuario="activo", email="activo@example.com")
    _cliente(
        db,
        crear_usuario,
        nombre_usuario="sinverificar",
        email="sinverificar@example.com",
        verificado=False,
    )
    _cliente(
        db,
        crear_usuario,
        nombre_usuario="inactivo",
        email="inactivo@example.com",
        activo=False,
    )
    admin = _cliente(
        db,
        crear_usuario,
        nombre_usuario="admin",
        email="admin@example.com",
        rol=Rol.ADMIN,
    )
    root = _cliente(
        db,
        crear_usuario,
        nombre_usuario="root",
        email=None,
        rol=Rol.ROOT,
    )
    assert admin.suscrito_recomendaciones is True
    assert root.suscrito_recomendaciones is True

    destinatarios = service.destinatarios_recomendaciones(db, AHORA)

    assert [destinatario.usuario_id for destinatario in destinatarios] == [activo.id]


def test_rf63_excluye_quien_recibio_correo_hace_menos_de_7_dias(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-63: quien recibió el correo hace menos de una semana no lo recibe otra vez."""
    activo = _cliente(db, crear_usuario, nombre_usuario="activo", email="activo@example.com")
    _cliente(
        db,
        crear_usuario,
        nombre_usuario="reciente",
        email="reciente@example.com",
        ultimo_correo=AHORA - timedelta(days=DIAS - 1),
    )

    destinatarios = service.destinatarios_recomendaciones(db, AHORA)

    assert [destinatario.usuario_id for destinatario in destinatarios] == [activo.id]


def test_rf63_incluye_en_el_borde_exacto_de_7_dias(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-63: al cumplirse exactamente una semana, el cliente vuelve a ser destinatario."""
    usuario = _cliente(
        db,
        crear_usuario,
        nombre_usuario="justo",
        email="justo@example.com",
        ultimo_correo=AHORA - timedelta(days=DIAS),
    )

    destinatarios = service.destinatarios_recomendaciones(db, AHORA)

    assert [destinatario.usuario_id for destinatario in destinatarios] == [usuario.id]


def test_rf63_marcar_correo_guarda_la_fecha_y_actualiza_la_anterior(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-63: tras marcar el envío, el cliente deja de ser destinatario hasta que pase la semana."""
    usuario = _cliente(db, crear_usuario, nombre_usuario="lauragomez", email="laura@example.com")

    service.marcar_correo_recomendaciones(db, usuario.id, AHORA)
    db.flush()

    assert service.destinatarios_recomendaciones(db, AHORA + timedelta(days=DIAS - 1)) == []
    assert [
        destinatario.usuario_id
        for destinatario in service.destinatarios_recomendaciones(db, AHORA + timedelta(days=DIAS))
    ] == [usuario.id]

    service.marcar_correo_recomendaciones(db, usuario.id, AHORA + timedelta(days=1))
    db.flush()

    db.expire_all()
    guardado = db.get(Usuario, usuario.id)
    assert guardado is not None
    assert guardado.ultimo_correo_recomendaciones_en == AHORA + timedelta(days=1)
