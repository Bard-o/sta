"""IP real de quien llama, detrás del proxy de Vite (RNF-13).

El proxy agrega la IP del navegador al final de X-Forwarded-For (`xfwd` en vite.config.ts).
Ese encabezado lo puede escribir cualquiera, así que solo se le cree cuando la conexión llega
desde una dirección de FORWARDED_ALLOW_IPS (`Settings.forwarded_allow_ips`), la misma lista que
usa uvicorn con --proxy-headers. Se recorre de derecha a izquierda y gana la primera dirección
que no es de un proxy: lo que el cliente haya escrito queda a la izquierda y se ignora. Es la
regla de uvicorn, así que da lo mismo si uvicorn ya reescribió la IP de la conexión o no: con
--proxy-headers uvicorn hace el trabajo principal y esta función es la red de seguridad que
funciona también sin él (TestClient, otro servidor) y que normaliza lo que uvicorn deja pasar.
"""

import ipaddress
from functools import lru_cache

from fastapi import Request

from app.core.config import get_settings

# Sin dirección de conexión (p. ej. un socket unix). Cabe en String(45).
IP_DESCONOCIDA = "desconocida"

type _Ip = ipaddress.IPv4Address | ipaddress.IPv6Address
type _Red = ipaddress.IPv4Network | ipaddress.IPv6Network


def ip_del_cliente(request: Request) -> str:
    """La IP de quien llama, para el límite de consultas del check-in (RNF-13).

    Si la conexión no viene de un proxy confiable, es la IP de la conexión y X-Forwarded-For
    se ignora. Si viene del proxy, es la última dirección del encabezado que no es de un proxy.
    Un encabezado mal formado no se cree: se devuelve la IP de la conexión. Si esa tampoco es
    una IP válida (uvicorn con --proxy-headers copia el texto de X-Forwarded-For en
    `request.client.host` sin comprobarlo), se devuelve IP_DESCONOCIDA: el resultado siempre es
    una IP o ese valor, y cabe en String(45).
    """
    directa = request.client.host if request.client and request.client.host else None
    ip_directa = _como_ip(directa) if directa is not None else None
    if ip_directa is None:
        return IP_DESCONOCIDA
    confiables = _proxies(get_settings().forwarded_allow_ips)
    if not _es_proxy(ip_directa, confiables):
        return str(ip_directa)

    saltos = [
        salto.strip()
        for valor in request.headers.getlist("x-forwarded-for")
        for salto in valor.split(",")
        if salto.strip()
    ]
    for salto in reversed(saltos):
        ip = _como_ip(salto)
        if ip is None:
            return str(ip_directa)
        if not _es_proxy(ip, confiables):
            return str(ip)
    # Sin encabezado, o todos son proxies: el primero es el más lejano (igual que uvicorn).
    primera = _como_ip(saltos[0]) if saltos else None
    return str(primera) if primera is not None else str(ip_directa)


@lru_cache(maxsize=8)
def _proxies(texto: str) -> tuple[_Red, ...] | None:
    """Redes de FORWARDED_ALLOW_IPS; None si es "*" (se confía en todos, como uvicorn)."""
    entradas = [entrada.strip() for entrada in texto.split(",") if entrada.strip()]
    if "*" in entradas:
        return None
    return tuple(ipaddress.ip_network(entrada) for entrada in entradas)


def _es_proxy(ip: _Ip, confiables: tuple[_Red, ...] | None) -> bool:
    if confiables is None:
        return True
    return any(ip.version == red.version and ip in red for red in confiables)


def _como_ip(texto: str) -> _Ip | None:
    """IP de un salto de X-Forwarded-For; acepta `ip:puerto` y `[ipv6]:puerto`."""
    if texto.startswith("[") and "]" in texto:
        texto = texto[1 : texto.index("]")]
    elif texto.count(":") == 1:
        texto = texto.split(":", 1)[0]
    try:
        ip = ipaddress.ip_address(texto)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped  # ::ffff:172.28.0.1 → 172.28.0.1
    return ip
