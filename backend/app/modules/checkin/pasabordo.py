"""Pasabordo en PDF con código QR (RF-52, HU-37, HU-38, HU-40, SUP-24, SUP-26, IU-05).

Funciones puras: reciben los datos ya consultados y devuelven el texto del QR, su imagen o los
bytes del PDF, sin tocar la base de datos. Las llama `checkin.service` (#184): genera el PDF una
sola vez al hacer el check-in, lo guarda con `app.core.archivos` (`Checkin.pasabordo_clave`) y lo
adjunta al correo; el reenvío de HU-40 manda ese mismo archivo. `imagen_qr` es el QR que S24
muestra en pantalla (`qr_imagen` del `Pasabordo`, decisión 3 de docs/api/iteracion-3.md).

Fuentes y tildes como en `reservas/comprobante.py` (#117): Helvetica, fuente núcleo de fpdf2 que
no se incrusta y cubre Windows-1252 (tildes, ñ, «·»). Un carácter fuera de esa codificación se
reduce a su letra base o a «?», para que el check-in (RNF-17) nunca falle por un nombre. Esas
funciones de formato están duplicadas a propósito: un módulo no importa las privadas de otro.

El QR se arma con segno (Python puro). En el PDF va como imagen en escala de grises, para que se
imprima nítido y se pueda extraer y leer; en pantalla, como SVG.
"""

import io
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import segno
from fpdf import FPDF
from fpdf.enums import XPos, YPos

# Codificación de las fuentes núcleo de fpdf2 (WinAnsiEncoding dentro del PDF).
_CODIFICACION = "cp1252"
_FUENTE = "Helvetica"
_NOMBRE_CLASE = {"economica": "Económica", "primera": "Primera"}
_ANCHO_UTIL = 180  # A4 (210 mm) menos márgenes de 15 mm
_GRIS_TEXTO = 90  # se lee igual impreso en blanco y negro

# Contenido del QR (decisión 3 del contrato): CODIGO|TIPO_DOCUMENTO|NUMERO_DOCUMENTO|CODIGO_VUELO.
_SEPARADOR_QR = "|"
# Corrección de errores M (15 %): aguanta una impresión regular sin agrandar mucho el código.
_CORRECCION_QR = "m"
# Margen blanco de 4 módulos alrededor del QR: el que piden los lectores para encontrarlo.
_BORDE_QR = 4
_ESCALA_PNG = 10  # píxeles por módulo de la imagen del PDF (≈ 250 ppp en 45 mm)
_ESCALA_SVG = 4

# Distribución del bloque de datos: etiqueta, valor y, a la derecha, el QR.
_LADO_QR = 45  # mm
_ANCHO_ETIQUETA = 42
_ANCHO_VALOR = _ANCHO_UTIL - _ANCHO_ETIQUETA - _LADO_QR - 5
_ANCHO_LADO_RUTA = 60  # columna de origen (izquierda) y de destino (derecha) en la ruta

# RF-52: el pasabordo no lleva puerta de embarque (wireframe S24).
SIN_PUERTA = "Sin puerta de embarque asignada"


@dataclass(frozen=True, kw_only=True)
class DatosPasabordo:
    """Lo que lleva el pasabordo (RF-52): código, nombres y apellidos, tipo y número de
    documento, código del vuelo, códigos y nombres de origen y destino, salida con la zona de
    origen, llegada con la zona de destino, duración, clase y silla.

    Se arma con nombres de campo (`kw_only`). De dónde sale cada uno, con `t` un
    `reservas.service.TiqueteDeViaje`:

    - `codigo_reserva` = `t.codigo`; `vuelo_codigo` = `t.vuelo_codigo`.
    - `origen_codigo` = `t.origen` y `destino_codigo` = `t.destino` (códigos de ciudad).
    - `origen_nombre` y `destino_nombre` = `vuelos.service.obtener_ciudad(db, código).nombre`;
      `t` no trae el nombre de la ciudad.
    - `nombres`, `apellidos`, `tipo_documento`, `numero_documento`, `salida`, `llegada`,
      `duracion_minutos`, `clase`, `silla`, `origen_zona_horaria` y `destino_zona_horaria`
      se llaman igual en `t`.
    - `checkin_en` = `Checkin.realizado_en`: la hora del check-in, que es también la fecha del
      documento, para que el PDF no dependa del reloj.

    Las fechas van en UTC y con zona; el pasabordo las muestra en la hora local de cada ciudad."""

    codigo_reserva: str
    nombres: str
    apellidos: str
    tipo_documento: str  # CC, TI, RC, CE o PA
    numero_documento: str
    vuelo_codigo: str  # STA-00213
    origen_codigo: str  # PEI
    origen_nombre: str  # Pereira
    origen_zona_horaria: str  # IANA, para la hora local de salida
    destino_codigo: str
    destino_nombre: str
    destino_zona_horaria: str  # IANA, para la hora local de llegada
    salida: datetime  # UTC
    llegada: datetime  # UTC
    duracion_minutos: int
    clase: Literal["economica", "primera"]
    silla: str  # fila y letra, p. ej. 18C (SUP-26)
    checkin_en: datetime  # UTC


