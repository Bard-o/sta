"""Interfaz pública del módulo auditoría. Otros módulos solo llaman a estas funciones.

Los registros no se modifican ni se borran (RF-26, RNF-16). `registrar` los escribe en la misma
transacción que la acción auditada; la consulta de HU-50 los lee, los filtra y arma el «Objeto»,
el «Antes» y el «Después» que muestra la pantalla.
"""

import json
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, cast, get_args
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import DatosInvalidos
from app.core.security import Rol
from app.modules.auditoria.models import RegistroAuditoria

_ZONA_NEGOCIO = ZoneInfo("America/Bogota")

AccionAuditada = Literal[
    "vuelo.crear",
    "vuelo.editar",
    "vuelo.cancelar",
    "vuelo.cancelar_fuerza_mayor",
    "promocion.crear",
    "administrador.crear",
    "administrador.reenviar_invitacion",
    "administrador.desactivar",
    "administrador.reactivar",
    "muro.responder",
]
EntidadAuditada = Literal["vuelo", "promocion", "usuario", "mensaje_muro"]

_ACCIONES_AUDITADAS = frozenset(get_args(AccionAuditada))
_ENTIDADES_AUDITADAS = frozenset(get_args(EntidadAuditada))

# Claves que podrían llevar una contraseña. Se comparan sin tildes y en minúscula.
_RAICES_CONTRASENA = ("contrasena", "password", "passwd", "pwd", "secret", "secreto")
# `confirmacion` repite la contraseña nueva en los schemas de usuarios (HU-05, HU-06, HU-12).
_CLAVES_CONTRASENA = frozenset({"clave", "confirmacion"})


