"""Decisión tras una fuerza mayor: reembolso o reubicación (HU-33, RF-20, RF-21, RF-24, RF-41,
RF-42 y RF-48).

Cada prueba arma la compra y deja los tiquetes afectados en `pendiente_decision` como lo haría
la cancelación de un vuelo; la API y el service usan `ahora=AHORA` para no depender del reloj.
"""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import CorreoEnCola
from app.core.errors import DatosInvalidos
from app.modules.monedero import service as monedero_service
from app.modules.monedero.models import Movimiento
from app.modules.reservas import service
from app.modules.reservas.models import Tiquete, Tramo, Viajero
from app.modules.reservas.schemas import DecisionTiqueteEntrada
from app.modules.reservas.tests.apoyo import AHORA, SALIDA, cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import (
    crear_compra,
    crear_compra_con_promocion,
    crear_trayecto_completo,
)
from app.modules.vuelos import service as vuelos_service
from app.modules.vuelos.tests.fabricas import crear_vuelo

PLAZO = timedelta(hours=48)


def _cancelar(vuelo: Any, *, motivo: str = "huelga") -> None:
    """Deja los datos que la fuerza mayor guarda en el vuelo (HU-32)."""
    vuelo.estado = "cancelado"
    vuelo.motivo_cancelacion = motivo
    vuelo.detalle_cancelacion = "Paro de controladores aéreos."
    vuelo.cancelado_en = AHORA


def _pendiente(db: Session, compra: Any, *, vuelo: Any | None = None) -> None:
    """Deja en `pendiente_decision` los tiquetes de la compra (o los de un vuelo)."""
    for tiquete in tiquetes_de(db, compra):
        if vuelo is None or tiquete.vuelo_id == vuelo.id:
            tiquete.estado = "pendiente_decision"
            tiquete.decidir_hasta = AHORA + PLAZO
    db.flush()


def _pagada(db: Session, compra: Any) -> None:
    compra.pagada_en = AHORA
    compra.estado = "activa"
    db.flush()


def _correos(db: Session) -> list[CorreoEnCola]:
    return list(db.scalars(select(CorreoEnCola).order_by(CorreoEnCola.id)))


def _movimientos(db: Session, cliente_id: int) -> list[Movimiento]:
    return list(
        db.scalars(
            select(Movimiento).where(Movimiento.cliente_id == cliente_id).order_by(Movimiento.id)
        )
    )


def _precio(db: Session, tiquete: Tiquete) -> int:
    return db.get_one(Tramo, tiquete.tramo_id).precio


def _decision(tiquete: Tiquete, **cambios: Any) -> DecisionTiqueteEntrada:
    datos: dict[str, Any] = {"tiquete_id": tiquete.id, "opcion": "reembolso"}
    datos.update(cambios)
    return DecisionTiqueteEntrada(**datos)


def test_hu33_get_muestra_fuerza_mayor_regreso_y_alternativas(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-20 · RF-21: el cliente ve el vuelo cancelado, el motivo, el plazo, su regreso
    y las alternativas compatibles, sin modificar estados ni dinero."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_decision_get")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida, motivo="desastre_natural")
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=3))
    alternativa = crear_vuelo(db, salida=SALIDA + timedelta(days=1))
    tarde = crear_vuelo(db, salida=SALIDA + timedelta(days=5))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")
    _pagada(db, compra)
    _pendiente(db, compra, vuelo=ida)
    tiquete_ida = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == ida.id)
    tiquete_regreso = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == regreso.id)

    decision = service.obtener_decision(db, cliente.id, compra.id, ahora=AHORA)

    assert decision.compra_id == compra.id
    assert decision.codigo == (compra.codigo or "")
    (pendiente,) = decision.tiquetes
    assert pendiente.tiquete_id == tiquete_ida.id
    assert pendiente.vuelo.id == ida.id
    assert pendiente.fuerza_mayor.motivo == "desastre_natural"
    assert pendiente.fuerza_mayor.detalle == "Paro de controladores aéreos."
    assert pendiente.fuerza_mayor.cancelado_en == AHORA
    assert pendiente.decidir_hasta == AHORA + PLAZO
    assert pendiente.valor_pagado == _precio(db, tiquete_ida)
    assert pendiente.silla
    assert pendiente.regreso is not None
    assert pendiente.regreso.tiquete_id == tiquete_regreso.id
    assert pendiente.regreso.vuelo.id == regreso.id
    assert [a.vuelo.id for a in pendiente.alternativas] == [alternativa.id, tarde.id]
    assert [a.compatible_con_regreso for a in pendiente.alternativas] == [True, False]
    assert tiquete_ida.estado == "pendiente_decision"
    assert monedero_service.saldo_de(db, cliente.id) == 0


