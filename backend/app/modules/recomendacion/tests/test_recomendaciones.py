"""RF-62, HU-44: qué vuelos se recomiendan, en qué orden y con qué motivo."""

from datetime import timedelta
from typing import Any, get_args

import pytest
from sqlalchemy.orm import Session

from app.modules.recomendacion.schemas import DimensionPerfil
from app.modules.recomendacion.service import (
    ResultadoRecomendacion,
    _texto_motivo,
    recomendaciones_de,
)
from app.modules.recomendacion.tests.apoyo import (
    AHORA,
    buscar,
    cliente,
    comprar,
    reservar,
    vuelo,
)
from app.modules.reservas.tests.fabricas import crear_compra
from app.modules.vuelos.tests.fabricas import crear_promocion_bd


def _tres_busquedas(db: Session, cli: Any, **filtros: Any) -> None:
    for _ in range(3):
        buscar(db, cli, **filtros)


def test_rf62_hu44_entre_1_y_4_de_vuelos_futuros_con_cupo_y_a_la_venta(
    db: Session, crear_usuario: Any
):
    """HU-44 · RF-62: solo vuelos programados, futuros, a la venta y con cupo; máximo 4."""
    cli = cliente(crear_usuario)
    otro = cliente(crear_usuario, "reco_otro")
    _tres_busquedas(db, cli, origen="PEI", destino="BOG")
    # Los inválidos salen antes que los válidos: si no se filtraran, ocuparían el top 4.
    vuelo(db, dias=2, estado="cancelado")
    vuelo(db, salida=AHORA - timedelta(days=1), estado="realizado")
    vuelo(db, salida=AHORA - timedelta(hours=2))
    vuelo(db, salida=AHORA + timedelta(minutes=30))  # dentro del límite de venta nacional
    lleno = vuelo(db, dias=1, capacidad_primera=1, capacidad_economica=1)
    comprar(db, otro, lleno, clase="primera")
    comprar(db, otro, lleno, clase="economica")
    validos = [vuelo(db, dias=d) for d in (3, 4, 5, 6, 7)]

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert resultado.estado == "con_recomendaciones"
    assert 1 <= len(resultado.recomendaciones) <= 4
    assert [r.vuelo_id for r in resultado.recomendaciones] == [v.id for v in validos[:4]]
    for r in resultado.recomendaciones:
        assert r.salida > AHORA + timedelta(hours=1)
        assert r.disponibles > 0
        assert r.motivo.startswith("Porque ")
        assert r.dimension in get_args(DimensionPerfil)


def test_hu44_vuelo_comprado_o_reservado_no_aparece(db: Session, crear_usuario: Any):
    """HU-44: lo que el cliente ya reservó o compró no se le recomienda."""
    cli = cliente(crear_usuario)
    reservar(db, cli, vuelo(db, dias=5))
    comprar(db, cli, vuelo(db, dias=6))
    libre = vuelo(db, dias=7)

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert [r.vuelo_id for r in resultado.recomendaciones] == [libre.id]


def test_rf62_clase_sugerida_cambia_si_la_preferida_no_tiene_cupo(db: Session, crear_usuario: Any):
    """RF-62: si la clase preferida está llena se sugiere la otra."""
    cli = cliente(crear_usuario)
    otro = cliente(crear_usuario, "reco_otro")
    comprar(db, cli, vuelo(db, dias=20))
    candidato = vuelo(db, dias=10, capacidad_economica=1)
    comprar(db, otro, candidato)

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert len(resultado.recomendaciones) == 1
    assert resultado.recomendaciones[0].clase == "primera"
    assert resultado.recomendaciones[0].precio_base == 750_000


def test_rf62_motivo_por_ruta(db: Session, crear_usuario: Any):
    """RF-62: la ruta que el cliente suele volar explica la recomendación."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db, dias=20))
    vuelo(db, dias=10)

    recomendacion = recomendaciones_de(db, cli.id, ahora=AHORA).recomendaciones[0]

    assert recomendacion.dimension == "ruta"
    assert recomendacion.motivo == "Porque sueles volar de Pereira a Bogotá."


def test_rf62_motivo_por_destino(db: Session, crear_usuario: Any):
    """RF-62: sin ruta en común, el destino habitual explica la recomendación."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db, origen="BOG", destino="MDE", dias=20))
    comprar(db, cli, vuelo(db, origen="CLO", destino="MDE", dias=21))
    vuelo(db, origen="CTG", destino="MDE", dias=10)

    recomendacion = recomendaciones_de(db, cli.id, ahora=AHORA).recomendaciones[0]

    assert recomendacion.motivo == "Porque sueles volar a Medellín."


