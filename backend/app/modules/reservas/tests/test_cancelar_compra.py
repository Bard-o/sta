"""Cancelar una compra completa o por viajero (HU-34, RF-43, RF-48, SUP-14, SUP-16, RF-35).

Las compras salen por el flujo real (`comprar`) y los vuelos tienen hora fija en Bogotá (UTC-5),
así que los bordes del plazo se prueban al minuto.
"""

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.checkin.tests.fabricas import crear_checkin
from app.modules.monedero import service as monedero_service
from app.modules.monedero.models import Movimiento
from app.modules.monedero.tests.fabricas import crear_movimiento
from app.modules.reservas import service
from app.modules.reservas.models import Tiquete, Tramo, Transaccion, Viajero
from app.modules.reservas.tests.apoyo import cliente_verificado, comprar, entrada, viajero
from app.modules.vuelos import service as vuelos_service
from app.modules.vuelos.models import Vuelo
from app.modules.vuelos.tests.fabricas import crear_promocion_bd, crear_vuelo

BOGOTA = ZoneInfo("America/Bogota")
P = 280_000
SALIDA_NACIONAL = datetime(2026, 12, 10, 12, 0, tzinfo=BOGOTA)
SALIDA_INTERNACIONAL = datetime(2026, 12, 10, 20, 0, tzinfo=BOGOTA)
COMPRA = SALIDA_NACIONAL - timedelta(days=2)
LETRAS = "ABCDEFGHIJ"  # los nombres no admiten dígitos


def _v(n: int, *, menor: bool = False) -> dict[str, Any]:
    """Viajero `n` con documento propio; adulto salvo que sea `menor`."""
    return viajero(
        f"30000000{n:02d}",
        nombres=f"Viajero{LETRAS[n]}",
        email=f"viajero{n}@example.com",
        fecha_nacimiento=date(2015, 1, 1) if menor else date(1990, 1, 1),
    )


def _internacional(db: Session) -> Vuelo:
    return crear_vuelo(
        db,
        origen="PEI",
        destino="MAD",
        tipo="internacional",
        salida=SALIDA_INTERNACIONAL,
        duracion_minutos=600,
        precio_economica=2_450_000,
    )


def _trayecto(db: Session) -> tuple[Vuelo, Vuelo]:
    """Ida PEI-BOG y regreso BOG-PEI que sale 3 días después."""
    ida = crear_vuelo(db, salida=SALIDA_NACIONAL)
    regreso = crear_vuelo(
        db, origen="BOG", destino="PEI", salida=SALIDA_NACIONAL + timedelta(days=3)
    )
    return ida, regreso


def _tiquete(db: Session, compra: Transaccion, vuelo: Vuelo, n: int = 1) -> Tiquete:
    """Tiquete del viajero `n` de la compra en ese vuelo."""
    return db.scalars(
        select(Tiquete)
        .join(Tramo, Tiquete.tramo_id == Tramo.id)
        .join(Viajero, Tiquete.viajero_id == Viajero.id)
        .where(
            Tramo.transaccion_id == compra.id,
            Tiquete.vuelo_id == vuelo.id,
            Viajero.numero_documento == f"30000000{n:02d}",
        )
    ).one()


def _reembolsos(db: Session, cliente_id: int) -> list[Movimiento]:
    return list(
        db.scalars(
            select(Movimiento)
            .where(Movimiento.cliente_id == cliente_id, Movimiento.tipo == "reembolso")
            .order_by(Movimiento.id)
        )
    )


def _cliente(db: Session, crear_usuario: Callable[..., Any], nombre: str) -> Any:
    return cliente_verificado(db, crear_usuario, nombre_usuario=nombre)


