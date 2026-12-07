"""Correo semanal de recomendaciones (HU-45; RF-63, SUP-33, SUP-34, RNF-21).

Cada test cita el criterio de aceptación que cubre. La tarea se llama directamente con el
fixture `db` y un `ahora` fijo, como pide la skill. El envío real lo hace `core.enviar_correos`;
aquí se prueba el encolado, la marca del envío y el reintento con `smtp_falso`.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import mail
from app.core.config import get_settings
from app.core.db import CorreoEnCola
from app.core.planificador import planificador
from app.core.testing import SmtpFalso
from app.modules.recomendacion import correo, service
from app.modules.recomendacion.service import ResultadoRecomendacion, VueloRecomendado
from app.modules.recomendacion.tests.apoyo import AHORA, buscar, cliente, vuelo
from app.modules.usuarios import service as usuarios_service


def _cliente(db: Session, crear_usuario: Any, nombre: str = "cliente_correo") -> Any:
    """Cliente con correo verificado: requisito de `destinatarios_recomendaciones` (RF-63)."""
    cli = cliente(crear_usuario, nombre)
    cli.email_verificado = True
    db.flush()
    return cli


def _tres_busquedas(db: Session, cli: Any) -> None:
    """SUP-34: tres búsquedas ya son historial suficiente."""
    for _ in range(3):
        buscar(db, cli, origen="PEI", destino="BOG")


def _correos(db: Session, email: str | None = None) -> list[CorreoEnCola]:
    consulta = select(CorreoEnCola).order_by(CorreoEnCola.id)
    if email is not None:
        consulta = consulta.where(CorreoEnCola.destinatario == email)
    return list(db.scalars(consulta))


def _vuelo_recomendado(**cambios: Any) -> VueloRecomendado:
    """Recomendación conocida para probar el formato sin depender de la puntuación."""
    datos: dict[str, Any] = {
        "vuelo_id": 76,
        "codigo": "STA-00076",
        "tipo": "nacional",
        "origen": "PEI",
        "origen_nombre": "Pereira",
        "origen_zona_horaria": "America/Bogota",
        "destino": "MIA",
        "destino_nombre": "Miami",
        "destino_zona_horaria": "America/New_York",
        "salida": datetime(2027, 11, 15, 14, 30, tzinfo=UTC),
        "clase": "economica",
        "precio_base": 1_980_000,
        "precio_vigente": 1_584_000,
        "porcentaje_descuento": 20,
        "dimension": "destino",
        "motivo": "Porque sueles volar a Miami.",
        "llegada": datetime(2027, 11, 15, 19, 30, tzinfo=UTC),
        "disponibles": 12,
    }
    datos.update(cambios)
    return VueloRecomendado(**datos)


def test_hu45_envia_una_vez_por_semana_y_dos_corridas_no_duplican_el_correo(
    db: Session, crear_usuario: Any
) -> None:
    """HU-45: un cliente con historial y el correo activo lo recibe una vez por semana;
    correr la tarea dos veces seguidas no envía dos correos."""
    cli = _cliente(db, crear_usuario)
    _tres_busquedas(db, cli)
    vuelo(db, dias=10)

    assert correo.enviar_correos_semanales(db, AHORA) == 1
    assert cli.ultimo_correo_recomendaciones_en == AHORA
    assert len(_correos(db, cli.email)) == 1

    assert correo.enviar_correos_semanales(db, AHORA) == 0
    assert correo.enviar_correos_semanales(db, AHORA + timedelta(hours=6)) == 0
    assert len(_correos(db, cli.email)) == 1

    # A los 7 días vuelve a tocar (los 7 días los filtra destinatarios_recomendaciones).
    assert correo.enviar_correos_semanales(db, AHORA + timedelta(days=7)) == 1
    assert len(_correos(db, cli.email)) == 2


def test_hu45_un_cliente_que_desactiva_el_correo_no_lo_vuelve_a_recibir(
    db: Session, crear_usuario: Any
) -> None:
    """HU-45 · RF-63: al desactivar la preferencia deja de llegarle el correo."""
    cli = _cliente(db, crear_usuario)
    _tres_busquedas(db, cli)
    vuelo(db, dias=10)
    assert correo.enviar_correos_semanales(db, AHORA) == 1

    usuarios_service.cambiar_suscripcion(db, cli.id, recomendaciones=False)

    assert correo.enviar_correos_semanales(db, AHORA + timedelta(days=7)) == 0
    assert len(_correos(db, cli.email)) == 1


def test_hu45_sup34_un_cliente_sin_historial_suficiente_no_recibe_el_correo(
    db: Session, crear_usuario: Any
) -> None:
    """HU-45 · SUP-34: sin historial suficiente no hay recomendaciones ni correo."""
    cli = _cliente(db, crear_usuario)
    for _ in range(2):  # menos de 3 búsquedas y ninguna compra o reserva
        buscar(db, cli, origen="PEI", destino="BOG")
    vuelo(db, dias=10)

    assert correo.enviar_correos_semanales(db, AHORA) == 0
    assert _correos(db) == []
    assert cli.ultimo_correo_recomendaciones_en is None


def test_hu45_el_correo_trae_las_mismas_recomendaciones_que_s29_con_motivo_y_enlace(
    db: Session, crear_usuario: Any
) -> None:
    """HU-45: el correo trae las mismas recomendaciones que S29, con su motivo y el enlace a
    cada vuelo, y cierra con el enlace al perfil."""
    cli = _cliente(db, crear_usuario)
    _tres_busquedas(db, cli)
    vuelo(db, dias=3)
    vuelo(db, dias=4)

    s29 = service.recomendaciones_de(db, cli.id, ahora=AHORA)
    assert s29.estado == "con_recomendaciones"

    assert correo.enviar_correos_semanales(db, AHORA) == 1
    (fila,) = _correos(db, cli.email)
    base = get_settings().frontend_url.rstrip("/")

    assert fila.asunto == correo.ASUNTO
    for recomendacion in s29.recomendaciones:
        assert recomendacion.codigo in fila.texto
        assert recomendacion.motivo in fila.texto
        assert f"{base}/vuelos/{recomendacion.vuelo_id}" in fila.texto
        assert f"{base}/vuelos/{recomendacion.vuelo_id}" in fila.html
    assert f"{base}/perfil" in fila.texto
    assert "Puedes desactivar este correo en tu perfil" in fila.texto


def test_hu45_el_correo_formatea_fechas_horas_y_dinero_en_espanol_de_colombia(
    db: Session, crear_usuario: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """HU-45: salida en hora local `dd/mm/aaaa` y 24 h, precio COP con punto de miles."""
    cli = _cliente(db, crear_usuario)
    resultado = ResultadoRecomendacion(
        estado="con_recomendaciones", recomendaciones=[_vuelo_recomendado()]
    )
    monkeypatch.setattr(service, "recomendaciones_de", lambda *args, **kwargs: resultado)

    assert correo.enviar_correos_semanales(db, AHORA) == 1
    (fila,) = _correos(db, cli.email)

    assert "15/11/2027" in fila.texto
    assert "09:30" in fila.texto  # 14:30 UTC = 09:30 en Bogotá
    assert "(hora local de Pereira)" in fila.texto
    assert "Clase económica" in fila.texto
    assert "$ 1.584.000 (antes $ 1.980.000, 20 % menos)" in fila.texto
    assert "Porque sueles volar a Miami." in fila.texto
    assert fila.html is not None
    assert "09:30" in fila.html


def test_hu45_no_encola_correo_si_no_hay_recomendaciones(
    db: Session, crear_usuario: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """HU-45, decisión 11: solo se envía si hay recomendaciones; `sin_vuelos` no marca."""
    cli = _cliente(db, crear_usuario)
    monkeypatch.setattr(
        service,
        "recomendaciones_de",
        lambda *args, **kwargs: ResultadoRecomendacion(estado="sin_vuelos", recomendaciones=[]),
    )

    assert correo.enviar_correos_semanales(db, AHORA) == 0
    assert _correos(db) == []
    assert cli.ultimo_correo_recomendaciones_en is None


def test_rnf21_si_el_smtp_falla_el_correo_queda_en_cola_y_no_se_marca_dos_veces(
    db: Session, crear_usuario: Any, smtp_falso: SmtpFalso
) -> None:
    """RNF-21: con el SMTP caído el correo queda pendiente y se reintenta; la tarea no lo
    vuelve a encolar ni lo marca otra vez."""
    cli = _cliente(db, crear_usuario)
    _tres_busquedas(db, cli)
    vuelo(db, dias=10)
    smtp_falso.sin_conexion = True

    assert correo.enviar_correos_semanales(db, AHORA) == 1
    assert mail.enviar_pendientes(db, AHORA) == 0
    (fila,) = _correos(db, cli.email)
    assert fila.estado == "pendiente"
    assert fila.intentos == 1
    assert fila.ultimo_error

    # La tarea corre de nuevo: ni otro correo ni otra marca.
    assert correo.enviar_correos_semanales(db, AHORA) == 0
    assert len(_correos(db, cli.email)) == 1
    assert cli.ultimo_correo_recomendaciones_en == AHORA

    smtp_falso.sin_conexion = False
    assert mail.enviar_pendientes(db, AHORA + timedelta(minutes=2)) == 1
    assert fila.estado == "enviado"
    (mensaje,) = smtp_falso.enviados
    assert str(mensaje["To"]) == cli.email
    assert str(mensaje["Subject"]) == correo.ASUNTO


def test_la_tarea_del_correo_semanal_esta_registrada() -> None:
    """HU-45 · RNF-18: la tarea existe con su nombre único y corre cada hora."""
    assert correo.NOMBRE_TAREA == "recomendacion.enviar_correo_semanal"
    assert correo.NOMBRE_TAREA in planificador.tareas
    assert planificador._tareas[correo.NOMBRE_TAREA].cada == timedelta(hours=1)


def test_un_rollback_no_deja_correos_ni_marca_al_cliente(db: Session, crear_usuario: Any) -> None:
    """HU-45 · RNF-17: el correo y la marca viven en la transacción de la tarea."""
    cli = _cliente(db, crear_usuario)
    _tres_busquedas(db, cli)
    vuelo(db, dias=10)
    assert correo.enviar_correos_semanales(db, AHORA) == 1

    db.rollback()

    assert _correos(db) == []
    assert cli.ultimo_correo_recomendaciones_en is None
