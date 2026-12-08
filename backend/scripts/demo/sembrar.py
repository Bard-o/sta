"""Puebla una base con datos de demostración (issue #285).

Uso, desde la raíz del repositorio (la base es la de `DATABASE_URL`):

    docker compose run --rm backend uv run python -m scripts.demo.sembrar
    docker compose run --rm backend uv run python -m scripts.demo.sembrar \
        --contrasena 'Demo2026x' --credenciales /tmp/credenciales-demo.txt

Crea administradores, clientes, vuelos nacionales e internacionales (los próximos 45 días, con
Pereira ↔ Bogotá todos los días), promociones vigentes, saldo en el monedero, compras, reservas
y mensajes del muro con respuestas. Todo pasa por las funciones públicas de los `service.py`,
así que se respetan las reglas del negocio, la auditoría y las noticias.

Se puede correr más de una vez: los usuarios, los vuelos, las promociones, los viajes y los
mensajes que ya existen se reconocen y no se duplican. Los datos salen de un generador con
semilla: la misma semilla da los mismos vuelos.

La contraseña de todos los usuarios de demostración sale de `--contrasena`, de `DEMO_CONTRASENA`
o, si faltan, se genera una al azar. Nunca se imprime: queda en el archivo de `--credenciales`
(permisos 600), junto con los nombres de usuario.
"""

from __future__ import annotations

import argparse
import os
import random
import secrets
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import MetaData, Table, select, update
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.errors import AppError
from app.core.security import Rol, hash_contrasena, verificar_contrasena
from app.modules.monedero import service as monedero_service
from app.modules.monedero.schemas import RecargaEntrada, TarjetaEntrada
from app.modules.muro import service as muro_service
from app.modules.muro.schemas import MensajeMuroEntrada, RespuestaMuroEntrada
from app.modules.reservas import service as reservas_service
from app.modules.reservas.schemas import TramoViajeEntrada, ViajeEntrada, ViajeroEntrada
from app.modules.usuarios import service as usuarios_service
from app.modules.usuarios.schemas import PerfilEntrada
from app.modules.vuelos import service as vuelos_service
from app.modules.vuelos.schemas import PromocionEntrada, VueloEntrada

SEMILLA = 285
DIAS_DE_VUELOS = 45
PRIMER_DIA = 2  # el primer vuelo sale pasado mañana: la venta cierra antes de la salida
VUELOS_ALEATORIOS = 120
PROMOCIONES = 14
ZONA_BOGOTA = ZoneInfo("America/Bogota")
VISA_DE_PRUEBA = "4242424242424242"
DOMINIO_CORREO = "sta.test"

ADMINISTRADORES = [
    ("adm_valentina", "Valentina", "Ospina Duque"),
    ("adm_andres", "Andrés", "Cardona Ríos"),
    ("adm_marcela", "Marcela", "Londoño Arias"),
]

NOMBRES = [
    "Laura", "Carlos", "Daniela", "Santiago", "Camila", "Juan", "Valeria", "Mateo", "Sofía",
    "Sebastián", "Isabella", "Nicolás", "Mariana", "Felipe", "Natalia", "David", "Paula",
    "Alejandro", "Juliana", "Esteban", "Manuela", "Julián", "Catalina", "Tomás",
]  # fmt: skip
APELLIDOS = [
    "Gómez", "Rodríguez", "Martínez", "López", "García", "Hernández", "Ramírez", "Torres",
    "Vargas", "Castaño", "Giraldo", "Zapata", "Ortiz", "Mejía", "Quintero", "Salazar",
    "Restrepo", "Arango", "Montoya", "Cano", "Osorio", "Henao", "Bedoya", "Jaramillo",
]  # fmt: skip

# Peso de cada ciudad al elegir rutas: los hubs concentran los vuelos (producto de los dos).
PESO_CIUDAD = {
    "BOG": 10, "MDE": 6, "CLO": 5, "CTG": 5, "BAQ": 4, "PEI": 8, "BGA": 3, "SMR": 3, "ADZ": 3,
    "CUC": 2, "MIA": 5, "JFK": 4, "MAD": 4, "EZE": 2,
}  # fmt: skip
HORAS = (5, 6, 7, 8, 9, 10, 12, 14, 15, 16, 17, 18, 19, 20)

