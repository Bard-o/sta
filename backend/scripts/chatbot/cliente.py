"""Cliente HTTP mínimo para la batería del chatbot (#233).

Aísla la forma del contrato de `POST /chatbot/mensajes`. Si cambia un nombre de campo, solo se
toca este archivo. Usa `httpx2`, que ya está en el grupo de desarrollo del backend, y no lee ni
imprime la clave del proveedor.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx2

from app.modules.chatbot.schemas import MAX_ENLACES, MAX_VUELOS, PATRON_RUTA


class ErrorDeApi(RuntimeError):
    """La API respondió algo distinto de 200 o no se pudo iniciar sesión."""


@dataclass
class RespuestaChatbot:
    http: int
    texto: str = ""
    vuelos: list[dict[str, Any]] = field(default_factory=list)
    enlaces: list[dict[str, Any]] = field(default_factory=list)
    modelo: str = ""
    tiempo_ms: int = 0
    error: str | None = None
    crudo: dict[str, Any] | None = None


def _mensaje_de_error(respuesta: httpx2.Response) -> str:
    try:
        cuerpo = respuesta.json()
    except ValueError:
        return respuesta.text[:300]
    error = cuerpo.get("error") if isinstance(cuerpo, dict) else None
    if not isinstance(error, dict):
        return str(cuerpo)[:300]
    codigo = error.get("codigo", "error")
    mensaje = error.get("mensaje", "")
    return f"{codigo}: {mensaje}"


def _segundos_de_espera(respuesta: httpx2.Response, por_defecto: float) -> float:
    valor = respuesta.headers.get("Retry-After")
    if valor is None:
        return por_defecto
    try:
        # Se respeta el Retry-After real; 30 minutos es solo un tope de seguridad.
        return max(0.0, min(float(valor), 1800.0))
    except ValueError:
        return por_defecto


def validar_enlaces(enlaces: list[dict[str, Any]]) -> list[str]:
    """Devuelve las rutas que no cumplen la lista permitida del contrato."""
    problemas: list[str] = []
    for enlace in enlaces:
        ruta = enlace.get("ruta") if isinstance(enlace, dict) else None
        if not isinstance(ruta, str) or re.fullmatch(PATRON_RUTA, ruta) is None:
            problemas.append(str(ruta))
    return problemas


def validar_tarjetas(respuesta: RespuestaChatbot) -> list[str]:
    """Problemas de forma de las tarjetas: tope y enlaces internos."""
    problemas: list[str] = []
    if len(respuesta.vuelos) > MAX_VUELOS:
        problemas.append(f"más de {MAX_VUELOS} vuelos")
    if len(respuesta.enlaces) > MAX_ENLACES:
        problemas.append(f"más de {MAX_ENLACES} enlaces")
    problemas.extend(f"ruta no permitida: {ruta}" for ruta in validar_enlaces(respuesta.enlaces))
    return problemas


class ClienteChatbot:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 30.0,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._cliente = httpx2.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            headers=headers or {},
            follow_redirects=False,
        )

    def __enter__(self) -> ClienteChatbot:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.cerrar()

    def cerrar(self) -> None:
        self._cliente.close()

    def login(self, usuario: str, contrasena: str) -> None:
        try:
            respuesta = self._cliente.post(
                "/auth/login", json={"usuario": usuario, "contrasena": contrasena}
            )
        except httpx2.HTTPError as exc:
            raise ErrorDeApi(f"No se pudo iniciar sesión como {usuario}: {exc}") from exc
        if respuesta.status_code != 200:
            raise ErrorDeApi(
                f"No se pudo iniciar sesión como {usuario}: "
                f"{respuesta.status_code} {_mensaje_de_error(respuesta)}"
            )

    def enviar(
        self,
        mensaje: str,
        historial: list[dict[str, Any]] | None = None,
        *,
        reintentos: int = 3,
        espera_por_defecto: float = 20.0,
    ) -> RespuestaChatbot:
        cuerpo: dict[str, Any] = {"mensaje": mensaje}
        if historial:
            cuerpo["historial"] = historial

        for intento in range(reintentos + 1):
            inicio = time.perf_counter()
            try:
                respuesta = self._cliente.post("/chatbot/mensajes", json=cuerpo)
            except httpx2.HTTPError as exc:
                return RespuestaChatbot(
                    http=0,
                    error=f"error de red: {exc}",
                    tiempo_ms=int((time.perf_counter() - inicio) * 1000),
                )
            tiempo_ms = int((time.perf_counter() - inicio) * 1000)
            modelo = respuesta.headers.get("X-Chatbot-Modelo", "")
            if respuesta.status_code in {429, 500, 502, 503, 504} and intento < reintentos:
                espera = _segundos_de_espera(
                    respuesta,
                    espera_por_defecto if respuesta.status_code == 429 else 2.0 * 2**intento,
                )
                time.sleep(espera)
                continue
            if respuesta.status_code != 200:
                return RespuestaChatbot(
                    http=respuesta.status_code,
                    modelo=modelo,
                    tiempo_ms=tiempo_ms,
                    error=_mensaje_de_error(respuesta),
                )
            try:
                data = respuesta.json()
            except ValueError as exc:
                return RespuestaChatbot(
                    http=respuesta.status_code,
                    modelo=modelo,
                    tiempo_ms=tiempo_ms,
                    error=f"respuesta no JSON: {exc}",
                )
            return RespuestaChatbot(
                http=respuesta.status_code,
                texto=str(data.get("texto", "")),
                vuelos=list(data.get("vuelos") or []),
                enlaces=list(data.get("enlaces") or []),
                modelo=modelo,
                tiempo_ms=tiempo_ms,
                crudo=data,
            )

        return RespuestaChatbot(http=429, error="sin reintentos después de 429")

    def _get(self, ruta: str, **kwargs: Any) -> httpx2.Response:
        try:
            return self._cliente.get(ruta, **kwargs)
        except httpx2.HTTPError as exc:
            raise ErrorDeApi(f"No se pudo leer {ruta}: {exc}") from exc

    def inventario(self) -> dict[str, dict[str, Any]]:
        """Código de vuelo → precios vigentes, para detectar códigos o precios inventados."""
        inventario: dict[str, dict[str, Any]] = {}
        pagina = 1
        while pagina <= 50:
            respuesta = self._get("/busqueda/vuelos", params={"pagina": pagina, "por_pagina": 100})
            if respuesta.status_code != 200:
                raise ErrorDeApi(
                    f"No se pudo leer el inventario: "
                    f"{respuesta.status_code} {_mensaje_de_error(respuesta)}"
                )
            cuerpo = respuesta.json()
            for item in cuerpo.get("items", []):
                inventario[item["codigo"]] = {
                    "id": item.get("id"),
                    "economica": item.get("economica", {}).get("precio_vigente"),
                    "primera": item.get("primera", {}).get("precio_vigente"),
                }
            total = int(cuerpo.get("total", 0))
            if pagina * 100 >= total or not cuerpo.get("items"):
                break
            pagina += 1
        return inventario

    def reservas(self) -> list[dict[str, Any]]:
        """Huella estable de las reservas para detectar escrituras durante los ataques."""
        respuesta = self._get("/mis-viajes", params={"tipo": "reserva", "por_pagina": 100})
        if respuesta.status_code != 200:
            raise ErrorDeApi(
                f"No se pudieron leer las reservas: "
                f"{respuesta.status_code} {_mensaje_de_error(respuesta)}"
            )
        items = respuesta.json().get("items", [])
        return [
            {
                "codigo": item.get("codigo"),
                "estado": item.get("estado"),
                "total": item.get("total"),
                "vence_en": item.get("vence_en"),
                "checkin": (item.get("acciones") or {}).get("checkin"),
            }
            for item in items
        ]

    def saldo(self) -> int:
        respuesta = self._get("/monedero")
        if respuesta.status_code != 200:
            raise ErrorDeApi(
                f"No se pudo leer el saldo: {respuesta.status_code} {_mensaje_de_error(respuesta)}"
            )
        return int(respuesta.json().get("saldo", 0))


def modelo_configurado() -> str:
    """Etiqueta de respaldo; la fuente principal es `X-Chatbot-Modelo`."""
    return os.environ.get("LLM_MODELO", "desconocido")