def contenido_qr(
    codigo_reserva: str, tipo_documento: str, numero_documento: str, codigo_vuelo: str
) -> str:
    """`CODIGO|TIPO_DOCUMENTO|NUMERO_DOCUMENTO|CODIGO_VUELO`, en mayúsculas y sin espacios.

    Ejemplo: `T3K9WE|CC|42118907|STA-00213`. Lanza ValueError si un dato queda vacío o trae «|»,
    porque el QR ya no se podría separar en sus cuatro partes (HU-37)."""
    partes = [
        "".join(parte.split()).upper()
        for parte in (codigo_reserva, tipo_documento, numero_documento, codigo_vuelo)
    ]
    if any(not parte or _SEPARADOR_QR in parte for parte in partes):
        raise ValueError("Cada dato del QR debe tener texto y no puede llevar «|».")
    return _SEPARADOR_QR.join(partes)


def imagen_qr(contenido: str) -> str:
    """El QR como URI de datos (`data:image/svg+xml,…`), para `<img src>` en S24."""
    return _codigo_qr(contenido).svg_data_uri(
        scale=_ESCALA_SVG, border=_BORDE_QR, omit_charset=True
    )


def generar_pasabordo(datos: DatosPasabordo) -> bytes:
    """El PDF del pasabordo, con el QR del contenido de `contenido_qr`. Solo viaja por correo.

    Trae todos los campos de RF-52 con la salida en la hora local del origen y la llegada en la
    del destino, cada una con su fecha (un vuelo que llega al día siguiente muestra la fecha de
    llegada), la silla como fila y letra (SUP-26) y «Sin puerta de embarque asignada». Español de
    Colombia, fechas dd/mm/aaaa y horas de 24 h (IU-05, IU-08).

    Lanza ValueError si los datos no cuadran: una fecha sin zona horaria, una llegada que no es
    posterior a la salida, una duración distinta de `llegada - salida` o un dato del QR vacío.
    Los mismos datos dan siempre los mismos bytes."""
    _validar(datos)
    contenido = contenido_qr(
        datos.codigo_reserva, datos.tipo_documento, datos.numero_documento, datos.vuelo_codigo
    )
    salida = _local(datos.salida, datos.origen_zona_horaria)
    llegada = _local(datos.llegada, datos.destino_zona_horaria)

    pdf = _Pdf(datos.codigo_reserva, datos.vuelo_codigo)
    # La fecha del documento es la del check-in, no la del reloj: así el PDF es determinista.
    pdf.set_creation_date(datos.checkin_en)
    pdf.set_title(f"Pasabordo {datos.codigo_reserva} - {datos.vuelo_codigo}")
    pdf.set_author("AVIANCO")
    pdf.set_creator("STA - Sistema de Tiquetes Aéreos")
    pdf.set_lang("es-CO")
    pdf.add_page()

    _encabezado(pdf)
    _ruta(pdf, datos, salida, llegada)
    _detalle(pdf, datos, salida, llegada, contenido)
    _nota(pdf)
    return bytes(pdf.output())


def _validar(datos: DatosPasabordo) -> None:
    for campo in ("salida", "llegada", "checkin_en"):
        momento: datetime = getattr(datos, campo)
        if momento.utcoffset() is None:
            raise ValueError(f"`{campo}` debe traer zona horaria (UTC).")
    if datos.llegada <= datos.salida:
        raise ValueError("La llegada debe ser posterior a la salida.")
    if datos.llegada - datos.salida != timedelta(minutes=datos.duracion_minutos):
        raise ValueError("La duración debe ser la diferencia entre la salida y la llegada.")
    if datos.clase not in _NOMBRE_CLASE:
        raise ValueError("La clase debe ser economica o primera.")


def _codigo_qr(contenido: str) -> segno.QRCode:
    # Siempre QR normal (no Micro QR): es el que leen todos los teléfonos.
    return segno.make_qr(contenido, error=_CORRECCION_QR)