MENSAJES_DEL_MURO = [
    ("felicitacion", "Excelente atención en el aeropuerto, el personal fue muy amable. Gracias."),
    ("peticion", "¿Pueden agregar más vuelos de Pereira a Cartagena los fines de semana?"),
    ("queja", "Mi vuelo salió con 40 minutos de retraso y nadie avisó por correo."),
    ("reclamo", "Pagué una reserva y el saldo del monedero no se actualizó de inmediato."),
    ("peticion", "Quisiera saber si habrá promociones para vuelos a Madrid en diciembre."),
    ("felicitacion", "La compra fue rápida y el mapa de sillas es muy claro. Buen trabajo."),
    ("queja", "El chatbot no me dio el precio de primera clase la primera vez que pregunté."),
    ("peticion", "¿Se puede cambiar la silla después de comprar? No encuentro la opción."),
]
RESPUESTAS_DEL_MURO = [
    "Gracias por escribirnos. Tomamos nota y lo revisamos con el equipo de operaciones.",
    "Lamentamos el inconveniente. Ya lo estamos revisando y te escribimos con novedades.",
    "Con gusto: puedes verlo en Mis viajes. Si no aparece, cuéntanos y lo resolvemos.",
    "Muchas gracias por tu mensaje, nos alegra que tu experiencia haya sido buena.",
]


@dataclass(frozen=True)
class Ruta:
    origen: str
    destino: str
    zona_origen: str
    tipo: str
    duracion: int
    peso: int


@dataclass(frozen=True)
class VueloSembrado:
    id: int
    codigo: str
    origen: str
    destino: str
    salida: datetime
    llegada: datetime


METADATA = MetaData()
TABLAS: dict[str, Table] = {}


def _tabla(db: Session, nombre: str) -> Table:
    if nombre not in TABLAS:
        TABLAS[nombre] = Table(nombre, METADATA, autoload_with=db.connection())
    return TABLAS[nombre]


# ---------- Usuarios ----------


def _asegurar_usuario(
    db: Session, *, nombre_usuario: str, contrasena: str, rol: Rol, email: str
) -> tuple[int, bool]:
    """Crea el usuario o lo deja listo (correo verificado, rol y contraseña). (id, creado)."""
    usuarios = _tabla(db, "usuarios")
    fila = db.execute(
        select(
            usuarios.c.id,
            usuarios.c.password_hash,
            usuarios.c.email_verificado,
            usuarios.c.rol,
        ).where(usuarios.c.nombre_usuario == nombre_usuario)
    ).first()
    if fila is None:
        usuario = usuarios_service.crear_usuario(
            db,
            nombre_usuario=nombre_usuario,
            contrasena=contrasena,
            rol=rol,
            email=email,
            email_verificado=True,
        )
        db.commit()
        return usuario.id, True
    cambios: dict[str, Any] = {}
    if not fila.email_verificado:
        cambios["email_verificado"] = True
    if not verificar_contrasena(contrasena, fila.password_hash):
        cambios["password_hash"] = hash_contrasena(contrasena)
    if cambios:
        db.execute(update(usuarios).where(usuarios.c.id == fila.id).values(**cambios))
        db.commit()
    return int(fila.id), False


def _completar_perfil(
    db: Session,
    *,
    usuario_id: int,
    nombres: str,
    apellidos: str,
    documento: str,
    email: str,
    telefono: str,
) -> None:
    """Perfil completo y documento: el cliente queda listo para reservar (RF-31)."""
    usuarios = _tabla(db, "usuarios")
    db.execute(
        update(usuarios)
        .where(usuarios.c.id == usuario_id)
        .values(tipo_documento="CC", numero_documento=documento)
    )
    db.commit()
    usuarios_service.actualizar_perfil(
        db,
        usuario_id,
        PerfilEntrada(
            nombres=nombres,
            apellidos=apellidos,
            fecha_nacimiento=date(1988 + usuario_id % 12, 1 + usuario_id % 12, 10),
            lugar_nacimiento={"pais": "CO", "municipio": "66001", "ciudad": None},
            direccion_facturacion="Cra. 7 # 19-28, Pereira",
            genero="femenino" if nombres[-1] == "a" else "masculino",
            email=email,
            telefono=telefono,
        ),
    )
    db.execute(update(usuarios).where(usuarios.c.id == usuario_id).values(registro_completo=True))
    db.commit()