def test_hu34_rf43_nacional_se_cancela_a_las_10_59_y_no_a_las_11_05(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · RF-43: en un vuelo nacional que sale a las 12:00 se cancela hasta las 11:00.

    A las 10:59 se cancela; a las 11:00:00 y a las 11:05 responde `fuera_de_plazo` con la hora
    de cierre en hora local.
    """
    cliente = _cliente(db, crear_usuario, "plazo_nacional")
    vuelo = crear_vuelo(db, salida=SALIDA_NACIONAL)
    primera = comprar(db, cliente.id, [vuelo], [_v(1)], ahora=COMPRA)
    segunda = comprar(db, cliente.id, [vuelo], [_v(2)], ahora=COMPRA)
    a_tiempo = datetime(2026, 12, 10, 10, 59, tzinfo=BOGOTA)

    service.cancelar_compra(
        db, cliente.id, primera.id, [_tiquete(db, primera, vuelo, 1).id], ahora=a_tiempo
    )

    esperado = (
        f"La cancelación de {vuelo.codigo} cerró el 10/12/2026 a las 11:00: se cancela hasta "
        "1 hora antes de la salida (3 horas si es internacional)."
    )
    ids = [_tiquete(db, segunda, vuelo, 2).id]
    for tarde in (
        datetime(2026, 12, 10, 11, 5, tzinfo=BOGOTA),
        datetime(2026, 12, 10, 11, 0, tzinfo=BOGOTA),
    ):
        with pytest.raises(service.FueraDePlazo) as error:
            service.cancelar_compra(db, cliente.id, segunda.id, ids, ahora=tarde)
        assert error.value.mensaje == esperado
    assert _tiquete(db, segunda, vuelo, 2).estado == "comprado"


def test_hu34_rf43_internacional_se_cancela_hasta_las_17_00(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · RF-43: en un vuelo internacional que sale a las 20:00 se cancela hasta las 17:00:

    a las 16:59 se cancela y a las 17:00 responde `fuera_de_plazo`.
    """
    cliente = _cliente(db, crear_usuario, "plazo_internacional")
    vuelo = _internacional(db)
    primera = comprar(db, cliente.id, [vuelo], [_v(1)], ahora=COMPRA)
    segunda = comprar(db, cliente.id, [vuelo], [_v(2)], ahora=COMPRA)

    service.cancelar_compra(
        db,
        cliente.id,
        primera.id,
        [_tiquete(db, primera, vuelo, 1).id],
        ahora=datetime(2026, 12, 10, 16, 59, tzinfo=BOGOTA),
    )
    with pytest.raises(service.FueraDePlazo) as error:
        service.cancelar_compra(
            db,
            cliente.id,
            segunda.id,
            [_tiquete(db, segunda, vuelo, 2).id],
            ahora=datetime(2026, 12, 10, 17, 0, tzinfo=BOGOTA),
        )

    assert "cerró el 10/12/2026 a las 17:00" in error.value.mensaje


def test_hu34_sup14_cancelar_la_ida_cancela_y_reembolsa_el_regreso(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · SUP-14: cancelar solo la ida cancela y reembolsa también el regreso del viajero,

    con un solo movimiento `reembolso` con el código de la compra.
    """
    cliente = _cliente(db, crear_usuario, "arrastra_regreso")
    ida, regreso = _trayecto(db)
    compra = comprar(
        db,
        cliente.id,
        [ida, regreso],
        [viajero("3000000001", clases=("economica", "economica"))],
        ahora=COMPRA,
    )
    id_ida, id_regreso = _tiquete(db, compra, ida).id, _tiquete(db, compra, regreso).id
    antes = monedero_service.saldo_de(db, cliente.id)
    momento = COMPRA + timedelta(hours=1)

    resultado = service.cancelar_compra(db, cliente.id, compra.id, [id_ida], ahora=momento)

    assert resultado.tiquetes_cancelados == sorted([id_ida, id_regreso])
    assert resultado.reembolsado == 2 * P
    for tiquete in (_tiquete(db, compra, ida), _tiquete(db, compra, regreso)):
        assert tiquete.estado == "cancelado"
        assert tiquete.valor_reembolsado == P
        assert tiquete.cancelado_en == momento
    reembolsos = _reembolsos(db, cliente.id)
    assert [(m.valor, m.referencia) for m in reembolsos] == [(2 * P, compra.codigo)]
    assert monedero_service.saldo_de(db, cliente.id) == antes + 2 * P
    assert compra.estado == "cancelada"
    assert compra.cancelada_en == momento


def test_hu34_sup14_cancelar_solo_el_regreso_deja_la_ida_activa(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · SUP-14: cancelar el regreso no toca la ida: la compra sigue `activa`."""
    cliente = _cliente(db, crear_usuario, "solo_regreso")
    ida, regreso = _trayecto(db)
    compra = comprar(
        db,
        cliente.id,
        [ida, regreso],
        [viajero("3000000001", clases=("economica", "economica"))],
        ahora=COMPRA,
    )

    resultado = service.cancelar_compra(
        db, cliente.id, compra.id, [_tiquete(db, compra, regreso).id], ahora=COMPRA
    )

    assert resultado.reembolsado == P
    assert _tiquete(db, compra, ida).estado == "comprado"
    assert compra.estado == "activa"
    assert compra.cancelada_en is None


def test_hu34_sup14_compras_separadas_son_independientes(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · SUP-14: si la ida y el regreso del mismo viajero se compraron por separado,

    cancelar la ida no toca la otra compra.
    """
    cliente = _cliente(db, crear_usuario, "compras_separadas")
    ida, regreso = _trayecto(db)
    compra_ida = comprar(db, cliente.id, [ida], [_v(1)], ahora=COMPRA)
    compra_regreso = comprar(db, cliente.id, [regreso], [_v(1)], ahora=COMPRA)

    resultado = service.cancelar_compra(
        db, cliente.id, compra_ida.id, [_tiquete(db, compra_ida, ida).id], ahora=COMPRA
    )

    assert resultado.reembolsado == P
    assert _tiquete(db, compra_regreso, regreso).estado == "comprado"
    assert compra_regreso.estado == "activa"


def test_hu34_sup16_cancelar_un_viajero_deja_la_compra_activa(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · SUP-16: cancelar uno de tres viajeros deja la compra `activa`; al cancelar los

    otros dos queda `cancelada`.
    """
    cliente = _cliente(db, crear_usuario, "tres_viajeros")
    vuelo = crear_vuelo(db, salida=SALIDA_NACIONAL)
    compra = comprar(db, cliente.id, [vuelo], [_v(1), _v(2), _v(3)], ahora=COMPRA)

    service.cancelar_compra(
        db, cliente.id, compra.id, [_tiquete(db, compra, vuelo, 1).id], ahora=COMPRA
    )

    assert compra.estado == "activa"
    assert [_tiquete(db, compra, vuelo, n).estado for n in (2, 3)] == ["comprado", "comprado"]
    restantes = [_tiquete(db, compra, vuelo, n).id for n in (2, 3)]
    service.cancelar_compra(db, cliente.id, compra.id, restantes, ahora=COMPRA)
    assert compra.estado == "cancelada"
    assert compra.cancelada_en == COMPRA


def test_hu34_tiquete_con_checkin_es_rechazado(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · RF-43: un tiquete con check-in no se cancela, ni siquiera arrastrado por la ida."""
    cliente = _cliente(db, crear_usuario, "con_checkin")
    ida, regreso = _trayecto(db)
    compra = comprar(
        db,
        cliente.id,
        [ida, regreso],
        [viajero("3000000001", clases=("economica", "economica"))],
        ahora=COMPRA,
    )
    saldo = monedero_service.saldo_de(db, cliente.id)
    tiquete_ida, tiquete_regreso = _tiquete(db, compra, ida), _tiquete(db, compra, regreso)
    crear_checkin(db, tiquete_regreso.id)

    with pytest.raises(service.TiqueteConCheckin) as error:
        service.cancelar_compra(db, cliente.id, compra.id, [tiquete_ida.id], ahora=COMPRA)
    assert error.value.codigo == "tiquete_con_checkin"
    with pytest.raises(service.TiqueteConCheckin):
        service.cancelar_compra(db, cliente.id, compra.id, [tiquete_regreso.id], ahora=COMPRA)

    assert monedero_service.saldo_de(db, cliente.id) == saldo
    assert _reembolsos(db, cliente.id) == []
    assert tiquete_ida.estado == tiquete_regreso.estado == "comprado"


def test_hu34_rf35_cancelar_al_ultimo_adulto_exige_cancelar_a_los_menores(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · RF-35: no puede quedar un menor sin un adulto en el vuelo: se cancela al menor

    con el último adulto, o se deja a otro adulto. Cancelar solo al menor es válido.
    """
    cliente = _cliente(db, crear_usuario, "menores")
    vuelo = crear_vuelo(db, salida=SALIDA_NACIONAL)
    uno = comprar(db, cliente.id, [vuelo], [_v(1), _v(2, menor=True)], ahora=COMPRA)
    adulto, menor = _tiquete(db, uno, vuelo, 1), _tiquete(db, uno, vuelo, 2)

    with pytest.raises(service.MenorSinAdulto) as error:
        service.cancelar_compra(db, cliente.id, uno.id, [adulto.id], ahora=COMPRA)
    assert error.value.campos == {
        "tiquete_ids": "Cancela también a los menores o deja a un adulto en el vuelo."
    }
    assert adulto.estado == "comprado"

    service.cancelar_compra(db, cliente.id, uno.id, [menor.id], ahora=COMPRA)
    assert menor.estado == "cancelado"
    service.cancelar_compra(db, cliente.id, uno.id, [adulto.id], ahora=COMPRA)
    assert uno.estado == "cancelada"

    dos = comprar(db, cliente.id, [vuelo], [_v(3), _v(4), _v(5, menor=True)], ahora=COMPRA)
    service.cancelar_compra(db, cliente.id, dos.id, [_tiquete(db, dos, vuelo, 3).id], ahora=COMPRA)
    assert dos.estado == "activa"

    tres = comprar(db, cliente.id, [vuelo], [_v(6), _v(7, menor=True)], ahora=COMPRA)
    resultado = service.cancelar_compra(
        db, cliente.id, tres.id, [_tiquete(db, tres, vuelo, n).id for n in (6, 7)], ahora=COMPRA
    )
    assert len(resultado.tiquetes_cancelados) == 2


def test_hu34_rf48_reembolsa_el_valor_exacto_pagado_y_libera_las_sillas(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · RF-48 · RF-24: con una promoción del 40 % se reembolsa lo que se pagó (600.000),

    el saldo vuelve al de antes de la compra y la silla y el documento quedan libres.
    """
    cliente = _cliente(db, crear_usuario, "reembolso_promocion")
    otro = _cliente(db, crear_usuario, "reembolso_promocion_otro")
    vuelo = crear_vuelo(db, salida=SALIDA_NACIONAL, precio_economica=1_000_000)
    crear_promocion_bd(
        db, vuelo, porcentaje=40, inicio=COMPRA - timedelta(days=1), fin=COMPRA + timedelta(days=1)
    )
    compra = comprar(db, cliente.id, [vuelo], [_v(1)], ahora=COMPRA, saldo=2_000_000)
    assert monedero_service.saldo_de(db, cliente.id) == 2_000_000 - 600_000

    resultado = service.cancelar_compra(
        db, cliente.id, compra.id, [_tiquete(db, compra, vuelo).id], ahora=COMPRA
    )

    assert resultado.reembolsado == 600_000
    assert [m.valor for m in _reembolsos(db, cliente.id)] == [600_000]
    assert monedero_service.saldo_de(db, cliente.id) == 2_000_000
    assert service.ocupacion_de_vuelos(db, [vuelo.id])[vuelo.id].vendidas_economica == 0
    detalle = vuelos_service.obtener_vuelo_detalle(db, vuelo.id, ahora=COMPRA)
    assert detalle.economica.disponibles == vuelo.capacidad_economica
    otra = comprar(db, otro.id, [vuelo], [_v(1)], ahora=COMPRA)
    assert otra.estado == "activa"


def test_hu34_validaciones_en_el_orden_del_contrato(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34: 404, compra pagada (409), tiquetes vigentes de esta compra (422), check-in (409),

    plazo (409) y menores (422): se responde el primer error en ese orden.
    """
    cliente = _cliente(db, crear_usuario, "orden_validaciones")
    ajeno = _cliente(db, crear_usuario, "orden_validaciones_ajeno")
    vuelo = crear_vuelo(db, salida=SALIDA_NACIONAL)
    tarde = datetime(2026, 12, 10, 11, 30, tzinfo=BOGOTA)
    elegir = "Elige tiquetes vigentes de esta compra."

    # (a) una compra pendiente no es cancelable.
    pendiente = service.crear_compra(db, cliente.id, entrada([vuelo], [_v(9)]), ahora=COMPRA)
    with pytest.raises(service.EstadoInvalido) as error:
        service.cancelar_compra(db, cliente.id, pendiente.id, [1], ahora=COMPRA)
    assert error.value.mensaje == "Solo se cancela una compra pagada."

    # (b) un tiquete de otra compra del mismo cliente.
    uno = comprar(db, cliente.id, [vuelo], [_v(1)], ahora=COMPRA)
    dos = comprar(db, cliente.id, [vuelo], [_v(2)], ahora=COMPRA)
    with pytest.raises(service.DatosInvalidos) as error:
        service.cancelar_compra(
            db, cliente.id, uno.id, [_tiquete(db, dos, vuelo, 2).id], ahora=COMPRA
        )
    assert error.value.campos == {"tiquete_ids": elegir}

    # (c) un tiquete pendiente de decisión (fuerza mayor) se decide con HU-33, no se cancela.
    en_decision = _tiquete(db, dos, vuelo, 2)
    en_decision.estado = "pendiente_decision"
    en_decision.decidir_hasta = COMPRA + timedelta(hours=48)
    db.flush()
    with pytest.raises(service.DatosInvalidos) as error:
        service.cancelar_compra(db, cliente.id, dos.id, [en_decision.id], ahora=COMPRA)
    assert error.value.campos == {"tiquete_ids": elegir}

    # (d) un tiquete ya cancelado.
    service.cancelar_compra(db, cliente.id, uno.id, [_tiquete(db, uno, vuelo, 1).id], ahora=COMPRA)
    with pytest.raises(service.DatosInvalidos) as error:
        service.cancelar_compra(
            db, cliente.id, uno.id, [_tiquete(db, uno, vuelo, 1).id], ahora=COMPRA
        )
    assert error.value.campos == {"tiquete_ids": elegir}

    # (e) el check-in se valida antes que el plazo.
    tres = comprar(db, cliente.id, [vuelo], [_v(3)], ahora=COMPRA)
    crear_checkin(db, _tiquete(db, tres, vuelo, 3).id)
    with pytest.raises(service.TiqueteConCheckin):
        service.cancelar_compra(
            db, cliente.id, tres.id, [_tiquete(db, tres, vuelo, 3).id], ahora=tarde
        )

    # (f) el plazo se valida antes que los menores.
    cuatro = comprar(db, cliente.id, [vuelo], [_v(4), _v(5, menor=True)], ahora=COMPRA)
    with pytest.raises(service.FueraDePlazo):
        service.cancelar_compra(
            db, cliente.id, cuatro.id, [_tiquete(db, cuatro, vuelo, 4).id], ahora=tarde
        )

    # (g) una compra de otro cliente no existe, antes que cualquier otra regla.
    with pytest.raises(service.CompraNoEncontrada):
        service.cancelar_compra(
            db, ajeno.id, cuatro.id, [_tiquete(db, cuatro, vuelo, 4).id], ahora=tarde
        )


def test_hu34_los_ids_repetidos_se_cancelan_una_vez(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34: un id repetido en la petición cancela el tiquete y reembolsa su valor una vez."""
    cliente = _cliente(db, crear_usuario, "ids_repetidos")
    vuelo = crear_vuelo(db, salida=SALIDA_NACIONAL)
    compra = comprar(db, cliente.id, [vuelo], [_v(1)], ahora=COMPRA)
    tiquete = _tiquete(db, compra, vuelo)

    resultado = service.cancelar_compra(
        db, cliente.id, compra.id, [tiquete.id, tiquete.id], ahora=COMPRA
    )

    assert resultado.tiquetes_cancelados == [tiquete.id]
    assert resultado.reembolsado == P
    assert [m.valor for m in _reembolsos(db, cliente.id)] == [P]


def test_hu34_hu27_pagar_a_otro_viajero_reactiva_la_compra_cancelada(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · HU-27: si en una reserva pagada en parte se cancelan los tiquetes ya pagados, la

    compra queda `cancelada`; al pagar al otro viajero vuelve a `activa` y sin `cancelada_en`,
    y conserva lo reembolsado.
    """
    cliente = _cliente(db, crear_usuario, "reactiva_compra")
    vuelo = crear_vuelo(db, salida=SALIDA_NACIONAL)
    crear_movimiento(db, cliente.id, valor=5_000_000, saldo_resultante=5_000_000)
    reserva = service.crear_reserva(db, cliente.id, entrada([vuelo], [_v(1), _v(2)]), ahora=COMPRA)
    por_documento = {v.numero_documento: v.id for v in service.viaje_de(db, reserva).viajeros}
    _, compra = service.pagar_reserva(
        db, cliente.id, reserva.id, [por_documento["3000000001"]], ahora=COMPRA
    )
    momento = COMPRA + timedelta(hours=1)
    service.cancelar_compra(
        db, cliente.id, compra.id, [_tiquete(db, compra, vuelo, 1).id], ahora=momento
    )
    assert (compra.estado, compra.cancelada_en) == ("cancelada", momento)

    _, misma = service.pagar_reserva(
        db, cliente.id, reserva.id, [por_documento["3000000002"]], ahora=momento
    )

    assert misma.id == compra.id
    assert (compra.estado, compra.cancelada_en) == ("activa", None)
    assert reserva.estado == "pagada"
    assert [_tiquete(db, compra, vuelo, n).estado for n in (1, 2)] == ["cancelado", "comprado"]
    viaje = service.viaje_de(db, compra)
    assert viaje.estado == "activa"
    assert viaje.cancelada_en is None
    assert viaje.total_reembolsado == P
    assert viaje.total == 2 * P
    assert monedero_service.saldo_de(db, cliente.id) == 5_000_000 - P
