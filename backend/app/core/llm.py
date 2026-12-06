"""Adaptador del modelo de lenguaje (RNF-26, RF-71; issue #230).

Habla con cualquier proveedor compatible con OpenAI (POST {LLM_BASE_URL}/chat/completions).
Proveedor, clave y modelos salen del .env (LLM_*): cambiar de proveedor o de modelo solo exige
cambiar el .env y recrear el backend (docker compose up -d backend).

    from app.core import llm

    try:
        respuesta = llm.completar(
            [llm.Mensaje.sistema(instrucciones), *historial, llm.Mensaje.usuario(texto)],
            herramientas=[llm.Herramienta("buscar_vuelos", "Busca vuelos…", esquema_json)],
            plazo_segundos=fin - time.monotonic(),   # varias rondas: un solo plazo de 15 s
        )
    except llm.ProveedorNoDisponible:
        ...  # 503 chatbot_no_disponible (RF-71)
    historial.append(respuesta.como_mensaje())
    for llamada in respuesta.llamadas:
        historial.append(llm.Mensaje.resultado(llamada.id, json.dumps(datos, ensure_ascii=False)))

- Prueba LLM_MODELO y luego cada LLM_MODELOS_RESPALDO ante 429, 5xx u otro error HTTP, tiempo
  agotado, error de conexión, respuesta que no es JSON o respuesta vacía. Con 401 o 403 se
  detiene: la clave no sirve para ningún modelo.
- Todo cabe en LLM_TIMEOUT_SEGUNDOS (15, RF-71), contando los respaldos.
- Sin LLM_BASE_URL, LLM_API_KEY o LLM_MODELO, o si nada responde: ProveedorNoDisponible.
- El log registra modelo, duración, tokens y costo si el proveedor los informa. Nunca la clave
  ni el contenido de los mensajes (RNF-15).

Tests: el fixture `llm_falso` (app/core/testing.py) reemplaza al proveedor; `_sin_llm_real` borra
la configuración LLM_* del .env durante toda la sesión, así que ningún test sale a la red.
"""

import json
import logging
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, Self

import httpx

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

RolMensaje = Literal["system", "user", "assistant", "tool"]

ESTADOS_CLAVE_RECHAZADA = frozenset({401, 403})
TIEMPO_MINIMO_INTENTO = 0.5  # con menos segundos de plazo no se prueba otro modelo
TIEMPO_MAXIMO_CONEXION = 5.0

_transporte: httpx.BaseTransport | None = None  # los tests ponen un httpx.MockTransport
_monotonico = time.monotonic  # los tests lo reemplazan para probar el presupuesto de tiempo


