"""Cancelación de un vuelo por fuerza mayor (HU-32, RF-20, RF-26, SUP-04, RNF-17).

La cancelación cierra el vuelo con su motivo, deja los tiquetes vendidos pendientes de decisión
durante 48 horas, anula las reservas sin pagar y lo audita. La vista previa cuenta lo mismo que
la cancelación hace.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DatosInvalidos, NoEncontrado
from app.core.security import Rol
from app.modules.auditoria.models import RegistroAuditoria
from app.modules.noticias import service as noticias_service
from app.modules.noticias.models import Noticia
from app.modules.reservas.tests.apoyo import cliente_verificado, tiquetes_de
from app.modules.reservas.tests.fabricas import (
    crear_compra,
    crear_reserva,
    crear_trayecto_completo,
)
from app.modules.vuelos import service
from app.modules.vuelos.models import Vuelo
from app.modules.vuelos.schemas import FuerzaMayorEntrada
from app.modules.vuelos.tests.fabricas import crear_promocion_bd, crear_vuelo

AHORA = datetime(2026, 10, 20, 15, 0, tzinfo=UTC)
SALIDA = datetime(2099, 1, 15, 10, 0, tzinfo=UTC)
PLAZO = timedelta(hours=48)


def entrada(motivo: str = "huelga", detalle: str | None = None) -> FuerzaMayorEntrada:
    return FuerzaMayorEntrada(motivo=motivo, detalle=detalle)


def _publicar_noticia(db: Session, vuelo: Vuelo) -> Noticia:
    """Deja una noticia del vuelo en el carrusel, como la deja HU-13."""
    noticias_service.publicar_noticia_vuelo(
        db,
        noticias_service.VueloPublicado(
            vuelo_id=vuelo.id,
            codigo=vuelo.codigo,
            origen=noticias_service.CiudadPublicada("PEI", "Pereira", "America/Bogota"),
            destino=noticias_service.CiudadPublicada("BOG", "Bogotá", "America/Bogota"),
            salida=vuelo.salida,
            precio_economica=vuelo.precio_economica,
            precio_primera=vuelo.precio_primera,
            imagen_url="https://example.com/vuelo.png",
        ),
    )
    return db.scalars(select(Noticia).order_by(Noticia.id.desc())).first()


def test_hu32_la_vista_previa_cuenta_lo_mismo_que_cancela(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32: la vista previa cuenta los tiquetes y las reservas afectados, y la cancelación
    mueve exactamente esos."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_previo")
    vuelo = crear_vuelo(db, salida=SALIDA)
    crear_compra(db, cliente.id, vuelo, cantidad=2)
    crear_reserva(db, cliente.id, vuelo)

    vista = service.vista_previa_de_fuerza_mayor(db, vuelo.id, ahora=AHORA)

    assert vista.tiquetes_afectados == 2
    assert vista.reservas_anuladas == 1
    assert vista.decidir_hasta == AHORA + PLAZO

    admin = crear_usuario(Rol.ADMIN)
    aplicada = service.cancelar_por_fuerza_mayor(
        db, vuelo.id, entrada(), usuario_id=admin.id, ahora=AHORA
    )
    assert aplicada.tiquetes_afectados == vista.tiquetes_afectados
    assert aplicada.reservas_anuladas == vista.reservas_anuladas
    assert aplicada.decidir_hasta == vista.decidir_hasta


def test_hu32_el_vuelo_inexistente_responde_no_encontrado(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32: la vista previa y la cancelación de un vuelo que no existe dan 404 no_encontrado."""
    with pytest.raises(NoEncontrado):
        service.vista_previa_de_fuerza_mayor(db, 404_404, ahora=AHORA)

    with pytest.raises(NoEncontrado):
        service.cancelar_por_fuerza_mayor(
            db, 404_404, entrada(), usuario_id=crear_usuario(Rol.ADMIN).id, ahora=AHORA
        )


@pytest.mark.parametrize("estado", ["cancelado", "realizado"])
def test_hu32_un_vuelo_cerrado_no_se_cancela(
    db: Session, crear_usuario: Callable[..., Any], estado: str
) -> None:
    """HU-32: un vuelo realizado o ya cancelado responde `vuelo_cerrado` (409)."""
    admin = crear_usuario(Rol.ADMIN)
    vuelo = crear_vuelo(db, salida=SALIDA, estado=estado)

    with pytest.raises(service.VueloCerrado) as error:
        service.cancelar_por_fuerza_mayor(db, vuelo.id, entrada(), usuario_id=admin.id, ahora=AHORA)
    assert error.value.codigo == "vuelo_cerrado"

    with pytest.raises(service.VueloCerrado):
        service.vista_previa_de_fuerza_mayor(db, vuelo.id, ahora=AHORA)


