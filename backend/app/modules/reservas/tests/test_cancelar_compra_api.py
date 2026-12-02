"""API de cancelar una compra: vista previa y cancelación (HU-34, RF-43, RF-48, RNF-23).

Los vuelos salen dentro de 30 días porque los endpoints usan la hora real; la compra se hace por
el flujo real con esa misma hora.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.testing import CONTRASENA_TEST
from app.modules.checkin.tests.fabricas import crear_checkin
from app.modules.reservas import service
from app.modules.reservas.models import Tiquete, Tramo, Transaccion, Viajero
from app.modules.reservas.tests.apoyo import cliente_verificado, comprar, entrada, viajero
from app.modules.vuelos.models import Vuelo
from app.modules.vuelos.tests.fabricas import crear_vuelo

BOGOTA = ZoneInfo("America/Bogota")
P = 280_000
LETRAS = "ABCDEFGHIJ"  # los nombres no admiten dígitos


def _v(n: int, *, menor: bool = False, clases: tuple[str, ...] = ("economica",)) -> dict[str, Any]:
    return viajero(
        f"30000000{n:02d}",
        nombres=f"Viajero{LETRAS[n]}",
        email=f"viajero{n}@example.com",
        fecha_nacimiento=date(2015, 1, 1) if menor else date(1990, 1, 1),
        clases=clases,
    )


def _login(client: TestClient, usuario: object) -> None:
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200


def _vuelo(db: Session, dias: int = 30, **cambios: Any) -> Vuelo:
    return crear_vuelo(db, salida=datetime.now(UTC) + timedelta(days=dias), **cambios)


def _tiquete(db: Session, compra: Transaccion, vuelo: Vuelo, n: int = 1) -> Tiquete:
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


def _ahora() -> datetime:
    return datetime.now(UTC)


def _error(respuesta: Any, estado: int, codigo: str) -> dict[str, Any]:
    """Comprueba el formato único de error y devuelve el detalle."""
    assert respuesta.status_code == estado, respuesta.text
    error = respuesta.json()["error"]
    assert error["codigo"] == codigo
    assert error["mensaje"]
    return error


def _trayecto(db: Session) -> tuple[Vuelo, Vuelo]:
    ida = _vuelo(db)
    regreso = _vuelo(db, 33, origen="BOG", destino="PEI")
    return ida, regreso


def test_hu34_vista_previa_muestra_limite_valor_y_arrastre(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34: la vista previa de un trayecto completo con un adulto y un menor lista los cuatro

    tiquetes por id, con su límite (1 hora antes de la salida), su valor, si es menor y el
    regreso que arrastra cada ida.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_previa")
    ida, regreso = _trayecto(db)
    dos = ("economica", "economica")
    compra = comprar(
        db,
        cliente.id,
        [ida, regreso],
        [_v(1, clases=dos), _v(2, menor=True, clases=dos)],
        ahora=_ahora(),
    )
    _login(client, cliente)

    respuesta = client.get(f"/api/v1/compras/{compra.id}/cancelacion")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["compra_id"] == compra.id
    assert cuerpo["codigo"] == compra.codigo
    assert len(cuerpo["tramos"]) == 2
    tiquetes = cuerpo["tiquetes"]
    assert [t["tiquete_id"] for t in tiquetes] == sorted(t["tiquete_id"] for t in tiquetes)
    assert len(tiquetes) == 4
    limites = {
        ida.id: ida.salida - timedelta(hours=1),
        regreso.id: regreso.salida - timedelta(hours=1),
    }
    for n, menor in ((1, False), (2, True)):
        id_ida, id_regreso = _tiquete(db, compra, ida, n).id, _tiquete(db, compra, regreso, n).id
        de_ida = next(t for t in tiquetes if t["tiquete_id"] == id_ida)
        de_regreso = next(t for t in tiquetes if t["tiquete_id"] == id_regreso)
        assert de_ida["arrastra"] == [id_regreso]
        assert de_regreso["arrastra"] == []
        assert de_ida["tramo"] == 0
        assert de_regreso["tramo"] == 1
        for tiquete, vuelo in ((de_ida, ida), (de_regreso, regreso)):
            assert tiquete["menor"] is menor
            assert tiquete["valor"] == P
            assert tiquete["cancelable"] is True
            assert tiquete["motivo_no_cancelable"] is None
            assert datetime.fromisoformat(tiquete["cancelar_hasta"]) == limites[vuelo.id]
    assert datetime.fromisoformat(cuerpo["cancelar_hasta"]) == limites[ida.id]


def test_hu34_vista_previa_coincide_con_lo_que_se_acredita(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · RF-48: lo que suma la vista previa (el tiquete y su arrastre) es lo que devuelve

    `reembolsado`, `total_reembolsado` y el movimiento `reembolso` del monedero.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_coincide")
    ida, regreso = _trayecto(db)
    compra = comprar(
        db, cliente.id, [ida, regreso], [_v(1, clases=("economica", "economica"))], ahora=_ahora()
    )
    _login(client, cliente)
    previa = client.get(f"/api/v1/compras/{compra.id}/cancelacion").json()
    elegido = next(t for t in previa["tiquetes"] if t["arrastra"])
    por_id = {t["tiquete_id"]: t for t in previa["tiquetes"]}
    esperado = elegido["valor"] + sum(por_id[i]["valor"] for i in elegido["arrastra"])

    respuesta = client.post(
        f"/api/v1/compras/{compra.id}/cancelar", json={"tiquete_ids": [elegido["tiquete_id"]]}
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["reembolsado"] == esperado == 2 * P
    assert cuerpo["tiquetes_cancelados"] == sorted([elegido["tiquete_id"], *elegido["arrastra"]])
    assert cuerpo["compra"]["total_reembolsado"] == esperado
    assert cuerpo["compra"]["estado"] == "cancelada"
    assert cuerpo["compra"]["cancelada_en"] is not None
    assert cuerpo["compra"]["vence_en"] is None
    movimientos = client.get("/api/v1/monedero/movimientos", params={"tipo": "reembolso"}).json()
    assert [(m["valor"], m["referencia"]) for m in movimientos["items"]] == [
        (esperado, compra.codigo)
    ]


def test_hu34_vista_previa_explica_por_que_no_se_cancela(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34: un tiquete pendiente de decisión (aunque tenga check-in), uno con check-in y uno

    fuera de plazo salen `cancelable: false` con su motivo; sin cancelables el límite es null.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_motivos")
    vuelo = _vuelo(db)
    compra = comprar(db, cliente.id, [vuelo], [_v(1), _v(2), _v(3)], ahora=_ahora())
    en_decision, con_checkin, libre = (_tiquete(db, compra, vuelo, n) for n in (1, 2, 3))
    en_decision.estado = "pendiente_decision"
    en_decision.decidir_hasta = _ahora() + timedelta(hours=48)
    crear_checkin(db, en_decision.id)
    crear_checkin(db, con_checkin.id)
    cercano = crear_vuelo(db, salida=_ahora() + timedelta(minutes=30))
    tarde = comprar(db, cliente.id, [cercano], [_v(4)], ahora=_ahora() - timedelta(days=1))
    _login(client, cliente)

    previa = client.get(f"/api/v1/compras/{compra.id}/cancelacion").json()
    de_tarde = client.get(f"/api/v1/compras/{tarde.id}/cancelacion").json()

    motivos = {
        t["tiquete_id"]: (t["cancelable"], t["motivo_no_cancelable"]) for t in previa["tiquetes"]
    }
    assert motivos == {
        en_decision.id: (False, "pendiente_decision"),
        con_checkin.id: (False, "checkin"),
        libre.id: (True, None),
    }
    assert [(t["cancelable"], t["motivo_no_cancelable"]) for t in de_tarde["tiquetes"]] == [
        (False, "fuera_de_plazo")
    ]
    assert de_tarde["cancelar_hasta"] is None
    assert previa["cancelar_hasta"] is not None


def test_hu34_api_errores_en_el_formato_unico(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34: los errores de la vista previa y de la cancelación salen en el formato único con

    el código y el mensaje del contrato.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_errores")
    ajeno = cliente_verificado(db, crear_usuario, nombre_usuario="api_errores_ajeno")
    vuelo = _vuelo(db)
    cercano = crear_vuelo(db, salida=_ahora() + timedelta(minutes=30))
    pendiente = service.crear_compra(
        db, cliente.id, entrada([_vuelo(db, 40)], [_v(9)]), ahora=_ahora()
    )
    uno = comprar(db, cliente.id, [vuelo], [_v(1)], ahora=_ahora())
    dos = comprar(db, cliente.id, [vuelo], [_v(2)], ahora=_ahora())
    con_menor = comprar(db, cliente.id, [vuelo], [_v(3), _v(4, menor=True)], ahora=_ahora())
    con_checkin = comprar(db, cliente.id, [vuelo], [_v(5)], ahora=_ahora())
    crear_checkin(db, _tiquete(db, con_checkin, vuelo, 5).id)
    tarde = comprar(db, cliente.id, [cercano], [_v(6)], ahora=_ahora() - timedelta(days=1))
    de_otro = comprar(db, ajeno.id, [vuelo], [_v(7)], ahora=_ahora())
    _login(client, cliente)

    def cancelar(compra: Transaccion, *ids: int) -> Any:
        return client.post(f"/api/v1/compras/{compra.id}/cancelar", json={"tiquete_ids": list(ids)})

    solo_pagada = "Solo se cancela una compra pagada."
    assert (
        _error(client.get(f"/api/v1/compras/{pendiente.id}/cancelacion"), 409, "estado_invalido")[
            "mensaje"
        ]
        == solo_pagada
    )
    assert _error(cancelar(pendiente, 1), 409, "estado_invalido")["mensaje"] == solo_pagada
    error = _error(cancelar(uno, _tiquete(db, dos, vuelo, 2).id), 422, "datos_invalidos")
    assert error["campos"] == {"tiquete_ids": "Elige tiquetes vigentes de esta compra."}
    error = _error(
        cancelar(con_checkin, _tiquete(db, con_checkin, vuelo, 5).id), 409, "tiquete_con_checkin"
    )
    assert error["mensaje"] == "Un viajero ya hizo el check-in: su tiquete no se puede cancelar."
    _error(cancelar(tarde, _tiquete(db, tarde, cercano, 6).id), 409, "fuera_de_plazo")
    error = _error(
        cancelar(con_menor, _tiquete(db, con_menor, vuelo, 3).id), 422, "menor_sin_adulto"
    )
    assert error["campos"] == {
        "tiquete_ids": "Cancela también a los menores o deja a un adulto en el vuelo."
    }
    _error(client.get(f"/api/v1/compras/{de_otro.id}/cancelacion"), 404, "no_encontrado")
    _error(cancelar(de_otro, _tiquete(db, de_otro, vuelo, 7).id), 404, "no_encontrado")


def test_hu34_rf48_el_monedero_muestra_el_reembolso(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-34 · RF-48: tras cancelar, el saldo vuelve al de antes de la compra y los movimientos

    muestran el `reembolso` con el valor exacto y el código de la compra como referencia.
    """
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="api_monedero")
    vuelo = _vuelo(db)
    compra = comprar(db, cliente.id, [vuelo], [_v(1)], ahora=_ahora(), saldo=2_000_000)
    _login(client, cliente)
    assert client.get("/api/v1/monedero").json()["saldo"] == 2_000_000 - P

    cancelada = client.post(
        f"/api/v1/compras/{compra.id}/cancelar",
        json={"tiquete_ids": [_tiquete(db, compra, vuelo).id]},
    )

    assert cancelada.status_code == 200
    assert client.get("/api/v1/monedero").json()["saldo"] == 2_000_000
    movimientos = client.get("/api/v1/monedero/movimientos").json()["items"]
    assert (movimientos[0]["tipo"], movimientos[0]["valor"], movimientos[0]["referencia"]) == (
        "reembolso",
        P,
        compra.codigo,
    )
    assert movimientos[0]["saldo_resultante"] == 2_000_000


