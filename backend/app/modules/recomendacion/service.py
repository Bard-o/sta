"""Perfil de preferencias y recomendaciones de vuelos (HU-44; RF-60 a RF-62, RF-64, SUP-33,
SUP-34, RNF-23).

El perfil de un cliente se aprende de sus eventos (reservas, compras y cancelaciones, de
`reservas.service.eventos_de_cliente`) y de sus búsquedas (`busqueda.service.busquedas_de`).
Cada evento pesa su peso base por un decaimiento exponencial con vida media de 90 días:

- compra 3.0 > reserva 2.0 > búsqueda 1.0; una cancelación quita del vuelo cancelado la fracción de
  tiquetes que cancela (sin pasar de cero ni tocar otros vuelos);
- las dimensiones con pesos son destino, ruta, origen, franja (en hora local del origen), tipo de
  día (fin de semana o entre semana) y clase; además hay una antelación habitual (promedio
  ponderado de los días entre la compra o reserva y la salida) y una sensibilidad al precio;
- la señal de precio vale 1.0 en una búsqueda con precio máximo, 0.5 si solo ordena por precio
  (es el orden por defecto) y 1.0 en una compra o reserva con promoción.

Los vuelos candidatos se puntúan sumando, por dimensión, la participación del perfil por la
importancia de la dimensión (destino 1.0, ruta 1.2, origen 0.6, franja 0.5, día 0.4, precio 0.8,
clase 0.3, antelación 0.3); la de precio solo cuenta con sensibilidad alta (0.6 o más). El motivo
sale de la plantilla de la dimensión que más aportó.

Ninguna función de este módulo hace `commit`: el router (o quien llame) confirma, y la tarea
programada la confirma el planificador.
"""

import hashlib
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import constantes_desde_configuracion, get_settings
from app.core.planificador import registrar_tarea
from app.modules.busqueda import service as busqueda_service
from app.modules.recomendacion import correo
from app.modules.recomendacion.models import PerfilRecomendacion
from app.modules.recomendacion.schemas import (
    Clase,
    DimensionPerfil,
    EstadoRecomendaciones,
    TipoVuelo,
)
from app.modules.reservas import service as reservas_service
from app.modules.vuelos import service as vuelos_service

# RNF-23: de solo lectura, leídas de core/config.py en cada acceso (en tests, cambiar_reglas).
constantes_desde_configuracion(
    __name__,
    RECOMENDACIONES_MAX="recomendaciones_max",
    RECOMENDACIONES_MIN_RESERVAS="recomendaciones_min_reservas",
    RECOMENDACIONES_MIN_BUSQUEDAS="recomendaciones_min_busquedas",
)

NOMBRE_TAREA_ACTUALIZAR = "recomendacion.actualizar_perfiles"
VIGENCIA_PERFIL = timedelta(hours=24)  # RF-61: el perfil se refresca como máximo cada 24 h
SENSIBILIDAD_PRECIO_ALTA = 0.6  # RF-61: desde aquí el cliente "busca precios bajos"

Franja = Literal["madrugada", "manana", "tarde", "noche"]
TipoDia = Literal["fin_de_semana", "entre_semana"]

_PESO_POR_EVENTO: dict[str, float] = {"compra": 3.0, "reserva": 2.0}
_PESO_BUSQUEDA = 1.0
_VIDA_MEDIA = timedelta(days=90)
_SENAL_PRECIO_MAXIMO = 1.0
_SENAL_ORDEN_PRECIO = 0.5  # "precio" es el orden por defecto de la búsqueda
_IMPORTANCIA: dict[DimensionPerfil, float] = {
    "destino": 1.0,
    "ruta": 1.2,
    "origen": 0.6,
    "franja": 0.5,
    "dia_semana": 0.4,
    "precio": 0.8,
    "clase": 0.3,
    "antelacion": 0.3,
}
# Desempate del motivo: la más específica primero.
_ORDEN_DIMENSIONES: tuple[DimensionPerfil, ...] = (
    "ruta",
    "destino",
    "origen",
    "franja",
    "dia_semana",
    "precio",
    "clase",
    "antelacion",
)
_DIMENSIONES_CON_PESOS = ("destino", "ruta", "origen", "franja", "dia_semana", "clase")
_PUNTUACION_MINIMA = 1e-9
_POR_PAGINA_CANDIDATOS = 200
_MAX_CANDIDATOS = 1000
_TOLERANCIA_ANTELACION_MIN_DIAS = 7.0
_NOMBRE_FRANJA: dict[str, str] = {
    "madrugada": "madrugada",
    "manana": "mañana",
    "tarde": "tarde",
    "noche": "noche",
}


