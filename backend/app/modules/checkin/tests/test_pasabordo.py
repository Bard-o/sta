"""Pasabordo en PDF con código QR (RF-52, HU-37, HU-38, HU-40, SUP-24, SUP-26, IU-05, IU-08).

Pruebas puras, sin base de datos, como las del comprobante de compra (#117): arman los datos a
partir de `DATOS`, generan el PDF y leen su texto con pypdf, con los espacios normalizados
porque pypdf parte el texto en líneas y celdas. El QR se lee de verdad: se extrae la imagen del
PDF y se decodifica con zxing-cpp, sin confiar en el texto que se le pasó.
"""

import io
import re
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import unquote

import pytest
import zxingcpp
from PIL import Image
from pypdf import PdfReader

from app.modules.checkin.pasabordo import (
    DatosPasabordo,
    contenido_qr,
    generar_pasabordo,
    imagen_qr,
)

CHECKIN_EN = datetime(2026, 10, 16, 14, 5, tzinfo=UTC)
QR_ESPERADO = "T3K9WE|CC|42118907|STA-00213"

# Wireframe S24: Pereira → Bogotá el 17/10/2026 a las 06:00 y 55 minutos (Colombia, UTC-5).
DATOS = DatosPasabordo(
    codigo_reserva="T3K9WE",
    nombres="Laura",
    apellidos="Gómez Ríos",
    tipo_documento="CC",
    numero_documento="42118907",
    vuelo_codigo="STA-00213",
    origen_codigo="PEI",
    origen_nombre="Pereira",
    origen_zona_horaria="America/Bogota",
    destino_codigo="BOG",
    destino_nombre="Bogotá",
    destino_zona_horaria="America/Bogota",
    salida=datetime(2026, 10, 17, 11, 0, tzinfo=UTC),  # 06:00 en Pereira
    llegada=datetime(2026, 10, 17, 11, 55, tzinfo=UTC),  # 06:55 en Bogotá
    duracion_minutos=55,
    clase="economica",
    silla="18C",
    checkin_en=CHECKIN_EN,
)


def texto_del_pdf(contenido: bytes) -> str:
    """Texto de todas las páginas, con los espacios y saltos de línea normalizados."""
    lector = PdfReader(io.BytesIO(contenido))
    return " ".join(" ".join(pagina.extract_text() for pagina in lector.pages).split())


def qr_del_pdf(contenido: bytes) -> str:
    """Extrae la única imagen del pasabordo y la decodifica como QR con zxing-cpp."""
    paginas = PdfReader(io.BytesIO(contenido)).pages
    assert len(paginas) == 1
    imagenes = list(paginas[0].images)
    assert len(imagenes) == 1
    imagen = imagenes[0].image
    assert imagen is not None
    leidos = zxingcpp.read_barcodes(imagen.convert("L"))
    assert len(leidos) == 1
    assert leidos[0].format == zxingcpp.BarcodeFormat.QRCode
    return leidos[0].text


def qr_del_svg(uri: str) -> str:
    """Dibuja el SVG de `imagen_qr` (el trazo `M x y h n m dx dy …` de segno) en una imagen, con
    8 píxeles por unidad, y la decodifica como QR con zxing-cpp."""
    svg = unquote(uri.removeprefix("data:image/svg+xml,"))
    ancho = re.search(r"width='(\d+)'", svg)
    camino = re.search(r" d='([^']+)'", svg)
    assert ancho is not None
    assert camino is not None
    lado = int(ancho.group(1)) // 4  # el SVG está a escala 4
    trazo = camino.group(1)
    imagen = Image.new("L", (lado * 8, lado * 8), 255)
    x = y = 0.0
    for orden, valores in re.findall(r"([Mmhv])([-\d. ]+)", trazo):
        numeros = [float(valor) for valor in valores.split()]
        if orden == "M":
            x, y = numeros
        elif orden == "m":
            x, y = x + numeros[0], y + numeros[1]
        elif orden == "h":
            fila = int(y)
            for columna in range(int(x), int(x + numeros[0])):
                imagen.paste(0, (columna * 8, fila * 8, columna * 8 + 8, fila * 8 + 8))
            x += numeros[0]
    leidos = zxingcpp.read_barcodes(imagen)
    assert len(leidos) == 1
    return leidos[0].text


def test_el_qr_del_pdf_al_leerlo_devuelve_la_reserva_el_documento_y_el_vuelo() -> None:
    """HU-37 · RF-52: el QR del pasabordo, al leerlo, devuelve exactamente el código de reserva,
    el documento y el código del vuelo. Se decodifica la imagen que va en el PDF."""
    assert qr_del_pdf(generar_pasabordo(DATOS)) == QR_ESPERADO


def test_el_qr_del_pdf_va_en_mayusculas_y_sin_espacios() -> None:
    """Decisión 3 del contrato: el QR del PDF es el de `contenido_qr`, aunque los datos lleguen
    en minúsculas o con espacios."""
    datos = replace(
        DATOS,
        codigo_reserva="t3k9we",
        tipo_documento="pa",
        numero_documento="ab 12345",
        vuelo_codigo="sta-00213",
    )
    assert qr_del_pdf(generar_pasabordo(datos)) == "T3K9WE|PA|AB12345|STA-00213"