def _sembrar_usuarios(db: Session, contrasena: str) -> tuple[list[int], list[dict[str, Any]]]:
    administradores: list[int] = []
    for nombre_usuario, nombres, apellidos in ADMINISTRADORES:
        email = f"{nombre_usuario}@{DOMINIO_CORREO}"
        usuario_id, creado = _asegurar_usuario(
            db, nombre_usuario=nombre_usuario, contrasena=contrasena, rol=Rol.ADMIN, email=email
        )
        if creado:
            _completar_perfil(
                db,
                usuario_id=usuario_id,
                nombres=nombres,
                apellidos=apellidos,
                documento=f"1088{usuario_id:06d}",
                email=email,
                telefono=f"31200{usuario_id:05d}"[:10],
            )
        administradores.append(usuario_id)

    clientes: list[dict[str, Any]] = []
    for i, (nombres, apellidos) in enumerate(zip(NOMBRES, APELLIDOS, strict=True), start=1):
        sin_tildes = unicodedata.normalize("NFKD", nombres).encode("ascii", "ignore").decode()
        nombre_usuario = f"cliente_{sin_tildes.lower()[:5]}{i:02d}"
        email = f"{nombre_usuario}@{DOMINIO_CORREO}"
        usuario_id, creado = _asegurar_usuario(
            db,
            nombre_usuario=nombre_usuario,
            contrasena=contrasena,
            rol=Rol.CLIENTE,
            email=email,
        )
        datos = {
            "id": usuario_id,
            "nombre_usuario": nombre_usuario,
            "nombres": nombres,
            "apellidos": apellidos,
            "documento": f"10{(i * 7_919_113) % 100_000_000:08d}",
            "email": email,
            "telefono": f"3{(i * 1_234_567) % 1_000_000_000:09d}",
        }
        if creado:
            _completar_perfil(
                db,
                usuario_id=usuario_id,
                nombres=nombres,
                apellidos=apellidos,
                documento=datos["documento"],
                email=email,
                telefono=datos["telefono"],
            )
        clientes.append(datos)
    return administradores, clientes


# ---------- Vuelos y promociones ----------


def _rutas_validas(db: Session) -> list[Ruta]:
    """Todos los pares de ciudades que RF-14 permite, con su duración y su peso."""
    ciudades = vuelos_service.listar_ciudades(db)
    rutas: list[Ruta] = []
    for origen in ciudades:
        for destino in ciudades:
            if origen.codigo == destino.codigo:
                continue
            try:
                tipo = vuelos_service.validar_ruta(origen, destino)
            except AppError:
                continue  # esa ruta no existe
            rutas.append(
                Ruta(
                    origen=origen.codigo,
                    destino=destino.codigo,
                    zona_origen=origen.zona_horaria,
                    tipo=tipo,
                    duracion=vuelos_service.calcular_duracion_minutos(origen, destino),
                    peso=PESO_CIUDAD.get(origen.codigo, 1) * PESO_CIUDAD.get(destino.codigo, 1),
                )
            )
    return rutas


def _redondear(valor: float) -> int:
    return max(1_000, round(valor / 1_000) * 1_000)


def _precios(rng: random.Random, ruta: Ruta) -> tuple[int, int]:
    """Precio de económica y de primera, creciente con la duración."""
    if ruta.tipo == "nacional":
        economica = _redondear(rng.uniform(0.8, 1.3) * (110_000 + 2_600 * ruta.duracion))
        primera = _redondear(economica * rng.uniform(2.2, 2.9))
    else:
        economica = _redondear(rng.uniform(0.85, 1.25) * (700_000 + 3_200 * ruta.duracion))
        primera = _redondear(economica * rng.uniform(2.5, 3.2))
    return economica, primera


def _programar(
    db: Session,
    rng: random.Random,
    ruta: Ruta,
    dia: date,
    hora: time,
    *,
    admin_id: int,
    ahora: datetime,
) -> VueloSembrado | None:
    economica, primera = _precios(rng, ruta)
    entrada = VueloEntrada(
        origen=ruta.origen,
        destino=ruta.destino,
        fecha_salida=dia,
        hora_salida=hora,
        precio_economica=economica,
        precio_primera=primera,
    )
    try:
        creado = vuelos_service.programar_vuelo(db, entrada, usuario_id=admin_id, ahora=ahora)
        db.commit()
    except AppError:
        db.rollback()  # ya existía un vuelo igual (idempotencia) o la regla no lo permite
        return None
    return VueloSembrado(
        creado.vuelo.id,
        creado.vuelo.codigo,
        ruta.origen,
        ruta.destino,
        creado.vuelo.salida,
        creado.vuelo.llegada,
    )