@dataclass(frozen=True)
class VueloRecomendado:
    vuelo_id: int
    codigo: str
    tipo: TipoVuelo
    origen: str
    origen_nombre: str
    origen_zona_horaria: str
    destino: str
    destino_nombre: str
    destino_zona_horaria: str
    salida: datetime
    clase: Clase
    precio_base: int
    precio_vigente: int
    porcentaje_descuento: int | None
    dimension: DimensionPerfil
    motivo: str
    llegada: datetime  # agregado para la tarjeta del chatbot (#242)
    disponibles: int  # sillas libres en `clase`; agregado para #242


@dataclass(frozen=True)
class ResultadoRecomendacion:
    estado: EstadoRecomendaciones
    recomendaciones: list[VueloRecomendado]


@dataclass(frozen=True)
class PerfilPreferencias:
    """Perfil de preferencias del cliente (RF-61). Pesos >= 0 sin normalizar."""

    cliente_id: int
    destinos: dict[str, float]
    rutas: dict[str, float]  # "PEI-BOG"
    origenes: dict[str, float]
    franjas: dict[str, float]  # claves de Franja
    dias: dict[str, float]  # claves de TipoDia
    clases: dict[str, float]
    sensibilidad_precio: float  # 0 a 1
    antelacion_dias: float | None
    reservas_y_compras: int
    busquedas: int
    actualizado_en: datetime

    @property
    def franja_preferida(self) -> str | None:
        return _mayor(self.franjas)

    @property
    def origen_habitual(self) -> str | None:
        return _mayor(self.origenes)

    @property
    def clase_preferida(self) -> str | None:
        return _mayor(self.clases)


# ---------------------------------------------------------------------------------------------
# Funciones públicas
# ---------------------------------------------------------------------------------------------


def perfil_de(db: Session, cliente_id: int, *, ahora: datetime | None = None) -> PerfilPreferencias:
    """Perfil del cliente (RF-61). Lo recalcula y guarda si no existe, si hay eventos o búsquedas
    nuevos (cambió la firma) o si tiene 24 horas o más (flush, sin commit)."""
    momento = ahora or datetime.now(UTC)
    eventos = reservas_service.eventos_de_cliente(db, cliente_id)
    busquedas = busqueda_service.busquedas_de(db, cliente_id)
    firma = _firma(eventos, busquedas)
    fila = db.scalar(
        select(PerfilRecomendacion).where(PerfilRecomendacion.cliente_id == cliente_id)
    )
    if fila is not None and fila.firma == firma and fila.actualizado_en > momento - VIGENCIA_PERFIL:
        return _a_perfil(fila)
    perfil = _calcular_perfil(cliente_id, eventos, busquedas, momento)
    _guardar_perfil(db, perfil, firma)
    if fila is not None:
        db.expire(fila)  # el upsert de Core no refresca el objeto del identity map
    return perfil


