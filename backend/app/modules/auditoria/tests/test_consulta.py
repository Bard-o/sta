"""HU-50, RF-26: la consulta de auditoría filtra, ordena y arma los resúmenes.

Cada test cita el criterio de aceptación o el requisito que cubre.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import Rol
from app.core.testing import CONTRASENA_TEST
from app.modules.auditoria.models import RegistroAuditoria
from app.modules.muro import service as muro_service
from app.modules.muro.tests.fabricas import cliente_muro, mensaje_muro
from app.modules.vuelos.tests.fabricas import crear_vuelo

RUTA = "/api/v1/auditoria"


def _entrar(client: TestClient, usuario: Any) -> None:
    respuesta = client.post(
        "/api/v1/auth/login",
        json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
    )
    assert respuesta.status_code == 200, respuesta.text


def _registro(
    db: Session,
    usuario_id: int,
    *,
    accion: str = "vuelo.crear",
    entidad: str = "vuelo",
    entidad_id: int = 1,
    antes: dict[str, Any] | None = None,
    despues: dict[str, Any] | None = None,
    creado_en: datetime | None = None,
) -> RegistroAuditoria:
    registro = RegistroAuditoria(
        usuario_id=usuario_id,
        accion=accion,
        entidad=entidad,
        entidad_id=entidad_id,
        antes=antes,
        despues=despues,
        creado_en=creado_en or datetime.now(UTC),
    )
    db.add(registro)
    db.flush()
    return registro


def _items(client: TestClient, **params: object) -> list[dict[str, Any]]:
    respuesta = client.get(RUTA, params={"por_pagina": 100, **params})
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["items"]


def test_hu50_combina_filtros_y_pagina_del_mas_reciente_al_mas_antiguo(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50: usuario, acción y fechas se combinan; el orden es descendente y pagina."""
    ana = crear_usuario(Rol.ADMIN, nombre_usuario="ana")
    beto = crear_usuario(Rol.ADMIN, nombre_usuario="beto")

    # 2026-09-30 en hora de Colombia: de 05:00 UTC a 04:59 UTC del día siguiente.
    _registro(
        db,
        ana.id,
        entidad_id=1,
        creado_en=datetime(2026, 9, 30, 4, 59, tzinfo=UTC),
    )
    primero = _registro(
        db,
        ana.id,
        entidad_id=2,
        creado_en=datetime(2026, 9, 30, 5, 0, tzinfo=UTC),
    )
    ultimo = _registro(
        db,
        ana.id,
        entidad_id=3,
        creado_en=datetime(2026, 10, 1, 4, 59, tzinfo=UTC),
    )
    _registro(
        db,
        ana.id,
        entidad_id=4,
        creado_en=datetime(2026, 10, 1, 5, 0, tzinfo=UTC),
    )
    _registro(
        db,
        ana.id,
        accion="vuelo.editar",
        entidad_id=5,
        creado_en=datetime(2026, 9, 30, 17, 0, tzinfo=UTC),
    )
    _registro(
        db,
        beto.id,
        entidad_id=6,
        creado_en=datetime(2026, 9, 30, 17, 0, tzinfo=UTC),
    )
    _entrar(client, ana)

    respuesta = client.get(
        RUTA,
        params={
            "usuario_id": ana.id,
            "accion": "vuelo.crear",
            "desde": "2026-09-30",
            "hasta": "2026-09-30",
            "por_pagina": 1,
        },
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["total"] == 2
    assert [item["id"] for item in cuerpo["items"]] == [ultimo.id]

    segunda = client.get(
        RUTA,
        params={
            "usuario_id": ana.id,
            "accion": "vuelo.crear",
            "desde": "2026-09-30",
            "hasta": "2026-09-30",
            "por_pagina": 1,
            "pagina": 2,
        },
    )

    assert [item["id"] for item in segunda.json()["items"]] == [primero.id]


def test_hu50_editar_el_precio_deja_el_antes_y_el_despues_visibles(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50 · RF-26: editar el precio deja el valor anterior y el nuevo en la consulta."""
    admin = crear_usuario(Rol.ADMIN, nombre_usuario="cruiz")
    vuelo = crear_vuelo(db)
    _registro(
        db,
        admin.id,
        accion="vuelo.editar",
        entidad_id=vuelo.id,
        antes={"precio_economica": 262_500},
        despues={"precio_economica": 280_000},
    )
    _entrar(client, admin)

    item = _items(client)[0]

    assert item["objeto"] == vuelo.codigo
    assert item["antes"] == {"precio_economica": 262_500}
    assert item["despues"] == {"precio_economica": 280_000}
    assert item["resumen_antes"] == "Precio económica $ 262.500"
    assert item["resumen_despues"] == "Precio económica $ 280.000"


def test_hu50_los_resumenes_de_vuelos_usan_la_hora_local(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50: «Pereira → Bogotá» y las horas salen en la zona local, no en UTC."""
    admin = crear_usuario(Rol.ADMIN, nombre_usuario="cruiz")
    vuelo = crear_vuelo(db, salida=datetime(2026, 12, 10, 11, 0, tzinfo=UTC))
    _registro(
        db,
        admin.id,
        accion="vuelo.crear",
        entidad_id=vuelo.id,
        despues={
            "codigo": vuelo.codigo,
            "tipo": "nacional",
            "origen": "PEI",
            "destino": "BOG",
            "salida": vuelo.salida.isoformat(),
        },
    )
    _registro(
        db,
        admin.id,
        accion="vuelo.editar",
        entidad_id=vuelo.id,
        antes={
            "salida": "2026-12-10T11:00:00+00:00",
            "llegada": "2026-12-10T11:50:00+00:00",
            "capacidad_primera": 25,
            "capacidad_economica": 125,
        },
        despues={
            "salida": "2026-12-10T12:00:00+00:00",
            "llegada": "2026-12-10T12:50:00+00:00",
            "capacidad_primera": 30,
            "capacidad_economica": 150,
        },
    )
    _entrar(client, admin)

    editado, creado = _items(client)

    assert creado["objeto"] == vuelo.codigo
    assert creado["resumen_antes"] is None
    assert creado["resumen_despues"] == "Pereira → Bogotá, 10/12/2026 06:00"
    assert editado["resumen_antes"] == (
        "Salida 10/12/2026 06:00; Llegada 10/12/2026 06:50; "
        "Sillas en primera 25; Sillas en económica 125"
    )
    assert editado["resumen_despues"] == (
        "Salida 10/12/2026 07:00; Llegada 10/12/2026 07:50; "
        "Sillas en primera 30; Sillas en económica 150"
    )


def test_hu50_las_etiquetas_de_vuelo_editar_cubren_el_catalogo(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50: cada campo de `vuelo.editar` usa la etiqueta del contrato, en su orden."""
    admin = crear_usuario(Rol.ADMIN, nombre_usuario="cruiz")
    vuelo = crear_vuelo(db)
    _registro(
        db,
        admin.id,
        accion="vuelo.editar",
        entidad_id=vuelo.id,
        antes={
            "codigo": "STA-00001",
            "tipo": "nacional",
            "origen": "PEI",
            "destino": "BOG",
            "salida": "2026-12-10T11:00:00+00:00",
            "llegada": "2026-12-10T11:50:00+00:00",
            "duracion_minutos": 50,
            "precio_economica": 262_500,
            "precio_primera": 720_000,
            "capacidad_primera": 25,
            "capacidad_economica": 125,
            "estado": "programado",
        },
        despues={
            "codigo": "STA-00002",
            "tipo": "internacional",
            "origen": "PEI",
            "destino": "BOG",
            "salida": "2026-12-10T12:00:00+00:00",
            "llegada": "2026-12-10T13:10:00+00:00",
            "duracion_minutos": 70,
            "precio_economica": 280_000,
            "precio_primera": 750_000,
            "capacidad_primera": 30,
            "capacidad_economica": 150,
            "estado": "programado",
        },
    )
    _entrar(client, admin)

    item = _items(client)[0]

    assert item["resumen_antes"] == (
        "Código STA-00001; Tipo Nacional; Origen Pereira; Destino Bogotá; "
        "Salida 10/12/2026 06:00; Llegada 10/12/2026 06:50; Duración 50 min; "
        "Precio económica $ 262.500; Precio primera $ 720.000; "
        "Sillas en primera 25; Sillas en económica 125; Estado Programado"
    )
    assert item["resumen_despues"] == (
        "Código STA-00002; Tipo Internacional; Origen Pereira; Destino Bogotá; "
        "Salida 10/12/2026 07:00; Llegada 10/12/2026 08:10; Duración 1 h 10 min; "
        "Precio económica $ 280.000; Precio primera $ 750.000; "
        "Sillas en primera 30; Sillas en económica 150; Estado Programado"
    )


def test_hu50_los_resumenes_de_cancelaciones_y_promociones(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50: cancelar y crear promociones muestran el estado y la vigencia del contrato."""
    admin = crear_usuario(Rol.ADMIN, nombre_usuario="cruiz")
    vuelo = crear_vuelo(db)
    _registro(
        db,
        admin.id,
        accion="vuelo.cancelar",
        entidad_id=vuelo.id,
        antes={"estado": "programado"},
        despues={"estado": "cancelado"},
    )
    _registro(
        db,
        admin.id,
        accion="vuelo.cancelar_fuerza_mayor",
        entidad_id=vuelo.id,
        antes={"estado": "programado"},
        despues={
            "estado": "cancelado",
            "motivo": "obstruccion_pista",
            "detalle": "Pista cerrada",
        },
    )
    _registro(
        db,
        admin.id,
        accion="promocion.crear",
        entidad="promocion",
        entidad_id=1,
        despues={
            "vuelo_id": vuelo.id,
            "porcentaje": 40,
            "clases": ["economica", "primera"],
            "inicio": "2026-10-01T05:00:00+00:00",
            "fin": "2026-10-04T05:00:00+00:00",
            "estado": "programada",
        },
    )
    _entrar(client, admin)

    promocion, fuerza_mayor, cancelado = _items(client)

    assert cancelado["resumen_antes"] == "Programado"
    assert cancelado["resumen_despues"] == "Cancelado"
    assert fuerza_mayor["resumen_antes"] == "Programado"
    assert fuerza_mayor["resumen_despues"] == (
        "Cancelado. Motivo: Obstrucción de pista. Pista cerrada"
    )
    assert promocion["objeto"] == vuelo.codigo
    assert promocion["resumen_antes"] is None
    assert promocion["resumen_despues"] == "40 %, económica y primera, 01/10/2026 a 04/10/2026"


def test_hu50_los_resumenes_de_administradores(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50: invitar, reenviar, desactivar y reactivar muestran el estado del administrador."""
    root = crear_usuario(Rol.ROOT, nombre_usuario="root")
    _registro(
        db,
        root.id,
        accion="administrador.crear",
        entidad="usuario",
        entidad_id=1,
        despues={
            "nombre_usuario": "jtorres",
            "email": "jorge.torres@avianco.test",
            "estado": "invitacion_pendiente",
        },
    )
    _registro(
        db,
        root.id,
        accion="administrador.reenviar_invitacion",
        entidad="usuario",
        entidad_id=1,
        despues={
            "nombre_usuario": "jtorres",
            "email": "jorge.torres@avianco.test",
            "estado": "invitacion_pendiente",
        },
    )
    _registro(
        db,
        root.id,
        accion="administrador.desactivar",
        entidad="usuario",
        entidad_id=2,
        antes={"nombre_usuario": "mlopez", "estado": "activo"},
        despues={"nombre_usuario": "mlopez", "estado": "inactivo"},
    )
    _registro(
        db,
        root.id,
        accion="administrador.reactivar",
        entidad="usuario",
        entidad_id=2,
        antes={"nombre_usuario": "mlopez", "estado": "inactivo"},
        despues={"nombre_usuario": "mlopez", "estado": "activo"},
    )
    _entrar(client, root)

    reactivado, desactivado, reenviado, creado = _items(client)

    assert creado["objeto"] == "jtorres"
    assert creado["resumen_antes"] is None
    assert creado["resumen_despues"] == "Invitación enviada a jorge.torres@avianco.test"
    assert reenviado["resumen_despues"] == "Invitación enviada a jorge.torres@avianco.test"
    assert (desactivado["resumen_antes"], desactivado["resumen_despues"]) == (
        "Activo",
        "Inactivo",
    )
    assert (reactivado["resumen_antes"], reactivado["resumen_despues"]) == (
        "Inactivo",
        "Activo",
    )


def test_hu50_muro_responder_muestra_el_muro_del_cliente(
    db: Session,
    client: TestClient,
    crear_usuario: Callable[..., Any],
    monkeypatch,
):
    """HU-50: la respuesta del muro se muestra como «Muro de {cliente}», recortada a 80."""
    admin = crear_usuario(Rol.ADMIN, nombre_usuario="cruiz")
    cliente = cliente_muro(db, crear_usuario, nombre_usuario="lauragomez")
    mensaje = mensaje_muro(db, cliente.id)
    texto = "Laura, lamentamos el retraso. Revisamos el caso y te escribimos con la respuesta."
    _registro(
        db,
        admin.id,
        accion="muro.responder",
        entidad="mensaje_muro",
        entidad_id=mensaje.id,
        despues={"respuesta_id": 1, "texto": texto},
    )
    # La función pública de `muro` llega con el contrato de la iteración 4 (@pandi-5).
    monkeypatch.setattr(
        muro_service,
        "clientes_de_mensajes",
        lambda _db, _ids: {mensaje.id: cliente.id},
        raising=False,
    )
    _entrar(client, admin)

    item = _items(client)[0]

    assert item["objeto"] == "Muro de Laura Gómez"
    assert item["resumen_antes"] is None
    assert item["resumen_despues"] == f"«{texto[:80]}…»"


def test_hu50_si_no_se_puede_resolver_el_objeto_usa_el_generico(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50: si el objeto no existe, se muestra «{entidad} {entidad_id}»."""
    admin = crear_usuario(Rol.ADMIN, nombre_usuario="cruiz")
    _registro(db, admin.id, accion="vuelo.editar", entidad_id=999_999)
    _registro(
        db,
        admin.id,
        accion="promocion.crear",
        entidad="promocion",
        entidad_id=7,
        despues={"vuelo_id": 999_999, "porcentaje": 20, "clases": ["economica"]},
    )
    _entrar(client, admin)

    promocion, editado = _items(client)

    assert editado["objeto"] == "vuelo 999999"
    assert promocion["objeto"] == "promocion 7"


def test_hu50_usuarios_del_filtro_solo_con_registros_y_ordenados(
    db: Session, client: TestClient, crear_usuario: Callable[..., Any]
):
    """HU-50: el filtro de usuario solo trae cuentas con registros, por nombre de usuario."""
    zulu = crear_usuario(Rol.ADMIN, nombre_usuario="zulu")
    alfa = crear_usuario(Rol.ADMIN, nombre_usuario="alfa")
    root = crear_usuario(Rol.ROOT, nombre_usuario="root")
    _registro(db, zulu.id)
    _registro(db, alfa.id)
    _registro(db, root.id)
    crear_usuario(Rol.ADMIN, nombre_usuario="sin_registros")
    _entrar(client, alfa)

    respuesta = client.get(f"{RUTA}/usuarios")

    assert respuesta.status_code == 200
    usuarios = respuesta.json()
    assert [usuario["nombre_usuario"] for usuario in usuarios] == ["alfa", "root", "zulu"]
    assert [usuario["nombre"] for usuario in usuarios] == ["alfa", "root", "zulu"]
    assert {usuario["rol"] for usuario in usuarios} == {"admin", "root"}