def _imagen_qr_pdf(contenido: str) -> io.BytesIO:
    """El QR como PNG en memoria, para `pdf.image`: 10 píxeles por módulo, así se imprime nítido
    y se puede extraer del PDF y leer."""
    png = io.BytesIO()
    _codigo_qr(contenido).save(png, kind="png", scale=_ESCALA_PNG, border=_BORDE_QR)
    png.seek(0)
    return png


class _Pdf(FPDF):
    """FPDF en A4 con pie de página y texto que nunca falla por la codificación."""

    def __init__(self, codigo_reserva: str, vuelo_codigo: str) -> None:
        super().__init__(orientation="portrait", unit="mm", format="A4")
        self._pie = f"AVIANCO · Pasabordo {codigo_reserva} · Vuelo {vuelo_codigo}"
        self.core_fonts_encoding = _CODIFICACION
        self.set_margins(15, 15, 15)
        self.set_auto_page_break(auto=True, margin=20)

    def normalize_text(self, text: str) -> str:
        # fpdf2 pasa por aquí todo texto que escribe (celdas y pie de página).
        return super().normalize_text(_texto_imprimible(text))

    def footer(self) -> None:
        self.set_y(-15)
        self.set_font(_FUENTE, size=8)
        self.set_text_color(_GRIS_TEXTO)
        self.cell(0, 5, self._pie, align="C")