def test_rnf23_con_el_limite_internacional_en_4_horas_la_cancelacion_cierra_4_horas_antes(
    db: Session, crear_usuario: Callable[..., Any], cambiar_reglas: Callable[..., Any]
) -> None:
    """RNF-23 · RF-43: con `limite_venta_internacional_horas=4` un vuelo internacional que sale

    a las 20:00 se cancela hasta las 16:00, y la vista previa y el mensaje lo reflejan.
    """
    cambiar_reglas(limite_venta_internacional_horas=4)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="rnf23_cancelacion")
    salida = datetime(2026, 12, 10, 20, 0, tzinfo=BOGOTA)
    vuelo = crear_vuelo(
        db,
        origen="PEI",
        destino="MAD",
        tipo="internacional",
        salida=salida,
        duracion_minutos=600,
        precio_economica=2_450_000,
    )
    compra = comprar(db, cliente.id, [vuelo], [_v(1), _v(2)], ahora=salida - timedelta(days=2))

    previa = service.previsualizar_cancelacion_compra(
        db, cliente.id, compra.id, ahora=datetime(2026, 12, 10, 15, 0, tzinfo=BOGOTA)
    )
    service.cancelar_compra(
        db,
        cliente.id,
        compra.id,
        [_tiquete(db, compra, vuelo, 1).id],
        ahora=datetime(2026, 12, 10, 15, 59, tzinfo=BOGOTA),
    )
    try:
        service.cancelar_compra(
            db,
            cliente.id,
            compra.id,
            [_tiquete(db, compra, vuelo, 2).id],
            ahora=datetime(2026, 12, 10, 16, 0, tzinfo=BOGOTA),
        )
    except service.FueraDePlazo as error:
        mensaje = error.mensaje
    else:
        raise AssertionError("A las 16:00 la cancelación ya debía estar cerrada.")

    assert previa.cancelar_hasta == datetime(2026, 12, 10, 16, 0, tzinfo=BOGOTA)
    assert mensaje == (
        f"La cancelación de {vuelo.codigo} cerró el 10/12/2026 a las 16:00: se cancela hasta "
        "1 hora antes de la salida (4 horas si es internacional)."
    )