def _sembrar_vuelos(
    db: Session, rng: random.Random, *, admin_ids: Sequence[int], ahora: datetime
) -> tuple[list[VueloSembrado], int]:
    rutas = _rutas_validas(db)
    por_par = {(r.origen, r.destino): r for r in rutas}
    hoy = ahora.astimezone(ZONA_BOGOTA).date()
    nuevos: list[VueloSembrado] = []
    intentos = 0

    def crear(ruta: Ruta | None, dia: date, hora: time) -> None:
        nonlocal intentos
        if ruta is None:
            return
        intentos += 1
        vuelo = _programar(db, rng, ruta, dia, hora, admin_id=rng.choice(admin_ids), ahora=ahora)
        if vuelo is not None:
            nuevos.append(vuelo)

    # Columna vertebral: Pereira ↔ Bogotá a diario y Pereira ↔ Medellín / Cartagena a ratos, para
    # que «vuelos de Pereira a Bogotá el viernes» siempre tenga respuesta.
    for desplazamiento in range(PRIMER_DIA, PRIMER_DIA + 21):
        dia = hoy + timedelta(days=desplazamiento)
        for origen, destino, hora in (
            ("PEI", "BOG", time(6, 30)),
            ("PEI", "BOG", time(15, 0)),
            ("BOG", "PEI", time(9, 0)),
            ("BOG", "PEI", time(18, 15)),
            ("PEI", "MDE", time(7, 45)),
            ("MDE", "PEI", time(17, 30)),
        ):
            crear(por_par.get((origen, destino)), dia, hora)
        if desplazamiento % 2 == 0:
            crear(por_par.get(("PEI", "CTG")), dia, time(11, 20))
            crear(por_par.get(("CTG", "PEI")), dia, time(16, 40))
        if desplazamiento % 5 == 0:
            crear(por_par.get(("PEI", "MIA")), dia, time(9, 10))
            crear(por_par.get(("MIA", "PEI")), dia, time(14, 30))

    # El resto del catálogo, repartido en los 45 días con los hubs más frecuentes.
    for _ in range(VUELOS_ALEATORIOS):
        ruta = rng.choices(rutas, weights=[r.peso for r in rutas])[0]
        dia = hoy + timedelta(days=rng.randint(PRIMER_DIA, DIAS_DE_VUELOS))
        crear(ruta, dia, time(rng.choice(HORAS), rng.randrange(0, 60, 5)))
    return nuevos, intentos


def _vuelos_a_la_venta(db: Session, ahora: datetime) -> list[VueloSembrado]:
    """Los vuelos programados (también los de corridas anteriores), por salida ascendente."""
    hoy = ahora.astimezone(ZONA_BOGOTA).date()
    encontrados: list[VueloSembrado] = []
    pagina = 1
    while True:
        lista = vuelos_service.listar_vuelos_gestion(
            db,
            desde=hoy,
            hasta=hoy + timedelta(days=DIAS_DE_VUELOS + 2),
            pagina=pagina,
            por_pagina=100,
            ahora=ahora,
        )
        for item in lista.items:
            encontrados.append(
                VueloSembrado(
                    item.vuelo.id,
                    item.vuelo.codigo,
                    item.origen.codigo,
                    item.destino.codigo,
                    item.vuelo.salida,
                    item.vuelo.llegada,
                )
            )
        if pagina * 100 >= lista.total:
            break
        pagina += 1
    return sorted(encontrados, key=lambda v: v.salida)


def _sembrar_promociones(
    db: Session,
    rng: random.Random,
    vuelos: Sequence[VueloSembrado],
    *,
    admin_id: int,
    ahora: datetime,
) -> int:
    ya = vuelos_service.listar_promociones(db, estado="vigente", por_pagina=100, ahora=ahora)
    if ya.total >= PROMOCIONES:
        return 0
    creadas = 0
    candidatos = [v for v in vuelos if v.salida > ahora + timedelta(days=4)]
    for vuelo in rng.sample(candidatos, k=min(len(candidatos), PROMOCIONES * 2)):
        if creadas >= PROMOCIONES - ya.total:
            break
        entrada = PromocionEntrada(
            porcentaje=rng.choice([10, 15, 20, 25, 30, 35]),
            clases=rng.choice([["economica"], ["economica"], ["economica", "primera"]]),
            inicio=ahora - timedelta(minutes=5),
            fin=min(ahora + timedelta(days=20), vuelo.salida - timedelta(days=1)),
        )
        try:
            vuelos_service.crear_promocion(db, vuelo.id, entrada, usuario_id=admin_id, ahora=ahora)
            db.commit()
            creadas += 1
        except AppError:
            db.rollback()
    return creadas