def test_hu33_get_devuelve_vacio_sin_pendientes_dentro_del_plazo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · SUP-04: el GET no muestra lo que ya se decidió ni lo que venció."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_decision_vacia")
    vuelo = crear_vuelo(db, salida=SALIDA)
    _cancelar(vuelo)
    compra = crear_compra(db, cliente.id, vuelo, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]
    tiquete.estado = "reembolsado"
    tiquete.cancelado_en = AHORA
    db.flush()

    assert service.obtener_decision(db, cliente.id, compra.id, ahora=AHORA).tiquetes == []


def test_hu33_reembolso_acredita_el_precio_congelado(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-24 · RF-48: el reembolso usa el precio congelado del tramo (con promoción) y
    deja la compra reembolsada, con un único movimiento y un correo por viajero."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_reembolso")
    vuelo = crear_vuelo(db, salida=SALIDA)
    _cancelar(vuelo)
    compra = crear_compra_con_promocion(db, cliente.id, vuelo, porcentaje=20)
    _pagada(db, compra)
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]
    precio = _precio(db, tiquete)

    resultado = service.decidir(db, cliente.id, compra.id, [_decision(tiquete)], ahora=AHORA)

    assert resultado.reembolsado == precio
    assert resultado.compra.estado == "reembolsada"
    assert tiquete.estado == "reembolsado"
    assert tiquete.cancelado_en == AHORA
    assert tiquete.valor_reembolsado == precio
    assert monedero_service.saldo_de(db, cliente.id) == precio
    assert [(m.tipo, m.valor) for m in _movimientos(db, cliente.id)] == [("reembolso", precio)]
    (correo,) = _correos(db)
    viajero = db.get_one(Viajero, tiquete.viajero_id)
    assert correo.destinatario == viajero.email
    assert f"{precio:,}".replace(",", ".") in correo.texto


def test_hu33_reembolso_de_la_ida_conserva_el_regreso(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · SUP-14: con `conservar_regreso`, se reembolsa solo la ida y el regreso sigue
    comprado."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_conserva")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=3))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")
    _pagada(db, compra)
    _pendiente(db, compra, vuelo=ida)
    tiquete_ida = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == ida.id)
    tiquete_regreso = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == regreso.id)

    resultado = service.decidir(
        db,
        cliente.id,
        compra.id,
        [_decision(tiquete_ida, conservar_regreso=True)],
        ahora=AHORA,
    )

    assert resultado.reembolsado == _precio(db, tiquete_ida)
    assert tiquete_ida.estado == "reembolsado"
    assert tiquete_regreso.estado == "comprado"
    assert monedero_service.saldo_de(db, cliente.id) == _precio(db, tiquete_ida)
    assert compra.estado == "activa"


def test_hu33_reembolso_de_la_ida_sin_regreso_reembolsa_los_dos(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · SUP-14 · RF-48: al no conservar el regreso, sus dos tiquetes se reembolsan en un
    solo movimiento y la compra queda reembolsada."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_sin_regreso")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=3))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")
    _pagada(db, compra)
    _pendiente(db, compra, vuelo=ida)
    tiquete_ida = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == ida.id)
    tiquete_regreso = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == regreso.id)
    total = _precio(db, tiquete_ida) + _precio(db, tiquete_regreso)

    resultado = service.decidir(
        db,
        cliente.id,
        compra.id,
        [_decision(tiquete_ida, conservar_regreso=False)],
        ahora=AHORA,
    )

    assert resultado.reembolsado == total
    assert tiquete_ida.estado == "reembolsado"
    assert tiquete_regreso.estado == "reembolsado"
    assert monedero_service.saldo_de(db, cliente.id) == total
    assert [(m.tipo, m.valor) for m in _movimientos(db, cliente.id)] == [("reembolso", total)]
    assert compra.estado == "reembolsada"