def test_contenido_qr_une_los_cuatro_datos_en_mayusculas_y_sin_espacios() -> None:
    """Decisión 3 del contrato: `CODIGO|TIPO_DOCUMENTO|NUMERO_DOCUMENTO|CODIGO_VUELO`."""
    assert contenido_qr("T3K9WE", "CC", "42118907", "STA-00213") == QR_ESPERADO
    assert contenido_qr(" t3k9we", "cc ", "4211 8907", "sta-00213") == QR_ESPERADO


@pytest.mark.parametrize(
    "partes",
    [
        ("", "CC", "42118907", "STA-00213"),
        ("T3K9WE", "CC", "   ", "STA-00213"),
        ("T3K9WE", "CC", "4211|8907", "STA-00213"),
    ],
    ids=["codigo-vacio", "documento-en-blanco", "con-separador"],
)
def test_contenido_qr_rechaza_un_dato_vacio_o_con_separador(
    partes: tuple[str, str, str, str],
) -> None:
    """HU-37: un QR con una parte vacía o con «|» de más no se podría leer en cuatro partes."""
    with pytest.raises(ValueError, match="QR"):
        contenido_qr(*partes)


def test_imagen_qr_es_una_uri_de_datos_svg_lista_para_img_src() -> None:
    """Decisión 3 · S24: `qr_imagen` es `data:image/svg+xml,…` con un SVG completo. Los mismos
    datos dan la misma imagen y otros datos, otra."""
    uri = imagen_qr(QR_ESPERADO)

    assert uri.startswith("data:image/svg+xml,")
    svg = unquote(uri.removeprefix("data:image/svg+xml,"))
    assert svg.startswith("<svg")
    assert svg.rstrip().endswith("</svg>")
    assert imagen_qr(QR_ESPERADO) == uri
    # El SVG es el QR del contenido: dibujado y decodificado devuelve el mismo texto.
    assert qr_del_svg(uri) == QR_ESPERADO
    assert qr_del_svg(imagen_qr("T3K9WE|CC|42118907|STA-00214")) == "T3K9WE|CC|42118907|STA-00214"
    assert imagen_qr("T3K9WE|CC|42118907|STA-00214") != uri


def test_el_pdf_trae_cada_campo_de_rf_52() -> None:
    """RF-52 · HU-37: nombre, tipo y número de documento, vuelo, origen, destino, fecha, salida y
    llegada en hora local, duración, clase, silla como fila y letra (SUP-26), código de reserva
    y, en vez de puerta de embarque, «Sin puerta de embarque asignada» (S24)."""
    texto = texto_del_pdf(generar_pasabordo(DATOS))

    for campo in (
        "AVIANCO",
        "Pasabordo",
        "Viajero: Laura Gómez Ríos",
        "Documento: CC 42118907",
        "Vuelo: STA-00213",
        "Origen: Pereira (PEI)",
        "Destino: Bogotá (BOG)",
        "Fecha: 17/10/2026",
        "Salida: 17/10/2026 06:00 Pereira (UTC-5)",
        "Llegada: 17/10/2026 06:55 Bogotá (UTC-5)",
        "Duración: 55 min",
        "Clase: Económica",
        "Silla: 18C",
        "Código de reserva: T3K9WE",
        "Puerta: Sin puerta de embarque asignada",
    ):
        assert campo in texto, campo
    # IU-05 · IU-08: horas de 24 h y fechas dd/mm/aaaa, nunca AM/PM ni fechas ISO.
    assert re.search(r"\b(AM|PM)\b|\b[ap]\. ?m\.", texto) is None
    assert re.search(r"\d{4}-\d{2}-\d{2}", texto) is None


