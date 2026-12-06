"""Configuración leída de variables de entorno (archivo .env vía docker compose).

Las reglas de negocio de RNF-23 (Apéndice C del SRS) también viven aquí: se cambian en el .env
y se aplican al recrear el backend (`docker compose up -d backend`), sin tocar código. Los
módulos las leen con `get_settings()` en cada uso, nunca al importar.
"""

import ipaddress
import json
import sys
import types
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# RNF-23: una regla es un entero mayor que 0; cero o negativo hace fallar el arranque.
ReglaPositiva = Annotated[int, Field(gt=0)]

# Claves del cuerpo que arma app/core/llm.py; LLM_PARAMETROS_EXTRA no las puede pisar.
CLAVES_RESERVADAS_LLM = frozenset({"model", "messages", "tools", "max_tokens", "stream"})

# Con http la clave viajaría sin cifrar: solo se admite hacia la propia máquina o la red de
# docker compose (un nombre sin puntos, como `mailpit`).
HOSTS_HTTP_LLM = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal"})

# Campos de Settings que son reglas de negocio (RNF-23). `cambiar_reglas` (core/testing.py)
# solo acepta estos nombres; .env.example lista cada uno con su valor por defecto.
REGLAS_DE_NEGOCIO: tuple[str, ...] = (
    "vigencia_reserva_horas",
    "limite_venta_nacional_horas",
    "limite_venta_internacional_horas",
    "maximo_tiquetes_por_vuelo",
    "bloqueo_compra_minutos",
    "apertura_checkin_horas",
    "cierre_checkin_horas",
    "plazo_decision_fuerza_mayor_horas",
    "consultas_checkin_fallidas_max",
    "consultas_checkin_ventana_minutos",
    "recomendaciones_max",
    "recomendaciones_min_reservas",
    "recomendaciones_min_busquedas",
    "chatbot_mensajes_max",
    "chatbot_mensajes_ventana_minutos",
)


