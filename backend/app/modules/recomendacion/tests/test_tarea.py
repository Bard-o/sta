"""RF-61: actualización del perfil y tarea programada `recomendacion.actualizar_perfiles`."""

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.core.planificador import planificador
from app.modules.recomendacion.service import (
    NOMBRE_TAREA_ACTUALIZAR,
    actualizar_perfiles,
    perfil_de,
)
from app.modules.recomendacion.tests.apoyo import (
    AHORA,
    cliente,
    comprar,
    fila_de_perfil,
    vuelo,
)


def test_rf61_un_evento_nuevo_se_refleja_en_la_siguiente_lectura(db: Session, crear_usuario: Any):
    """RF-61: el perfil refleja un evento nuevo en la siguiente lectura."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db, destino="BOG"))
    assert "MDE" not in perfil_de(db, cli.id, ahora=AHORA).destinos

    comprar(db, cli, vuelo(db, destino="MDE", dias=12), pagada_en=AHORA + timedelta(hours=1))

    assert "MDE" in perfil_de(db, cli.id, ahora=AHORA + timedelta(hours=2)).destinos


def test_rf61_la_tarea_refresca_el_perfil_a_las_24_horas_y_es_idempotente(
    db: Session, crear_usuario: Any
):
    """RF-61: a las 24 horas la tarea recalcula; correrla dos veces no cambia nada."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db, destino="BOG"))
    perfil_de(db, cli.id, ahora=AHORA)
    comprar(db, cli, vuelo(db, destino="MDE", dias=12), pagada_en=AHORA + timedelta(hours=1))

    assert actualizar_perfiles(db, AHORA + timedelta(hours=23)) == 0
    assert "MDE" not in fila_de_perfil(db, cli.id).pesos["destino"]

    assert actualizar_perfiles(db, AHORA + timedelta(hours=24)) == 1
    fila = fila_de_perfil(db, cli.id)
    assert "MDE" in fila.pesos["destino"]
    assert fila.actualizado_en == AHORA + timedelta(hours=24)
    copia = (fila.pesos, fila.firma, fila.actualizado_en, fila.sensibilidad_precio)

    assert actualizar_perfiles(db, AHORA + timedelta(hours=24)) == 0
    fila = fila_de_perfil(db, cli.id)
    assert (fila.pesos, fila.firma, fila.actualizado_en, fila.sensibilidad_precio) == copia


def test_rf61_la_lectura_no_reescribe_un_perfil_sin_cambios(db: Session, crear_usuario: Any):
    """RF-61: leer dos veces sin eventos nuevos no vuelve a guardar el perfil."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db))

    perfil_de(db, cli.id, ahora=AHORA)
    perfil_de(db, cli.id, ahora=AHORA + timedelta(hours=1))

    assert fila_de_perfil(db, cli.id).actualizado_en == AHORA


def test_la_tarea_actualizar_perfiles_esta_registrada():
    """RF-61 · RNF-18: la tarea corre cada minuto y al arrancar."""
    assert NOMBRE_TAREA_ACTUALIZAR == "recomendacion.actualizar_perfiles"
    assert NOMBRE_TAREA_ACTUALIZAR in planificador.tareas
    assert planificador._tareas[NOMBRE_TAREA_ACTUALIZAR].cada == timedelta(minutes=1)