# ---------- Monedero, compras y reservas ----------


def _asegurar_saldo(db: Session, cliente: dict[str, Any], objetivo: int, ahora: datetime) -> None:
    tarjetas = [t for t in monedero_service.listar_tarjetas(db, cliente["id"], ahora=ahora)]
    tarjeta = next((t for t in tarjetas if not t.vencida), None)
    if tarjeta is None:
        mes = (ahora.month % 12) + 1
        tarjeta = monedero_service.registrar_tarjeta(
            db,
            cliente["id"],
            TarjetaEntrada(
                tipo="credito",
                titular=f"{cliente['nombres']} {cliente['apellidos']}".upper(),
                numero=VISA_DE_PRUEBA,
                vencimiento=f"{mes:02d}/{(ahora.year + 5) % 100:02d}",
                cvv="123",
            ),
            ahora=ahora,
        )
        db.commit()
    saldo = monedero_service.saldo_de(db, cliente["id"])
    if saldo < objetivo:
        monedero_service.recargar(
            db,
            cliente["id"],
            RecargaEntrada(tarjeta_id=tarjeta.id, valor=objetivo - saldo),
            ahora=ahora,
        )
        db.commit()


def _tiene_viajes(db: Session, cliente_id: int, ahora: datetime) -> bool:
    return any(
        reservas_service.listar_mis_viajes(
            db, cliente_id, tipo=tipo, por_pagina=1, ahora=ahora
        ).total
        for tipo in ("reserva", "compra")
    )


def _viajero(cliente: dict[str, Any], clases: list[str]) -> ViajeroEntrada:
    return ViajeroEntrada(
        tipo_documento="CC",
        numero_documento=cliente["documento"],
        nombres=cliente["nombres"],
        apellidos=cliente["apellidos"],
        fecha_nacimiento=date(1990, 5, 15),
        genero="femenino" if cliente["nombres"][-1] == "a" else "masculino",
        telefono=cliente["telefono"],
        email=cliente["email"],
        contacto_nombre="María Pérez",
        contacto_telefono="3007654321",
        clases=clases,  # type: ignore[arg-type]
    )


def _entrada(cliente: dict[str, Any], tramos: Sequence[VueloSembrado], clase: str) -> ViajeEntrada:
    return ViajeEntrada(
        tramos=[TramoViajeEntrada(vuelo_id=v.id) for v in tramos],
        viajeros=[_viajero(cliente, [clase] * len(tramos))],
    )


def _sembrar_viajes(
    db: Session,
    rng: random.Random,
    clientes: Sequence[dict[str, Any]],
    vuelos: Sequence[VueloSembrado],
    ahora: datetime,
) -> dict[str, int]:
    contadores = {"compras": 0, "reservas": 0}
    desde_pereira = [
        v for v in vuelos if v.origen == "PEI" and v.salida > ahora + timedelta(days=3)
    ]
    otros = [v for v in vuelos if v.salida > ahora + timedelta(days=3)]
    if not desde_pereira or not otros:
        return contadores

    for i, cliente in enumerate(clientes[:16]):
        _asegurar_saldo(
            db, cliente, rng.choice([1_500_000, 2_500_000, 4_000_000, 6_000_000]), ahora
        )
        if _tiene_viajes(db, cliente["id"], ahora):
            continue  # ya tiene viajes de una corrida anterior
        clase = "primera" if i % 5 == 4 else "economica"

        ida = rng.choice(desde_pereira)
        vuelta = next(
            (
                v
                for v in vuelos
                if v.origen == ida.destino
                and v.destino == "PEI"
                and v.salida > ida.llegada + timedelta(hours=26)
            ),
            None,
        )
        tramos = [ida] if i % 4 else ([ida, vuelta] if vuelta else [ida])
        try:
            if i % 3 == 1:
                reservas_service.crear_reserva(
                    db, cliente["id"], _entrada(cliente, tramos, clase), ahora=ahora
                )
                db.commit()
                contadores["reservas"] += 1
            else:
                compra = reservas_service.crear_compra(
                    db, cliente["id"], _entrada(cliente, tramos, clase), ahora=ahora
                )
                db.commit()
                reservas_service.confirmar_compra(db, cliente["id"], compra.id, ahora=ahora)
                db.commit()
                contadores["compras"] += 1
        except AppError:
            db.rollback()
        # Algunos clientes, además, dejan una reserva sin pagar en otro vuelo.
        if i % 3 == 0:
            otro = rng.choice([v for v in otros if v.id not in {t.id for t in tramos}])
            try:
                reservas_service.crear_reserva(
                    db, cliente["id"], _entrada(cliente, [otro], "economica"), ahora=ahora
                )
                db.commit()
                contadores["reservas"] += 1
            except AppError:
                db.rollback()
    return contadores