class _ManejadorStderr(logging.Handler):
    """Escribe en el sys.stderr vigente (pytest lo cambia mientras captura). Uvicorn solo
    configura sus loggers: sin esto los INFO de este módulo no salen en `docker compose logs`."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            sys.stderr.write(self.format(record) + "\n")
        except Exception:  # un log nunca debe tumbar la petición
            self.handleError(record)


if not any(isinstance(h, _ManejadorStderr) for h in logger.handlers):
    _manejador = _ManejadorStderr()
    _manejador.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    logger.addHandler(_manejador)
logger.setLevel(logging.INFO)


@dataclass(frozen=True)
class LlamadaHerramienta:
    """Una herramienta que el modelo pide ejecutar.

    `argumentos` vale {} si el JSON es inválido o no es un objeto; `argumentos_json` se guarda
    tal cual para devolvérselo al proveedor en la siguiente ronda.
    """

    id: str
    nombre: str
    argumentos: dict[str, Any]
    argumentos_json: str


@dataclass(frozen=True)
class Mensaje:
    rol: RolMensaje
    contenido: str = ""
    llamadas: tuple[LlamadaHerramienta, ...] = ()
    llamada_id: str | None = None

    def __post_init__(self) -> None:
        if self.rol == "tool" and not self.llamada_id:
            raise ValueError("Un mensaje `tool` necesita `llamada_id`.")
        if self.llamadas and self.rol != "assistant":
            raise ValueError("Solo un mensaje `assistant` lleva llamadas a herramientas.")

    @classmethod
    def sistema(cls, texto: str) -> Self:
        return cls("system", texto)

    @classmethod
    def usuario(cls, texto: str) -> Self:
        return cls("user", texto)

    @classmethod
    def asistente(cls, texto: str = "", llamadas: Sequence[LlamadaHerramienta] = ()) -> Self:
        return cls("assistant", texto, tuple(llamadas))

    @classmethod
    def resultado(cls, llamada_id: str, contenido: str) -> Self:
        """El resultado de ejecutar una herramienta que pidió el modelo."""
        return cls("tool", contenido, llamada_id=llamada_id)


@dataclass(frozen=True)
class Herramienta:
    """Una herramienta que el modelo puede pedir; `parametros` es un JSON Schema."""

    nombre: str
    descripcion: str
    parametros: Mapping[str, Any] = field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )


@dataclass(frozen=True)
class RespuestaLLM:
    texto: str
    llamadas: tuple[LlamadaHerramienta, ...] = ()
    modelo: str = ""
    tokens_entrada: int | None = None
    tokens_salida: int | None = None
    costo_usd: float | None = None

    def como_mensaje(self) -> Mensaje:
        """La respuesta como mensaje `assistant`, para agregarla al historial."""
        return Mensaje.asistente(self.texto, self.llamadas)


@dataclass(frozen=True)
class Intento:
    """Un modelo que se probó y falló."""

    modelo: str
    motivo: str
    segundos: float


class ProveedorNoDisponible(RuntimeError):
    """Ningún modelo respondió a tiempo (RF-71). El chatbot la traduce a su 503.

    No es un AppError: este módulo no conoce HTTP. `motivo` y `intentos` sirven para depurar y
    nunca contienen la clave ni el cuerpo de las respuestas del proveedor.
    """

    def __init__(self, motivo: str, intentos: Sequence[Intento] = ()) -> None:
        super().__init__(f"El modelo de lenguaje no está disponible: {motivo}.")
        self.motivo = motivo
        self.intentos = tuple(intentos)


class ProveedorLLM(Protocol):
    def completar(
        self,
        mensajes: tuple[Mensaje, ...],
        *,
        herramientas: tuple[Herramienta, ...],
        max_tokens: int | None,
        plazo_segundos: float | None,
    ) -> RespuestaLLM: ...


def completar(
    mensajes: Sequence[Mensaje],
    *,
    herramientas: Sequence[Herramienta] | None = None,
    max_tokens: int | None = None,
    plazo_segundos: float | None = None,
) -> RespuestaLLM:
    """Pide al modelo la siguiente respuesta: texto, o llamadas a herramientas.

    `plazo_segundos` acota el tiempo de esta llamada (nunca más que LLM_TIMEOUT_SEGUNDOS);
    sirve para repartir un solo plazo entre varias rondas de herramientas. Lanza
    ProveedorNoDisponible si falta la configuración o ningún modelo responde.
    """
    if not mensajes:
        raise ValueError("completar necesita al menos un mensaje.")
    return _proveedor().completar(
        tuple(mensajes),
        herramientas=tuple(herramientas or ()),
        max_tokens=max_tokens,
        plazo_segundos=plazo_segundos,
    )


def _proveedor() -> ProveedorLLM:
    """El proveedor del .env. El fixture `llm_falso` reemplaza esta función."""
    return ProveedorCompatibleOpenAI(get_settings())


class _Fallo(Exception):
    """Un modelo no sirvió; `definitivo` es que ninguno servirá (clave rechazada)."""

    def __init__(self, motivo: str, definitivo: bool = False) -> None:
        super().__init__(motivo)
        self.motivo = motivo
        self.definitivo = definitivo


class ProveedorCompatibleOpenAI:
    """Cliente de POST {base}/chat/completions con modelos de respaldo y un plazo total."""

    def __init__(self, settings: Settings) -> None:
        self._s = settings

    def completar(
        self,
        mensajes: tuple[Mensaje, ...],
        *,
        herramientas: tuple[Herramienta, ...],
        max_tokens: int | None,
        plazo_segundos: float | None,
    ) -> RespuestaLLM:
        s = self._s
        if not s.llm_configurado or s.llm_api_key is None:
            logger.warning(
                "Modelo de lenguaje sin configurar (LLM_BASE_URL, LLM_API_KEY o LLM_MODELO); "
                "el chatbot no está disponible."
            )
            raise ProveedorNoDisponible("falta configurar LLM_BASE_URL, LLM_API_KEY o LLM_MODELO")

        presupuesto = float(s.llm_timeout_segundos)
        if plazo_segundos is not None:
            presupuesto = min(plazo_segundos, presupuesto)
        fin = _monotonico() + presupuesto

        cuerpo_base: dict[str, Any] = {
            **s.llm_parametros_extra,
            "messages": [_mensaje_openai(m) for m in mensajes],
            "max_tokens": max_tokens or s.llm_max_tokens,
        }
        if herramientas:
            cuerpo_base["tools"] = [_herramienta_openai(h) for h in herramientas]
        # Único sitio donde se lee la clave.
        cabeceras = {"Authorization": f"Bearer {s.llm_api_key.get_secret_value()}"}
        url = f"{s.llm_base_url}/chat/completions"

        intentos: list[Intento] = []
        with httpx.Client(
            transport=_transporte, timeout=httpx.Timeout(max(presupuesto, 0.001))
        ) as cliente:
            for modelo in s.llm_modelos:
                restante = fin - _monotonico()
                if restante < TIEMPO_MINIMO_INTENTO:
                    break
                inicio = _monotonico()
                try:
                    respuesta = _pedir(
                        cliente,
                        url,
                        cabeceras,
                        {**cuerpo_base, "model": modelo},
                        modelo,
                        httpx.Timeout(restante, connect=min(restante, TIEMPO_MAXIMO_CONEXION)),
                    )
                except _Fallo as fallo:
                    segundos = _monotonico() - inicio
                    intentos.append(Intento(modelo, fallo.motivo, segundos))
                    logger.warning(
                        "Modelo de lenguaje: %s falló (%s) en %.1f s.",
                        modelo,
                        fallo.motivo,
                        segundos,
                    )
                    if fallo.definitivo:
                        raise ProveedorNoDisponible(
                            "el proveedor rechazó la clave (LLM_API_KEY)", intentos
                        ) from None
                    continue
                _registrar_exito(respuesta, _monotonico() - inicio)
                return respuesta

        logger.warning(
            "Modelo de lenguaje: ningún modelo respondió dentro del plazo (%s).",
            ", ".join(f"{i.modelo}: {i.motivo}" for i in intentos) or "sin intentos",
        )
        raise ProveedorNoDisponible("ningún modelo respondió dentro del plazo", intentos)


def _pedir(
    cliente: httpx.Client,
    url: str,
    cabeceras: dict[str, str],
    cuerpo: dict[str, Any],
    modelo: str,
    timeout: httpx.Timeout,
) -> RespuestaLLM:
    """Una petición a un modelo. Lanza _Fallo; nunca incluye el cuerpo de la respuesta HTTP."""
    try:
        respuesta = cliente.post(url, headers=cabeceras, json=cuerpo, timeout=timeout)
    except httpx.TimeoutException:
        raise _Fallo("tiempo agotado") from None
    except httpx.HTTPError as exc:
        raise _Fallo(f"error de conexión ({type(exc).__name__})") from None
    estado = respuesta.status_code
    if estado in ESTADOS_CLAVE_RECHAZADA:
        raise _Fallo(f"HTTP {estado}", definitivo=True)
    if not 200 <= estado < 300:
        raise _Fallo(f"HTTP {estado}")
    try:
        datos = respuesta.json()
    except ValueError:
        raise _Fallo("respuesta que no es JSON") from None
    return _leer_respuesta(datos, modelo)


def _leer_respuesta(datos: Any, modelo: str) -> RespuestaLLM:
    choices = datos.get("choices") if isinstance(datos, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise _Fallo("respuesta sin choices")
    mensaje = choices[0].get("message")
    if not isinstance(mensaje, dict):
        raise _Fallo("respuesta sin choices")

    texto = _leer_texto(mensaje.get("content"))
    llamadas = _leer_llamadas(mensaje.get("tool_calls"))
    if not texto and not llamadas:
        raise _Fallo("respuesta vacía")

    modelo_real = datos.get("model")
    usage = datos.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    costo = usage.get("cost")
    return RespuestaLLM(
        texto=texto,
        llamadas=llamadas,
        modelo=modelo_real if isinstance(modelo_real, str) and modelo_real else modelo,
        tokens_entrada=_entero(usage.get("prompt_tokens")),
        tokens_salida=_entero(usage.get("completion_tokens")),
        costo_usd=float(costo)
        if isinstance(costo, int | float) and not isinstance(costo, bool)
        else None,
    )


def _entero(valor: Any) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) else None


def _leer_texto(contenido: Any) -> str:
    if isinstance(contenido, str):
        return contenido.strip()
    if isinstance(contenido, list):
        partes = [
            parte["text"]
            for parte in contenido
            if isinstance(parte, dict) and isinstance(parte.get("text"), str)
        ]
        return "".join(partes).strip()
    return ""


def _leer_llamadas(crudas: Any) -> tuple[LlamadaHerramienta, ...]:
    if not isinstance(crudas, list):
        return ()
    llamadas: list[LlamadaHerramienta] = []
    for i, cruda in enumerate(crudas, start=1):
        funcion = cruda.get("function") if isinstance(cruda, dict) else None
        if not isinstance(funcion, dict) or not isinstance(funcion.get("name"), str):
            continue
        argumentos = funcion.get("arguments")
        if isinstance(argumentos, dict):
            argumentos_json = json.dumps(argumentos, ensure_ascii=False)
        elif isinstance(argumentos, str):
            argumentos_json = argumentos
        else:
            argumentos_json = "{}"
        try:
            leidos = json.loads(argumentos_json)
        except ValueError:
            leidos = {}
        identificador = cruda.get("id")
        if not isinstance(identificador, str) or not identificador:
            identificador = f"llamada_{i}"
        llamadas.append(
            LlamadaHerramienta(
                id=identificador,
                nombre=funcion["name"],
                argumentos=leidos if isinstance(leidos, dict) else {},
                argumentos_json=argumentos_json,
            )
        )
    return tuple(llamadas)


def _mensaje_openai(mensaje: Mensaje) -> dict[str, Any]:
    if mensaje.rol == "tool":
        return {
            "role": "tool",
            "tool_call_id": mensaje.llamada_id,
            "content": mensaje.contenido,
        }
    if mensaje.rol == "assistant" and mensaje.llamadas:
        return {
            "role": "assistant",
            "content": mensaje.contenido or None,
            "tool_calls": [
                {
                    "id": llamada.id,
                    "type": "function",
                    "function": {"name": llamada.nombre, "arguments": llamada.argumentos_json},
                }
                for llamada in mensaje.llamadas
            ],
        }
    return {"role": mensaje.rol, "content": mensaje.contenido}


def _herramienta_openai(herramienta: Herramienta) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": herramienta.nombre,
            "description": herramienta.descripcion,
            "parameters": dict(herramienta.parametros),
        },
    }


def _registrar_exito(respuesta: RespuestaLLM, segundos: float) -> None:
    def _dato(valor: int | None) -> str:
        return "sin dato" if valor is None else str(valor)

    costo = "no informado" if respuesta.costo_usd is None else f"US$ {respuesta.costo_usd:.6f}"
    logger.info(
        "Modelo de lenguaje: respondió %s en %.1f s (tokens: %s de entrada y %s de salida; "
        "costo: %s).",
        respuesta.modelo,
        segundos,
        _dato(respuesta.tokens_entrada),
        _dato(respuesta.tokens_salida),
        costo,
    )
