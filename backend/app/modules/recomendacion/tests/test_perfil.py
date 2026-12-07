"""RF-61: el perfil de preferencias se aprende de reservas, compras, cancelaciones y búsquedas."""

from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.modules.recomendacion.service import (
    SENSIBILIDAD_PRECIO_ALTA,
    _franja_de_hora,
    perfil_de,
)
from app.modules.recomendacion.tests.apoyo import (
    AHORA,
    buscar,
    cancelar_tiquetes,
    cliente,
    comprar,
    reservar,
    vuelo,
)
from app.modules.reservas import service as reservas_service
from app.modules.reservas.tests.fabricas import crear_compra, crear_compra_con_promocion


def test_rf61_hu44_tres_compras_nocturnas_dan_noche_como_franja_de_mayor_peso(
    db: Session, crear_usuario: Any
):
    """HU-44 · RF-61: 3 vuelos nocturnos (hora local) dejan «noche» como la franja de mayor peso."""
    cli = cliente(crear_usuario)
    base = datetime(2027, 3, 10, 1, 30, tzinfo=UTC)  # 20:30 en Bogotá
    for i, destino in enumerate(("BOG", "MDE", "CLO")):
        comprar(db, cli, vuelo(db, destino=destino, salida=base + timedelta(days=i)))
    buscar(db, cli, hora_desde=time(6), hora_hasta=time(11, 59))

    perfil = perfil_de(db, cli.id, ahora=AHORA)

    assert perfil.franja_preferida == "noche"
    assert perfil.franjas["noche"] > perfil.franjas["manana"]
    assert "madrugada" not in perfil.franjas  # se usa la hora local y no UTC


def test_rf61_franja_y_fin_de_semana_en_la_hora_local_del_origen(db: Session, crear_usuario: Any):
    """RF-61: sábado 02:30 UTC es viernes 21:30 en Bogotá: noche y entre semana."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db, salida=datetime(2027, 3, 6, 2, 30, tzinfo=UTC)))

    perfil = perfil_de(db, cli.id, ahora=AHORA)

    assert set(perfil.franjas) == {"noche"}
    assert set(perfil.dias) == {"entre_semana"}


def test_rf61_compra_pesa_mas_que_reserva_y_reserva_mas_que_busqueda(
    db: Session, crear_usuario: Any
):
    """RF-61: compra > reserva > búsqueda con la misma antigüedad."""
    cli = cliente(crear_usuario)
    fecha = AHORA - timedelta(days=2)
    comprar(db, cli, vuelo(db, destino="MDE"), pagada_en=fecha)
    reservar(db, cli, vuelo(db, destino="CTG"), creado_en=fecha)
    buscar(db, cli, momento=fecha, origen="PEI", destino="CLO")

    perfil = perfil_de(db, cli.id, ahora=AHORA)

    assert perfil.destinos["MDE"] > perfil.destinos["CTG"] > perfil.destinos["CLO"] > 0


def test_rf61_los_eventos_recientes_pesan_mas(db: Session, crear_usuario: Any):
    """RF-61: el decaimiento por antigüedad favorece lo reciente."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db, destino="MDE"), pagada_en=AHORA - timedelta(days=200))
    comprar(db, cli, vuelo(db, destino="CTG"), pagada_en=AHORA - timedelta(days=2))

    perfil = perfil_de(db, cli.id, ahora=AHORA)

    assert perfil.destinos["CTG"] > perfil.destinos["MDE"]


def test_rf61_una_cancelacion_resta_peso_a_lo_cancelado(db: Session, crear_usuario: Any):
    """RF-61: lo que el cliente canceló deja de pesar en el perfil."""
    cli = cliente(crear_usuario)
    reserva = reservar(db, cli, vuelo(db, destino="CTG"), creado_en=AHORA - timedelta(days=5))
    reservas_service.cancelar_reserva(db, cli.id, reserva.id, ahora=AHORA - timedelta(days=1))
    comprar(db, cli, vuelo(db, destino="MDE"), pagada_en=AHORA - timedelta(days=10))

    perfil = perfil_de(db, cli.id, ahora=AHORA)

    assert "CTG" not in perfil.destinos
    assert "MDE" in perfil.destinos


def test_rf61_cancelar_una_compra_no_toca_lo_de_otra_compra(db: Session, crear_usuario: Any):
    """RF-61: cancelar por completo una compra deja intactos origen, clase, franja y día de otra."""
    con_cancelada = cliente(crear_usuario, "reco_con_cancelada")
    solo_una = cliente(crear_usuario, "reco_solo_una")
    fecha = AHORA - timedelta(days=5)
    for dias, cli in ((20, con_cancelada), (27, solo_una)):
        comprar(db, cli, vuelo(db, destino="BOG", dias=dias), pagada_en=fecha, clase="primera")
    cancelada = crear_compra(
        db,
        con_cancelada.id,
        vuelo(db, destino="MDE", dias=21),
        cantidad=3,
        estado="activa",
        pagada_en=fecha,
    )
    cancelar_tiquetes(db, cancelada, 3, momento=AHORA - timedelta(days=1))

    perfil = perfil_de(db, con_cancelada.id, ahora=AHORA)
    esperado = perfil_de(db, solo_una.id, ahora=AHORA)

    assert "MDE" not in perfil.destinos
    assert perfil.origenes == pytest.approx(esperado.origenes)
    assert perfil.clases == pytest.approx(esperado.clases)
    assert perfil.franjas == pytest.approx(esperado.franjas)
    assert perfil.dias == pytest.approx(esperado.dias)
    assert perfil.rutas == pytest.approx(esperado.rutas)