def test_hu32_un_vuelo_que_ya_salio_no_se_cancela(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32: un vuelo que ya salió tampoco se cancela, aunque siga como programado."""
    admin = crear_usuario(Rol.ADMIN)
    vuelo = crear_vuelo(db, salida=AHORA - timedelta(minutes=5))

    with pytest.raises(service.VueloCerrado):
        service.cancelar_por_fuerza_mayor(db, vuelo.id, entrada(), usuario_id=admin.id, ahora=AHORA)


def test_hu32_cancelar_cierra_el_vuelo_y_lo_deja_pendiente_de_decision(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · RF-20: el vuelo queda cancelado con su motivo y detalle, ningún tiquete queda
    activo, los vendidos pasan a `pendiente_decision` con 48 horas y las reservas se anulan."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_cancela")
    admin = crear_usuario(Rol.ADMIN)
    vuelo = crear_vuelo(db, salida=SALIDA)
    compra = crear_compra(db, cliente.id, vuelo, cantidad=2)
    reserva = crear_reserva(db, cliente.id, vuelo)

    aplicada = service.cancelar_por_fuerza_mayor(
        db,
        vuelo.id,
        entrada("desastre_natural", "  Inundaciones en la pista.  "),
        usuario_id=admin.id,
        ahora=AHORA,
    )

    assert vuelo.estado == "cancelado"
    assert vuelo.motivo_cancelacion == "desastre_natural"
    assert vuelo.detalle_cancelacion == "Inundaciones en la pista."
    assert vuelo.cancelado_en == AHORA
    assert aplicada.tiquetes_afectados == 2
    assert aplicada.reservas_anuladas == 1
    assert aplicada.decidir_hasta == AHORA + PLAZO

    for tiquete in tiquetes_de(db, compra):
        assert tiquete.estado == "pendiente_decision"
        assert tiquete.decidir_hasta == AHORA + PLAZO
        # RF-20: la hora de la fuerza mayor vive en el vuelo, no en el tiquete.
        assert tiquete.cancelado_en is None
    for tiquete in tiquetes_de(db, reserva):
        assert tiquete.estado == "cancelado"
    assert reserva.estado == "cancelada"


def test_hu32_cierra_las_promociones_y_retira_las_noticias(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · HU-16: las promociones del vuelo quedan canceladas y sus noticias salen del
    carrusel, igual que en una cancelación sin ventas."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_promo")
    admin = crear_usuario(Rol.ADMIN)
    vuelo = crear_vuelo(db, salida=SALIDA)
    noticia = _publicar_noticia(db, vuelo)
    promocion = crear_promocion_bd(db, vuelo)
    crear_compra(db, cliente.id, vuelo)

    aplicada = service.cancelar_por_fuerza_mayor(
        db, vuelo.id, entrada(), usuario_id=admin.id, ahora=AHORA
    )

    assert promocion.estado == "cancelada"
    assert noticia.vigente is False
    assert aplicada.tiquetes_afectados == 1


def test_hu32_rf26_la_cancelacion_queda_en_la_auditoria(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · RF-26 · RNF-16: queda la auditoría `vuelo.cancelar_fuerza_mayor` con el motivo,
    los tiquetes afectados y las reservas anuladas."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_audita")
    admin = crear_usuario(Rol.ADMIN)
    vuelo = crear_vuelo(db, salida=SALIDA)
    crear_compra(db, cliente.id, vuelo)
    crear_reserva(db, cliente.id, vuelo)

    service.cancelar_por_fuerza_mayor(
        db,
        vuelo.id,
        entrada("obstruccion_pista", "Pista bloqueada."),
        usuario_id=admin.id,
        ahora=AHORA,
    )

    registro = db.scalars(
        select(RegistroAuditoria).where(RegistroAuditoria.accion == "vuelo.cancelar_fuerza_mayor")
    ).one()
    assert registro.entidad == "vuelo"
    assert registro.entidad_id == vuelo.id
    assert registro.usuario_id == admin.id
    assert registro.antes == {"estado": "programado"}
    assert registro.despues == {
        "estado": "cancelado",
        "motivo": "obstruccion_pista",
        "detalle": "Pista bloqueada.",
        "tiquetes_afectados": 1,
        "reservas_anuladas": 1,
        "promociones_canceladas": [],
        "decidir_hasta": (AHORA + PLAZO).isoformat(),
    }


@pytest.mark.parametrize("detalle", [None, "", "   "])
def test_hu32_el_motivo_otro_exige_el_detalle(
    db: Session, crear_usuario: Callable[..., Any], detalle: str | None
) -> None:
    """HU-32 · RF-20: con el motivo «otro», el detalle es obligatorio (422 campos.detalle)."""
    admin = crear_usuario(Rol.ADMIN)
    vuelo = crear_vuelo(db, salida=SALIDA)

    with pytest.raises(DatosInvalidos) as error:
        service.cancelar_por_fuerza_mayor(
            db, vuelo.id, entrada("otro", detalle), usuario_id=admin.id, ahora=AHORA
        )
    assert error.value.campos == {"detalle": "Describe el motivo para los pasajeros."}


def test_hu32_el_404_y_el_409_van_antes_que_el_detalle(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32: el orden del contrato es 404, 409 y 422: un vuelo inexistente o cerrado responde
    eso aunque además le falte el detalle a «otro»."""
    admin = crear_usuario(Rol.ADMIN)

    with pytest.raises(NoEncontrado):
        service.cancelar_por_fuerza_mayor(
            db, 404_404, entrada("otro"), usuario_id=admin.id, ahora=AHORA
        )

    vuelo = crear_vuelo(db, salida=SALIDA, estado="cancelado")
    with pytest.raises(service.VueloCerrado):
        service.cancelar_por_fuerza_mayor(
            db, vuelo.id, entrada("otro"), usuario_id=admin.id, ahora=AHORA
        )


def test_rf20_la_ida_cancelada_no_toca_el_regreso(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-20 · HU-32: si se cancela la ida de un trayecto completo, el tiquete del regreso sigue
    comprado hasta que el cliente decida (HU-33)."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_trayecto")
    admin = crear_usuario(Rol.ADMIN)
    ida = crear_vuelo(db, salida=SALIDA)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=2))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")

    aplicada = service.cancelar_por_fuerza_mayor(
        db, ida.id, entrada(), usuario_id=admin.id, ahora=AHORA
    )

    assert aplicada.tiquetes_afectados == 1
    estados = {tiquete.vuelo_id: tiquete.estado for tiquete in tiquetes_de(db, compra)}
    assert estados == {ida.id: "pendiente_decision", regreso.id: "comprado"}
    assert compra.estado == "activa"