def recomendaciones_de(
    db: Session, cliente_id: int, *, ahora: datetime | None = None
) -> ResultadoRecomendacion:
    """Recomendaciones del cliente (HU-44, RF-62, RF-64): hasta `recomendaciones_max`, con su
    motivo. Recalcula y guarda el perfil si hay eventos nuevos o tiene más de 24 horas
    (flush, sin commit)."""
    momento = ahora or datetime.now(UTC)
    perfil = perfil_de(db, cliente_id, ahora=momento)
    if not _historial_suficiente(perfil):
        return ResultadoRecomendacion(estado="sin_historial", recomendaciones=[])
    excluidos = reservas_service.vuelos_de_cliente(db, cliente_id)
    candidatos: list[tuple[vuelos_service.VueloDetalleGestion, Clase]] = []
    for detalle in _candidatos(db, momento):
        if detalle.vuelo.id in excluidos:
            continue
        clase = _clase_sugerida(perfil, detalle)
        if clase is not None:
            candidatos.append((detalle, clase))
    if not candidatos:
        return ResultadoRecomendacion(estado="sin_vuelos", recomendaciones=[])
    precio_minimo = min(_datos_de_clase(d, c).precio for d, c in candidatos)
    puntuados: list[tuple[float, vuelos_service.VueloDetalleGestion, Clase, DimensionPerfil]] = []
    for detalle, clase in candidatos:
        aportes = _aportes(perfil, detalle, clase, momento, precio_minimo)
        total = sum(aportes.values())
        if total <= _PUNTUACION_MINIMA:
            continue
        puntuados.append((round(total, 9), detalle, clase, _dimension_principal(aportes)))
    puntuados.sort(key=lambda p: (-p[0], p[1].vuelo.salida, p[1].vuelo.id))
    elegidos = puntuados[: get_settings().recomendaciones_max]
    if not elegidos:
        return ResultadoRecomendacion(estado="sin_vuelos", recomendaciones=[])
    return ResultadoRecomendacion(
        estado="con_recomendaciones",
        recomendaciones=[_a_vuelo_recomendado(perfil, d, c, dim) for _, d, c, dim in elegidos],
    )


def actualizar_perfiles(db: Session, ahora: datetime) -> int:
    """RF-61: recalcula los perfiles con `actualizado_en <= ahora - 24 h`. Un evento nuevo se ve
    en la siguiente lectura; sin lecturas, aquí a más tardar a las 24 horas. Idempotente: la
    segunda corrida con el mismo `ahora` no encuentra nada. Sin commit. Devuelve cuántos
    recalculó."""
    limite = ahora - VIGENCIA_PERFIL
    cliente_ids = list(
        db.scalars(
            select(PerfilRecomendacion.cliente_id)
            .where(PerfilRecomendacion.actualizado_en <= limite)
            .order_by(PerfilRecomendacion.cliente_id)
        )
    )
    for cliente_id in cliente_ids:
        eventos = reservas_service.eventos_de_cliente(db, cliente_id)
        busquedas = busqueda_service.busquedas_de(db, cliente_id)
        _guardar_perfil(
            db,
            _calcular_perfil(cliente_id, eventos, busquedas, ahora),
            _firma(eventos, busquedas),
        )
    return len(cliente_ids)


# ---------------------------------------------------------------------------------------------
# Cálculo del perfil
# ---------------------------------------------------------------------------------------------


def _decaimiento(fecha: datetime, momento: datetime) -> float:
    edad = max(timedelta(0), momento - fecha)
    return 0.5 ** (edad / _VIDA_MEDIA)


def _franja_de_hora(hora: int) -> Franja:
    if hora < 6:
        return "madrugada"
    if hora < 12:
        return "manana"
    if hora < 18:
        return "tarde"
    return "noche"


def _franja(salida: datetime, zona_horaria: str) -> Franja:
    return _franja_de_hora(salida.astimezone(ZoneInfo(zona_horaria)).hour)


def _tipo_dia_de_fecha(fecha: date) -> TipoDia:
    return "fin_de_semana" if fecha.weekday() >= 5 else "entre_semana"


def _tipo_dia(salida: datetime, zona_horaria: str) -> TipoDia:
    return _tipo_dia_de_fecha(salida.astimezone(ZoneInfo(zona_horaria)).date())


def _firma(
    eventos: Sequence[reservas_service.EventoDeCliente],
    busquedas: Sequence[busqueda_service.BusquedaRegistrada],
) -> str:
    """Resume los eventos y búsquedas usados, para saber si hay algo nuevo."""
    resumen = hashlib.sha256()
    for e in eventos:
        linea = f"{e.tipo}|{e.fecha.isoformat()}|{e.vuelo_id}|{e.clase}|{e.cantidad_tiquetes}\n"
        resumen.update(linea.encode())
    resumen.update(b"#")
    for b in busquedas:
        resumen.update(f"{b.registrada_en.isoformat()}|{b.total}\n".encode())
    return resumen.hexdigest()


