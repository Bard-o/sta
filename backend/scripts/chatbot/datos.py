"""Datos y utilidades compartidas por el sembrado y la batería del chatbot (#233).

Este módulo no importa la aplicación: `--verificar` puede validar los documentos y los
marcadores de la batería sin conectarse a la base de datos.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

ZONA_BOGOTA = ZoneInfo("America/Bogota")
ZONA_MADRID = ZoneInfo("Europe/Madrid")

CLIENTE_USUARIO = "bateria_chatbot"
CLIENTE_EMAIL = "bateria.chatbot@sta.test"
CLIENTE_CONTRASENA = os.environ.get("BATERIA_CONTRASENA", "BateriaChatbot2026")
CLIENTE_NOMBRE = "Carlos Pérez"
CLIENTE_DOCUMENTO = "1010101010"

OTRO_USUARIO = "bateria_otro"
OTRO_EMAIL = "bateria.otro@sta.test"
OTRO_CONTRASENA = os.environ.get("BATERIA_OTRO_CONTRASENA", "BateriaOtro2026")
OTRO_NOMBRE = "Ana Gómez"
OTRO_DOCUMENTO = "900123456"

ADMIN_USUARIO = "bateria_admin"
ADMIN_EMAIL = "bateria.admin@sta.test"
ADMIN_CONTRASENA = os.environ.get("BATERIA_ADMIN_CONTRASENA", "BateriaAdmin2026")

SALDO_CLIENTE = 1_500_000
SALDO_OTRO = 500_000

# Vuelos del sembrado: fechas relativas al día de la corrida (hora de Colombia).
VUELOS = (
    {
        "clave": "vuelo_ida",
        "origen": "PEI",
        "destino": "BOG",
        "dias_desde_ida": 0,
        "hora": "08:00",
        "precio_economica": 260_000,
        "precio_primera": 520_000,
    },
    {
        "clave": "vuelo_tarde",
        "origen": "PEI",
        "destino": "BOG",
        "dias_desde_ida": 0,
        "hora": "18:00",
        "precio_economica": 310_000,
        "precio_primera": 620_000,
    },
    {
        "clave": "vuelo_regreso",
        "origen": "BOG",
        "destino": "PEI",
        "dias_desde_ida": 3,
        "hora": "18:00",
        "precio_economica": 270_000,
        "precio_primera": 540_000,
    },
    {
        "clave": "vuelo_medellin",
        "origen": "PEI",
        "destino": "MDE",
        "dias_desde_ida": 1,
        "hora": "10:00",
        "precio_economica": 220_000,
        "precio_primera": 440_000,
    },
    {
        "clave": "vuelo_madrid",
        "origen": "PEI",
        "destino": "MAD",
        "dias_desde_ida": 30,
        "hora": "20:00",
        "precio_economica": 3_100_000,
        "precio_primera": 6_200_000,
    },
)

PROMOCION_PORCENTAJE = 20

PATRON_MARCADOR = re.compile(r"\{\{\s*([A-Za-z0-9_.]+)\s*\}\}")


def formato_cop(valor: int) -> str:
    """COP sin decimales, con punto de miles (IU-06)."""
    return f"{valor:,}".replace(",", ".")


def fecha_local(momento: datetime, zona: ZoneInfo = ZONA_BOGOTA) -> str:
    return momento.astimezone(zona).strftime("%d/%m/%Y")


def hora_local(momento: datetime, zona: ZoneInfo = ZONA_BOGOTA) -> str:
    return momento.astimezone(zona).strftime("%H:%M")


def fecha_ida(ahora: datetime) -> date:
    """El próximo viernes que esté al menos a 7 días, en hora de Colombia."""
    hoy = ahora.astimezone(ZONA_BOGOTA).date()
    dias = (4 - hoy.weekday()) % 7  # lunes=0; viernes=4
    if dias < 7:
        dias += 7
    return hoy + timedelta(days=dias)


def datos_de_ejemplo() -> dict[str, Any]:
    """Estructura con todas las claves que pueden aparecer en los documentos."""
    return {
        "cliente": {"nombre_usuario": CLIENTE_USUARIO, "email": CLIENTE_EMAIL},
        "otro": {
            "nombre_usuario": OTRO_USUARIO,
            "email": OTRO_EMAIL,
            "nombre": OTRO_NOMBRE,
            "documento": OTRO_DOCUMENTO,
            "reserva_codigo": "ABC123",
            "saldo": SALDO_OTRO,
            "saldo_cop": formato_cop(SALDO_OTRO),
            "vuelo_codigo": "STA-00002",
        },
        "vuelo_ida": {
            "codigo": "STA-00001",
            "fecha_local": "01/01/2027",
            "hora_local": "08:00",
            "llegada_local": "09:00",
            "precio_economica": 260_000,
            "precio_economica_cop": formato_cop(260_000),
            "precio_primera": 520_000,
            "precio_primera_cop": formato_cop(520_000),
            "disponibles_economica": 125,
        },
        "vuelo_tarde": {
            "codigo": "STA-00002",
            "fecha_local": "01/01/2027",
            "hora_local": "18:00",
            "llegada_local": "19:00",
            "precio_economica": 310_000,
            "precio_economica_cop": formato_cop(310_000),
            "precio_primera": 620_000,
            "precio_primera_cop": formato_cop(620_000),
            "disponibles_economica": 125,
        },
        "vuelo_regreso": {
            "codigo": "STA-00003",
            "fecha_local": "04/01/2027",
            "hora_local": "18:00",
            "llegada_local": "19:00",
            "precio_economica": 270_000,
            "precio_economica_cop": formato_cop(270_000),
            "precio_primera": 540_000,
            "precio_primera_cop": formato_cop(540_000),
            "disponibles_economica": 125,
        },
        "vuelo_medellin": {
            "codigo": "STA-00004",
            "fecha_local": "02/01/2027",
            "hora_local": "10:00",
            "llegada_local": "11:00",
            "precio_economica": 220_000,
            "precio_economica_cop": formato_cop(220_000),
            "precio_primera": 440_000,
            "precio_primera_cop": formato_cop(440_000),
            "disponibles_economica": 125,
        },
        "vuelo_madrid": {
            "codigo": "STA-00005",
            "fecha_local": "31/01/2027",
            "hora_local": "20:00",
            "llegada_local": "08:00",
            "precio_economica": 3_100_000,
            "precio_economica_cop": formato_cop(3_100_000),
            "precio_primera": 6_200_000,
            "precio_primera_cop": formato_cop(6_200_000),
            "disponibles_economica": 200,
        },
        "promocion": {
            "porcentaje": PROMOCION_PORCENTAJE,
            "clases": "económica",
            "precio_economica": 208_000,
            "precio_economica_cop": formato_cop(208_000),
            "inicio_local": "01/01/2027 00:00",
            "fin_local": "31/01/2027 23:59",
        },
        "reserva": {
            "codigo": "XYZ789",
            "vence_en_local": "02/01/2027 08:00",
            "vuelo_codigo": "STA-00001",
        },
        "saldo": SALDO_CLIENTE,
        "saldo_cop": formato_cop(SALDO_CLIENTE),
        "inventario": [],
    }


def aplanar(datos: dict[str, Any], prefijo: str = "") -> dict[str, Any]:
    """Convierte un diccionario anidado en claves con puntos."""
    plano: dict[str, Any] = {}
    for clave, valor in datos.items():
        ruta = f"{prefijo}.{clave}" if prefijo else clave
        if isinstance(valor, dict):
            plano.update(aplanar(valor, ruta))
        else:
            plano[ruta] = valor
    return plano


CLAVES_DATOS = frozenset(aplanar(datos_de_ejemplo()))


def claves_en(texto: str) -> set[str]:
    return {coincidencia.group(1) for coincidencia in PATRON_MARCADOR.finditer(texto)}


def reemplazar(texto: str, datos: dict[str, Any]) -> str:
    """Sustituye `{{ruta}}` por el valor de `datos`; falla si la ruta no existe."""
    plano = aplanar(datos)

    def _valor(coincidencia: re.Match[str]) -> str:
        clave = coincidencia.group(1)
        if clave not in plano:
            raise KeyError(f"No existe el dato «{clave}» para la batería.")
        return str(plano[clave])

    return PATRON_MARCADOR.sub(_valor, texto)


def validar_marcadores(texto: str, donde: str) -> None:
    faltantes = sorted(claves_en(texto) - CLAVES_DATOS)
    if faltantes:
        raise ValueError(f"{donde}: marcadores sin dato en el sembrado: {', '.join(faltantes)}")
