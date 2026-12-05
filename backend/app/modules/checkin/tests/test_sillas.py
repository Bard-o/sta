"""Mapa y cambio de silla (HU-39, RF-53, RF-54, RNF-17).

Los tests de endpoint usan la sesión del comprador; el acceso del check-in rápido tiene sus
propios casos. Las horas de las ventanas se construyen relativas a `datetime.now` porque los
endpoints no reciben una hora fija.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.checkin import service
from app.modules.checkin.models import CambioDeSilla
from app.modules.checkin.tests.apoyo import compra_de, entrar
from app.modules.checkin.tests.fabricas import crear_checkin
from app.modules.reservas import service as reservas_service
from app.modules.reservas.tests.apoyo import tiquetes_de
from app.modules.reservas.tests.fabricas import crear_compra


def _tiquete(db: Session, compra: Any) -> Any:
    return tiquetes_de(db, compra)[0]


def _mapa(client: TestClient, tiquete_id: int, **kwargs: Any):
    return client.get(f"/api/v1/checkin/tiquetes/{tiquete_id}/sillas", **kwargs)


def _cambiar(client: TestClient, tiquete_id: int, numero_silla: int, **kwargs: Any):
    return client.post(
        f"/api/v1/checkin/tiquetes/{tiquete_id}/silla",
        json={"numero_silla": numero_silla},
        **kwargs,
    )


def _pedir(client: TestClient, metodo: str, tiquete_id: int, **kwargs: Any):
    if metodo == "GET":
        return _mapa(client, tiquete_id, **kwargs)
    return _cambiar(client, tiquete_id, 41, **kwargs)


def _filas_de_cambio(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(CambioDeSilla)) or 0


def test_rf54_el_mapa_de_un_vuelo_nacional_usa_la_cabina_de_150_sillas(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39 · RF-54: el mapa de un vuelo nacional usa la cabina de 150 sillas (filas 1 a 5
    de primera y 6 a 30 de económica); el conteo visual lo cubre `seat-map.test.tsx`."""
    cliente, vuelo, compra = compra_de(db, crear_usuario, cantidad=1, codigo="MAPA54")
    tiquete = _tiquete(db, compra)
    tiquete.numero_silla = 89  # 18D, para no chocar con los bordes
    db.flush()

    primera = crear_compra(db, cliente.id, vuelo, clase="primera", cantidad=2)
    primera_uno, primera_dos = tiquetes_de(db, primera)
    primera_uno.numero_silla = 1  # 1A
    primera_dos.numero_silla = 25  # 5E

    economica = crear_compra(db, cliente.id, vuelo, clase="economica", cantidad=2)
    economica_uno, economica_dos = tiquetes_de(db, economica)
    economica_uno.numero_silla = 26  # 6A
    economica_dos.numero_silla = 150  # 30E
    db.flush()

    entrar(client, cliente)
    respuesta = _mapa(client, tiquete.id)

    assert respuesta.status_code == 200, respuesta.text
    mapa = respuesta.json()
    assert mapa["vuelo"]["tipo"] == "nacional"
    assert mapa["clase"] == "economica"
    assert mapa["silla_actual"] == {"silla": "18D", "numero_silla": 89}
    assert {silla["numero_silla"]: silla["silla"] for silla in mapa["ocupadas"]} == {
        1: "1A",
        25: "5E",
        26: "6A",
        150: "30E",
    }
    assert mapa["ventana"]["estado"] == "abierta"
    assert mapa["cambio_disponible"] is True
    assert mapa["checkin"] is False