def _normalizar(clave: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", clave).encode("ascii", "ignore").decode()
    return sin_tildes.strip().lower()


def _es_clave_de_contrasena(clave: object) -> bool:
    normalizada = _normalizar(str(clave))
    return normalizada in _CLAVES_CONTRASENA or any(
        raiz in normalizada for raiz in _RAICES_CONTRASENA
    )


def _revisar_claves(valor: Any, campo: str) -> None:
    if isinstance(valor, dict):
        for clave, contenido in valor.items():
            if _es_clave_de_contrasena(clave):
                raise DatosInvalidos(campos={campo: "No puede contener contraseñas."})
            _revisar_claves(contenido, campo)
    elif isinstance(valor, (list, tuple)):
        for elemento in valor:
            _revisar_claves(elemento, campo)


def _validar_detalle(valor: dict[str, Any] | None, campo: str) -> None:
    if valor is None:
        return
    if not isinstance(valor, dict):
        raise DatosInvalidos(campos={campo: "Debe ser un objeto JSON."})
    _revisar_claves(valor, campo)
    try:
        json.dumps(valor, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raise DatosInvalidos(
            campos={campo: "Solo admite valores serializables en JSON (fechas en ISO 8601)."}
        ) from None


def registrar(
    db: Session,
    *,
    usuario_id: int,
    accion: AccionAuditada,
    entidad: EntidadAuditada,
    entidad_id: int,
    antes: dict[str, Any] | None = None,
    despues: dict[str, Any] | None = None,
) -> None:
    """Registra una acción administrativa con la fecha y hora actuales en UTC.

    `antes` y `despues` llevan solo valores serializables en JSON (fechas en ISO 8601) y nunca
    claves de contraseña. No hace commit: el registro entra en la misma transacción que la
    acción, o no entra (RF-26, RNF-17).
    """
    if accion not in _ACCIONES_AUDITADAS:
        raise DatosInvalidos(campos={"accion": "No es una acción auditable."})
    if entidad not in _ENTIDADES_AUDITADAS:
        raise DatosInvalidos(campos={"entidad": "No es una entidad auditable."})
    _validar_detalle(antes, "antes")
    _validar_detalle(despues, "despues")

    db.add(
        RegistroAuditoria(
            usuario_id=usuario_id,
            accion=accion,
            entidad=entidad,
            entidad_id=entidad_id,
            antes=antes,
            despues=despues,
        )
    )
    db.flush()


# ---------- Consulta de HU-50 ----------

# Orden en el que se muestran los campos de un `vuelo.editar`. Es el de `_detalle_auditoria`
# de `vuelos.service`, que es el que fija el contrato de la iteración 4.
_CAMPOS_VUELO = (
    "codigo",
    "tipo",
    "origen",
    "destino",
    "salida",
    "llegada",
    "duracion_minutos",
    "precio_economica",
    "precio_primera",
    "capacidad_primera",
    "capacidad_economica",
    "estado",
)
_ESTADO_VUELO = {
    "programado": "Programado",
    "realizado": "Realizado",
    "cancelado": "Cancelado",
}
_ESTADO_ADMINISTRADOR = {
    "activo": "Activo",
    "inactivo": "Inactivo",
    "invitacion_pendiente": "Invitación pendiente",
    "invitacion_vencida": "Invitación vencida",
}
_NOMBRE_CLASE = {"economica": "económica", "primera": "primera"}
_MAX_RESUMEN_MURO = 80


@dataclass(frozen=True)
class UsuarioVisto:
    """Usuario que aparece en el filtro y en cada registro de la auditoría."""

    id: int
    nombre_usuario: str
    nombre: str
    rol: Rol


@dataclass(frozen=True)
class RegistroVisto:
    """Registro de auditoría con el «Objeto», el «Antes» y el «Después» ya resueltos."""

    id: int
    creado_en: datetime
    usuario: UsuarioVisto
    accion: AccionAuditada
    entidad: EntidadAuditada
    entidad_id: int
    objeto: str
    antes: dict[str, Any] | None
    despues: dict[str, Any] | None
    resumen_antes: str | None
    resumen_despues: str | None


@dataclass(frozen=True)
class PaginaRegistros:
    """Página de la consulta, con el total de registros que pasan los filtros."""

    items: list[RegistroVisto]
    total: int
    pagina: int
    por_pagina: int


def listar(
    db: Session,
    *,
    usuario_id: int | None = None,
    accion: AccionAuditada | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    pagina: int = 1,
    por_pagina: int = 20,
) -> PaginaRegistros:
    """Registros de auditoría, del más reciente al más antiguo (HU-50, RF-26).

    `usuario_id`, `accion` y el rango de días de Colombia se combinan. `desde` y `hasta`
    incluyen el día completo; `total` cuenta los registros que pasan los filtros. No hace
    commit: es una consulta de solo lectura (RNF-16).
    """
    if desde is not None and hasta is not None and hasta < desde:
        raise DatosInvalidos(
            "Revisa los rangos marcados.",
            codigo="rango_invalido",
            campos={"hasta": "La fecha final no puede ser anterior a la inicial."},
        )

    filtros = _filtros(usuario_id=usuario_id, accion=accion, desde=desde, hasta=hasta)
    total = db.scalar(select(func.count()).select_from(RegistroAuditoria).where(*filtros)) or 0
    filas = db.scalars(
        select(RegistroAuditoria)
        .where(*filtros)
        .order_by(RegistroAuditoria.creado_en.desc(), RegistroAuditoria.id.desc())
        .offset((pagina - 1) * por_pagina)
        .limit(por_pagina)
    ).all()
    contexto = _contexto(db, filas)
    return PaginaRegistros(
        items=[_a_registro(fila, contexto) for fila in filas],
        total=total,
        pagina=pagina,
        por_pagina=por_pagina,
    )


def listar_usuarios(db: Session) -> list[UsuarioVisto]:
    """Usuarios con al menos un registro, ordenados por nombre de usuario (HU-50)."""
    from app.modules.usuarios import service as usuarios_service

    ids = db.scalars(select(RegistroAuditoria.usuario_id).distinct()).all()
    nombres = usuarios_service.nombres_de_usuarios(db, ids)
    return sorted(
        (_a_usuario(nombres[usuario_id]) for usuario_id in ids if usuario_id in nombres),
        key=lambda usuario: usuario.nombre_usuario,
    )


def _filtros(
    *,
    usuario_id: int | None,
    accion: AccionAuditada | None,
    desde: date | None,
    hasta: date | None,
) -> list[Any]:
    filtros: list[Any] = []
    if usuario_id is not None:
        filtros.append(RegistroAuditoria.usuario_id == usuario_id)
    if accion is not None:
        filtros.append(RegistroAuditoria.accion == accion)
    if desde is not None:
        filtros.append(RegistroAuditoria.creado_en >= _inicio_del_dia(desde))
    if hasta is not None:
        filtros.append(RegistroAuditoria.creado_en < _inicio_del_dia(hasta + timedelta(days=1)))
    return filtros


def _inicio_del_dia(fecha: date) -> datetime:
    """Medianoche de `fecha` en hora de Colombia, en UTC (filtros de HU-50)."""
    return datetime.combine(fecha, datetime.min.time(), tzinfo=_ZONA_NEGOCIO).astimezone(UTC)


@dataclass(frozen=True)
class _Contexto:
    """Datos de otros módulos que se resuelven una sola vez para toda la página."""

    usuarios: dict[int, Any]
    codigos: dict[int, str]
    vuelos: dict[int, Any]
    ciudades: dict[str, Any]
    clientes: dict[int, int]


def _contexto(db: Session, filas: list[RegistroAuditoria]) -> _Contexto:
    # Imports diferidos: usuarios, vuelos y muro importan `auditoria.service` al cargarse.
    from app.modules.muro import service as muro_service
    from app.modules.usuarios import service as usuarios_service
    from app.modules.vuelos import service as vuelos_service

    usuario_ids = {fila.usuario_id for fila in filas}
    vuelo_ids: set[int] = set()
    mensaje_ids: set[int] = set()
    for fila in filas:
        if fila.entidad == "vuelo":
            vuelo_ids.add(fila.entidad_id)
        elif fila.accion == "promocion.crear":
            vuelo_id = (fila.despues or {}).get("vuelo_id")
            if isinstance(vuelo_id, int):
                vuelo_ids.add(vuelo_id)
        elif fila.accion == "muro.responder":
            mensaje_ids.add(fila.entidad_id)

    clientes = _clientes_de_mensajes(muro_service, db, mensaje_ids)
    nombres = usuarios_service.nombres_de_usuarios(db, sorted(usuario_ids | set(clientes.values())))
    return _Contexto(
        usuarios=nombres,
        codigos=vuelos_service.codigos_de_vuelos(db, sorted(vuelo_ids)),
        vuelos=vuelos_service.datos_de_vuelos_evento(db, vuelo_ids),
        ciudades={ciudad.codigo: ciudad for ciudad in vuelos_service.listar_ciudades(db)},
        clientes=clientes,
    )


def _clientes_de_mensajes(muro_service: Any, db: Session, mensaje_ids: set[int]) -> dict[int, int]:
    """Mensaje del muro -> cliente dueño, con la función pública de `muro.service`.

    La función llega con el contrato de la iteración 4 (@pandi-5). Mientras no esté, el
    «Objeto» de `muro.responder` cae al formato genérico.
    """
    if not mensaje_ids:
        return {}
    funcion = getattr(muro_service, "clientes_de_mensajes", None)
    return funcion(db, sorted(mensaje_ids)) if funcion is not None else {}


def _a_registro(fila: RegistroAuditoria, contexto: _Contexto) -> RegistroVisto:
    usuario = contexto.usuarios.get(fila.usuario_id)
    if usuario is None:
        raise RuntimeError(f"El usuario {fila.usuario_id} de la auditoría no existe.")
    resumen_antes, resumen_despues = _resumenes(fila, contexto)
    return RegistroVisto(
        id=fila.id,
        creado_en=fila.creado_en,
        usuario=_a_usuario(usuario),
        accion=cast(AccionAuditada, fila.accion),
        entidad=cast(EntidadAuditada, fila.entidad),
        entidad_id=fila.entidad_id,
        objeto=_objeto(fila, contexto),
        antes=fila.antes,
        despues=fila.despues,
        resumen_antes=resumen_antes,
        resumen_despues=resumen_despues,
    )


def _a_usuario(datos: Any) -> UsuarioVisto:
    return UsuarioVisto(
        id=datos.id,
        nombre_usuario=datos.nombre_usuario,
        nombre=datos.nombre,
        rol=datos.rol,
    )


def _objeto(fila: RegistroAuditoria, contexto: _Contexto) -> str:
    fallback = f"{fila.entidad} {fila.entidad_id}"
    if fila.accion.startswith("vuelo."):
        return contexto.codigos.get(fila.entidad_id, fallback)
    if fila.accion == "promocion.crear":
        vuelo_id = (fila.despues or {}).get("vuelo_id")
        if isinstance(vuelo_id, int):
            return contexto.codigos.get(vuelo_id, fallback)
        return fallback
    if fila.accion.startswith("administrador."):
        datos = fila.despues or fila.antes or {}
        nombre_usuario = datos.get("nombre_usuario")
        return str(nombre_usuario) if nombre_usuario else fallback
    if fila.accion == "muro.responder":
        cliente_id = contexto.clientes.get(fila.entidad_id)
        cliente = contexto.usuarios.get(cliente_id) if cliente_id is not None else None
        return f"Muro de {cliente.nombre}" if cliente is not None else fallback
    return fallback


def _resumenes(fila: RegistroAuditoria, contexto: _Contexto) -> tuple[str | None, str | None]:
    antes = fila.antes
    despues = fila.despues
    match fila.accion:
        case "vuelo.crear":
            return None, _resumen_vuelo_creado(despues, contexto)
        case "vuelo.editar":
            datos_vuelo = contexto.vuelos.get(fila.entidad_id)
            return (
                _resumen_vuelo_editado(antes, datos_vuelo, contexto),
                _resumen_vuelo_editado(despues, datos_vuelo, contexto),
            )
        case "vuelo.cancelar":
            return "Programado", "Cancelado"
        case "vuelo.cancelar_fuerza_mayor":
            return "Programado", _resumen_fuerza_mayor(despues)
        case "promocion.crear":
            return None, _resumen_promocion(despues)
        case "administrador.crear" | "administrador.reenviar_invitacion":
            return None, _resumen_invitacion(despues)
        case "administrador.desactivar" | "administrador.reactivar":
            return _estado_administrador(antes), _estado_administrador(despues)
        case "muro.responder":
            return None, _resumen_muro(despues)
        case _:
            return None, None


def _resumen_vuelo_creado(despues: dict[str, Any] | None, contexto: _Contexto) -> str | None:
    if not despues:
        return None
    origen = contexto.ciudades.get(despues.get("origen"))
    destino = contexto.ciudades.get(despues.get("destino"))
    salida = despues.get("salida")
    if origen is None or destino is None or not isinstance(salida, str):
        return None
    fecha = _fecha_local(salida, origen.zona_horaria)
    if fecha is None:
        return None
    return f"{origen.nombre} → {destino.nombre}, {fecha}"


def _resumen_vuelo_editado(
    valores: dict[str, Any] | None,
    datos_vuelo: Any,
    contexto: _Contexto,
) -> str | None:
    if not valores:
        return None
    partes = [
        _etiqueta_vuelo(campo, valores[campo], datos_vuelo, contexto)
        for campo in _CAMPOS_VUELO
        if campo in valores
    ]
    # Un campo nuevo que no esté en el catálogo no se pierde: se muestra con su nombre.
    partes.extend(f"{campo} {valores[campo]}" for campo in valores if campo not in _CAMPOS_VUELO)
    return "; ".join(partes) or None


def _etiqueta_vuelo(
    campo: str,
    valor: object,
    datos_vuelo: Any,
    contexto: _Contexto,
) -> str:
    match campo:
        case "codigo":
            return f"Código {valor}"
        case "tipo":
            return f"Tipo {_capitalizar(valor)}"
        case "origen":
            return f"Origen {_nombre_ciudad(valor, contexto)}"
        case "destino":
            return f"Destino {_nombre_ciudad(valor, contexto)}"
        case "salida":
            fecha = _fecha_local(valor, _zona(datos_vuelo, contexto, "origen"))
            return f"Salida {fecha or valor}"
        case "llegada":
            fecha = _fecha_local(valor, _zona(datos_vuelo, contexto, "destino"))
            return f"Llegada {fecha or valor}"
        case "duracion_minutos":
            return f"Duración {_duracion(valor)}"
        case "precio_economica":
            return f"Precio económica {_dinero(valor)}"
        case "precio_primera":
            return f"Precio primera {_dinero(valor)}"
        case "capacidad_economica":
            return f"Sillas en económica {valor}"
        case "capacidad_primera":
            return f"Sillas en primera {valor}"
        case "estado":
            return f"Estado {_estado_vuelo(valor)}"
        case _:
            return f"{campo} {valor}"


def _resumen_fuerza_mayor(despues: dict[str, Any] | None) -> str | None:
    if not despues:
        return None
    from app.modules.vuelos import service as vuelos_service

    motivo = despues.get("motivo")
    nombre = vuelos_service.NOMBRE_MOTIVO.get(str(motivo), str(motivo))
    resumen = f"Cancelado. Motivo: {nombre}"
    detalle = despues.get("detalle")
    if detalle:
        resumen += f". {detalle}"
    return resumen


def _resumen_promocion(despues: dict[str, Any] | None) -> str | None:
    if not despues:
        return None
    porcentaje = despues.get("porcentaje")
    clases = despues.get("clases")
    clases = clases if isinstance(clases, list) else []
    clases_texto = " y ".join(_NOMBRE_CLASE.get(str(clase), str(clase)) for clase in clases)
    inicio = _fecha_colombia(despues.get("inicio"))
    fin = _fecha_colombia(despues.get("fin"))
    if porcentaje is None or not clases_texto or inicio is None or fin is None:
        return None
    return f"{porcentaje} %, {clases_texto}, {inicio} a {fin}"


def _resumen_invitacion(despues: dict[str, Any] | None) -> str | None:
    email = (despues or {}).get("email")
    return f"Invitación enviada a {email}" if email else None


def _resumen_muro(despues: dict[str, Any] | None) -> str | None:
    texto = (despues or {}).get("texto")
    if not isinstance(texto, str) or not texto:
        return None
    if len(texto) > _MAX_RESUMEN_MURO:
        texto = f"{texto[:_MAX_RESUMEN_MURO]}…"
    return f"«{texto}»"


def _estado_administrador(valores: dict[str, Any] | None) -> str | None:
    estado = (valores or {}).get("estado")
    if estado is None:
        return None
    return _ESTADO_ADMINISTRADOR.get(str(estado), _capitalizar(estado))


def _estado_vuelo(valor: object) -> str:
    return _ESTADO_VUELO.get(str(valor), _capitalizar(valor))


def _capitalizar(valor: object) -> str:
    return str(valor).capitalize()


def _nombre_ciudad(codigo: object, contexto: _Contexto) -> str:
    ciudad = contexto.ciudades.get(codigo) if isinstance(codigo, str) else None
    return ciudad.nombre if ciudad is not None else str(codigo)


def _zona(datos_vuelo: Any, contexto: _Contexto, lado: str) -> str | None:
    if datos_vuelo is None:
        return None
    codigo = datos_vuelo.origen if lado == "origen" else datos_vuelo.destino
    ciudad = contexto.ciudades.get(codigo)
    return ciudad.zona_horaria if ciudad is not None else None


def _fecha_local(valor: object, zona: str | None) -> str | None:
    momento = _momento(valor)
    if momento is None or zona is None:
        return None
    return momento.astimezone(ZoneInfo(zona)).strftime("%d/%m/%Y %H:%M")


def _fecha_colombia(valor: object) -> str | None:
    momento = _momento(valor)
    if momento is None:
        return None
    return momento.astimezone(_ZONA_NEGOCIO).strftime("%d/%m/%Y")


def _momento(valor: object) -> datetime | None:
    if not isinstance(valor, str):
        return None
    try:
        momento = datetime.fromisoformat(valor)
    except ValueError:
        return None
    return momento if momento.tzinfo is not None else momento.replace(tzinfo=UTC)


def _dinero(valor: object) -> str:
    try:
        return f"$ {int(valor):,}".replace(",", ".")
    except (TypeError, ValueError):
        return str(valor)


def _duracion(valor: object) -> str:
    try:
        minutos = int(valor)
    except (TypeError, ValueError):
        return str(valor)
    horas, resto = divmod(minutos, 60)
    if resto == 0:
        return f"{horas} h"
    if horas == 0:
        return f"{resto} min"
    return f"{horas} h {resto} min"