def _sumar(
    pesos: dict[str, defaultdict[str, float]],
    *,
    origen: str | None,
    destino: str | None,
    franja: str | None,
    tipo_dia: str | None,
    clase: str | None,
    peso: float,
) -> None:
    if origen:
        pesos["origen"][origen] += peso
    if destino:
        pesos["destino"][destino] += peso
    if origen and destino:
        pesos["ruta"][f"{origen}-{destino}"] += peso
    if franja:
        pesos["franja"][franja] += peso
    if tipo_dia:
        pesos["dia_semana"][tipo_dia] += peso
    if clase:
        pesos["clase"][clase] += peso


def _texto(valor: Any) -> str | None:
    return valor if isinstance(valor, str) and valor else None


def _hora(valor: Any) -> time | None:
    try:
        return time.fromisoformat(valor)
    except (TypeError, ValueError):
        return None


def _fecha(valor: Any) -> date | None:
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError):
        return None


def _franja_de_busqueda(criterios: dict[str, Any]) -> Franja | None:
    horas = [_hora(criterios.get("hora_desde")), _hora(criterios.get("hora_hasta"))]
    franjas = {_franja_de_hora(h.hour) for h in horas if h is not None}
    return next(iter(franjas)) if len(franjas) == 1 else None


def _tipo_dia_de_busqueda(criterios: dict[str, Any]) -> TipoDia | None:
    desde = _fecha(criterios.get("fecha_desde"))
    hasta = _fecha(criterios.get("fecha_hasta"))
    if desde is not None and desde == hasta:
        return _tipo_dia_de_fecha(desde)
    return None


def _clase_de_busqueda(criterios: dict[str, Any]) -> Clase | None:
    clase = criterios.get("clase")
    return clase if clase in ("economica", "primera") else None


def _senal_de_precio(criterios: dict[str, Any]) -> float:
    if criterios.get("precio_max") is not None:
        return _SENAL_PRECIO_MAXIMO
    if criterios.get("orden") == "precio":
        return _SENAL_ORDEN_PRECIO
    return 0.0


def _limpiar(pesos: dict[str, float]) -> dict[str, float]:
    return {k: round(v, 6) for k, v in sorted(pesos.items()) if round(v, 6) > 0}


def _contar_reservas_y_compras(
    eventos: Sequence[reservas_service.EventoDeCliente],
) -> int:
    # Un trayecto completo da dos eventos con la misma fecha: cuenta como una compra.
    return len({(e.tipo, e.fecha) for e in eventos if e.tipo != "cancelacion"})


@dataclass
class _PesoDeVuelo:
    """Lo que un cliente hizo en un vuelo y una clase, para netear las cancelaciones."""

    evento: reservas_service.EventoDeCliente
    peso: float = 0.0
    tiquetes: int = 0
    cancelados: int = 0