def test_hu33_reubicacion_crea_tramo_y_tiquetes_con_el_mismo_precio(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-21 · RF-41: la reubicación conserva la compra, congela el mismo precio, asigna
    sillas juntas y deja los originales en `reubicado` sin mover dinero."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_reubicacion")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    alternativa = crear_vuelo(db, salida=SALIDA + timedelta(days=1))
    compra = crear_compra(db, cliente.id, ida, cantidad=2, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    originales = tiquetes_de(db, compra)
    precio = _precio(db, originales[0])

    resultado = service.decidir(
        db,
        cliente.id,
        compra.id,
        [
            _decision(original, opcion="reubicacion", vuelo_id=alternativa.id)
            for original in originales
        ],
        ahora=AHORA,
    )

    assert resultado.reembolsado == 0
    assert resultado.compra.estado == "reubicada"
    assert all(t.estado == "reubicado" and t.cancelado_en == AHORA for t in originales)
    nuevos = [t for t in tiquetes_de(db, compra) if t.tiquete_original_id is not None]
    assert len(nuevos) == 2
    assert {t.vuelo_id for t in nuevos} == {alternativa.id}
    assert {t.estado for t in nuevos} == {"comprado"}
    assert {t.tramo_id for t in nuevos} == {nuevos[0].tramo_id}
    assert _precio(db, nuevos[0]) == precio == _precio(db, nuevos[1])
    assert len({t.numero_silla for t in nuevos}) == 2
    assert all(26 <= t.numero_silla <= 150 for t in nuevos)
    assert monedero_service.saldo_de(db, cliente.id) == 0
    assert _movimientos(db, cliente.id) == []
    assert len(_correos(db)) == 2
    assert all(alternativa.codigo in correo.texto for correo in _correos(db))
    viaje = service.viaje_de(db, compra, ahora=AHORA)
    assert viaje.tramos[-1].vuelo.id == alternativa.id
    assert viaje.tramos[-1].reemplaza_tramo == 0


def test_hu33_reubicacion_sin_conservar_el_regreso_reembolsa_solo_el_regreso(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-21 · SUP-14: la ida se reubica, el regreso se reembolsa y la compra queda
    reubicada."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_reubica_regreso")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=3))
    alternativa = crear_vuelo(db, salida=SALIDA + timedelta(days=1))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")
    _pagada(db, compra)
    _pendiente(db, compra, vuelo=ida)
    tiquete_ida = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == ida.id)
    tiquete_regreso = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == regreso.id)

    resultado = service.decidir(
        db,
        cliente.id,
        compra.id,
        [
            _decision(
                tiquete_ida,
                opcion="reubicacion",
                vuelo_id=alternativa.id,
                conservar_regreso=False,
            )
        ],
        ahora=AHORA,
    )

    assert resultado.reembolsado == _precio(db, tiquete_regreso)
    assert tiquete_ida.estado == "reubicado"
    assert tiquete_regreso.estado == "reembolsado"
    assert monedero_service.saldo_de(db, cliente.id) == _precio(db, tiquete_regreso)
    assert compra.estado == "reubicada"
    assert len([t for t in tiquetes_de(db, compra) if t.tiquete_original_id is not None]) == 1