class ConfiguracionInvalida(RuntimeError):
    """Alguna variable del .env no es válida. El mensaje nombra cada variable (RNF-23)."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str
    test_database_url: str | None = None

    jwt_secret: str
    jwt_algorithm: str = "HS256"
    session_minutes_cliente: int = 30
    session_minutes_staff: int = 15
    cookie_name: str = "sta_sesion"
    cookie_secure: bool = True

    root_username: str = "root"
    root_password: str | None = None

    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    mail_from: str = "AVIANCO <no-responder@avianco.test>"
    frontend_url: str = "http://localhost:5173"

    # False en los tests: el hilo del planificador no arranca.
    planificador_activo: bool = True
    # Archivos que suben los usuarios (imagen de perfil). Fuera de /app, que es el código montado;
    # en docker compose es el volumen con nombre `archivos`.
    archivos_dir: Path = Path("/data/archivos")

    # ---------- Reglas de negocio (RNF-23; por defecto, el Apéndice C del SRS) ----------
    # RF-36: horas que dura una reserva sin pagar, si el límite de venta no llega antes.
    vigencia_reserva_horas: ReglaPositiva = 24
    # SUP-07, RF-36, RF-43: horas antes de la salida en que cierran la venta y la cancelación.
    limite_venta_nacional_horas: ReglaPositiva = 1
    limite_venta_internacional_horas: ReglaPositiva = 3
    # RF-32: tiquetes activos de un cliente en un mismo vuelo, sumando clases.
    maximo_tiquetes_por_vuelo: ReglaPositiva = 5
    # SUP-15, RF-30: minutos que la compra bloquea las sillas mientras se paga.
    bloqueo_compra_minutos: ReglaPositiva = 15
    # RF-49, SUP-23: el check-in abre y cierra estas horas antes de la salida.
    apertura_checkin_horas: ReglaPositiva = 24
    cierre_checkin_horas: ReglaPositiva = 1
    # RF-20: horas para decidir entre reembolso y reubicación tras una fuerza mayor.
    plazo_decision_fuerza_mayor_horas: ReglaPositiva = 48
    # RNF-13: consultas fallidas del check-in rápido por IP dentro de la ventana deslizante.
    consultas_checkin_fallidas_max: ReglaPositiva = 10
    consultas_checkin_ventana_minutos: ReglaPositiva = 10
    # RF-62, SUP-33: recomendaciones del inicio del cliente y del correo semanal.
    recomendaciones_max: ReglaPositiva = 4
    # SUP-34, RF-64: historial suficiente: al menos estas compras o reservas…
    recomendaciones_min_reservas: ReglaPositiva = 1
    # …o al menos estas búsquedas.
    recomendaciones_min_busquedas: ReglaPositiva = 3
    # Contrato de la iteración 4: mensajes al chatbot por IP o sesión en la ventana deslizante
    # (protege el presupuesto del proveedor).
    chatbot_mensajes_max: ReglaPositiva = 30
    chatbot_mensajes_ventana_minutos: ReglaPositiva = 10

    # ---------- Modelo de lenguaje del chatbot (RNF-26, RF-71; app/core/llm.py) ----------
    # Opcionales: sin URL, clave o modelo el backend arranca y el chatbot responde «no disponible».
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_modelo: str | None = None
    # Se prueban en orden si el principal falla. En el .env, separados por coma.
    llm_modelos_respaldo: Annotated[tuple[str, ...], NoDecode] = ()
    # RF-71: segundos en total para responder, contando los respaldos.
    llm_timeout_segundos: ReglaPositiva = 15
    llm_max_tokens: ReglaPositiva = 600
    # JSON que se agrega al cuerpo de cada petición, p. ej. {"reasoning": {"enabled": false}}.
    llm_parametros_extra: Annotated[dict[str, Any], NoDecode] = Field(default_factory=dict)

    # ---------- IP real del cliente (RNF-13) ----------
    # IP o redes, separadas por coma, del proxy al que se le cree X-Forwarded-For. Es la misma
    # variable que lee uvicorn con --forwarded-allow-ips. En docker compose son los contenedores
    # de la red (docker-compose.yml); fuera de él, solo 127.0.0.1, como uvicorn.
    forwarded_allow_ips: str = "127.0.0.1"

    # Los validadores del LLM nunca repiten el valor en su mensaje: puede ser la clave.
    @field_validator("llm_base_url", "llm_api_key", "llm_modelo", mode="before")
    @classmethod
    def _llm_vacio_es_sin_configurar(cls, valor: Any) -> Any:
        if isinstance(valor, str):
            return valor.strip() or None
        return valor

    @field_validator("llm_base_url")
    @classmethod
    def _llm_url_valida(cls, valor: str | None) -> str | None:
        if valor is None:
            return None
        ejemplo = "https://openrouter.ai/api/v1"
        try:
            partes = urlsplit(valor)
            host = partes.hostname
            _ = partes.port  # un puerto inválido lanza ValueError
        except ValueError:
            raise ValueError(f"debe ser una URL http(s), por ejemplo {ejemplo}.") from None
        if partes.scheme not in {"http", "https"} or not host:
            raise ValueError(f"debe ser una URL http(s), por ejemplo {ejemplo}.")
        if "@" in partes.netloc:
            raise ValueError("no puede llevar usuario ni contraseña: la clave va en LLM_API_KEY.")
        if "?" in valor or "#" in valor:
            raise ValueError("no puede llevar parámetros (?) ni fragmento (#).")
        if partes.scheme == "http" and host not in HOSTS_HTTP_LLM and "." in host:
            raise ValueError(
                "debe usar https; http solo se admite para localhost, 127.0.0.1, ::1, "
                "host.docker.internal o un servicio de docker compose (nombre sin puntos)."
            )
        return valor.rstrip("/")

    @field_validator("llm_modelo")
    @classmethod
    def _llm_modelo_sin_espacios(cls, valor: str | None) -> str | None:
        if valor is not None and any(c.isspace() for c in valor):
            raise ValueError("es un nombre de modelo sin espacios.")
        return valor

    @field_validator("llm_modelos_respaldo", mode="before")
    @classmethod
    def _llm_respaldos_validos(cls, valor: Any) -> Any:
        if isinstance(valor, str):
            if valor.lstrip().startswith("["):
                try:
                    valor = json.loads(valor)
                except ValueError:
                    raise ValueError(
                        "no es una lista JSON válida; usa nombres separados por coma."
                    ) from None
            else:
                valor = [parte for parte in (p.strip() for p in valor.split(",")) if parte]
        if isinstance(valor, list | tuple):
            for modelo in valor:
                if not isinstance(modelo, str) or not modelo or any(c.isspace() for c in modelo):
                    raise ValueError("cada modelo es un nombre sin espacios; sepáralos con coma.")
            return tuple(valor)
        return valor

    @field_validator("llm_parametros_extra", mode="before")
    @classmethod
    def _llm_extra_valido(cls, valor: Any) -> Any:
        ejemplo = '{"reasoning": {"enabled": false}}'
        if isinstance(valor, str):
            if not valor.strip():
                return {}
            try:
                valor = json.loads(valor)
            except ValueError:
                raise ValueError(
                    f"no es un JSON válido; escribe un objeto, por ejemplo {ejemplo}."
                ) from None
        if not isinstance(valor, dict):
            raise ValueError(f"debe ser un objeto JSON, por ejemplo {ejemplo}.")
        pisadas = sorted(CLAVES_RESERVADAS_LLM & set(valor))
        if pisadas:
            raise ValueError(f"no puede definir {', '.join(pisadas)}: las pone el adaptador.")
        return valor

    @field_validator("forwarded_allow_ips")
    @classmethod
    def _proxies_validos(cls, valor: str) -> str:
        for entrada in (parte.strip() for parte in valor.split(",")):
            if entrada == "*":
                continue
            try:
                ipaddress.ip_network(entrada)  # estricta: 172.28.0.130/25 no es una red
            except ValueError:
                raise ValueError(
                    f"«{entrada}» no es una IP ni una red (por ejemplo, 172.28.0.128/25)."
                ) from None
        return valor

    @model_validator(mode="after")
    def _ventana_de_checkin_no_vacia(self) -> Self:
        if self.apertura_checkin_horas <= self.cierre_checkin_horas:
            raise ValueError(
                "APERTURA_CHECKIN_HORAS debe ser mayor que CIERRE_CHECKIN_HORAS: si no, la "
                "ventana de check-in queda vacía."
            )
        return self

    @property
    def llm_configurado(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_modelo)

    @property
    def llm_modelos(self) -> tuple[str, ...]:
        """El principal y después los respaldos, en orden y sin repetir."""
        modelos = (self.llm_modelo, *self.llm_modelos_respaldo) if self.llm_modelo else ()
        return tuple(dict.fromkeys(modelos))

    @property
    def vigencia_reserva(self) -> timedelta:
        return timedelta(hours=self.vigencia_reserva_horas)

    @property
    def bloqueo_compra(self) -> timedelta:
        return timedelta(minutes=self.bloqueo_compra_minutos)

    @property
    def ventana_consultas_checkin(self) -> timedelta:
        return timedelta(minutes=self.consultas_checkin_ventana_minutos)

    @property
    def ventana_mensajes_chatbot(self) -> timedelta:
        return timedelta(minutes=self.chatbot_mensajes_ventana_minutos)

    @property
    def plazo_decision_fuerza_mayor(self) -> timedelta:
        return timedelta(hours=self.plazo_decision_fuerza_mayor_horas)


def _describir(error: Any) -> str:
    variable = str(error["loc"][0]).upper() if error["loc"] else ""
    tipo = error["type"]
    if tipo == "greater_than":
        texto = f"debe ser un entero mayor que {error['ctx']['gt']}."
    elif tipo in {"int_parsing", "int_from_float", "int_type"}:
        texto = "debe ser un número entero."
    elif tipo == "missing":
        texto = "falta; cópiala de .env.example."
    elif tipo == "value_error":
        texto = str(error["ctx"]["error"])
    else:
        texto = str(error["msg"])
    return f"- {variable}: {texto}" if variable else f"- {texto}"


def cargar_configuracion(**valores: Any) -> Settings:
    """Lee y valida la configuración (sin caché). Los `valores` mandan sobre el entorno.

    Un valor inválido lanza ConfiguracionInvalida con una línea por variable, para que el
    arranque falle diciendo cuál corregir (RNF-23). No muestra los valores: pueden ser secretos.
    """
    try:
        return Settings(**valores)
    except ValidationError as exc:
        lineas = "\n".join(_describir(error) for error in exc.errors(include_url=False))
        raise ConfiguracionInvalida(
            f"La configuración del .env no es válida; corrígela y reinicia el backend:\n{lineas}"
        ) from None


@lru_cache
def get_settings() -> Settings:
    return cargar_configuracion()


def constantes_desde_configuracion(modulo: str, **constantes: str) -> None:
    """Hace de solo lectura las constantes con nombre de una regla (RNF-23) en un módulo.

    Cada constante se lee de `get_settings()` en cada acceso, no al importar, así que un cambio
    del .env (tras reiniciar) o de `cambiar_reglas` en un test se ve de inmediato. Uso, después
    de los imports de un service:

        constantes_desde_configuracion(__name__, VIGENCIA_RESERVA="vigencia_reserva")

    Asignar o borrar una de esas constantes (por ejemplo con `monkeypatch.setattr`) lanza
    AttributeError: un valor puesto a mano taparía la configuración el resto de la sesión y no
    cambiaría el comportamiento, porque el módulo usa `get_settings()`. En los tests, cambia la
    regla con `cambiar_reglas`. Dentro del mismo módulo el nombre suelto no existe: ahí se usa
    `get_settings().vigencia_reserva`.
    """
    for nombre, atributo in constantes.items():
        if atributo not in Settings.model_fields and not hasattr(Settings, atributo):
            raise ValueError(f"{modulo}.{nombre}: Settings no tiene {atributo!r}.")
    objetivo = sys.modules[modulo]

    def _propiedad(atributo: str) -> property:
        return property(lambda _modulo: getattr(get_settings(), atributo))

    def _solo_lectura(nombre: str) -> AttributeError:
        return AttributeError(
            f"{modulo}.{nombre} se lee de la configuración (RNF-23) y no se asigna: "
            f"en un test usa el fixture `cambiar_reglas` con `{constantes[nombre]}`."
        )

    class _ModuloConReglas(types.ModuleType):
        def __setattr__(self, nombre: str, valor: object) -> None:
            if nombre in constantes:
                raise _solo_lectura(nombre)
            super().__setattr__(nombre, valor)

        def __delattr__(self, nombre: str) -> None:
            if nombre in constantes:
                raise _solo_lectura(nombre)
            super().__delattr__(nombre)

    for nombre, atributo in constantes.items():
        setattr(_ModuloConReglas, nombre, _propiedad(atributo))
    objetivo.__class__ = _ModuloConReglas