# ---------- Muro ----------


def _sembrar_muro(
    db: Session,
    rng: random.Random,
    clientes: Sequence[dict[str, Any]],
    admin_ids: Sequence[int],
) -> tuple[int, int]:
    publicados = respondidos = 0
    for (tipo, texto), cliente in zip(MENSAJES_DEL_MURO, clientes[4:], strict=False):
        if muro_service.obtener_muro(db, cliente["id"], por_pagina=1).total:
            continue
        mensaje = muro_service.publicar_mensaje(
            db,
            cliente["id"],
            MensajeMuroEntrada(tipo=tipo, texto=texto),  # type: ignore[arg-type]
        )
        db.commit()
        publicados += 1
        if publicados % 3 != 0:  # algunos quedan sin responder, para la bandeja
            muro_service.responder_mensaje(
                db,
                mensaje.id,
                rng.choice(admin_ids),
                RespuestaMuroEntrada(texto=rng.choice(RESPUESTAS_DEL_MURO)),
            )
            db.commit()
            respondidos += 1
    return publicados, respondidos


# ---------- Programa ----------


def _credenciales(ruta: Path, contrasena: str, clientes: Sequence[dict[str, Any]]) -> None:
    lineas = [
        "Usuarios de demostración (la misma contraseña para todos).",
        f"Contraseña: {contrasena}",
        "",
        "Administradores: " + ", ".join(nombre for nombre, _, _ in ADMINISTRADORES),
        "Clientes: " + ", ".join(c["nombre_usuario"] for c in clientes),
        "",
    ]
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    ruta.chmod(0o600)


def main() -> None:
    parser = argparse.ArgumentParser(description="Puebla la base con datos de demostración.")
    parser.add_argument("--contrasena", default=os.environ.get("DEMO_CONTRASENA"))
    parser.add_argument("--credenciales", type=Path, default=Path("credenciales-demo.txt"))
    parser.add_argument("--semilla", type=int, default=SEMILLA)
    argumentos = parser.parse_args()

    contrasena = argumentos.contrasena or f"Demo{secrets.token_hex(4)}7"
    rng = random.Random(argumentos.semilla)
    ahora = datetime.now(UTC)

    with SessionLocal() as db:
        admin_ids, clientes = _sembrar_usuarios(db, contrasena)
        print(f"Usuarios: {len(admin_ids)} administradores y {len(clientes)} clientes.")

        nuevos, intentos = _sembrar_vuelos(db, rng, admin_ids=admin_ids, ahora=ahora)
        print(f"Vuelos: {len(nuevos)} nuevos de {intentos} intentos.")

        vuelos = _vuelos_a_la_venta(db, ahora)
        print(f"Vuelos a la venta en total: {len(vuelos)}.")

        promociones = _sembrar_promociones(db, rng, vuelos, admin_id=admin_ids[0], ahora=ahora)
        print(f"Promociones nuevas: {promociones}.")

        viajes = _sembrar_viajes(db, rng, clientes, vuelos, ahora)
        print(f"Viajes: {viajes['compras']} compras y {viajes['reservas']} reservas.")

        publicados, respondidos = _sembrar_muro(db, rng, clientes, admin_ids)
        print(f"Muro: {publicados} mensajes, {respondidos} respondidos.")

    _credenciales(argumentos.credenciales, contrasena, clientes)
    print(f"Credenciales guardadas en {argumentos.credenciales} (permisos 600).")


if __name__ == "__main__":
    main()