def test_hu33_alternativas_de_filtra_ordena_y_limita(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-21 · SUP-03: misma ruta, salida posterior, programado, a la venta y con cupo;
    ordenadas por salida y máximo tres."""
    cancelado = crear_vuelo(db, salida=SALIDA)
    _cancelar(cancelado)
    antes = crear_vuelo(db, salida=SALIDA - timedelta(days=1))
    otra_ruta = crear_vuelo(db, destino="MDE", salida=SALIDA + timedelta(hours=1))
    cancelada = crear_vuelo(db, salida=SALIDA + timedelta(hours=2), estado="cancelado")
    llena = crear_vuelo(
        db,
        salida=SALIDA + timedelta(hours=3),
        capacidad_primera=1,
        capacidad_economica=1,
    )
    otra_persona = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_llena")
    crear_compra(db, otra_persona.id, llena, pagada_en=AHORA, estado="activa")
    validas = [
        crear_vuelo(db, salida=SALIDA + timedelta(days=1)),
        crear_vuelo(db, salida=SALIDA + timedelta(days=2)),
        crear_vuelo(db, salida=SALIDA + timedelta(days=3)),
        crear_vuelo(db, salida=SALIDA + timedelta(days=4)),
    ]

    alternativas = vuelos_service.alternativas_de(db, cancelado.id, "economica", ahora=AHORA)

    assert [detalle.vuelo.id for detalle in alternativas] == [vuelo.id for vuelo in validas[:3]]
    assert all(
        detalle.vuelo.id not in {antes.id, otra_ruta.id, cancelada.id, llena.id}
        for detalle in alternativas
    )
    assert all(detalle.economica.disponibles == 125 for detalle in alternativas)

    # Con `ahora` cerca de una alternativa, la que ya cerró su venta deja de ofrecerse.
    cerca = vuelos_service.alternativas_de(
        db,
        cancelado.id,
        "economica",
        maximo=10,
        ahora=SALIDA + timedelta(days=2),
    )
    assert [detalle.vuelo.id for detalle in cerca] == [validas[2].id, validas[3].id]


def test_hu33_alternativa_que_llega_despues_del_regreso_se_rechaza(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · SUP-14: una alternativa posterior a la salida del regreso no sirve si se
    conserva el regreso."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_tarde")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=2))
    tarde = crear_vuelo(db, salida=SALIDA + timedelta(days=4))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")
    _pagada(db, compra)
    _pendiente(db, compra, vuelo=ida)
    tiquete = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == ida.id)

    with pytest.raises(service.AlternativaInvalida) as error:
        service.decidir(
            db,
            cliente.id,
            compra.id,
            [
                _decision(
                    tiquete,
                    opcion="reubicacion",
                    vuelo_id=tarde.id,
                    conservar_regreso=True,
                )
            ],
            ahora=AHORA,
        )

    assert error.value.codigo == "alternativa_invalida"
    assert error.value.campos == {
        "decisiones.0.vuelo_id": "Este vuelo llega después de la salida de tu regreso."
    }
    assert tiquete.estado == "pendiente_decision"


def test_hu33_la_reubicacion_exige_el_vuelo(db: Session, crear_usuario: Callable[..., Any]) -> None:
    """HU-33 · IU-07: sin vuelo alternativo, la reubicación responde el campo `vuelo_id`."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_campo_vuelo")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    compra = crear_compra(db, cliente.id, ida, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]

    with pytest.raises(DatosInvalidos) as error:
        service.decidir(
            db,
            cliente.id,
            compra.id,
            [_decision(tiquete, opcion="reubicacion", vuelo_id=None)],
            ahora=AHORA,
        )

    assert error.value.campos == {"decisiones.0.vuelo_id": "Elige el vuelo de la reubicación."}


def test_hu33_la_ida_con_regreso_exige_conservar_el_regreso(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · IU-07: en una ida con regreso hay que decir si se conserva."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_campo_regreso")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=3))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")
    _pagada(db, compra)
    _pendiente(db, compra, vuelo=ida)
    tiquete = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == ida.id)

    with pytest.raises(DatosInvalidos) as error:
        service.decidir(
            db,
            cliente.id,
            compra.id,
            [_decision(tiquete, opcion="reembolso", conservar_regreso=None)],
            ahora=AHORA,
        )

    assert error.value.campos == {
        "decisiones.0.conservar_regreso": "Indica si conservas el regreso."
    }


def test_hu33_alternativa_invalida_y_tiquete_ajeno(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · SUP-03 · IU-07: un vuelo que no es alternativa o un tiquete de otra compra no
    aplican."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_invalida")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    antes = crear_vuelo(db, salida=SALIDA - timedelta(hours=1))
    compra = crear_compra(db, cliente.id, ida, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]

    with pytest.raises(service.AlternativaInvalida) as error:
        service.decidir(
            db,
            cliente.id,
            compra.id,
            [_decision(tiquete, opcion="reubicacion", vuelo_id=antes.id)],
            ahora=AHORA,
        )
    assert error.value.campos == {
        "decisiones.0.vuelo_id": "Elige uno de los vuelos alternativos que te ofrecemos."
    }

    otra = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_otro_tiquete")
    otro_vuelo = crear_vuelo(db, destino="MDE", salida=SALIDA + timedelta(days=1))
    otra_compra = crear_compra(db, otra.id, otro_vuelo, pagada_en=AHORA, estado="activa")
    otro_tiquete = tiquetes_de(db, otra_compra)[0]
    with pytest.raises(DatosInvalidos) as error:
        service.decidir(db, cliente.id, compra.id, [_decision(otro_tiquete)], ahora=AHORA)
    assert error.value.campos == {
        "decisiones.0.tiquete_id": ("Elige un tiquete de esta compra afectado por la cancelación.")
    }


