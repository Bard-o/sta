"""Contrato de las recomendaciones (docs/api/iteracion-4.md, HU-44).

El motivo sale de una plantilla según la dimensión del perfil que más aportó, nunca del modelo
de lenguaje (RF-62). La cantidad máxima es configurable (RNF-23), así que `recomendaciones` no
lleva `max_length`.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Clase = Literal["economica", "primera"]
TipoVuelo = Literal["nacional", "internacional"]
# `sin_vuelos`: historial suficiente, pero ningún vuelo cumple las condiciones de RF-62.
EstadoRecomendaciones = Literal["sin_historial", "sin_vuelos", "con_recomendaciones"]
DimensionPerfil = Literal[
    "destino", "ruta", "origen", "franja", "dia_semana", "precio", "clase", "antelacion"
]


class CiudadRecomendacion(BaseModel):
    codigo: str
    nombre: str
    zona_horaria: str


class VueloRecomendado(BaseModel):
    id: int
    codigo: str
    tipo: TipoVuelo
    origen: CiudadRecomendacion
    destino: CiudadRecomendacion
    salida: datetime = Field(description="UTC.")


class Recomendacion(BaseModel):
    vuelo: VueloRecomendado
    clase: Clase = Field(description="La clase sugerida por el perfil (RF-61).")
    precio_base: int = Field(description="COP, sin promoción.")
    precio_vigente: int = Field(
        description="COP, con la promoción vigente de la clase si la hay (RF-24)."
    )
    porcentaje_descuento: int | None = Field(
        description="Porcentaje de la promoción vigente; null sin promoción."
    )
    dimension: DimensionPerfil = Field(
        description="La dimensión del perfil que más aportó a la puntuación."
    )
    motivo: str = Field(description="Texto para mostrar, con la plantilla de `dimension`.")


class RecomendacionesSalida(BaseModel):
    estado: EstadoRecomendaciones
    recomendaciones: list[Recomendacion] = Field(
        description="Entre 1 y RECOMENDACIONES_MAX (4) con `con_recomendaciones`; vacía en los "
        "demás estados (RF-62, RF-64)."
    )
