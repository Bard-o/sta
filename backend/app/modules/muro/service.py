"""Interfaz pública del módulo muro (HU-41 a HU-43, RF-57 a RF-59).

El cliente escribe en su muro privado y los administradores responden desde la bandeja. Los
mensajes y las respuestas no se editan ni se borran. Ninguna función hace commit: van en la
transacción de quien llama (RNF-17), que en los endpoints es el router.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from html import escape
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import DatosInvalidos, NoEncontrado
from app.core.mail import encolar_correo
from app.core.security import Rol
from app.modules.auditoria import service as auditoria_service
from app.modules.muro import models, schemas
from app.modules.usuarios import service as usuarios_service

_ZONA_NEGOCIO = ZoneInfo("America/Bogota")


def publicar_mensaje(
    db: Session, cliente_id: int, datos: schemas.MensajeMuroEntrada
) -> schemas.MensajeMuro:
    """Publica un mensaje nuevo en el muro del cliente (HU-41, RF-57).

    El texto se guarda tal cual, sin escapar ni recortar (RNF-11). El mensaje queda
    `sin_responder` hasta que un administrador lo responda.
    """
    mensaje = models.MensajeMuro(
        cliente_id=cliente_id,
        tipo=datos.tipo,
        texto=datos.texto,
    )
    db.add(mensaje)
    db.flush()
    return _a_mensaje(mensaje, [])


def obtener_muro(
    db: Session,
    cliente_id: int,
    *,
    pagina: int = 1,
    por_pagina: int = 20,
) -> schemas.PaginaMensajesMuro:
    """Mensajes del cliente con sus respuestas, del más reciente al más antiguo (HU-41)."""
    mensajes, total = _pagina_de_mensajes(db, cliente_id, pagina=pagina, por_pagina=por_pagina)
    return schemas.PaginaMensajesMuro(
        items=mensajes,
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
    )


def listar_bandeja(
    db: Session,
    *,
    estado: schemas.EstadoMensaje | None = None,
    cliente_id: int | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    pagina: int = 1,
    por_pagina: int = 20,
) -> schemas.PaginaBandejaMuros:
    """Bandeja de todos los muros: pendientes primero y luego el más reciente (HU-42, RF-59).

    `sin_responder` cuenta los pendientes que cumplen los filtros de cliente y fecha, sin
    importar el filtro de estado; es el contador de la bandeja.
    """
    if desde is not None and hasta is not None and hasta < desde:
        raise DatosInvalidos(
            "Revisa los rangos marcados.",
            codigo="rango_invalido",
            campos={"hasta": "La fecha final no puede ser anterior a la inicial."},
        )

    filtros = _filtros_de_bandeja(cliente_id=cliente_id, desde=desde, hasta=hasta)
    sin_responder = (
        db.scalar(
            select(func.count())
            .select_from(models.MensajeMuro)
            .where(*filtros, ~_existe_respuesta())
        )
        or 0
    )

    filtros_estado = list(filtros)
    if estado == "respondido":
        filtros_estado.append(_existe_respuesta())
    elif estado == "sin_responder":
        filtros_estado.append(~_existe_respuesta())

    total = (
        db.scalar(select(func.count()).select_from(models.MensajeMuro).where(*filtros_estado)) or 0
    )
    filas = db.scalars(
        select(models.MensajeMuro)
        .where(*filtros_estado)
        .order_by(
            _existe_respuesta().asc(),
            models.MensajeMuro.creado_en.desc(),
            models.MensajeMuro.id.desc(),
        )
        .offset((pagina - 1) * por_pagina)
        .limit(por_pagina)
    ).all()

    respuestas = _respuestas_por_mensaje(db, [fila.id for fila in filas])
    nombres = usuarios_service.nombres_de_usuarios(db, [fila.cliente_id for fila in filas])
    items = [
        schemas.MensajeBandeja(
            **_a_mensaje(fila, respuestas.get(fila.id, [])).model_dump(),
            cliente=_cliente_muro(fila.cliente_id, nombres),
        )
        for fila in filas
    ]
    return schemas.PaginaBandejaMuros(
        items=items,
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
        sin_responder=sin_responder,
    )


def obtener_muro_de_cliente(
    db: Session,
    cliente_id: int,
    *,
    pagina: int = 1,
    por_pagina: int = 20,
) -> schemas.MuroDeCliente:
    """Muro completo de un cliente para un administrador (HU-42).

    Un id que no existe o que no es de un cliente responde `no_encontrado`, igual que uno
    ajeno: no se revela si la cuenta existe.
    """
    nombres = usuarios_service.nombres_de_usuarios(db, [cliente_id])
    datos = nombres.get(cliente_id)
    if datos is None or datos.rol != Rol.CLIENTE:
        raise NoEncontrado("El cliente no existe.")

    mensajes, total = _pagina_de_mensajes(db, cliente_id, pagina=pagina, por_pagina=por_pagina)
    return schemas.MuroDeCliente(
        cliente=_cliente_muro(cliente_id, nombres),
        items=mensajes,
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
    )


def clientes_de_mensajes(db: Session, mensaje_ids: Iterable[int]) -> dict[int, int]:
    """Mensaje del muro -> id del cliente dueño (HU-50, para mostrar «Muro de {cliente}»).

    Los ids que no existen no aparecen en el resultado.
    """
    ids = sorted(set(mensaje_ids))
    if not ids:
        return {}
    filas = db.execute(
        select(models.MensajeMuro.id, models.MensajeMuro.cliente_id).where(
            models.MensajeMuro.id.in_(ids)
        )
    )
    return {mensaje_id: cliente_id for mensaje_id, cliente_id in filas}


def responder_mensaje(
    db: Session,
    mensaje_id: int,
    administrador_id: int,
    datos: schemas.RespuestaMuroEntrada,
) -> schemas.MensajeMuro:
    """Responde un mensaje del muro y devuelve el hilo completo (HU-43, RF-58).

    Un mensaje ya respondido recibe otra respuesta: las autorías de todos los administradores
    se conservan. La respuesta queda en la auditoría y se encola el aviso al cliente en la
    misma transacción.
    """
    mensaje = db.get(models.MensajeMuro, mensaje_id)
    if mensaje is None:
        raise NoEncontrado("El mensaje no existe.")

    respuesta = models.RespuestaMuro(
        mensaje_id=mensaje.id,
        administrador_id=administrador_id,
        texto=datos.texto,
    )
    db.add(respuesta)
    db.flush()

    auditoria_service.registrar(
        db,
        usuario_id=administrador_id,
        accion="muro.responder",
        entidad="mensaje_muro",
        entidad_id=mensaje.id,
        despues={"respuesta_id": respuesta.id, "texto": respuesta.texto},
    )
    _encolar_aviso_de_respuesta(db, mensaje, respuesta, administrador_id)

    return _a_mensaje(mensaje, _respuestas_de_mensaje(db, mensaje.id))


def _pagina_de_mensajes(
    db: Session,
    cliente_id: int,
    *,
    pagina: int,
    por_pagina: int,
) -> tuple[list[schemas.MensajeMuro], int]:
    total = (
        db.scalar(
            select(func.count())
            .select_from(models.MensajeMuro)
            .where(models.MensajeMuro.cliente_id == cliente_id)
        )
        or 0
    )
    filas = db.scalars(
        select(models.MensajeMuro)
        .where(models.MensajeMuro.cliente_id == cliente_id)
        .order_by(models.MensajeMuro.creado_en.desc(), models.MensajeMuro.id.desc())
        .offset((pagina - 1) * por_pagina)
        .limit(por_pagina)
    ).all()
    respuestas = _respuestas_por_mensaje(db, [fila.id for fila in filas])
    return [_a_mensaje(fila, respuestas.get(fila.id, [])) for fila in filas], total


def _filtros_de_bandeja(
    *,
    cliente_id: int | None,
    desde: date | None,
    hasta: date | None,
) -> list[object]:
    filtros: list[object] = []
    if cliente_id is not None:
        filtros.append(models.MensajeMuro.cliente_id == cliente_id)
    if desde is not None:
        filtros.append(models.MensajeMuro.creado_en >= _inicio_del_dia(desde))
    if hasta is not None:
        filtros.append(models.MensajeMuro.creado_en < _inicio_del_dia(hasta + timedelta(days=1)))
    return filtros


def _existe_respuesta():
    """Subconsulta correlacionada: el mensaje tiene al menos una respuesta (RF-58)."""
    return (
        select(models.RespuestaMuro.id)
        .where(models.RespuestaMuro.mensaje_id == models.MensajeMuro.id)
        .exists()
    )


def _inicio_del_dia(fecha: date) -> datetime:
    """Medianoche de `fecha` en hora de Colombia, en UTC (filtros de HU-42)."""
    return datetime.combine(fecha, time.min, tzinfo=_ZONA_NEGOCIO).astimezone(UTC)


def _respuestas_por_mensaje(
    db: Session, mensaje_ids: list[int]
) -> dict[int, list[schemas.RespuestaMuro]]:
    if not mensaje_ids:
        return {}
    filas = db.scalars(
        select(models.RespuestaMuro)
        .where(models.RespuestaMuro.mensaje_id.in_(mensaje_ids))
        .order_by(models.RespuestaMuro.creada_en, models.RespuestaMuro.id)
    ).all()
    nombres = usuarios_service.nombres_de_usuarios(db, [fila.administrador_id for fila in filas])
    por_mensaje: dict[int, list[schemas.RespuestaMuro]] = {}
    for fila in filas:
        por_mensaje.setdefault(fila.mensaje_id, []).append(_a_respuesta(fila, nombres))
    return por_mensaje


def _respuestas_de_mensaje(db: Session, mensaje_id: int) -> list[schemas.RespuestaMuro]:
    return _respuestas_por_mensaje(db, [mensaje_id]).get(mensaje_id, [])


def _a_mensaje(
    fila: models.MensajeMuro, respuestas: list[schemas.RespuestaMuro]
) -> schemas.MensajeMuro:
    return schemas.MensajeMuro(
        id=fila.id,
        tipo=fila.tipo,
        texto=fila.texto,
        creado_en=fila.creado_en,
        estado="respondido" if respuestas else "sin_responder",
        respuestas=respuestas,
    )


def _a_respuesta(
    fila: models.RespuestaMuro,
    nombres: dict[int, usuarios_service.NombreDeUsuario],
) -> schemas.RespuestaMuro:
    autor = nombres.get(fila.administrador_id)
    return schemas.RespuestaMuro(
        id=fila.id,
        texto=fila.texto,
        creada_en=fila.creada_en,
        administrador=schemas.AutorRespuesta(
            id=fila.administrador_id,
            nombre=autor.nombre if autor is not None else "Administrador",
        ),
    )


def _cliente_muro(
    cliente_id: int, nombres: dict[int, usuarios_service.NombreDeUsuario]
) -> schemas.ClienteMuro:
    datos = nombres.get(cliente_id)
    if datos is None:
        return schemas.ClienteMuro(id=cliente_id, nombre="Cliente", nombre_usuario="")
    return schemas.ClienteMuro(
        id=datos.id, nombre=datos.nombre, nombre_usuario=datos.nombre_usuario
    )


def _encolar_aviso_de_respuesta(
    db: Session,
    mensaje: models.MensajeMuro,
    respuesta: models.RespuestaMuro,
    administrador_id: int,
) -> None:
    """Avisa al cliente por correo dentro de la transacción de la respuesta (RF-58).

    El HTML escapa el texto de la respuesta; el texto plano lo lleva tal cual, porque el
    correo no lo interpreta como HTML (RNF-11).
    """
    nombres = usuarios_service.nombres_de_usuarios(db, [mensaje.cliente_id, administrador_id])
    cliente = nombres.get(mensaje.cliente_id)
    if cliente is None or cliente.email is None:
        return
    administrador = nombres.get(administrador_id)
    nombre_admin = administrador.nombre if administrador is not None else "Un administrador"
    base = get_settings().frontend_url.rstrip("/")
    texto = (
        f"Hola {cliente.nombre}:\n\n"
        f"{nombre_admin} respondió tu mensaje del muro:\n\n"
        f"{respuesta.texto}\n\n"
        f"Puedes verlo en {base}/muro"
    )
    html = (
        f"<p>Hola {escape(cliente.nombre)}:</p>"
        f"<p><strong>{escape(nombre_admin)}</strong> respondió tu mensaje del muro:</p>"
        f"<blockquote>{escape(respuesta.texto)}</blockquote>"
        f'<p><a href="{escape(base)}/muro">Ver mi muro</a></p>'
    )
    encolar_correo(db, cliente.email, "Respondieron en tu muro", texto, html)