def test_rf20_fuerza_mayor_de_devuelve_el_motivo_de_cada_vuelo(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """HU-32 · HU-33: `fuerza_mayor_de` entrega el motivo, el detalle y la hora a la decisión; un
    vuelo cancelado sin fuerza mayor no aparece."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_motivo")
    admin = crear_usuario(Rol.ADMIN)
    con_motivo = crear_vuelo(db, salida=SALIDA)
    crear_compra(db, cliente.id, con_motivo)
    sin_motivo = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA)

    service.cancelar_por_fuerza_mayor(
        db, con_motivo.id, entrada("protesta", "Bloqueos."), usuario_id=admin.id, ahora=AHORA
    )
    service.cancelar_vuelo(db, sin_motivo.id, usuario_id=admin.id, ahora=AHORA)

    motivos = service.fuerza_mayor_de(db, [con_motivo.id, sin_motivo.id])

    assert set(motivos) == {con_motivo.id}
    assert motivos[con_motivo.id].motivo == "protesta"
    assert motivos[con_motivo.id].detalle == "Bloqueos."
    assert motivos[con_motivo.id].cancelado_en == AHORA
    assert service.fuerza_mayor_de(db, []) == {}


def test_rf20_cancelar_el_regreso_deja_pendiente_solo_ese_tiquete(
    db: Session, crear_usuario: Callable[..., Any]
) -> None:
    """RF-20 · HU-32: si el cancelado es el regreso, solo ese tiquete queda pendiente y la ida
    sigue comprada."""
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_regreso_fm")
    admin = crear_usuario(Rol.ADMIN)
    ida = crear_vuelo(db, salida=SALIDA)
    regreso = crear_vuelo(db, origen="BOG", destino="PEI", salida=SALIDA + timedelta(days=2))
    compra = crear_trayecto_completo(db, cliente.id, ida, regreso, estado="activa")

    aplicada = service.cancelar_por_fuerza_mayor(
        db, regreso.id, entrada(), usuario_id=admin.id, ahora=AHORA
    )

    assert aplicada.tiquetes_afectados == 1
    estados = {tiquete.vuelo_id: tiquete.estado for tiquete in tiquetes_de(db, compra)}
    assert estados == {ida.id: "comprado", regreso.id: "pendiente_decision"}
    assert compra.estado == "activa"


def test_rnf23_el_plazo_sale_de_la_configuracion(
    db: Session, crear_usuario: Callable[..., Any], cambiar_reglas: Callable[..., Any]
) -> None:
    """HU-32 · RF-20 · RNF-23: las horas para decidir salen de `core/config.py`; la vista previa
    y la cancelación usan el mismo plazo."""
    cambiar_reglas(plazo_decision_fuerza_mayor_horas=24)
    cliente = cliente_verificado(db, crear_usuario, nombre_usuario="cliente_plazo")
    admin = crear_usuario(Rol.ADMIN)
    vuelo = crear_vuelo(db, salida=SALIDA)
    crear_compra(db, cliente.id, vuelo)

    vista = service.vista_previa_de_fuerza_mayor(db, vuelo.id, ahora=AHORA)
    aplicada = service.cancelar_por_fuerza_mayor(
        db, vuelo.id, entrada(), usuario_id=admin.id, ahora=AHORA
    )

    assert vista.decidir_hasta == AHORA + timedelta(hours=24)
    assert aplicada.decidir_hasta == AHORA + timedelta(hours=24)