def _calcular_perfil(
    cliente_id: int,
    eventos: Sequence[reservas_service.EventoDeCliente],
    busquedas: Sequence[busqueda_service.BusquedaRegistrada],
    momento: datetime,
) -> PerfilPreferencias:
    pesos: dict[str, defaultdict[str, float]] = {
        dim: defaultdict(float) for dim in _DIMENSIONES_CON_PESOS
    }
    precio_positivo = precio_total = antelacion_suma = antelacion_peso = 0.0
    # Por (vuelo, clase): peso de compras y reservas, tiquetes originales y tiquetes cancelados.
    por_vuelo: dict[tuple[int, str], _PesoDeVuelo] = {}
    for e in eventos:
        acumulado = por_vuelo.setdefault((e.vuelo_id, e.clase), _PesoDeVuelo(evento=e))
        if e.tipo == "cancelacion":
            acumulado.cancelados += e.cantidad_tiquetes
            continue
        peso = _PESO_POR_EVENTO[e.tipo] * _decaimiento(e.fecha, momento)
        acumulado.peso += peso
        acumulado.tiquetes += e.cantidad_tiquetes
        precio_total += peso
        if e.con_promocion:
            precio_positivo += peso
        antelacion_suma += peso * max(0.0, e.antelacion.total_seconds() / 86400)
        antelacion_peso += peso
    for acumulado in por_vuelo.values():
        # Cancelar quita del peso de ese vuelo la fracción de tiquetes cancelados, sin pasar de 0
        # y sin tocar lo que el cliente hizo en otros vuelos.
        e = acumulado.evento
        if acumulado.tiquetes <= 0:
            continue
        cancelada = min(1.0, acumulado.cancelados / acumulado.tiquetes)
        _sumar(
            pesos,
            origen=e.origen,
            destino=e.destino,
            franja=_franja(e.salida, e.origen_zona_horaria),
            tipo_dia=_tipo_dia(e.salida, e.origen_zona_horaria),
            clase=e.clase,
            peso=max(0.0, acumulado.peso * (1 - cancelada)),
        )
    for b in busquedas:
        peso = _PESO_BUSQUEDA * _decaimiento(b.registrada_en, momento)
        criterios = b.criterios
        precio_total += peso
        precio_positivo += peso * _senal_de_precio(criterios)
        if "vuelo_ida_id" in criterios:  # regreso (HU-21): solo historial y precio
            continue
        _sumar(
            pesos,
            origen=_texto(criterios.get("origen")),
            destino=_texto(criterios.get("destino")),
            franja=_franja_de_busqueda(criterios),
            tipo_dia=_tipo_dia_de_busqueda(criterios),
            clase=_clase_de_busqueda(criterios),
            peso=peso,
        )
    sensibilidad = round(min(1.0, precio_positivo / precio_total), 6) if precio_total > 0 else 0.0
    return PerfilPreferencias(
        cliente_id=cliente_id,
        destinos=_limpiar(pesos["destino"]),
        rutas=_limpiar(pesos["ruta"]),
        origenes=_limpiar(pesos["origen"]),
        franjas=_limpiar(pesos["franja"]),
        dias=_limpiar(pesos["dia_semana"]),
        clases=_limpiar(pesos["clase"]),
        sensibilidad_precio=sensibilidad,
        antelacion_dias=round(antelacion_suma / antelacion_peso, 6)
        if antelacion_peso > 0
        else None,
        reservas_y_compras=_contar_reservas_y_compras(eventos),
        busquedas=len(busquedas),
        actualizado_en=momento,
    )


def _historial_suficiente(perfil: PerfilPreferencias) -> bool:
    """SUP-34, RF-64: umbrales de la configuración (RNF-23)."""
    settings = get_settings()
    return (
        perfil.reservas_y_compras >= settings.recomendaciones_min_reservas
        or perfil.busquedas >= settings.recomendaciones_min_busquedas
    )


def _mayor(pesos: dict[str, float]) -> str | None:
    """La clave de mayor peso; en empate, la primera por orden alfabético."""
    if not pesos:
        return None
    return min(pesos.items(), key=lambda kv: (-kv[1], kv[0]))[0]


def _guardar_perfil(db: Session, perfil: PerfilPreferencias, firma: str) -> None:
    valores: dict[str, Any] = {
        "pesos": {
            "destino": perfil.destinos,
            "ruta": perfil.rutas,
            "origen": perfil.origenes,
            "franja": perfil.franjas,
            "dia_semana": perfil.dias,
            "clase": perfil.clases,
        },
        "sensibilidad_precio": perfil.sensibilidad_precio,
        "antelacion_dias": perfil.antelacion_dias,
        "reservas_y_compras": perfil.reservas_y_compras,
        "busquedas": perfil.busquedas,
        "firma": firma,
        "actualizado_en": perfil.actualizado_en,
    }
    consulta = insert(PerfilRecomendacion).values(cliente_id=perfil.cliente_id, **valores)
    consulta = consulta.on_conflict_do_update(
        index_elements=[PerfilRecomendacion.cliente_id],
        set_={nombre: consulta.excluded[nombre] for nombre in valores},
    )
    db.execute(consulta)