def test_rf61_cancelar_un_tiquete_de_cinco_resta_solo_su_parte(db: Session, crear_usuario: Any):
    """RF-61: cancelar 1 de 5 tiquetes reduce el peso del destino un 20 %, no más."""
    parcial = cliente(crear_usuario, "reco_parcial")
    completa = cliente(crear_usuario, "reco_completa")
    fecha = AHORA - timedelta(days=5)
    compras = {}
    for dias, cli in ((20, parcial), (22, completa)):
        compras[cli.id] = crear_compra(
            db,
            cli.id,
            vuelo(db, destino="MDE", dias=dias),
            cantidad=5,
            estado="activa",
            pagada_en=fecha,
        )
    cancelar_tiquetes(db, compras[parcial.id], 1, momento=AHORA - timedelta(days=1))

    reducido = perfil_de(db, parcial.id, ahora=AHORA).destinos["MDE"]
    completo = perfil_de(db, completa.id, ahora=AHORA).destinos["MDE"]

    assert reducido == pytest.approx(completo * 0.8)


def test_rf61_casi_siempre_busca_con_precio_maximo_tiene_sensibilidad_alta(
    db: Session, crear_usuario: Any
):
    """RF-61: 4 de 5 búsquedas con precio máximo dan una sensibilidad al precio alta."""
    cli = cliente(crear_usuario)
    for _ in range(4):
        buscar(db, cli, orden="fecha", precio_max=300_000)
    buscar(db, cli, orden="fecha")

    perfil = perfil_de(db, cli.id, ahora=AHORA)

    assert perfil.sensibilidad_precio >= SENSIBILIDAD_PRECIO_ALTA


def test_rf61_sin_senales_de_precio_la_sensibilidad_es_baja(db: Session, crear_usuario: Any):
    """RF-61: buscar sin precio máximo ni orden por precio no da señal de precio."""
    cli = cliente(crear_usuario)
    for _ in range(5):
        buscar(db, cli, orden="fecha", origen="PEI")

    assert perfil_de(db, cli.id, ahora=AHORA).sensibilidad_precio == 0.0


def test_rf61_ordenar_por_precio_sube_la_sensibilidad_a_media(db: Session, crear_usuario: Any):
    """RF-61: ordenar por precio (el orden por defecto) pesa la mitad que un precio máximo."""
    cli = cliente(crear_usuario)
    for _ in range(3):
        buscar(db, cli, orden="precio")

    sensibilidad = perfil_de(db, cli.id, ahora=AHORA).sensibilidad_precio

    assert sensibilidad == pytest.approx(0.5)
    assert sensibilidad < SENSIBILIDAD_PRECIO_ALTA


def test_rf61_compras_con_promocion_suben_la_sensibilidad(db: Session, crear_usuario: Any):
    """RF-61: comprar con promoción es una señal de precio completa."""
    con_promocion = cliente(crear_usuario, "reco_promo")
    sin_promocion = cliente(crear_usuario, "reco_normal")
    pagada_en = AHORA - timedelta(days=2)
    crear_compra_con_promocion(
        db, con_promocion.id, vuelo(db), porcentaje=20, estado="activa", pagada_en=pagada_en
    )
    comprar(db, sin_promocion, vuelo(db, destino="MDE"), pagada_en=pagada_en)

    assert perfil_de(db, con_promocion.id, ahora=AHORA).sensibilidad_precio == 1.0
    assert perfil_de(db, sin_promocion.id, ahora=AHORA).sensibilidad_precio == 0.0


def test_rf61_antelacion_y_origen_habituales(db: Session, crear_usuario: Any):
    """RF-61: antelación habitual (días entre la compra y la salida) y origen habitual."""
    cli = cliente(crear_usuario)
    for destino in ("BOG", "MDE"):
        pagada_en = AHORA - timedelta(days=2)
        v = vuelo(db, destino=destino, salida=pagada_en + timedelta(days=15))
        crear_compra(db, cli.id, v, estado="activa", pagada_en=pagada_en)

    perfil = perfil_de(db, cli.id, ahora=AHORA)

    assert perfil.antelacion_dias == pytest.approx(15)
    assert perfil.origen_habitual == "PEI"


def test_rf61_clase_preferida(db: Session, crear_usuario: Any):
    """RF-61: la clase con más peso es la preferida."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db, destino="BOG"), clase="primera")
    comprar(db, cli, vuelo(db, destino="MDE"), clase="primera")
    comprar(db, cli, vuelo(db, destino="CLO"), clase="economica")

    assert perfil_de(db, cli.id, ahora=AHORA).clase_preferida == "primera"


@pytest.mark.parametrize(
    ("hora", "franja"),
    [
        (0, "madrugada"),
        (5, "madrugada"),
        (6, "manana"),
        (11, "manana"),
        (12, "tarde"),
        (17, "tarde"),
        (18, "noche"),
        (23, "noche"),
    ],
)
def test_rf61_franjas_por_hora_local(hora: int, franja: str):
    """RF-61: madrugada 0-5, mañana 6-11, tarde 12-17 y noche 18-23."""
    assert _franja_de_hora(hora) == franja