@pytest.mark.parametrize(
    ("cambios", "esperados"),
    [
        (
            # Bogotá → Madrid en diciembre: sale el 02/12 a las 22:00 (UTC-5) y llega el 03/12
            # a las 14:00 en Madrid (UTC+1).
            {
                "origen_codigo": "BOG",
                "origen_nombre": "Bogotá",
                "origen_zona_horaria": "America/Bogota",
                "destino_codigo": "MAD",
                "destino_nombre": "Madrid",
                "destino_zona_horaria": "Europe/Madrid",
                "salida": datetime(2026, 12, 3, 3, 0, tzinfo=UTC),
                "llegada": datetime(2026, 12, 3, 13, 0, tzinfo=UTC),
                "duracion_minutos": 600,
            },
            (
                "Fecha: 02/12/2026",
                "Salida: 02/12/2026 22:00 Bogotá (UTC-5)",
                "Llegada: 03/12/2026 14:00 Madrid (UTC+1)",
                "Duración: 10 h",
            ),
        ),
        (
            # Nueva York → Cartagena en julio: la llegada es el 21/07 en UTC, pero el 20/07 a
            # las 23:30 en Cartagena; la salida, en horario de verano de Nueva York (UTC-4).
            {
                "origen_codigo": "NYC",
                "origen_nombre": "Nueva York",
                "origen_zona_horaria": "America/New_York",
                "destino_codigo": "CTG",
                "destino_nombre": "Cartagena",
                "destino_zona_horaria": "America/Bogota",
                "salida": datetime(2026, 7, 20, 23, 45, tzinfo=UTC),
                "llegada": datetime(2026, 7, 21, 4, 30, tzinfo=UTC),
                "duracion_minutos": 285,
            },
            (
                "Fecha: 20/07/2026",
                "Salida: 20/07/2026 19:45 Nueva York (UTC-4)",
                "Llegada: 20/07/2026 23:30 Cartagena (UTC-5)",
                "Duración: 4 h 45 min",
            ),
        ),
    ],
    ids=["llega-al-dia-siguiente", "llegada-en-hora-local-del-destino"],
)
def test_salida_y_llegada_van_en_la_hora_local_de_cada_ciudad_con_su_fecha(
    cambios: dict[str, object], esperados: tuple[str, ...]
) -> None:
    """RF-52 · IU-05: la salida en la hora local del origen y la llegada en la del destino, cada
    una con su fecha y su desfase. Un vuelo que llega al día siguiente muestra la fecha de
    llegada; la fecha del vuelo es la de la salida en el origen."""
    texto = texto_del_pdf(generar_pasabordo(replace(DATOS, **cambios)))

    for esperado in esperados:
        assert esperado in texto, esperado


def test_nombres_con_tildes_y_apellidos_largos_salen_completos() -> None:
    """RF-52: un nombre con tildes y eñes y apellidos largos se ve completo (baja de línea en
    vez de cortarse) y el pasabordo sigue en una sola página."""
    nombres = "María de los Ángeles"
    apellidos = "Castañeda Ñúñez de Valdeorras Santamaría y Villavicencio Echeverri"
    contenido = generar_pasabordo(replace(DATOS, nombres=nombres, apellidos=apellidos))

    assert f"Viajero: {nombres} {apellidos}" in texto_del_pdf(contenido)
    assert len(PdfReader(io.BytesIO(contenido)).pages) == 1


def test_un_nombre_fuera_de_la_fuente_no_rompe_el_pasabordo() -> None:
    """RNF-17: el PDF se genera aunque el nombre traiga letras que Helvetica no tiene; si
    fallara, se revertiría el check-in de todo el grupo. Tildes y ñ se conservan."""
    datos = replace(DATOS, nombres="Nguyễn Văn José", apellidos="李 Muñoz")
    texto = texto_del_pdf(generar_pasabordo(datos))

    assert "Viajero: Nguyen Van José ? Muñoz" in texto


def test_letras_que_no_se_descomponen_se_reducen_a_su_letra_base() -> None:
    """RNF-17: Ł, Đ, Ħ, ı y ẞ no tienen marca que quitar; se reemplazan a mano en vez de
    salir como «?». La ß sí existe en Windows-1252 y se conserva."""
    datos = replace(DATOS, nombres="Łukasz Đorđe", apellidos="Ħamrun Iıl Weiẞ Groß")
    texto = texto_del_pdf(generar_pasabordo(datos))

    assert "Viajero: Lukasz Dorde Hamrun Iil WeiSS Groß" in texto


def test_primera_clase_y_silla_como_fila_y_letra() -> None:
    """RF-52 · SUP-26: la clase en español y la silla como fila y letra («2A»)."""
    texto = texto_del_pdf(generar_pasabordo(replace(DATOS, clase="primera", silla="2A")))

    assert "Clase: Primera" in texto
    assert "Silla: 2A" in texto


def test_los_mismos_datos_dan_el_mismo_pdf() -> None:
    """HU-40: el PDF es función de los datos; la fecha del documento es la del check-in, no la
    del reloj."""
    contenido = generar_pasabordo(DATOS)

    assert contenido.startswith(b"%PDF-")
    assert generar_pasabordo(DATOS) == contenido
    metadatos = PdfReader(io.BytesIO(contenido)).metadata
    assert metadatos is not None
    assert metadatos.title == "Pasabordo T3K9WE - STA-00213"
    assert metadatos.creation_date == CHECKIN_EN


@pytest.mark.parametrize(
    ("cambios", "mensaje"),
    [
        ({"salida": datetime(2026, 10, 17, 11, 0)}, "zona horaria"),
        ({"checkin_en": datetime(2026, 10, 16, 14, 5)}, "zona horaria"),
        ({"llegada": datetime(2026, 10, 17, 11, 0, tzinfo=UTC)}, "posterior a la salida"),
        ({"duracion_minutos": 60}, "duración"),
        ({"numero_documento": ""}, "QR"),
    ],
    ids=[
        "salida-sin-zona",
        "checkin-sin-zona",
        "llegada-igual-a-salida",
        "duracion-distinta",
        "documento-vacio",
    ],
)
def test_datos_que_no_cuadran_lanzan_value_error(cambios: dict[str, object], mensaje: str) -> None:
    """RF-52: un error de quien llama no se convierte en un pasabordo con horas equivocadas."""
    with pytest.raises(ValueError, match=mensaje):
        generar_pasabordo(replace(DATOS, **cambios))