def _a_perfil(fila: PerfilRecomendacion) -> PerfilPreferencias:
    pesos = fila.pesos
    return PerfilPreferencias(
        cliente_id=fila.cliente_id,
        destinos=dict(pesos.get("destino", {})),
        rutas=dict(pesos.get("ruta", {})),
        origenes=dict(pesos.get("origen", {})),
        franjas=dict(pesos.get("franja", {})),
        dias=dict(pesos.get("dia_semana", {})),
        clases=dict(pesos.get("clase", {})),
        sensibilidad_precio=fila.sensibilidad_precio,
        antelacion_dias=fila.antelacion_dias,
        reservas_y_compras=fila.reservas_y_compras,
        busquedas=fila.busquedas,
        actualizado_en=fila.actualizado_en,
    )


# ---------------------------------------------------------------------------------------------
# Puntuación de candidatos
# ---------------------------------------------------------------------------------------------


def _candidatos(db: Session, momento: datetime) -> list[vuelos_service.VueloDetalleGestion]:
    """Vuelos programados, futuros y dentro del límite de venta (los 1000 más próximos)."""
    detalles: list[vuelos_service.VueloDetalleGestion] = []
    pagina = 1
    while len(detalles) < _MAX_CANDIDATOS:
        resultado = vuelos_service.buscar_vuelos(
            db,
            vuelos_service.FiltrosBusqueda(),
            orden="fecha",
            pagina=pagina,
            por_pagina=_POR_PAGINA_CANDIDATOS,
            ahora=momento,
        )
        detalles.extend(resultado.items)
        if not resultado.items or pagina * _POR_PAGINA_CANDIDATOS >= resultado.total:
            break
        pagina += 1
    return detalles[:_MAX_CANDIDATOS]


def _datos_de_clase(
    detalle: vuelos_service.VueloDetalleGestion, clase: Clase
) -> vuelos_service.ClaseDetalleVuelo:
    return detalle.economica if clase == "economica" else detalle.primera


def _clase_sugerida(
    perfil: PerfilPreferencias, detalle: vuelos_service.VueloDetalleGestion
) -> Clase | None:
    """La clase de mayor peso del perfil; si no tiene cupo, la otra; sin cupo en ninguna, None."""
    preferida: Clase = "primera" if perfil.clase_preferida == "primera" else "economica"
    otra: Clase = "economica" if preferida == "primera" else "primera"
    if _datos_de_clase(detalle, preferida).disponibles > 0:
        return preferida
    if _datos_de_clase(detalle, otra).disponibles > 0:
        return otra
    return None


def _participacion(pesos: dict[str, float], clave: str) -> float:
    total = sum(pesos.values())
    return pesos.get(clave, 0.0) / total if total > 0 else 0.0


def _afinidad_antelacion(habitual: float | None, hasta_salida: timedelta) -> float:
    if habitual is None:
        return 0.0
    dias = hasta_salida.total_seconds() / 86400
    return max(0.0, 1 - abs(dias - habitual) / max(habitual, _TOLERANCIA_ANTELACION_MIN_DIAS))


def _aportes(
    perfil: PerfilPreferencias,
    detalle: vuelos_service.VueloDetalleGestion,
    clase: Clase,
    momento: datetime,
    precio_minimo: int,
) -> dict[DimensionPerfil, float]:
    vuelo = detalle.vuelo
    zona = detalle.origen.zona_horaria
    datos = _datos_de_clase(detalle, clase)
    con_promocion = datos.promocion is not None
    afinidad_precio = 0.5 * (1.0 if con_promocion else 0.0) + 0.5 * (precio_minimo / datos.precio)
    # RF-61: solo quien de verdad busca precios bajos puntúa por precio; la sensibilidad media del
    # orden por defecto (precio) no basta para recomendar un vuelo sin otra afinidad.
    sensibilidad = (
        perfil.sensibilidad_precio
        if perfil.sensibilidad_precio >= SENSIBILIDAD_PRECIO_ALTA
        else 0.0
    )
    base: dict[DimensionPerfil, float] = {
        "destino": _participacion(perfil.destinos, vuelo.destino_codigo),
        "ruta": _participacion(perfil.rutas, f"{vuelo.origen_codigo}-{vuelo.destino_codigo}"),
        "origen": _participacion(perfil.origenes, vuelo.origen_codigo),
        "franja": _participacion(perfil.franjas, _franja(vuelo.salida, zona)),
        "dia_semana": _participacion(perfil.dias, _tipo_dia(vuelo.salida, zona)),
        "precio": sensibilidad * afinidad_precio,
        "clase": _participacion(perfil.clases, clase),
        "antelacion": _afinidad_antelacion(perfil.antelacion_dias, vuelo.salida - momento),
    }
    return {dim: valor * _IMPORTANCIA[dim] for dim, valor in base.items()}


