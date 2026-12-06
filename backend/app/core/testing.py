"""Fixtures de pytest compartidas por todos los módulos (se cargan desde conftest.py).

- `db`: sesión sobre la base de datos de tests; todo lo que haga el test se deshace al final.
- `client`: TestClient de la API que usa esa misma sesión.
- `crear_usuario`: crea un usuario con rol y contraseña dados (`registro_completo=False` para un
  administrador con el registro incompleto, HU-12).
- `client_como`: TestClient con la sesión iniciada para un rol.
- `base_confirmada`: sesiones que confirman de verdad (una por hilo) para pruebas de concurrencia;
  borra lo confirmado y falla si quedan datos (#129).
- `smtp_falso`: reemplaza el servidor SMTP de app.core.mail (correos enviados, fallos simulados).
- `llm_falso`: reemplaza al modelo de lenguaje de app.core.llm con respuestas, llamadas a
  herramientas y fallas programadas; guarda cada petición (#230).
- `_sin_llm_real` (automática, de sesión): borra la configuración LLM_* del .env y hace fallar
  cualquier petición HTTP real del adaptador (app/core/llm.py): ningún test habla con un
  proveedor, aunque el .env tenga una clave (#230).
- `_logger_del_llm_activo` (automática): reactiva el logger de app.core.llm para `caplog`.
- `_sin_planificador_real` (automática): apaga el hilo del planificador en todos los tests.
- `archivos_dir` (autouse): los archivos de app.core.archivos van a un tmp_path del test,
  nunca al volumen real.
- `cambiar_reglas`: cambia reglas de negocio (RNF-23) solo en este test, sin variables de entorno;
  `cambiar_reglas(limite_venta_internacional_horas=4)` o `with cambiar_reglas(...):`. Las
  constantes con nombre de los módulos (`reservas.service.VIGENCIA_RESERVA`…) son de solo
  lectura: `monkeypatch.setattr` sobre ellas lanza AttributeError; para cambiarlas se usa este
  fixture.
- `_reglas_del_srs` (automática, de sesión): los tests parten de los valores del SRS aunque el
  .env cambie alguna regla.
"""

import importlib
import json
import pkgutil
import smtplib
import threading
from collections import Counter, deque
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Self

import httpx
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, Table, create_engine, delete, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app import modules
from app.core import llm
from app.core.config import REGLAS_DE_NEGOCIO, Settings, cargar_configuracion, get_settings
from app.core.db import Base, get_db
from app.core.security import Rol
from app.main import app

CONTRASENA_TEST = "Clave1234"
CONEXIONES_SIMULTANEAS = 60  # 50 hilos (RNF-17) + holgura; PostgreSQL 16 admite 100
_ESPERA_LARGADA = 30  # s que un hilo espera a los demás en la barrera
_ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def _url_de_tests() -> str:
    settings = get_settings()
    if settings.test_database_url:
        return settings.test_database_url
    url = make_url(settings.database_url)
    return url.set(database=f"{url.database}_test").render_as_string(hide_password=False)


def _crear_base_si_no_existe(url: str) -> None:
    destino = make_url(url)
    admin = create_engine(destino.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        existe = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :nombre"),
            {"nombre": destino.database},
        )
        if not existe:
            conn.execute(text(f'CREATE DATABASE "{destino.database}"'))
    admin.dispose()


