"""Histórico de compras y reservas (HU-36, RF-21, RF-45).

Los tests llaman al service con `ahora=AHORA` (1 de diciembre de 2026, 10:00 UTC). Los estados
terminales se preparan con las fábricas; los pagos y las cancelaciones, por el flujo real.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.testing import ReglasCambiadas
from app.modules.checkin.tests.fabricas import crear_cambio_de_silla, crear_checkin
from app.modules.monedero.tests.fabricas import crear_movimiento
from app.modules.reservas import service
from app.modules.reservas.models import Tiquete, Tramo, Transaccion, Viajero
from app.modules.reservas.tests.apoyo import (
    AHORA,
    SALIDA,
    cliente_verificado,
    comprar,
    tiquetes_de,
)
from app.modules.reservas.tests.fabricas import (
    crear_compra,
    crear_reserva,
    crear_tiquete,
    crear_tramo,
    crear_trayecto_completo,
)
from app.modules.vuelos.tests.fabricas import crear_vuelo

P = 280_000


def _vuelo(db: Session, salida: datetime = SALIDA, **cambios: Any) -> Any:
    return crear_vuelo(db, salida=salida, **cambios)


def _ids(pagina: Any) -> set[int]:
    return {viaje.id for viaje in pagina.items}


def _reubicar(db: Session, compra: Transaccion, vuelo_alternativo: Any) -> tuple[Tiquete, Tiquete]:
    """Reemplaza el primer tiquete por otro vuelo, como deja la decisión de HU-33."""
    original = tiquetes_de(db, compra)[0]
    tramo_original = db.get(Tramo, original.tramo_id)
    assert tramo_original is not None
    tramo_alternativo = crear_tramo(
        db, compra, vuelo_alternativo, clase=tramo_original.clase, precio=tramo_original.precio
    )
    viajero = db.get(Viajero, original.viajero_id)
    assert viajero is not None
    nuevo = crear_tiquete(
        db,
        tramo_alternativo,
        viajero,
        vuelo=vuelo_alternativo,
        tiquete_original_id=original.id,
    )
    original.estado = "reubicado"
    compra.estado = "reubicada"
    db.flush()
    return original, nuevo


def test_hu36_la_compra_cancelada_muestra_la_fecha_y_el_total_reembolsado(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36 · RF-45: el histórico y el detalle traen `cancelada_en`, `cancelado_en` y el valor
    reembolsado de cada tiquete, no solo el estado."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cancelada")
    vuelo = _vuelo(db)
    compra = comprar(db, cliente.id, [vuelo])
    tiquete = tiquetes_de(db, compra)[0]

    service.cancelar_compra(db, cliente.id, compra.id, [tiquete.id], ahora=AHORA)
    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.estado == "cancelada"
    assert viaje.cancelada_en == AHORA
    assert viaje.total_reembolsado == P
    cancelado = viaje.viajeros[0].tiquetes[0]
    assert cancelado.estado == "cancelado"
    assert cancelado.cancelado_en == AHORA
    assert cancelado.valor_reembolsado == P


def test_hu36_el_filtro_de_vencidas_incluye_lo_que_la_tarea_no_proceso(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: `?estado=vencida` ve una reserva con el plazo pasado aunque el planificador no
    haya corrido; al listarla queda vencida con sus tiquetes vencidos."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_vencida")
    reserva = crear_reserva(
        db, cliente.id, _vuelo(db), cantidad=1, vence_en=AHORA - timedelta(hours=1)
    )
    assert reserva.estado == "vigente"

    pagina = service.listar_mis_viajes(
        db, cliente.id, tipo="reserva", estado="vencida", ahora=AHORA
    )

    assert _ids(pagina) == {reserva.id}
    viaje = pagina.items[0]
    assert viaje.estado == "vencida"
    assert viaje.viajeros[0].tiquetes[0].estado == "vencido"
    assert reserva.estado == "vencida"


def test_hu36_el_detalle_de_una_compra_trae_vuelos_viajeros_clase_sillas_y_valores(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: el detalle de una compra muestra el trayecto completo, los viajeros, la clase, la
    silla y el valor pagado, con el código de la compra."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_detalle")
    ida = _vuelo(db)
    regreso = _vuelo(db, SALIDA + timedelta(days=2), origen="BOG", destino="PEI")
    compra = crear_trayecto_completo(
        db,
        cliente.id,
        ida,
        regreso,
        cantidad=2,
        clase="economica",
        estado="activa",
    )
    compra.codigo = "TR34IP"
    db.flush()

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.codigo == "TR34IP"
    assert [tramo.orden for tramo in viaje.tramos] == [0, 1]
    assert [tramo.vuelo.id for tramo in viaje.tramos] == [ida.id, regreso.id]
    assert viaje.total == 2 * 2 * P
    assert viaje.total_pendiente == 0
    for viajero in viaje.viajeros:
        assert len(viajero.tiquetes) == 2
        for tiquete in viajero.tiquetes:
            assert tiquete.clase == "economica"
            assert tiquete.silla
            assert tiquete.precio == P
            assert tiquete.estado == "comprado"
            assert tiquete.checkin is False


def test_hu36_rf21_un_vuelo_que_ya_llego_deja_la_compra_en_realizada(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36 · RF-21: una compra con todos sus tiquetes comprados en vuelos que ya llegaron se
    lee como realizada, sin guardarla así, y solo sale con `?estado=realizada`."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_realizada")
    vuelo = _vuelo(db, AHORA - timedelta(hours=3), duracion_minutos=50)
    compra = crear_compra(
        db,
        cliente.id,
        vuelo,
        estado="activa",
        estado_tiquete="comprado",
        pagada_en=AHORA,
        codigo="RE21AL",
    )

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.estado == "realizada"
    assert compra.estado == "activa"
    assert _ids(
        service.listar_mis_viajes(db, cliente.id, tipo="compra", estado="realizada", ahora=AHORA)
    ) == {compra.id}
    assert (
        service.listar_mis_viajes(db, cliente.id, tipo="compra", estado="activa", ahora=AHORA).items
        == []
    )


def test_hu36_los_filtros_de_compra_cubren_todos_los_estados(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: las compras se filtran por `activa`, `realizada`, `cancelada`, `reembolsada` y
    `reubicada`; el estado efectivo decide antes de paginar."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_filtros_compra")
    futuro = _vuelo(db)
    pasado = _vuelo(db, AHORA - timedelta(hours=3), duracion_minutos=50)
    activa = crear_compra(db, cliente.id, futuro, estado="activa", pagada_en=AHORA, codigo="AC36TI")
    realizada = crear_compra(
        db, cliente.id, pasado, estado="activa", pagada_en=AHORA, codigo="RE36AL"
    )
    cancelada = crear_compra(
        db,
        cliente.id,
        futuro,
        estado="cancelada",
        estado_tiquete="cancelado",
        pagada_en=AHORA,
        cancelada_en=AHORA,
        codigo="CA36NC",
    )
    reembolsada = crear_compra(
        db,
        cliente.id,
        futuro,
        estado="reembolsada",
        estado_tiquete="reembolsado",
        pagada_en=AHORA,
        codigo="RE36EM",
    )
    reubicada = crear_compra(
        db, cliente.id, futuro, estado="activa", pagada_en=AHORA, codigo="RE36UB"
    )
    _reubicar(db, reubicada, _vuelo(db, SALIDA + timedelta(days=1)))

    esperados = {
        "activa": {activa.id},
        "realizada": {realizada.id},
        "cancelada": {cancelada.id},
        "reembolsada": {reembolsada.id},
        "reubicada": {reubicada.id},
    }
    for estado, ids in esperados.items():
        pagina = service.listar_mis_viajes(
            db, cliente.id, tipo="compra", estado=estado, ahora=AHORA
        )
        assert _ids(pagina) == ids, estado
    assert service.listar_mis_viajes(db, cliente.id, tipo="compra", ahora=AHORA).total == 5


def test_hu36_los_filtros_de_reserva_cubren_todos_los_estados(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: las reservas se filtran por `vigente`, `pagada`, `vencida` y `cancelada`."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_filtros_reserva")
    vuelo = _vuelo(db)
    vigente = crear_reserva(db, cliente.id, vuelo)
    vencida = crear_reserva(db, cliente.id, vuelo, vence_en=AHORA - timedelta(hours=1))
    pagada = crear_reserva(db, cliente.id, vuelo)
    crear_movimiento(db, cliente.id, valor=2_000_000, saldo_resultante=2_000_000)
    service.pagar_reserva(db, cliente.id, pagada.id, ahora=AHORA)
    cancelada = crear_reserva(db, cliente.id, vuelo)
    service.cancelar_reserva(db, cliente.id, cancelada.id, ahora=AHORA)

    esperados = {
        "vigente": {vigente.id},
        "pagada": {pagada.id},
        "vencida": {vencida.id},
        "cancelada": {cancelada.id},
    }
    for estado, ids in esperados.items():
        pagina = service.listar_mis_viajes(
            db, cliente.id, tipo="reserva", estado=estado, ahora=AHORA
        )
        assert _ids(pagina) == ids, estado


def test_hu36_las_acciones_de_una_reserva_vigente(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: una reserva vigente ofrece pagar lo pendiente, cancelar y muestra hasta cuándo."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_acciones_reserva")
    reserva = crear_reserva(db, cliente.id, _vuelo(db))

    viaje = service.viaje_de(db, reserva, ahora=AHORA)

    assert viaje.acciones.pagar is True
    assert viaje.acciones.cancelar is True
    assert viaje.acciones.cancelar_hasta == reserva.vence_en
    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_cierra_en is None
    assert viaje.acciones.cambiar_silla is False


def test_hu36_las_acciones_de_cancelar_una_compra_respetan_el_limite(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: antes del límite de venta una compra se puede cancelar; después, no."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_limite")
    vuelo = _vuelo(db, AHORA + timedelta(hours=2))
    compra = comprar(db, cliente.id, [vuelo])

    viaje = service.viaje_de(db, compra, ahora=AHORA)
    assert viaje.acciones.cancelar is True
    assert viaje.acciones.cancelar_hasta == AHORA + timedelta(hours=1)

    tarde = _vuelo(db, AHORA + timedelta(minutes=30))
    cerrada = crear_compra(db, cliente.id, tarde, estado="activa", pagada_en=AHORA, codigo="CE36RR")
    viaje_cerrado = service.viaje_de(db, cerrada, ahora=AHORA)
    assert viaje_cerrado.acciones.cancelar is False
    assert viaje_cerrado.acciones.cancelar_hasta is None


def test_hu36_el_checkin_quita_las_acciones_de_cancelar_y_cambiar_silla(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: con check-in hecho no se cancela ni se cambia de silla; sin check-in, el cambio
    solo se ofrece antes del cierre de la ventana."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_checkin")
    vuelo = _vuelo(db, AHORA + timedelta(hours=2))
    compra = comprar(db, cliente.id, [vuelo])
    tiquete = tiquetes_de(db, compra)[0]
    crear_checkin(db, tiquete.id)

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_abre_en is None
    assert viaje.acciones.checkin_cierra_en is None
    assert viaje.acciones.cancelar is False
    assert viaje.acciones.cambiar_silla is False


def test_hu36_el_cambio_de_silla_usado_quita_la_accion(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: un tiquete con cambio de silla ya usado no ofrece otro cambio."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cambio")
    vuelo = _vuelo(db, AHORA + timedelta(hours=2))
    compra = comprar(db, cliente.id, [vuelo])
    tiquete = tiquetes_de(db, compra)[0]
    crear_cambio_de_silla(db, tiquete.id, silla_anterior=1, silla_nueva=2)

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is True
    assert viaje.acciones.cambiar_silla is False
    assert viaje.acciones.cancelar is True


def test_hu36_el_checkin_solo_se_ofrece_dentro_de_la_ventana(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: fuera de la ventana se informa la apertura; dentro, se ofrece el check-in."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_ventana")
    vuelo = _vuelo(db)  # sale en tres días: la ventana abre 24 horas antes
    compra = comprar(db, cliente.id, [vuelo])

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_abre_en == SALIDA - timedelta(hours=24)
    assert viaje.acciones.checkin_cierra_en is None
    assert viaje.acciones.cambiar_silla is True

    abierto = _vuelo(db, AHORA + timedelta(hours=2))
    compra_abierta = comprar(db, cliente.id, [abierto])
    viaje_abierto = service.viaje_de(db, compra_abierta, ahora=AHORA)
    assert viaje_abierto.acciones.checkin is True
    assert viaje_abierto.acciones.checkin_abre_en is None
    assert viaje_abierto.acciones.checkin_cierra_en is None


def test_hu36_decidir_solo_se_ofrece_en_pendientes_dentro_del_plazo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36 · HU-33: decidir aparece mientras el plazo de 48 horas siga abierto y desaparece al
    vencer; el detalle conserva el plazo más próximo."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_decidir")
    vuelo = _vuelo(db)
    compra = crear_compra(
        db,
        cliente.id,
        vuelo,
        estado="activa",
        estado_tiquete="pendiente_decision",
        pagada_en=AHORA,
        codigo="DE36CI",
    )
    tiquete = tiquetes_de(db, compra)[0]
    tiquete.decidir_hasta = AHORA + timedelta(hours=47)
    db.flush()

    viaje = service.viaje_de(db, compra, ahora=AHORA)
    assert viaje.acciones.decidir is True
    assert viaje.acciones.decidir_hasta == AHORA + timedelta(hours=47)
    assert viaje.acciones.cancelar is False

    tiquete.decidir_hasta = AHORA - timedelta(minutes=1)
    db.flush()
    vencido = service.viaje_de(db, compra, ahora=AHORA)
    assert vencido.acciones.decidir is False
    assert vencido.acciones.decidir_hasta is None


def test_hu36_el_vuelo_alternativo_va_al_final_y_hereda_el_orden(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36 · HU-33: el alternativo va al final de `tramos`, hereda el orden del reemplazado y
    el total no cuenta dos veces el tiquete reubicado."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_reubicada")
    original = _vuelo(db, estado="cancelado")
    alternativo = _vuelo(db, SALIDA + timedelta(days=1))
    compra = crear_compra(
        db, cliente.id, original, estado="activa", pagada_en=AHORA, codigo="F7M4YR"
    )
    tiquete_original, tiquete_nuevo = _reubicar(db, compra, alternativo)

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.estado == "reubicada"
    assert len(viaje.tramos) == 2
    assert [tramo.orden for tramo in viaje.tramos] == [0, 0]
    assert viaje.tramos[0].vuelo.id == original.id
    assert viaje.tramos[1].vuelo.id == alternativo.id
    assert viaje.tramos[1].reemplaza_tramo == 0
    assert viaje.total == P
    assert viaje.total_reembolsado == 0
    tiquetes = viaje.viajeros[0].tiquetes
    assert [tiquete.tramo for tiquete in tiquetes] == [0, 1]
    assert tiquetes[0].id == tiquete_original.id
    assert tiquetes[0].estado == "reubicado"
    assert tiquetes[1].id == tiquete_nuevo.id
    assert tiquetes[1].tiquete_original_id == tiquete_original.id
    assert viaje.acciones.cancelar is True
    assert viaje.acciones.cambiar_silla is True


def test_hu36_obtener_reserva_devuelve_cualquier_estado_y_404_si_no_es_del_cliente(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: el detalle acepta la reserva del cliente en cualquier estado, aplica el
    vencimiento efectivo y oculta las ajenas y las compras con 404."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_detalle_reserva")
    otro = cliente_verificado(db, crear_usuario, nombre_usuario="historico_detalle_otro")
    vuelo = _vuelo(db)
    propia = crear_reserva(db, cliente.id, vuelo, vence_en=AHORA - timedelta(hours=1))
    ajena = crear_reserva(db, otro.id, vuelo)

    detalle = service.obtener_reserva(db, cliente.id, propia.id, ahora=AHORA)
    assert detalle.id == propia.id
    assert detalle.estado == "vencida"

    for reserva_id in (ajena.id, 999_999):
        with pytest.raises(service.ReservaNoEncontrada) as error:
            service.obtener_reserva(db, cliente.id, reserva_id, ahora=AHORA)
        assert error.value.status_code == 404
        assert error.value.codigo == "no_encontrado"

    compra = crear_compra(db, cliente.id, vuelo, pagada_en=AHORA, codigo="NO36ES")
    with pytest.raises(service.ReservaNoEncontrada):
        service.obtener_reserva(db, cliente.id, compra.id, ahora=AHORA)


def test_hu36_el_filtro_por_fecha_sigue_usando_el_primer_tramo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-36: los filtros de fecha conservan la semántica de la iteración 2: día de salida del
    primer tramo en hora de Colombia."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_fechas")
    viaje = crear_reserva(db, cliente.id, _vuelo(db))

    dia = SALIDA.astimezone(UTC).date()
    assert _ids(
        service.listar_mis_viajes(db, cliente.id, tipo="reserva", desde=dia, hasta=dia, ahora=AHORA)
    ) == {viaje.id}


def test_hu38_con_el_checkin_cerrado_las_acciones_traen_el_cierre(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: con la ventana cerrada y el vuelo sin salir, las acciones traen el cierre del
    check-in para que la interfaz muestre «Hacer check-in» deshabilitado con esa fecha."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre")
    vuelo = _vuelo(db, AHORA + timedelta(minutes=30))
    compra = crear_compra(db, cliente.id, vuelo, estado="activa", pagada_en=AHORA, codigo="CI38RR")

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_abre_en is None
    assert viaje.acciones.checkin_cierra_en == vuelo.salida - timedelta(hours=1)


def test_hu38_en_un_trayecto_la_apertura_pendiente_gana_al_cierre(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: si la ida cerró y el regreso está por abrir, se informa la apertura del regreso,
    que es lo único que el cliente todavía puede hacer; el cierre queda vacío."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre_trayecto")
    ida = _vuelo(db, AHORA + timedelta(minutes=30))
    regreso = _vuelo(db, SALIDA, origen="BOG", destino="PEI")
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_abre_en == SALIDA - timedelta(hours=24)
    assert viaje.acciones.checkin_cierra_en is None


def test_hu38_con_varios_tramos_cerrados_el_cierre_es_el_mas_reciente(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: con la ida en el aire y el regreso también cerrado, vale el cierre más reciente."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre_varios")
    ida = _vuelo(db, AHORA - timedelta(minutes=30))  # llega en 20 minutos; cerró hace 90
    regreso = _vuelo(db, AHORA + timedelta(minutes=40), origen="BOG", destino="PEI")
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_abre_en is None
    assert viaje.acciones.checkin_cierra_en == AHORA - timedelta(minutes=20)


def test_hu38_sin_viajeros_pendientes_no_hay_apertura_ni_cierre(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: si el único viajero ya hizo el check-in no queda nada que ofrecer: ni la opción,
    ni la apertura, ni el cierre."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre_hecho")
    vuelo = _vuelo(db, AHORA + timedelta(minutes=30))
    compra = crear_compra(db, cliente.id, vuelo, estado="activa", pagada_en=AHORA, codigo="HE38CH")
    crear_checkin(db, tiquetes_de(db, compra)[0].id)

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_abre_en is None
    assert viaje.acciones.checkin_cierra_en is None


def test_hu38_un_vuelo_realizado_o_cancelado_sin_llegar_no_trae_cierre(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: el cierre solo se informa si el vuelo sigue `programado`; un vuelo realizado o
    cancelado, aunque no haya llegado según su hora, no lo trae con un tiquete comprado."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre_estado")
    for estado, codigo in (("realizado", "RE38ST"), ("cancelado", "CA38ST")):
        vuelo = _vuelo(db, AHORA - timedelta(minutes=10), estado=estado)
        assert vuelo.llegada > AHORA
        compra = crear_compra(
            db, cliente.id, vuelo, estado="activa", pagada_en=AHORA, codigo=codigo
        )

        viaje = service.viaje_de(db, compra, ahora=AHORA)

        assert viaje.acciones.checkin is False
        assert viaje.acciones.checkin_cierra_en is None


def test_hu38_un_vuelo_que_ya_llego_o_un_tiquete_que_no_esta_comprado_no_traen_cierre(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: tampoco hay cierre si el vuelo ya llegó (aunque el planificador no lo marcó), si el
    tiquete está cancelado o si está pendiente de decisión."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre_nulo")

    realizado = _vuelo(db, AHORA - timedelta(hours=3), estado="realizado")
    compra_realizada = crear_compra(
        db, cliente.id, realizado, estado="activa", pagada_en=AHORA, codigo="RE38AL"
    )
    viaje_realizado = service.viaje_de(db, compra_realizada, ahora=AHORA)
    assert viaje_realizado.estado == "realizada"
    assert viaje_realizado.acciones.checkin_cierra_en is None

    # El planificador aún no lo marcó como realizado, pero ya llegó.
    llegado = _vuelo(db, AHORA - timedelta(hours=3))
    compra_llegada = crear_compra(
        db, cliente.id, llegado, estado="activa", pagada_en=AHORA, codigo="LL38EG"
    )
    assert service.viaje_de(db, compra_llegada, ahora=AHORA).acciones.checkin_cierra_en is None

    pronto = _vuelo(db, AHORA + timedelta(minutes=30))
    compra_cancelada = crear_compra(
        db,
        cliente.id,
        pronto,
        estado="cancelada",
        estado_tiquete="cancelado",
        pagada_en=AHORA,
        codigo="CA38NC",
    )
    assert service.viaje_de(db, compra_cancelada, ahora=AHORA).acciones.checkin_cierra_en is None

    cancelado = _vuelo(db, AHORA + timedelta(minutes=30), estado="cancelado")
    compra_pendiente = crear_compra(
        db,
        cliente.id,
        cancelado,
        estado="activa",
        estado_tiquete="pendiente_decision",
        pagada_en=AHORA,
        codigo="PE38DE",
    )
    assert service.viaje_de(db, compra_pendiente, ahora=AHORA).acciones.checkin_cierra_en is None


@pytest.mark.parametrize(
    ("antes", "abierto"),
    [(timedelta(0), False), (timedelta(microseconds=1), True)],
    ids=["en_el_cierre", "un_microsegundo_antes"],
)
def test_hu38_el_borde_del_cierre_es_exacto(
    db: Session, crear_usuario: Callable[..., Any], antes: timedelta, abierto: bool
) -> None:
    """HU-38 · RF-50: la ventana es [apertura, cierre): con `ahora == cierre` ya está cerrada y se
    informa el cierre; un microsegundo antes sigue abierta y no hay cierre."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario=f"historico_borde_{abierto}")
    vuelo = _vuelo(db, AHORA + timedelta(hours=1) + antes)
    compra = crear_compra(db, cliente.id, vuelo, estado="activa", pagada_en=AHORA, codigo="BO38DE")

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is abierto
    assert viaje.acciones.checkin_cierra_en == (None if abierto else AHORA)