def _dimension_principal(aportes: dict[DimensionPerfil, float]) -> DimensionPerfil:
    mejor = _ORDEN_DIMENSIONES[0]
    for dimension in _ORDEN_DIMENSIONES:
        if aportes[dimension] > aportes[mejor]:
            mejor = dimension
    return mejor


def _texto_motivo(
    dimension: DimensionPerfil,
    *,
    origen: str,
    destino: str,
    franja: str,
    tipo_dia: str,
    clase: str,
    con_promocion: bool,
    antelacion_dias: float | None,
) -> str:
    """Plantilla del motivo de la dimensión (RF-62). Nunca la redacta el modelo de lenguaje."""
    if dimension == "destino":
        return f"Porque sueles volar a {destino}."
    if dimension == "ruta":
        return f"Porque sueles volar de {origen} a {destino}."
    if dimension == "origen":
        return f"Porque sueles salir desde {origen}."
    if dimension == "franja":
        return f"Porque sueles volar en la {_NOMBRE_FRANJA[franja]}."
    if dimension == "dia_semana":
        if tipo_dia == "fin_de_semana":
            return "Porque sueles volar los fines de semana."
        return "Porque sueles volar entre semana."
    if dimension == "precio":
        if con_promocion:
            return "Porque buscas precios bajos y este vuelo está en promoción."
        return "Porque buscas precios bajos."
    if dimension == "clase":
        nombre = "económica" if clase == "economica" else "primera clase"
        return f"Porque sueles viajar en {nombre}."
    n = max(1, round(antelacion_dias or 0))
    return f"Porque sueles comprar con {n} {'día' if n == 1 else 'días'} de antelación."


def _a_vuelo_recomendado(
    perfil: PerfilPreferencias,
    detalle: vuelos_service.VueloDetalleGestion,
    clase: Clase,
    dimension: DimensionPerfil,
) -> VueloRecomendado:
    vuelo = detalle.vuelo
    zona = detalle.origen.zona_horaria
    datos = _datos_de_clase(detalle, clase)
    return VueloRecomendado(
        vuelo_id=vuelo.id,
        codigo=vuelo.codigo,
        tipo=vuelo.tipo,
        origen=detalle.origen.codigo,
        origen_nombre=detalle.origen.nombre,
        origen_zona_horaria=zona,
        destino=detalle.destino.codigo,
        destino_nombre=detalle.destino.nombre,
        destino_zona_horaria=detalle.destino.zona_horaria,
        salida=vuelo.salida,
        clase=clase,
        precio_base=datos.precio_base,
        precio_vigente=datos.precio,
        porcentaje_descuento=datos.promocion.porcentaje if datos.promocion else None,
        dimension=dimension,
        motivo=_texto_motivo(
            dimension,
            origen=detalle.origen.nombre,
            destino=detalle.destino.nombre,
            franja=_franja(vuelo.salida, zona),
            tipo_dia=_tipo_dia(vuelo.salida, zona),
            clase=clase,
            con_promocion=datos.promocion is not None,
            antelacion_dias=perfil.antelacion_dias,
        ),
        llegada=vuelo.llegada,
        disponibles=max(0, datos.disponibles),
    )


# RF-61, RNF-18: refresca los perfiles de 24 horas o más; corre cada minuto y al arrancar.
registrar_tarea(NOMBRE_TAREA_ACTUALIZAR, actualizar_perfiles, cada=timedelta(minutes=1))

# RF-63, HU-45: correo semanal con las recomendaciones; los 7 días entre correos los filtra
# `usuarios.service.destinatarios_recomendaciones`, no la tarea.
registrar_tarea(correo.NOMBRE_TAREA, correo.enviar_correos_semanales, cada=correo.INTERVALO)