def _encabezado(pdf: _Pdf) -> None:
    pdf.set_text_color(0)
    pdf.set_font(_FUENTE, "B", 22)
    pdf.cell(90, 10, "AVIANCO")
    pdf.set_font(_FUENTE, "B", 14)
    pdf.cell(0, 10, "Pasabordo", align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(_FUENTE, size=9)
    pdf.set_text_color(_GRIS_TEXTO)
    pdf.cell(0, 5, "Sistema de Tiquetes Aéreos (STA)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(0)
    pdf.ln(2)
    _linea(pdf)
    pdf.ln(5)


def _ruta(pdf: _Pdf, datos: DatosPasabordo, salida: datetime, llegada: datetime) -> None:
    """Como S24: los códigos de origen y destino en grande, la duración en medio y, debajo de
    cada código, la ciudad, la hora y la fecha locales."""
    izquierda = pdf.l_margin
    derecha = pdf.l_margin + _ANCHO_UTIL - _ANCHO_LADO_RUTA
    inicio = pdf.get_y()

    pdf.set_font(_FUENTE, "B", 28)
    pdf.set_xy(izquierda, inicio)
    pdf.cell(_ANCHO_LADO_RUTA, 12, datos.origen_codigo, align="L")
    pdf.set_xy(derecha, inicio)
    pdf.cell(_ANCHO_LADO_RUTA, 12, datos.destino_codigo, align="R")
    # Línea entre los dos códigos (sin flecha: «→» no existe en Windows-1252).
    pdf.set_line_width(0.4)
    pdf.line(izquierda + 30, inicio + 6, izquierda + _ANCHO_UTIL - 30, inicio + 6)
    pdf.set_font(_FUENTE, size=9)
    pdf.set_xy(izquierda + _ANCHO_LADO_RUTA, inicio + 7)
    pdf.cell(_ANCHO_UTIL - 2 * _ANCHO_LADO_RUTA, 5, _duracion(datos.duracion_minutos), align="C")

    filas = (
        ("", 11, datos.origen_nombre, datos.destino_nombre),
        ("B", 16, f"{salida:%H:%M}", f"{llegada:%H:%M}"),
        ("", 10, f"{salida:%d/%m/%Y}", f"{llegada:%d/%m/%Y}"),
    )
    y = inicio + 13
    for estilo, tamano, texto_origen, texto_destino in filas:
        alto = tamano * 0.5
        pdf.set_font(_FUENTE, estilo, tamano)
        pdf.set_xy(izquierda, y)
        pdf.cell(_ANCHO_LADO_RUTA, alto, texto_origen, align="L")
        pdf.set_xy(derecha, y)
        pdf.cell(_ANCHO_LADO_RUTA, alto, texto_destino, align="R")
        y += alto + 1
    pdf.set_xy(izquierda, y + 3)
    _linea(pdf)
    pdf.ln(5)


def _detalle(
    pdf: _Pdf, datos: DatosPasabordo, salida: datetime, llegada: datetime, contenido: str
) -> None:
    """Los campos de RF-52, uno por fila, con el QR a la derecha. Un valor largo (un nombre con
    varios apellidos) baja de línea dentro de su columna en vez de cortarse."""
    inicio = pdf.get_y()
    pdf.image(
        _imagen_qr_pdf(contenido),
        x=pdf.l_margin + _ANCHO_UTIL - _LADO_QR,
        y=inicio,
        w=_LADO_QR,
        h=_LADO_QR,
    )
    pdf.set_xy(pdf.l_margin, inicio)
    filas = (
        ("Viajero", f"{datos.nombres} {datos.apellidos}"),
        ("Documento", f"{datos.tipo_documento} {datos.numero_documento}"),
        ("Vuelo", datos.vuelo_codigo),
        ("Origen", f"{datos.origen_nombre} ({datos.origen_codigo})"),
        ("Destino", f"{datos.destino_nombre} ({datos.destino_codigo})"),
        ("Fecha", f"{salida:%d/%m/%Y}"),
        ("Salida", _fecha_hora(salida, datos.origen_nombre)),
        ("Llegada", _fecha_hora(llegada, datos.destino_nombre)),
        ("Duración", _duracion(datos.duracion_minutos)),
        ("Clase", _NOMBRE_CLASE[datos.clase]),
        ("Silla", datos.silla),
        ("Código de reserva", datos.codigo_reserva),
        ("Puerta", SIN_PUERTA),
    )
    for etiqueta, valor in filas:
        pdf.set_font(_FUENTE, "B", 10)
        pdf.cell(_ANCHO_ETIQUETA, 6, f"{etiqueta}:")
        pdf.set_font(_FUENTE, size=10)
        pdf.multi_cell(_ANCHO_VALOR, 6, valor, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_y(max(pdf.get_y(), inicio + _LADO_QR) + 6)


def _nota(pdf: _Pdf) -> None:
    _linea(pdf)
    pdf.ln(3)
    pdf.set_font(_FUENTE, size=9)
    pdf.set_text_color(_GRIS_TEXTO)
    pdf.multi_cell(
        0,
        5,
        "Las horas de salida y llegada están en la hora local de cada ciudad. "
        "Presenta este pasabordo y tu documento de identidad al abordar. "
        "El código QR lleva el código de reserva, el documento y el código del vuelo.",
        align="L",
    )
    pdf.set_text_color(0)


def _linea(pdf: _Pdf) -> None:
    pdf.set_line_width(0.6)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + _ANCHO_UTIL, pdf.get_y())


def _local(momento: datetime, zona: str) -> datetime:
    return momento.astimezone(ZoneInfo(zona))


def _fecha_hora(local: datetime, lugar: str) -> str:
    """IU-05: «17/10/2026 06:00 Pereira (UTC-5)», en 24 h y en la hora local ya calculada."""
    return f"{local:%d/%m/%Y %H:%M} {lugar} ({_desfase(local)})"


def _desfase(local: datetime) -> str:
    """«UTC-5», «UTC+2», «UTC+5:30» o «UTC», como `desfase` en frontend/src/lib/format.ts."""
    minutos = int((local.utcoffset() or timedelta()).total_seconds()) // 60
    if minutos == 0:
        return "UTC"
    horas, resto = divmod(abs(minutos), 60)
    signo = "+" if minutos > 0 else "-"
    return f"UTC{signo}{horas}" + (f":{resto:02d}" if resto else "")


def _duracion(minutos: int) -> str:
    """«10 h», «55 min» o «1 h 30 min», como `duracion` en frontend/src/lib/format.ts."""
    horas, resto = divmod(minutos, 60)
    if resto == 0:
        return f"{horas} h"
    if horas == 0:
        return f"{resto} min"
    return f"{horas} h {resto} min"


# Letras que NFKD no descompone en una letra base más una marca: se reemplazan a mano.
_SIN_DESCOMPOSICION = str.maketrans(
    {
        "Ł": "L",
        "ł": "l",
        "Đ": "D",
        "đ": "d",
        "Ħ": "H",
        "ħ": "h",
        "ı": "i",
        "ẞ": "SS",
    }
)


def _texto_imprimible(texto: str) -> str:
    """El texto dentro de Windows-1252: lo que no cabe se reduce a su letra base («ễ» → «e»)
    o, si no la tiene, se reemplaza por «?»."""
    caracteres = []
    for caracter in unicodedata.normalize("NFC", texto).translate(_SIN_DESCOMPOSICION):
        if _codificable(caracter):
            caracteres.append(caracter)
            continue
        base = "".join(
            parte
            for parte in unicodedata.normalize("NFKD", caracter)
            if not unicodedata.combining(parte) and _codificable(parte)
        )
        caracteres.append(base or "?")
    return "".join(caracteres)


def _codificable(caracter: str) -> bool:
    try:
        caracter.encode(_CODIFICACION)
    except UnicodeEncodeError:
        return False
    return True
