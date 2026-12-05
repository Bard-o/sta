"""Consulta del check-in rápido (HU-37, RF-49, RF-50, RNF-11, RNF-13)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.checkin import service
from app.modules.checkin.models import ConsultaCheckinFallida
from app.modules.checkin.tests.apoyo import compra_de
from app.modules.reservas.tests.apoyo import tiquetes_de


def _documento(db: Session, compra: Any) -> tuple[str, str]:
    tiquete = tiquetes_de(db, compra)[0]
    return tiquete.tipo_documento, tiquete.numero_documento


def test_hu37_consulta_por_codigo_trae_los_viajeros_y_el_acceso(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-49: por código devuelve los viajeros pagados, el código, el documento
    enmascarado, la ventana abierta y un acceso que solo alcanza esos tiquetes."""
    _, _, compra = compra_de(db, crear_usuario, cantidad=2, codigo="ABC123")
    tiquetes = tiquetes_de(db, compra)

    respuesta = client.post("/api/v1/checkin/consultas", json={"codigo": "abc123"})

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert service.leer_acceso(cuerpo["acceso"]) == {tiquete.id for tiquete in tiquetes}
    assert datetime.fromisoformat(cuerpo["acceso_vence_en"]) > datetime.now(UTC)
    assert len(cuerpo["vuelos"]) == 1
    vuelo = cuerpo["vuelos"][0]
    assert vuelo["ventana"]["estado"] == "abierta"
    assert [t["id"] for t in vuelo["tiquetes"]] == [tiquete.id for tiquete in tiquetes]
    primero = vuelo["tiquetes"][0]
    assert primero["codigo_reserva"] == "ABC123"
    assert primero["documento_enmascarado"] == "****" + tiquetes[0].numero_documento[-4:]
    assert primero["nombres"] == "Ana"
    assert primero["silla"]
    for tiquete in vuelo["tiquetes"]:
        assert "email" not in tiquete
        assert "telefono" not in tiquete
        assert "fecha_nacimiento" not in tiquete