def test_hu38_una_reubicacion_trae_el_cierre_del_vuelo_nuevo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: en una compra reubicada solo cuenta el tiquete nuevo: sale el cierre de su vuelo
    si ya cerró y no ha llegado."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre_reubicada")
    original = _vuelo(db, SALIDA, estado="cancelado")
    compra = crear_compra(
        db, cliente.id, original, estado="activa", pagada_en=AHORA, codigo="RU38BI"
    )
    nuevo_vuelo = _vuelo(db, AHORA + timedelta(minutes=30))
    _reubicar(db, compra, nuevo_vuelo)

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_abre_en is None
    assert viaje.acciones.checkin_cierra_en == nuevo_vuelo.salida - timedelta(hours=1)


def test_hu38_con_un_tiquete_cancelado_cuenta_solo_el_que_sigue_comprado(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-38: en una compra con un tiquete cancelado y otro comprado, el cierre es el del comprado
    sin check-in; si ese ya hizo el check-in, no queda nada que informar."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre_parcial")
    vuelo = _vuelo(db, AHORA + timedelta(minutes=30))
    compra = crear_compra(
        db, cliente.id, vuelo, estado="activa", pagada_en=AHORA, cantidad=2, codigo="PA38RC"
    )
    cancelado, comprado = tiquetes_de(db, compra)
    cancelado.estado = "cancelado"
    db.flush()

    viaje = service.viaje_de(db, compra, ahora=AHORA)
    assert viaje.acciones.checkin is False
    assert viaje.acciones.checkin_cierra_en == vuelo.salida - timedelta(hours=1)

    crear_checkin(db, comprado.id)

    viaje_hecho = service.viaje_de(db, compra, ahora=AHORA)
    assert viaje_hecho.acciones.checkin_cierra_en is None


def test_hu38_rnf23_el_cierre_sigue_la_regla_configurable(
    db: Session,
    crear_usuario: Callable[..., Any],
    cambiar_reglas: Callable[..., ReglasCambiadas],
) -> None:
    """HU-38 · RNF-23: el cierre sale de la regla configurable, no de un valor fijo."""
    cambiar_reglas(cierre_checkin_horas=2)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="historico_cierre_regla")
    vuelo = _vuelo(db, AHORA + timedelta(minutes=90))
    compra = crear_compra(db, cliente.id, vuelo, estado="activa", pagada_en=AHORA, codigo="RE23CI")

    viaje = service.viaje_de(db, compra, ahora=AHORA)

    assert viaje.acciones.checkin_cierra_en == vuelo.salida - timedelta(hours=2)
