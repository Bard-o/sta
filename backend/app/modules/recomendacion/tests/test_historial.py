"""RF-64, SUP-34, RNF-23: cuándo hay historial suficiente para recomendar."""

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.modules.recomendacion.service import (
    ResultadoRecomendacion,
    perfil_de,
    recomendaciones_de,
)
from app.modules.recomendacion.tests.apoyo import (
    AHORA,
    buscar,
    cliente,
    comprar,
    reservar,
    vuelo,
)
from app.modules.reservas import service as reservas_service
from app.modules.reservas.tests.fabricas import crear_compra, crear_trayecto_completo


def test_rf64_hu44_cliente_recien_registrado_recibe_sin_historial(db: Session, crear_usuario: Any):
    """HU-44 · RF-64: sin reservas, compras ni búsquedas no hay recomendaciones."""
    cli = cliente(crear_usuario)
    vuelo(db)

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert resultado == ResultadoRecomendacion(estado="sin_historial", recomendaciones=[])


def test_sup34_dos_busquedas_no_bastan(db: Session, crear_usuario: Any):
    """HU-44 · SUP-34: con 2 búsquedas y nada más, no hay historial suficiente."""
    cli = cliente(crear_usuario)
    vuelo(db)
    for _ in range(2):
        buscar(db, cli, origen="PEI", destino="BOG")

    assert recomendaciones_de(db, cli.id, ahora=AHORA).estado == "sin_historial"


def test_sup34_tres_busquedas_bastan(db: Session, crear_usuario: Any):
    """HU-44 · SUP-34: con 3 búsquedas el cliente ya recibe recomendaciones."""
    cli = cliente(crear_usuario)
    vuelo(db)
    for _ in range(3):
        buscar(db, cli, origen="PEI", destino="BOG")

    assert recomendaciones_de(db, cli.id, ahora=AHORA).estado == "con_recomendaciones"


def test_sup34_una_compra_basta(db: Session, crear_usuario: Any):
    """HU-44 · SUP-34: con 1 compra ya recibe recomendaciones, sin el vuelo comprado."""
    cli = cliente(crear_usuario)
    comprado = vuelo(db, dias=20)
    libre = vuelo(db, dias=10)
    comprar(db, cli, comprado)

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert resultado.estado == "con_recomendaciones"
    assert [r.vuelo_id for r in resultado.recomendaciones] == [libre.id]


def test_sup34_una_reserva_basta(db: Session, crear_usuario: Any):
    """HU-44 · SUP-34: con 1 reserva vigente ya recibe recomendaciones."""
    cli = cliente(crear_usuario)
    vuelo(db, dias=10)
    reservar(db, cli, vuelo(db, dias=20))

    assert recomendaciones_de(db, cli.id, ahora=AHORA).estado == "con_recomendaciones"


def test_sup34_una_reserva_cancelada_tambien_cuenta(db: Session, crear_usuario: Any):
    """SUP-34: una reserva cancelada sigue siendo historial."""
    cli = cliente(crear_usuario)
    vuelo(db, dias=10)
    reserva = reservar(db, cli, vuelo(db, dias=20))
    reservas_service.cancelar_reserva(db, cli.id, reserva.id, ahora=AHORA - timedelta(days=1))

    assert perfil_de(db, cli.id, ahora=AHORA).reservas_y_compras == 1
    assert recomendaciones_de(db, cli.id, ahora=AHORA).estado != "sin_historial"


def test_sup34_compra_sin_pagar_no_cuenta(db: Session, crear_usuario: Any):
    """SUP-34: una compra bloqueada y sin pagar no es historial."""
    cli = cliente(crear_usuario)
    crear_compra(db, cli.id, vuelo(db), estado="pendiente", estado_tiquete="bloqueado")

    assert recomendaciones_de(db, cli.id, ahora=AHORA).estado == "sin_historial"


def test_sup34_un_trayecto_completo_cuenta_como_una_compra(db: Session, crear_usuario: Any):
    """SUP-34: ida y regreso en una compra son una sola compra."""
    cli = cliente(crear_usuario)
    compra = crear_trayecto_completo(
        db, cli.id, vuelo(db, dias=20), vuelo(db, origen="BOG", destino="PEI", dias=25)
    )
    compra.estado = "activa"
    compra.pagada_en = AHORA - timedelta(days=2)
    db.flush()

    assert perfil_de(db, cli.id, ahora=AHORA).reservas_y_compras == 1


def test_rnf23_los_umbrales_salen_de_la_configuracion(
    db: Session, crear_usuario: Any, cambiar_reglas: Any
):
    """RNF-23 · SUP-34: los umbrales de historial son configurables."""
    solo_busquedas = cliente(crear_usuario, "reco_busquedas")
    solo_compra = cliente(crear_usuario, "reco_compra")
    vuelo(db)
    for _ in range(2):
        buscar(db, solo_busquedas, origen="PEI", destino="BOG")
    comprar(db, solo_compra, vuelo(db, dias=20))

    with cambiar_reglas(recomendaciones_min_busquedas=2):
        assert recomendaciones_de(db, solo_busquedas.id, ahora=AHORA).estado == (
            "con_recomendaciones"
        )
    with cambiar_reglas(recomendaciones_min_reservas=2):
        assert recomendaciones_de(db, solo_compra.id, ahora=AHORA).estado == "sin_historial"