def test_hu33_no_se_puede_decidir_dos_veces_ni_despues_del_plazo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · SUP-04: una decisión tomada responde `decision_tomada`; si la tarea reembolsó
    al vencer, responde `plazo_vencido`."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_dos_veces")
    vuelo = crear_vuelo(db, salida=SALIDA)
    _cancelar(vuelo)
    compra = crear_compra(db, cliente.id, vuelo, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]

    service.decidir(db, cliente.id, compra.id, [_decision(tiquete)], ahora=AHORA)
    with pytest.raises(service.DecisionTomada) as error:
        service.decidir(db, cliente.id, compra.id, [_decision(tiquete)], ahora=AHORA)
    assert error.value.codigo == "decision_tomada"
    assert error.value.mensaje == "Ya decidiste sobre este tiquete."

    otra = crear_compra(db, cliente.id, vuelo, pagada_en=AHORA, estado="activa")
    tiquete_otra = tiquetes_de(db, otra)[0]
    tiquete_otra.estado = "pendiente_decision"
    tiquete_otra.decidir_hasta = AHORA
    db.flush()
    assert service.reembolsar_sin_decision(db, AHORA) == 1
    with pytest.raises(service.PlazoVencido) as error:
        service.decidir(db, cliente.id, otra.id, [_decision(tiquete_otra)], ahora=AHORA)
    assert error.value.codigo == "plazo_vencido"
    assert error.value.mensaje == (
        "Pasó el plazo de 48 horas para decidir: reembolsamos el tiquete a tu monedero."
    )


def test_hu33_menor_sin_adulto_no_se_reubica(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-35: un menor no puede quedar solo en el vuelo alternativo."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_menor")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    alternativa = crear_vuelo(db, salida=SALIDA + timedelta(days=1))
    compra = crear_compra(
        db,
        cliente.id,
        ida,
        pagada_en=AHORA,
        estado="activa",
        fecha_nacimiento=date.today() - timedelta(days=365 * 8),
    )
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]

    with pytest.raises(service.MenorSinAdulto) as error:
        service.decidir(
            db,
            cliente.id,
            compra.id,
            [_decision(tiquete, opcion="reubicacion", vuelo_id=alternativa.id)],
            ahora=AHORA,
        )

    assert error.value.codigo == "menor_sin_adulto"
    assert tiquete.estado == "pendiente_decision"
    assert monedero_service.saldo_de(db, cliente.id) == 0


def test_hu33_documento_duplicado_en_la_alternativa(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-32 · RF-42: el documento no puede quedar dos veces activo en el vuelo."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_duplicado")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    alternativa = crear_vuelo(db, salida=SALIDA + timedelta(days=1))
    compra = crear_compra(db, cliente.id, ida, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]
    otro = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_duplicado_otro")
    crear_compra(
        db,
        otro.id,
        alternativa,
        pagada_en=AHORA,
        estado="activa",
        tipo_documento=tiquete.tipo_documento,
        numero_documento=tiquete.numero_documento,
    )

    with pytest.raises(service.ViajeroDuplicado) as error:
        service.decidir(
            db,
            cliente.id,
            compra.id,
            [_decision(tiquete, opcion="reubicacion", vuelo_id=alternativa.id)],
            ahora=AHORA,
        )

    assert error.value.codigo == "viajero_duplicado"
    assert tiquete.estado == "pendiente_decision"