def test_hu37_consulta_por_codigo_muestra_ventana_por_abrir_y_cerrada(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-49: un código con la ventana por abrir o cerrada responde 200 con el
    estado, porque el SRS obliga a decir cuándo abre o que ya cerró."""
    ahora = datetime.now(UTC)
    compra_de(
        db,
        crear_usuario,
        salida=ahora + timedelta(days=2),
        codigo="FUT123",
    )
    compra_de(
        db,
        crear_usuario,
        salida=ahora + timedelta(minutes=30),
        codigo="CER123",
    )

    por_abrir = client.post("/api/v1/checkin/consultas", json={"codigo": "FUT123"})
    cerrada = client.post("/api/v1/checkin/consultas", json={"codigo": "CER123"})

    assert por_abrir.status_code == 200, por_abrir.text
    assert por_abrir.json()["vuelos"][0]["ventana"]["estado"] == "por_abrir"
    assert cerrada.status_code == 200, cerrada.text
    assert cerrada.json()["vuelos"][0]["ventana"]["estado"] == "cerrada"


def test_hu37_consulta_por_documento_solo_trae_los_de_ventana_abierta_y_sin_codigo(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RF-50, RNF-11: por documento solo salen los tiquetes con la ventana abierta y
    `codigo_reserva` va en `null` para no revelar el código de la compra."""
    ahora = datetime.now(UTC)
    _, _, abierta = compra_de(
        db,
        crear_usuario,
        salida=ahora + timedelta(hours=5),
        codigo="ABI123",
        numero_documento="1088345921",
    )
    compra_de(
        db,
        crear_usuario,
        salida=ahora + timedelta(minutes=30),
        codigo="CER456",
        numero_documento="1088345921",
    )
    tipo, numero = _documento(db, abierta)

    respuesta = client.post(
        "/api/v1/checkin/consultas",
        json={"tipo_documento": tipo, "numero_documento": numero},
    )

    assert respuesta.status_code == 200, respuesta.text
    vuelos = respuesta.json()["vuelos"]
    assert len(vuelos) == 1
    assert vuelos[0]["ventana"]["estado"] == "abierta"
    assert all(tiquete["codigo_reserva"] is None for tiquete in vuelos[0]["tiquetes"])


def test_hu37_los_tres_fallos_son_indistinguibles_y_cuentan_para_el_limite(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """HU-37 · RNF-11, RNF-13: código inexistente, código sin tiquetes pagados y documento
    sin ventana abierta responden el mismo 404 y registran el intento."""
    ahora = datetime.now(UTC)
    _, _, sin_pagar = compra_de(
        db,
        crear_usuario,
        salida=ahora + timedelta(hours=5),
        codigo="SIN123",
        estado="vigente",
        estado_tiquete="reservado",
    )
    _, _, cerrada = compra_de(
        db,
        crear_usuario,
        salida=ahora + timedelta(minutes=30),
        codigo="CER789",
        numero_documento="1099887766",
    )
    documento = _documento(db, cerrada)

    respuestas = [
        client.post("/api/v1/checkin/consultas", json={"codigo": "NOEXIS"}),
        client.post("/api/v1/checkin/consultas", json={"codigo": sin_pagar.codigo}),
        client.post(
            "/api/v1/checkin/consultas",
            json={"tipo_documento": documento[0], "numero_documento": documento[1]},
        ),
    ]

    assert [r.status_code for r in respuestas] == [404, 404, 404]
    mensajes = {r.json()["error"]["mensaje"] for r in respuestas}
    assert len(mensajes) == 1
    assert all(r.json()["error"]["codigo"] == "sin_tiquetes_para_checkin" for r in respuestas)
    assert db.scalar(select(func.count()).select_from(ConsultaCheckinFallida)) == 3


def test_rnf13_la_consulta_numero_11_desde_la_misma_ip_es_429(
    client: TestClient,
) -> None:
    """RNF-13 · HU-37: con 10 fallidas en 10 minutos, la siguiente responde 429 con
    `Retry-After`."""
    for _ in range(10):
        respuesta = client.post("/api/v1/checkin/consultas", json={"codigo": "NOEXIS"})
        assert respuesta.status_code == 404

    respuesta = client.post("/api/v1/checkin/consultas", json={"codigo": "NOEXIS"})

    assert respuesta.status_code == 429
    assert respuesta.json()["error"]["codigo"] == "demasiados_intentos"
    assert int(respuesta.headers["Retry-After"]) > 0


def test_rnf13_las_consultas_exitosas_no_cuentan_para_el_limite(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
) -> None:
    """RNF-13: solo cuentan las que fallan; una consulta que encuentra tiquetes no gasta
    intentos."""
    ahora = datetime.now(UTC)
    compra_de(db, crear_usuario, salida=ahora + timedelta(hours=5), codigo="OK1234")

    for _ in range(9):
        fallo = client.post("/api/v1/checkin/consultas", json={"codigo": "NOEXIS"})
        assert fallo.status_code == 404
    assert client.post("/api/v1/checkin/consultas", json={"codigo": "OK1234"}).status_code == 200
    assert client.post("/api/v1/checkin/consultas", json={"codigo": "NOEXIS"}).status_code == 404

    assert db.scalar(select(func.count()).select_from(ConsultaCheckinFallida)) == 10
    assert client.post("/api/v1/checkin/consultas", json={"codigo": "OK1234"}).status_code == 429


@pytest.mark.parametrize(
    "codigo",
    ["T3K9WE", "M2Z6RD", "V6N4JA"],
)
def test_hu37_el_limite_no_depende_del_codigo_consultado(client: TestClient, codigo: str) -> None:
    """RNF-13: el límite es por IP, no por código; cualquier consulta cuenta igual."""
    for _ in range(10):
        client.post("/api/v1/checkin/consultas", json={"codigo": "NOEXIS"})

    respuesta = client.post("/api/v1/checkin/consultas", json={"codigo": codigo})

    assert respuesta.status_code == 429