def test_rf62_motivo_por_franja(db: Session, crear_usuario: Any):
    """RF-62: la franja horaria habitual explica la recomendación."""
    cli = cliente(crear_usuario)
    noche = AHORA.replace(hour=1, minute=30)
    for dias, destino in ((20, "BOG"), (21, "MDE"), (22, "CLO")):
        comprar(db, cli, vuelo(db, destino=destino, salida=noche + timedelta(days=dias)))
    vuelo(db, origen="CTG", destino="SMR", salida=noche + timedelta(days=10))

    recomendacion = recomendaciones_de(db, cli.id, ahora=AHORA).recomendaciones[0]

    assert recomendacion.motivo == "Porque sueles volar en la noche."


def test_rf62_motivo_por_precio_con_y_sin_promocion(db: Session, crear_usuario: Any):
    """RF-62: quien busca precios bajos recibe primero el vuelo en promoción."""
    cli = cliente(crear_usuario)
    _tres_busquedas(db, cli, precio_max=500_000, orden="precio")
    # El de promoción sale después: gana por puntuación, no por el desempate de la salida.
    sin = vuelo(db, origen="CTG", destino="SMR", dias=10)
    con = vuelo(db, origen="CTG", destino="SMR", dias=11)
    crear_promocion_bd(
        db,
        con,
        porcentaje=20,
        clases=("economica",),
        inicio=AHORA - timedelta(days=1),
        fin=AHORA + timedelta(days=30),
    )

    primero, segundo = recomendaciones_de(db, cli.id, ahora=AHORA).recomendaciones

    assert primero.vuelo_id == con.id
    assert primero.porcentaje_descuento == 20
    assert primero.precio_vigente == 224_000
    assert primero.precio_base == 280_000
    assert primero.motivo == "Porque buscas precios bajos y este vuelo está en promoción."
    assert segundo.vuelo_id == sin.id
    assert segundo.motivo == "Porque buscas precios bajos."
    assert segundo.porcentaje_descuento is None


def test_rf62_sin_cupo_en_ninguna_clase_el_vuelo_se_descarta(db: Session, crear_usuario: Any):
    """RF-62: un vuelo sin sillas libres en ninguna clase no se recomienda."""
    cli = cliente(crear_usuario)
    otro = cliente(crear_usuario, "reco_otro")
    comprar(db, cli, vuelo(db, dias=20))
    lleno = vuelo(db, dias=10, capacidad_primera=1, capacidad_economica=1)
    comprar(db, otro, lleno, clase="economica")
    comprar(db, otro, lleno, clase="primera")

    assert recomendaciones_de(db, cli.id, ahora=AHORA) == ResultadoRecomendacion(
        estado="sin_vuelos", recomendaciones=[]
    )


def test_rf62_la_mayor_puntuacion_va_primero_aunque_salga_despues(db: Session, crear_usuario: Any):
    """RF-62: el orden es por puntuación; la salida solo desempata."""
    cli = cliente(crear_usuario)
    _tres_busquedas(db, cli, orden="fecha", origen="PEI", destino="BOG")
    menos_afin = vuelo(db, destino="MDE", dias=5)  # solo comparte el origen
    mas_afin = vuelo(db, dias=20)  # misma ruta

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert [r.vuelo_id for r in resultado.recomendaciones] == [mas_afin.id, menos_afin.id]


def test_rf62_un_precio_medio_no_basta_para_recomendar_por_precio(db: Session, crear_usuario: Any):
    """RF-61 · RF-62: ordenar por precio (el defecto) no es buscar precios bajos."""
    cli = cliente(crear_usuario)
    _tres_busquedas(db, cli, origen="PEI", destino="BOG")  # orden por defecto: precio
    vuelo(db, origen="CTG", destino="SMR", dias=10)

    assert recomendaciones_de(db, cli.id, ahora=AHORA).estado == "sin_vuelos"


def test_rf62_orden_por_puntuacion_y_desempate_por_salida(db: Session, crear_usuario: Any):
    """RF-62: con la misma puntuación gana el que sale antes."""
    cli = cliente(crear_usuario)
    _tres_busquedas(db, cli, origen="PEI", destino="BOG")
    lejano = vuelo(db, dias=20)
    cercano = vuelo(db, dias=5)
    medio = vuelo(db, dias=10)

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert [r.vuelo_id for r in resultado.recomendaciones] == [cercano.id, medio.id, lejano.id]