def test_hu33_sin_cupo_en_la_alternativa(db: Session, crear_usuario: Callable[..., Any]) -> None:
    """HU-33 · RF-41: si la clase se agotó, la reubicación responde `clase_agotada` y no cambia
    nada."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_sin_cupo")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    alternativa = crear_vuelo(
        db,
        salida=SALIDA + timedelta(days=1),
        capacidad_primera=1,
        capacidad_economica=1,
    )
    otro = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_sin_cupo_otro")
    crear_compra(db, otro.id, alternativa, pagada_en=AHORA, estado="activa")
    compra = crear_compra(db, cliente.id, ida, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]

    with pytest.raises(service.SillasInsuficientes) as error:
        service.decidir(
            db,
            cliente.id,
            compra.id,
            [_decision(tiquete, opcion="reubicacion", vuelo_id=alternativa.id)],
            ahora=AHORA,
        )

    assert error.value.codigo == "clase_agotada"
    assert tiquete.estado == "pendiente_decision"
    assert compra.estado == "activa"


def test_hu33_sin_alternativas_solo_queda_el_reembolso(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · SUP-03: sin vuelos posteriores con cupo, `alternativas` va vacío y el cliente
    puede reembolsar."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_sin_alternativas")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    compra = crear_compra(db, cliente.id, ida, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]

    decision = service.obtener_decision(db, cliente.id, compra.id, ahora=AHORA)
    assert decision.tiquetes[0].alternativas == []

    resultado = service.decidir(db, cliente.id, compra.id, [_decision(tiquete)], ahora=AHORA)
    assert resultado.reembolsado == _precio(db, tiquete)
    assert tiquete.estado == "reembolsado"


def test_hu33_reubicacion_conservando_el_regreso(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-21 · SUP-14: con `conservar_regreso`, la ida se reubica, el regreso sigue
    comprado y el correo lo dice."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_reubica_conserva")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=3))
    alternativa = crear_vuelo(db, salida=SALIDA + timedelta(days=1))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")
    _pagada(db, compra)
    _pendiente(db, compra, vuelo=ida)
    tiquete_ida = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == ida.id)
    tiquete_regreso = next(t for t in tiquetes_de(db, compra) if t.vuelo_id == regreso.id)

    resultado = service.decidir(
        db,
        cliente.id,
        compra.id,
        [
            _decision(
                tiquete_ida,
                opcion="reubicacion",
                vuelo_id=alternativa.id,
                conservar_regreso=True,
            )
        ],
        ahora=AHORA,
    )

    assert resultado.reembolsado == 0
    assert tiquete_ida.estado == "reubicado"
    assert tiquete_regreso.estado == "comprado"
    assert compra.estado == "reubicada"
    assert monedero_service.saldo_de(db, cliente.id) == 0
    nuevo = next(t for t in tiquetes_de(db, compra) if t.tiquete_original_id == tiquete_ida.id)
    assert nuevo.vuelo_id == alternativa.id
    (correo,) = _correos(db)
    assert "Conservas tu regreso" in correo.texto
    assert alternativa.codigo in correo.texto


def test_hu33_alternativas_por_clase_con_cupo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · RF-33 · SUP-03: el cupo se mira en la clase del tiquete, no en la otra."""
    cancelado = crear_vuelo(db, salida=SALIDA)
    _cancelar(cancelado)
    primera_llena = crear_vuelo(
        db,
        salida=SALIDA + timedelta(days=1),
        capacidad_primera=1,
        capacidad_economica=125,
    )
    otra = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_primera_llena")
    crear_compra(
        db,
        otra.id,
        primera_llena,
        clase="primera",
        pagada_en=AHORA,
        estado="activa",
    )
    libre = crear_vuelo(db, salida=SALIDA + timedelta(days=2))

    primera = vuelos_service.alternativas_de(db, cancelado.id, "primera", ahora=AHORA)
    economica = vuelos_service.alternativas_de(db, cancelado.id, "economica", ahora=AHORA)

    assert [detalle.vuelo.id for detalle in primera] == [libre.id]
    assert [detalle.vuelo.id for detalle in economica] == [
        primera_llena.id,
        libre.id,
    ]


def test_hu33_plazo_vencido_sin_tarea_y_reubicado_no_se_repite(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-33 · SUP-04: un pendiente con el plazo cumplido responde `plazo_vencido`; un tiquete
    reubicado responde `decision_tomada`."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_plazo_tarde")
    ida = crear_vuelo(db, salida=SALIDA)
    _cancelar(ida)
    alternativa = crear_vuelo(db, salida=SALIDA + timedelta(days=1))
    compra = crear_compra(db, cliente.id, ida, pagada_en=AHORA, estado="activa")
    _pendiente(db, compra)
    tiquete = tiquetes_de(db, compra)[0]
    tiquete.decidir_hasta = AHORA
    db.flush()

    with pytest.raises(service.PlazoVencido):
        service.decidir(db, cliente.id, compra.id, [_decision(tiquete)], ahora=AHORA)
    assert tiquete.estado == "pendiente_decision"

    tiquete.decidir_hasta = AHORA + PLAZO
    db.flush()
    service.decidir(
        db,
        cliente.id,
        compra.id,
        [_decision(tiquete, opcion="reubicacion", vuelo_id=alternativa.id)],
        ahora=AHORA,
    )
    with pytest.raises(service.DecisionTomada):
        service.decidir(db, cliente.id, compra.id, [_decision(tiquete)], ahora=AHORA)
