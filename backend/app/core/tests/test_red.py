"""IP real del cliente detrás del proxy de Vite (issue #175: RNF-13)."""

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core.config import get_settings
from app.core.red import IP_DESCONOCIDA, ip_del_cliente

PROXY = "172.28.0.130"  # un contenedor de la red de compose (el frontend)
RED_DEL_PROXY = "172.28.0.128/25"
NAVEGADOR = "192.168.1.20"


@pytest.fixture(autouse=True)
def proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "forwarded_allow_ips", RED_DEL_PROXY)


def _peticion(cliente: str | None, *reenviado: str) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"x-forwarded-for", valor.encode("latin-1")) for valor in reenviado],
        "client": (cliente, 50000) if cliente is not None else None,
    }
    return Request(scope)


def test_rnf13_sin_proxy_es_la_ip_de_la_conexion() -> None:
    """RNF-13: sin encabezado, la IP es la de la conexión."""
    assert ip_del_cliente(_peticion("203.0.113.7")) == "203.0.113.7"


def test_rnf13_un_x_forwarded_for_que_no_viene_del_proxy_no_cambia_la_ip() -> None:
    """RNF-13: quien no es el proxy no puede decir su IP con el encabezado."""
    assert ip_del_cliente(_peticion("203.0.113.7", "198.51.100.9")) == "203.0.113.7"


def test_rnf13_la_puerta_de_enlace_no_es_proxy() -> None:
    """RNF-13: lo que entra por los puertos publicados llega desde la puerta de enlace."""
    assert ip_del_cliente(_peticion("172.28.0.1", "198.51.100.9")) == "172.28.0.1"


def test_rnf13_por_el_proxy_es_la_ip_del_navegador() -> None:
    """RNF-13: desde el proxy, la IP es la que agregó Vite."""
    assert ip_del_cliente(_peticion(PROXY, NAVEGADOR)) == NAVEGADOR


def test_rnf13_lo_que_escribe_el_navegador_antes_del_proxy_se_ignora() -> None:
    """RNF-13: lo que el navegador puso en el encabezado queda a la izquierda y no cuenta."""
    assert ip_del_cliente(_peticion(PROXY, f"1.2.3.4, {NAVEGADOR}")) == NAVEGADOR


def test_rnf13_varios_encabezados_se_leen_como_uno() -> None:
    """RNF-13: dos encabezados X-Forwarded-For se leen en orden, como una sola lista."""
    assert ip_del_cliente(_peticion(PROXY, "1.2.3.4", NAVEGADOR)) == NAVEGADOR


def test_rnf13_una_cadena_de_proxies_confiables(monkeypatch: pytest.MonkeyPatch) -> None:
    """RNF-13: los proxies confiables del final de la cadena se saltan."""
    monkeypatch.setattr(get_settings(), "forwarded_allow_ips", f"{RED_DEL_PROXY},10.0.0.5")
    assert ip_del_cliente(_peticion(PROXY, f"{NAVEGADOR}, 10.0.0.5")) == NAVEGADOR


def test_rnf13_si_todos_son_proxies_gana_el_primero() -> None:
    """RNF-13: si toda la cadena son proxies, gana el más lejano (igual que uvicorn)."""
    assert ip_del_cliente(_peticion(PROXY, "172.28.0.140, 172.28.0.150")) == "172.28.0.140"


def test_rnf13_un_encabezado_mal_formado_no_se_cree() -> None:
    """RNF-13: un encabezado que no es una IP se ignora y queda la IP de la conexión."""
    assert ip_del_cliente(_peticion(PROXY, "x" * 60)) == PROXY


def test_rnf13_desde_el_proxy_sin_encabezado_es_el_proxy() -> None:
    """RNF-13: sin encabezado no hay nada que leer."""
    assert ip_del_cliente(_peticion(PROXY)) == PROXY


def test_rnf13_acepta_puerto_e_ipv4_mapeada() -> None:
    """RNF-13: `[::ffff:a.b.c.d]:puerto` se lee como la IPv4."""
    assert ip_del_cliente(_peticion(PROXY, "[::ffff:192.168.1.20]:5173")) == NAVEGADOR


def test_rnf13_sin_conexion_es_desconocida() -> None:
    """RNF-13: sin dirección de conexión hay un valor fijo que cabe en la columna."""
    assert ip_del_cliente(_peticion(None)) == IP_DESCONOCIDA


@pytest.mark.parametrize("texto", ["garbage", "x" * 80, "999.1.1.1", "testclient"])
def test_rnf13_si_la_ip_de_la_conexion_no_es_una_ip_es_desconocida(texto: str) -> None:
    """RNF-13: uvicorn --proxy-headers puede dejar en `client.host` el texto del encabezado;
    si no es una IP no se guarda (desbordaría String(45)) y se usa un valor fijo."""
    assert ip_del_cliente(_peticion(texto)) == IP_DESCONOCIDA


def test_rnf13_detras_de_uvicorn_un_x_forwarded_for_basura_desde_el_proxy_es_desconocida() -> None:
    """RNF-13: uvicorn copia `garbage` como IP de la conexión; ip_del_cliente no lo repite."""
    envuelta = ProxyHeadersMiddleware(_app(), trusted_hosts=RED_DEL_PROXY)
    with TestClient(envuelta, client=(PROXY, 40000)) as cliente:
        respuesta = cliente.get("/ip", headers={"X-Forwarded-For": "x" * 80})
    assert respuesta.json() == {"ip": IP_DESCONOCIDA}


def test_rnf13_la_ip_cabe_en_la_columna() -> None:
    """RNF-13: una IPv6 se normaliza y cabe en String(45)."""
    ip = ip_del_cliente(_peticion(PROXY, "2001:db8:0:0:0:0:0:1"))
    assert ip == "2001:db8::1"
    assert len(ip) <= 45


def _app() -> FastAPI:
    app = FastAPI()

    @app.get("/ip")
    def _ip(request: Request) -> dict[str, str]:
        return {"ip": ip_del_cliente(request)}

    return app


def test_rnf13_por_http_desde_el_proxy() -> None:
    """RNF-13: de punta a punta con una app mínima, desde una IP del proxy."""
    with TestClient(_app(), client=(PROXY, 40000)) as cliente:
        respuesta = cliente.get("/ip", headers={"X-Forwarded-For": f"1.2.3.4, {NAVEGADOR}"})
    assert respuesta.json() == {"ip": NAVEGADOR}


def test_rnf13_da_lo_mismo_detras_de_uvicorn_con_proxy_headers() -> None:
    """uvicorn --proxy-headers ya reescribe la IP; ip_del_cliente no la vuelve a cambiar."""
    envuelta = ProxyHeadersMiddleware(_app(), trusted_hosts=RED_DEL_PROXY)
    with TestClient(envuelta, client=(PROXY, 40000)) as cliente:
        reenviada = cliente.get("/ip", headers={"X-Forwarded-For": f"1.2.3.4, {NAVEGADOR}"})
    with TestClient(envuelta, client=("203.0.113.7", 40000)) as cliente:
        directa = cliente.get("/ip", headers={"X-Forwarded-For": "1.2.3.4"})
    assert reenviada.json() == {"ip": NAVEGADOR}
    assert directa.json() == {"ip": "203.0.113.7"}