def test_rnf23_la_cantidad_maxima_sale_de_la_configuracion(
    db: Session, crear_usuario: Any, cambiar_reglas: Any
):
    """RNF-23 · SUP-33: la cantidad de recomendaciones es configurable (4 por defecto)."""
    cli = cliente(crear_usuario)
    _tres_busquedas(db, cli, origen="PEI", destino="BOG")
    for dias in range(3, 9):
        vuelo(db, dias=dias)

    assert len(recomendaciones_de(db, cli.id, ahora=AHORA).recomendaciones) == 4
    with cambiar_reglas(recomendaciones_max=2):
        assert len(recomendaciones_de(db, cli.id, ahora=AHORA).recomendaciones) == 2


def test_rf62_sin_vuelos_con_historial_pero_sin_candidatos(db: Session, crear_usuario: Any):
    """RF-62: con historial pero sin vuelos que recomendar, el estado es sin_vuelos."""
    cli = cliente(crear_usuario)
    comprar(db, cli, vuelo(db, dias=10))

    assert recomendaciones_de(db, cli.id, ahora=AHORA) == ResultadoRecomendacion(
        estado="sin_vuelos", recomendaciones=[]
    )


def test_rf62_un_vuelo_sin_afinidad_no_se_recomienda(db: Session, crear_usuario: Any):
    """RF-62: un vuelo sin ningún motivo verdadero no se recomienda."""
    cli = cliente(crear_usuario)
    _tres_busquedas(db, cli, origen="PEI", destino="BOG")
    vuelo(db, origen="CTG", destino="SMR", dias=10)

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert resultado.estado == "sin_vuelos"
    assert resultado.recomendaciones == []


_BASE: dict[str, Any] = {
    "origen": "Pereira",
    "destino": "Bogotá",
    "franja": "noche",
    "tipo_dia": "entre_semana",
    "clase": "economica",
    "con_promocion": False,
    "antelacion_dias": 15.0,
}


@pytest.mark.parametrize(
    ("dimension", "cambios", "esperado"),
    [
        ("destino", {}, "Porque sueles volar a Bogotá."),
        ("ruta", {}, "Porque sueles volar de Pereira a Bogotá."),
        ("origen", {}, "Porque sueles salir desde Pereira."),
        ("franja", {"franja": "manana"}, "Porque sueles volar en la mañana."),
        ("franja", {"franja": "madrugada"}, "Porque sueles volar en la madrugada."),
        ("dia_semana", {"tipo_dia": "fin_de_semana"}, "Porque sueles volar los fines de semana."),
        ("dia_semana", {}, "Porque sueles volar entre semana."),
        (
            "precio",
            {"con_promocion": True},
            "Porque buscas precios bajos y este vuelo está en promoción.",
        ),
        ("precio", {}, "Porque buscas precios bajos."),
        ("clase", {}, "Porque sueles viajar en económica."),
        ("clase", {"clase": "primera"}, "Porque sueles viajar en primera clase."),
        ("antelacion", {"antelacion_dias": 0.4}, "Porque sueles comprar con 1 día de antelación."),
        ("antelacion", {}, "Porque sueles comprar con 15 días de antelación."),
    ],
)
def test_rf62_plantillas_del_motivo(dimension: Any, cambios: dict[str, Any], esperado: str):
    """RF-62: el motivo sale de una plantilla por dimensión."""
    assert _texto_motivo(dimension, **{**_BASE, **cambios}) == esperado


def test_rf62_hay_una_plantilla_por_dimension():
    """RF-62: toda dimensión del contrato tiene su plantilla."""
    for dimension in get_args(DimensionPerfil):
        assert _texto_motivo(dimension, **_BASE).startswith("Porque ")


def test_rf62_la_compra_de_otro_cliente_no_excluye_vuelos_de_este(db: Session, crear_usuario: Any):
    """RF-62: las compras de otros clientes no excluyen vuelos de este cliente."""
    cli = cliente(crear_usuario)
    otro = cliente(crear_usuario, "reco_otro")
    comprar(db, cli, vuelo(db, dias=20))
    compartido = vuelo(db, dias=10)
    crear_compra(db, otro.id, compartido, estado="activa", pagada_en=AHORA - timedelta(days=1))

    resultado = recomendaciones_de(db, cli.id, ahora=AHORA)

    assert [r.vuelo_id for r in resultado.recomendaciones] == [compartido.id]
