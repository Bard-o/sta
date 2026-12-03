"""Contrato HTTP de la cancelación por fuerza mayor (HU-32, docs/api/iteracion-3.md)."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.reservas.tests.apoyo import cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import crear_compra, crear_reserva
from app.modules.vuelos.models import Vuelo
from app.modules.vuelos.tests.fabricas import crear_vuelo, iniciar_sesion_admin

SALIDA = datetime(2099, 1, 15, 10, 0, tzinfo=UTC)
PLAZO = timedelta(hours=48)


def ruta(vuelo_id: int) -> str:
    return f"/api/v1/vuelos/{vuelo_id}/fuerza-mayor"


def _decidir_hasta(respuesta: dict) -> datetime:
    return datetime.fromisoformat(respuesta["decidir_hasta"])


def test_hu32_la_vista_previa_responde_el_contrato(
    client: TestClient, db: Session, crear_usuario
) -> None:
    """HU-32: el GET devuelve el vuelo, los tiquetes afectados, las reservas que se anulan y el
    plazo de 48 horas."""
    iniciar_sesion_admin(client, crear_usuario)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_http_previo")
    vuelo = crear_vuelo(db, salida=SALIDA)
    crear_compra(db, cliente.id, vuelo, cantidad=2)
    crear_reserva(db, cliente.id, vuelo)

    respuesta = client.get(ruta(vuelo.id))

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["vuelo"]["id"] == vuelo.id
    assert cuerpo["vuelo"]["codigo"] == vuelo.codigo
    assert cuerpo["tiquetes_afectados"] == 2
    assert cuerpo["reservas_anuladas"] == 1
    assert cuerpo["plazo_horas"] == 48
    assert _decidir_hasta(cuerpo) - datetime.now(UTC) > PLAZO - timedelta(minutes=1)


def test_hu32_la_vista_previa_de_un_vuelo_cerrado_responde_409(
    client: TestClient, db: Session, crear_usuario
) -> None:
    """HU-32: la vista previa de un vuelo cancelado, realizado o que ya salió da 409."""
    iniciar_sesion_admin(client, crear_usuario)
    vuelo = crear_vuelo(db, salida=SALIDA, estado="realizado")

    respuesta = client.get(ruta(vuelo.id))

    assert respuesta.status_code == 409
    error = respuesta.json()["error"]
    assert error["codigo"] == "vuelo_cerrado"
    assert error["mensaje"] == "El vuelo ya salió, se realizó o está cancelado."


def test_hu32_la_vista_previa_de_un_vuelo_inexistente_responde_404(
    client: TestClient, crear_usuario
) -> None:
    """HU-32: el vuelo inexistente responde 404 no_encontrado en el formato único."""
    iniciar_sesion_admin(client, crear_usuario)

    respuesta = client.get(ruta(999_999))

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrado"


def test_hu32_cancelar_responde_el_contrato_y_confirma(
    client: TestClient, db: Session, crear_usuario
) -> None:
    """HU-32 · RF-20: el POST cancela el vuelo, deja los vendidos pendientes y devuelve el
    motivo, el detalle y el plazo. El endpoint hace commit."""
    iniciar_sesion_admin(client, crear_usuario)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_http_cancela")
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo, cantidad=2)
    crear_reserva(db, cliente.id, vuelo)

    respuesta = client.post(
        ruta(vuelo.id),
        json={"motivo": "huelga", "detalle": "Paro de controladores aéreos."},
    )

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["vuelo"]["id"] == vuelo.id
    assert cuerpo["vuelo"]["estado"] == "cancelado"
    assert cuerpo["vuelo"]["cancelable"] is False
    assert cuerpo["motivo"] == "huelga"
    assert cuerpo["detalle"] == "Paro de controladores aéreos."
    assert cuerpo["tiquetes_afectados"] == 2
    assert cuerpo["reservas_anuladas"] == 1
    assert _decidir_hasta(cuerpo) - datetime.now(UTC) > PLAZO - timedelta(minutes=1)

    db.expire_all()
    assert db.get_one(Vuelo, vuelo.id).estado == "cancelado"
    assert [tiquete.estado for tiquete in tiquetes_de(db, compra)] == [
        "pendiente_decision",
        "pendiente_decision",
    ]


def test_hu32_cancelar_sin_motivo_responde_422_con_campos(
    client: TestClient, db: Session, crear_usuario
) -> None:
    """HU-32 · RF-20: sin motivo (o fuera del catálogo) la respuesta es 422 datos_invalidos con
    el error en `campos`."""
    iniciar_sesion_admin(client, crear_usuario)
    vuelo = crear_vuelo(db, salida=SALIDA)

    sin_motivo = client.post(ruta(vuelo.id), json={"detalle": "Sin motivo."})
    fuera_del_catalogo = client.post(ruta(vuelo.id), json={"motivo": "terremoto"})

    assert sin_motivo.status_code == 422
    assert "motivo" in sin_motivo.json()["error"]["campos"]
    assert fuera_del_catalogo.status_code == 422
    assert "motivo" in fuera_del_catalogo.json()["error"]["campos"]


def test_hu32_otro_sin_detalle_responde_422_con_campos_detalle(
    client: TestClient, db: Session, crear_usuario
) -> None:
    """HU-32 · RF-20: con el motivo «otro» el detalle es obligatorio y no puede ser solo
    espacios: 422 con `campos.detalle`."""
    iniciar_sesion_admin(client, crear_usuario)
    vuelo = crear_vuelo(db, salida=SALIDA)

    respuesta = client.post(ruta(vuelo.id), json={"motivo": "otro", "detalle": "   "})

    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == {
        "codigo": "datos_invalidos",
        "mensaje": "Revisa los campos marcados.",
        "campos": {"detalle": "Describe el motivo para los pasajeros."},
    }


def test_hu32_el_404_va_antes_que_la_validacion_del_detalle(
    client: TestClient, crear_usuario
) -> None:
    """HU-32: el orden del contrato es 404, 409 y 422; un vuelo inexistente responde 404 aunque
    le falte el detalle a «otro»."""
    iniciar_sesion_admin(client, crear_usuario)

    respuesta = client.post(ruta(999_999), json={"motivo": "otro"})

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrado"


def test_hu32_cancelar_un_vuelo_cerrado_responde_409(
    client: TestClient, db: Session, crear_usuario
) -> None:
    """HU-32: un vuelo cancelado responde 409 vuelo_cerrado."""
    iniciar_sesion_admin(client, crear_usuario)
    vuelo = crear_vuelo(db, salida=SALIDA, estado="cancelado")

    respuesta = client.post(ruta(vuelo.id), json={"motivo": "huelga"})

    assert respuesta.status_code == 409
    assert respuesta.json()["error"]["codigo"] == "vuelo_cerrado"