def test_rf54_una_silla_ocupada_responde_silla_ocupada(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39 · RF-54: una silla que ya tiene dueño no se puede elegir."""
    cliente, vuelo, compra = compra_de(db, crear_usuario, cantidad=1, codigo="OCUP54")
    tiquete = _tiquete(db, compra)
    otra = crear_compra(db, cliente.id, vuelo, cantidad=1)
    ocupada = _tiquete(db, otra)
    ocupada.numero_silla = 41  # 9A
    db.flush()
    entrar(client, cliente)

    respuesta = _cambiar(client, tiquete.id, 41)

    assert respuesta.status_code == 409, respuesta.text
    error = respuesta.json()["error"]
    assert error["codigo"] == "silla_ocupada"
    assert error["mensaje"] == ("La silla 9A acaba de ser ocupada por otro viajero. Elige otra.")
    assert error.get("campos") is None
    assert reservas_service.obtener_tiquete(db, tiquete.id).numero_silla == 26
    assert _filas_de_cambio(db) == 0


def test_rf53_la_silla_anterior_queda_libre_de_inmediato(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39 · RF-53: al cambiar, la silla anterior queda libre de inmediato."""
    cliente, vuelo, compra = compra_de(db, crear_usuario, cantidad=1, codigo="LIBER5")
    tiquete = _tiquete(db, compra)
    entrar(client, cliente)

    respuesta = _cambiar(client, tiquete.id, 41)

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["cambiada"] is True
    assert cuerpo["silla"] == {"silla": "9A", "numero_silla": 41}
    assert cuerpo["cambio_disponible"] is False

    # La primera silla libre de económica vuelve a ser la 26 (6A), la que dejó el tiquete.
    otra = crear_compra(db, cliente.id, vuelo, cantidad=1)
    assert _tiquete(db, otra).numero_silla == 26


def test_rf53_el_segundo_cambio_responde_cambio_de_silla_usado(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39 · RF-53: un segundo cambio del mismo viaje se rechaza."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="USADO5")
    tiquete = _tiquete(db, compra)
    entrar(client, cliente)

    primero = _cambiar(client, tiquete.id, 41)
    segundo = _cambiar(client, tiquete.id, 42)

    assert primero.status_code == 200, primero.text
    assert segundo.status_code == 409, segundo.text
    error = segundo.json()["error"]
    assert error["codigo"] == "cambio_de_silla_usado"
    assert error["mensaje"] == (
        "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes."
    )
    assert reservas_service.obtener_tiquete(db, tiquete.id).numero_silla == 41
    assert _filas_de_cambio(db) == 1


def test_rf53_confirmar_la_silla_actual_no_gasta_el_cambio(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39 · RF-53, SUP-27: confirmar la silla actual no gasta el cambio."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="CONFIR")
    tiquete = _tiquete(db, compra)
    entrar(client, cliente)

    confirmacion = _cambiar(client, tiquete.id, 26)

    assert confirmacion.status_code == 200, confirmacion.text
    cuerpo = confirmacion.json()
    assert cuerpo["cambiada"] is False
    assert cuerpo["silla"] == {"silla": "6A", "numero_silla": 26}
    assert cuerpo["cambio_disponible"] is True
    assert _filas_de_cambio(db) == 0

    cambio = _cambiar(client, tiquete.id, 41)
    assert cambio.status_code == 200, cambio.text


def test_rf53_una_silla_de_primera_con_tiquete_de_economica_responde_silla_de_otra_clase(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39 · RF-53: la silla debe ser de la clase del tiquete."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="CLASE5")
    tiquete = _tiquete(db, compra)
    entrar(client, cliente)

    respuesta = _cambiar(client, tiquete.id, 1)

    assert respuesta.status_code == 422, respuesta.text
    error = respuesta.json()["error"]
    assert error["codigo"] == "silla_de_otra_clase"
    assert error["campos"]["numero_silla"] == "Elige una silla de tu clase."
    assert reservas_service.obtener_tiquete(db, tiquete.id).numero_silla == 26
    assert _filas_de_cambio(db) == 0


def test_hu37_despues_del_checkin_el_cambio_es_rechazado(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37: después del check-in la silla ya no se cambia; el mapa sigue disponible."""
    cliente, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="CHECK5")
    tiquete = _tiquete(db, compra)
    crear_checkin(db, tiquete.id)
    db.flush()
    entrar(client, cliente)

    respuesta = _cambiar(client, tiquete.id, 41)

    assert respuesta.status_code == 409, respuesta.text
    error = respuesta.json()["error"]
    assert error["codigo"] == "tiquete_con_checkin"
    assert error["mensaje"] == ("Este viajero ya hizo el check-in: su silla ya no se cambia.")

    mapa = _mapa(client, tiquete.id)
    assert mapa.status_code == 200, mapa.text
    assert mapa.json()["checkin"] is True


@pytest.mark.parametrize("metodo", ["GET", "POST"])
def test_hu39_un_tiquete_ajeno_sin_pagar_o_de_otra_compra_responde_404(
    db: Session,
    client: TestClient,
    crear_usuario: Callable[..., Any],
    metodo: str,
) -> None:
    """HU-39: el tiquete de otro cliente, de otra consulta o sin pagar no se revela."""
    cliente, vuelo, compra = compra_de(db, crear_usuario, cantidad=1, codigo="CUAT39")
    tiquete = _tiquete(db, compra)

    otro_cliente, _, _ = compra_de(db, crear_usuario, cantidad=1, codigo="OTRO39")
    entrar(client, otro_cliente)
    ajena = _pedir(client, metodo, tiquete.id)
    assert ajena.status_code == 404
    assert ajena.json()["error"]["codigo"] == "no_encontrado"

    otra = crear_compra(db, cliente.id, vuelo, cantidad=1)
    otro_tiquete = _tiquete(db, otra)
    acceso, _ = service.crear_acceso([otro_tiquete.id])
    fuera_de_la_consulta = _pedir(client, metodo, tiquete.id, headers={"X-Acceso-Checkin": acceso})
    assert fuera_de_la_consulta.status_code == 404
    assert fuera_de_la_consulta.json()["error"]["codigo"] == "no_encontrado"

    sin_pagar_cliente, _, sin_pagar = compra_de(
        db,
        crear_usuario,
        cantidad=1,
        codigo="SINP39",
        estado="vigente",
        estado_tiquete="reservado",
    )
    entrar(client, sin_pagar_cliente)
    no_pagada = _pedir(client, metodo, _tiquete(db, sin_pagar).id)
    assert no_pagada.status_code == 404
    assert no_pagada.json()["error"]["codigo"] == "no_encontrado"


def test_hu39_el_acceso_valido_abre_el_mapa_y_el_cambio_sin_sesion(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39: el acceso del check-in rápido autoriza el mapa y el cambio sin sesión."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="ACCES5")
    tiquete = _tiquete(db, compra)
    acceso, _ = service.crear_acceso([tiquete.id])
    encabezados = {"X-Acceso-Checkin": acceso}

    mapa = _mapa(client, tiquete.id, headers=encabezados)
    cambio = _cambiar(client, tiquete.id, 41, headers=encabezados)

    assert mapa.status_code == 200, mapa.text
    assert cambio.status_code == 200, cambio.text
    assert cambio.json()["silla"] == {"silla": "9A", "numero_silla": 41}


def test_hu39_un_acceso_vencido_responde_403_antes_que_el_422_del_cuerpo(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39: el acceso vencido responde 403 aunque el cuerpo también sea inválido."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=1, codigo="VENC39")
    tiquete = _tiquete(db, compra)
    acceso, _ = service.crear_acceso([tiquete.id], ahora=datetime.now(UTC) - timedelta(minutes=31))

    respuesta = client.post(
        f"/api/v1/checkin/tiquetes/{tiquete.id}/silla",
        json={},
        headers={"X-Acceso-Checkin": acceso},
    )

    assert respuesta.status_code == 403, respuesta.text
    assert respuesta.json()["error"]["codigo"] == "acceso_vencido"


def test_hu39_una_ventana_cerrada_responde_checkin_cerrado(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39: el cambio se permite hasta el cierre de la ventana del check-in."""
    cliente, _, compra = compra_de(
        db,
        crear_usuario,
        cantidad=1,
        codigo="CERR39",
        salida=datetime.now(UTC) + timedelta(minutes=30),
    )
    tiquete = _tiquete(db, compra)
    entrar(client, cliente)

    mapa = _mapa(client, tiquete.id)
    respuesta = _cambiar(client, tiquete.id, 41)

    assert mapa.status_code == 200, mapa.text
    assert mapa.json()["ventana"]["estado"] == "cerrada"
    assert respuesta.status_code == 409, respuesta.text
    error = respuesta.json()["error"]
    assert error["codigo"] == "checkin_cerrado"
    assert "cerró el" in error["mensaje"]
    assert _filas_de_cambio(db) == 0


def test_hu39_antes_de_abrir_la_ventana_el_cambio_se_permite(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-39: la ventana `por_abrir` no bloquea el cambio; solo la cerrada."""
    cliente, _, compra = compra_de(
        db,
        crear_usuario,
        cantidad=1,
        codigo="ABRIR5",
        salida=datetime.now(UTC) + timedelta(hours=48),
    )
    tiquete = _tiquete(db, compra)
    entrar(client, cliente)

    mapa = _mapa(client, tiquete.id)
    respuesta = _cambiar(client, tiquete.id, 41)

    assert mapa.status_code == 200, mapa.text
    assert mapa.json()["ventana"]["estado"] == "por_abrir"
    assert respuesta.status_code == 200, respuesta.text