@pytest.fixture(autouse=True, scope="session")
def _sin_planificador_real() -> Iterator[None]:
    """El hilo del planificador nunca arranca en los tests (se prueba la clase con un reloj)."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(get_settings(), "planificador_activo", False)
        yield


@pytest.fixture(autouse=True, scope="session")
def _sin_llm_real() -> Iterator[None]:
    """Ningún test habla con un proveedor real aunque el .env tenga LLM_API_KEY (#230)."""

    def _sin_red(request: httpx.Request) -> httpx.Response:
        raise AssertionError(
            f"Un test intentó llamar al modelo de lenguaje real ({request.url.host}). "
            "Usa el fixture llm_falso."
        )

    with pytest.MonkeyPatch.context() as mp:
        settings = get_settings()
        sin_configurar: dict[str, Any] = {
            "llm_base_url": None,
            "llm_api_key": None,
            "llm_modelo": None,
            "llm_modelos_respaldo": (),
            "llm_parametros_extra": {},
            "llm_timeout_segundos": Settings.model_fields["llm_timeout_segundos"].default,
            "llm_max_tokens": Settings.model_fields["llm_max_tokens"].default,
        }
        for campo, valor in sin_configurar.items():
            mp.setattr(settings, campo, valor)
        # Tampoco las lee un `cargar_configuracion()` de un test.
        for campo in Settings.model_fields:
            if campo.startswith("llm_"):
                mp.delenv(campo.upper(), raising=False)
        mp.setattr(llm, "_transporte", httpx.MockTransport(_sin_red))
        yield


@pytest.fixture(autouse=True)
def _logger_del_llm_activo() -> None:
    """Los tests ven con `caplog` los logs de app.core.llm.

    alembic/env.py llama a logging.config.fileConfig al migrar la base de tests y apaga los
    loggers que ya existían.
    """
    llm.logger.disabled = False


@pytest.fixture(scope="session")
def engine_de_tests() -> Iterator[Engine]:
    """Base de tests desde cero en cada corrida, migrada con Alembic (prueba las migraciones)."""
    url = _url_de_tests()
    _crear_base_si_no_existe(url)
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    config = Config(str(_ALEMBIC_INI))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def archivos_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Los archivos subidos van a un directorio temporal del test, nunca al volumen real."""
    ruta = tmp_path / "archivos"  # no se crea: guardar() crea la raíz cuando hace falta
    monkeypatch.setattr(get_settings(), "archivos_dir", ruta)
    return ruta


# RNF-23: valores del SRS (Apéndice C), los defectos de Settings.
REGLAS_DEL_SRS: dict[str, int] = {
    campo: Settings.model_fields[campo].default for campo in REGLAS_DE_NEGOCIO
}


def aplicar_reglas(monkeypatch: pytest.MonkeyPatch, **cambios: int) -> Settings:
    """Cambia reglas de negocio (RNF-23) en la configuración compartida, con `monkeypatch`.

    Los nombres son los campos de Settings de REGLAS_DE_NEGOCIO. Valida igual que el arranque:
    un nombre desconocido lanza TypeError; cero, negativo o apertura ≤ cierre del check-in,
    ConfiguracionInvalida. Lo deshace el `monkeypatch` que se pase. Para un test usa el fixture
    `cambiar_reglas`; esta función sirve para fixtures propios de otro alcance.
    """
    desconocidas = sorted(set(cambios) - set(REGLAS_DE_NEGOCIO))
    if desconocidas:
        raise TypeError(
            f"No son reglas de negocio de Settings: {desconocidas}. "
            f"Usa una de {sorted(REGLAS_DE_NEGOCIO)}."
        )
    settings = get_settings()
    validada = cargar_configuracion(**{**settings.model_dump(), **cambios})
    for campo in cambios:
        monkeypatch.setattr(settings, campo, getattr(validada, campo))
    return settings


@pytest.fixture(autouse=True, scope="session")
def _reglas_del_srs() -> Iterator[None]:
    """Los tests parten de los valores del SRS aunque el .env cambie alguna regla (RNF-23)."""
    with pytest.MonkeyPatch.context() as mp:
        aplicar_reglas(mp, **REGLAS_DEL_SRS)
        yield


class ReglasCambiadas:
    """Lo que devuelve `cambiar_reglas(...)`: con `with`, el cambio se deshace al salir."""

    def __init__(self, parche: pytest.MonkeyPatch, settings: Settings) -> None:
        self._parche = parche
        self._settings = settings

    def __enter__(self) -> Settings:
        return self._settings

    def __exit__(self, *_: object) -> None:
        self._parche.undo()


@pytest.fixture
def cambiar_reglas() -> Iterator[Callable[..., ReglasCambiadas]]:
    """Cambia reglas de negocio solo durante el test, sin variables de entorno (RNF-23).

        def test_x(cambiar_reglas):
            cambiar_reglas(limite_venta_internacional_horas=4)      # hasta el final del test
            with cambiar_reglas(plazo_decision_fuerza_mayor_horas=1):  # solo en el bloque
                ...

    Los nombres son los campos de Settings (ver REGLAS_DE_NEGOCIO en app/core/config.py). Las
    constantes con nombre de los módulos (`reservas.service.VIGENCIA_RESERVA`…) y
    `vuelos.service.limite_de_venta` ven el cambio de inmediato. Al terminar el test todo
    vuelve a los valores del SRS.
    """
    parches: list[pytest.MonkeyPatch] = []

    def _cambiar(**cambios: int) -> ReglasCambiadas:
        parche = pytest.MonkeyPatch()
        parches.append(parche)
        try:
            return ReglasCambiadas(parche, aplicar_reglas(parche, **cambios))
        except BaseException:
            parche.undo()
            raise

    yield _cambiar
    for parche in reversed(parches):
        parche.undo()


class _ConexionSmtpFalsa:
    def __init__(self, enviados: list[EmailMessage], rechazados: set[str]) -> None:
        self._enviados = enviados
        self._rechazados = rechazados

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def send_message(self, mensaje: EmailMessage) -> None:
        destinatario = str(mensaje["To"])
        if destinatario in self._rechazados:
            raise smtplib.SMTPRecipientsRefused({destinatario: (550, b"Buzon inexistente")})
        self._enviados.append(mensaje)

    def quit(self) -> None:
        return None

    def close(self) -> None:
        return None


class SmtpFalso:
    """Servidor SMTP simulado que reemplaza smtplib.SMTP (fixture `smtp_falso`).

    enviados: mensajes aceptados; conexiones: (host, puerto) de cada conexión;
    sin_conexion=True: conectar lanza ConnectionRefusedError; rechazados: destinatarios que el
    servidor rechaza con SMTPRecipientsRefused.
    """

    def __init__(self) -> None:
        self.enviados: list[EmailMessage] = []
        self.conexiones: list[tuple[str, int]] = []
        self.sin_conexion = False
        self.rechazados: set[str] = set()

    def __call__(self, host: str, port: int, timeout: float | None = None) -> _ConexionSmtpFalsa:
        if self.sin_conexion:
            raise ConnectionRefusedError("SMTP simulado fuera de servicio")
        self.conexiones.append((host, port))
        return _ConexionSmtpFalsa(self.enviados, self.rechazados)


@dataclass(frozen=True)
class PeticionLLM:
    """Lo que el código pidió al modelo de lenguaje en una llamada a `llm.completar`."""

    mensajes: tuple[llm.Mensaje, ...]
    herramientas: tuple[llm.Herramienta, ...]
    max_tokens: int | None
    plazo_segundos: float | None

    @property
    def nombres_de_herramientas(self) -> frozenset[str]:
        return frozenset(h.nombre for h in self.herramientas)


MODELO_FALSO = "modelo-falso"


class LLMFalso:
    """Modelo de lenguaje simulado que reemplaza a `llm.completar` (fixture `llm_falso`, #230).

    Las respuestas se programan en orden, una por cada llamada que haga el código; una llamada
    sin respuesta programada falla el test (`AssertionError`). Un chatbot que usa una
    herramienta hace dos rondas:

        def test_x(llm_falso):
            llm_falso.llamar("buscar_vuelos", {"origen": "PEI"}).responder("Encontré 3 vuelos.")
            ...
            assert llm_falso.peticiones[0].nombres_de_herramientas == {"buscar_vuelos"}
            assert llm_falso.ultima_peticion.mensajes[-1].rol == "tool"

    peticiones: cada llamada recibida (mensajes, herramientas, max_tokens y plazo).
    """

    def __init__(self) -> None:
        self.peticiones: list[PeticionLLM] = []
        self._cola: deque[
            llm.RespuestaLLM | llm.ProveedorNoDisponible | Callable[[PeticionLLM], llm.RespuestaLLM]
        ] = deque()
        self._llamadas = 0

    @property
    def ultima_peticion(self) -> PeticionLLM:
        return self.peticiones[-1]

    def responder(self, texto: str, *, modelo: str = MODELO_FALSO) -> Self:
        """La siguiente llamada recibe este texto."""
        return self.programar(llm.RespuestaLLM(texto=texto, modelo=modelo))

    def llamar(
        self, nombre: str, argumentos: dict[str, Any] | None = None, *, texto: str = ""
    ) -> Self:
        """La siguiente llamada recibe una llamada a la herramienta `nombre`."""
        return self.llamar_varias((nombre, argumentos), texto=texto)

    def llamar_varias(self, *llamadas: tuple[str, dict[str, Any] | None], texto: str = "") -> Self:
        """La siguiente llamada recibe varias llamadas a herramientas a la vez."""
        creadas = tuple(
            llm.LlamadaHerramienta(
                id=f"llamada_{i}",
                nombre=nombre,
                argumentos=dict(argumentos or {}),
                argumentos_json=json.dumps(argumentos or {}, ensure_ascii=False),
            )
            for i, (nombre, argumentos) in enumerate(llamadas, start=1)
        )
        return self.programar(llm.RespuestaLLM(texto=texto, llamadas=creadas, modelo=MODELO_FALSO))

    def fallar(self, motivo: str = "proveedor simulado sin respuesta") -> Self:
        """La siguiente llamada lanza `llm.ProveedorNoDisponible` (RF-71)."""
        return self.programar(llm.ProveedorNoDisponible(motivo))

    def programar(
        self,
        respuesta: llm.RespuestaLLM
        | llm.ProveedorNoDisponible
        | Callable[[PeticionLLM], llm.RespuestaLLM],
    ) -> Self:
        """Encola una respuesta, una falla o una función que la arma a partir de la petición."""
        self._cola.append(respuesta)
        return self

    def completar(
        self,
        mensajes: tuple[llm.Mensaje, ...],
        *,
        herramientas: tuple[llm.Herramienta, ...],
        max_tokens: int | None,
        plazo_segundos: float | None,
    ) -> llm.RespuestaLLM:
        peticion = PeticionLLM(mensajes, herramientas, max_tokens, plazo_segundos)
        self.peticiones.append(peticion)
        self._llamadas += 1
        if not self._cola:
            raise AssertionError(
                f"llm_falso: la llamada {self._llamadas} no tiene respuesta programada; "
                "usa responder(), llamar() o fallar()."
            )
        siguiente = self._cola.popleft()
        if isinstance(siguiente, llm.ProveedorNoDisponible):
            raise siguiente
        if callable(siguiente):
            return siguiente(peticion)
        return siguiente


@pytest.fixture
def llm_falso(monkeypatch: pytest.MonkeyPatch) -> LLMFalso:
    """`llm.completar` responde lo que programe el test, sin red (#230)."""
    falso = LLMFalso()
    monkeypatch.setattr(llm, "_proveedor", lambda: falso)
    return falso


@pytest.fixture
def smtp_falso(monkeypatch: pytest.MonkeyPatch) -> SmtpFalso:
    """app.core.mail entrega a un servidor SMTP simulado (issue #5)."""
    servidor = SmtpFalso()
    monkeypatch.setattr(smtplib, "SMTP", servidor)
    return servidor


@pytest.fixture
def db(engine_de_tests: Engine) -> Iterator[Session]:
    """Sesión dentro de una transacción que se revierte al terminar el test.

    Los commit() del código bajo prueba se convierten en SAVEPOINT, así que no tocan la base.
    """
    with engine_de_tests.connect() as conn:
        transaccion = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaccion.rollback()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    # https para que la cookie de sesión viaje también con COOKIE_SECURE=true.
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def crear_usuario(db: Session) -> Callable[..., Any]:
    from app.modules.usuarios import service as usuarios_service

    def _crear(
        rol: Rol = Rol.CLIENTE,
        *,
        nombre_usuario: str | None = None,
        contrasena: str = CONTRASENA_TEST,
        email: str | None = None,
        activo: bool = True,
        registro_completo: bool = True,
    ) -> Any:
        nombre = nombre_usuario or f"{rol.value}_test"
        usuario = usuarios_service.crear_usuario(
            db,
            nombre_usuario=nombre,
            contrasena=contrasena,
            rol=rol,
            email=email,
            activo=activo,
        )
        if not registro_completo:
            usuario.registro_completo = False
            db.commit()
        return usuario

    return _crear


@pytest.fixture
def client_como(
    client: TestClient, crear_usuario: Callable[..., Any]
) -> Callable[[Rol], TestClient]:
    """`client_como(Rol.ADMIN)` crea un usuario de ese rol e inicia sesión con él."""

    def _como(rol: Rol) -> TestClient:
        usuario = crear_usuario(rol)
        respuesta = client.post(
            "/api/v1/auth/login",
            json={"usuario": usuario.nombre_usuario, "contrasena": CONTRASENA_TEST},
        )
        if respuesta.status_code != 200:
            raise AssertionError(respuesta.text)
        return client

    return _como


def _tablas_de_hijas_a_padres() -> list[Table]:
    """Todas las tablas del proyecto, de las que dependen de otras a las que no dependen."""
    # Mismo descubrimiento que alembic/env.py: cada app/modules/<modulo>/models.py registra las
    # suyas en Base.metadata (las de core/db.py ya están registradas por el import de arriba).
    for modulo in pkgutil.iter_modules(modules.__path__):
        if modulo.ispkg:
            try:
                importlib.import_module(f"app.modules.{modulo.name}.models")
            except ModuleNotFoundError as exc:
                if exc.name != f"app.modules.{modulo.name}.models":
                    raise
    return list(reversed(Base.metadata.sorted_tables))


class BaseConfirmada:
    """Sesiones que confirman de verdad, una por hilo, sobre la base de tests (fixture
    `base_confirmada`, #129).

    `en_paralelo` lanza varios trabajos a la vez, cada uno con su propia sesión y su propia
    conexión. Lo que un trabajo confirma lo ven los demás. Al terminar el test, `limpiar` borra
    todo lo que se confirmó: las filas con id mayor que el que había al empezar.
    """

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        # Igual que SessionLocal de app/core/db.py.
        self._sesiones = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        self._tablas = _tablas_de_hijas_a_padres()
        self._filas_iniciales = self._contar()
        self._ultimo_id = self._ultimos_ids()

    def sesion(self) -> Session:
        """Sesión nueva sobre su propia conexión; quien la pide la cierra."""
        return self._sesiones()

    def en_paralelo[T](self, trabajos: Sequence[Callable[[Session], T]]) -> list[T]:
        """Corre cada trabajo en su hilo y su sesión; todos arrancan a la vez.

        Cada hilo toma su conexión y espera en una barrera: nadie empieza hasta que todos
        tienen la suya, así que las transacciones se solapan de verdad. Devuelve los resultados
        en el orden de `trabajos`. Si alguno lanza una excepción, la relanza (la primera que no
        sea de la barrera) con una nota que dice cuántos hilos fallaron y por qué.
        """
        total = len(trabajos)
        if not 0 < total <= CONEXIONES_SIMULTANEAS:
            raise ValueError(f"Se admiten de 1 a {CONEXIONES_SIMULTANEAS} trabajos, no {total}.")
        barrera = threading.Barrier(total, timeout=_ESPERA_LARGADA)

        def _hilo(trabajo: Callable[[Session], T]) -> T:
            with self._sesiones() as sesion:
                try:
                    sesion.execute(text("SELECT 1"))  # toma la conexión antes de la largada
                except BaseException:
                    barrera.abort()
                    raise
                barrera.wait()
                return trabajo(sesion)

        with ThreadPoolExecutor(max_workers=total, thread_name_prefix="base-confirmada") as pool:
            futuros = [pool.submit(_hilo, trabajo) for trabajo in trabajos]

        excepciones = [e for futuro in futuros if (e := futuro.exception()) is not None]
        if excepciones:
            primera = next(
                (e for e in excepciones if not isinstance(e, threading.BrokenBarrierError)),
                excepciones[0],
            )
            tipos = Counter(type(e).__name__ for e in excepciones)
            primera.add_note(f"Fallaron {len(excepciones)} de {total} hilos: {dict(tipos)}")
            raise primera
        return [futuro.result() for futuro in futuros]

    def filas_nuevas(self) -> dict[str, int]:
        """Diferencia de filas de cada tabla respecto del inicio; solo las que cambiaron."""
        actuales = self._contar()
        return {
            nombre: actuales[nombre] - inicial
            for nombre, inicial in self._filas_iniciales.items()
            if actuales[nombre] != inicial
        }

    def limpiar(self) -> None:
        """Borra lo que el test confirmó: las filas con id mayor que el del inicio.

        No se usa TRUNCATE porque la base de tests es una sola para toda la corrida: guarda lo
        que siembran las migraciones (ciudades) y hay tests que suponen las demás tablas vacías.
        TRUNCATE ... CASCADE arrastraría tablas sin avisar y exige un bloqueo exclusivo. Borrar
        por id quita solo lo creado aquí, y las secuencias nunca retroceden. Es idempotente.
        """
        with self.engine.begin() as conexion:
            for tabla in self._tablas:
                if "id" in tabla.c:
                    conexion.execute(delete(tabla).where(tabla.c.id > self._ultimo_id[tabla.name]))

    def _contar(self) -> dict[str, int]:
        with self.engine.connect() as conexion:
            return {
                tabla.name: conexion.execute(select(func.count()).select_from(tabla)).scalar_one()
                for tabla in self._tablas
            }

    def _ultimos_ids(self) -> dict[str, int]:
        with self.engine.connect() as conexion:
            return {
                tabla.name: conexion.execute(
                    select(func.coalesce(func.max(tabla.c.id), 0))
                ).scalar_one()
                for tabla in self._tablas
                if "id" in tabla.c
            }


# Fixtures que envuelven la prueba en una transacción que se revierte: con ellas lo que se
# confirma en otra conexión no se vería, o se mezclaría con lo que `base_confirmada` borra.
_FIXTURES_CON_ROLLBACK = frozenset({"db", "client", "crear_usuario", "client_como"})


@pytest.fixture
def base_confirmada(
    request: pytest.FixtureRequest, engine_de_tests: Engine
) -> Iterator[BaseConfirmada]:
    """Sesiones que confirman de verdad, una por hilo, para pruebas de concurrencia (#129, RNF-17).

    A diferencia de `db`, lo confirmado lo ven las demás conexiones. Al terminar borra todo lo
    que el test confirmó (filas con id mayor que el inicial) y falla si alguna tabla no volvió a
    su conteo. No se combina con `db`, `client`, `crear_usuario` ni `client_como`.
    """
    mezcladas = _FIXTURES_CON_ROLLBACK & set(request.fixturenames)
    if mezcladas:
        pytest.fail(f"base_confirmada no se combina con {sorted(mezcladas)}", pytrace=False)
    # El pool por defecto (5 + 10) no alcanza para 50 hilos con una conexión cada uno.
    engine = create_engine(
        engine_de_tests.url, pool_size=CONEXIONES_SIMULTANEAS, max_overflow=0, pool_pre_ping=True
    )
    try:
        base = BaseConfirmada(engine)
        yield base
        base.limpiar()
        sobrantes = base.filas_nuevas()
    finally:
        engine.dispose()
    if sobrantes:
        raise AssertionError(f"La prueba dejó datos confirmados en la base de tests: {sobrantes}")
