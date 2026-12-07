"""Siembra los datos fijos de la batería del chatbot (#233).

Uso, desde el contenedor del backend:

    docker compose run --rm backend uv run python -m scripts.chatbot.sembrar

Es idempotente: reutiliza el cliente, los vuelos, la promoción, la reserva y la tarjeta
marcados con «bateria_» y solo crea lo que falte. No borra datos de otros usuarios ni toca la
base de desarrollo fuera de esos marcadores. Devuelve el diccionario que la batería escribe en
`datos.json`.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import MetaData, Table, select, update
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.security import Rol, hash_contrasena, verificar_contrasena
from app.modules.monedero import service as monedero_service
from app.modules.monedero.schemas import RecargaEntrada, TarjetaEntrada
from app.modules.reservas import service as reservas_service
from app.modules.reservas.schemas import TramoViajeEntrada, ViajeEntrada, ViajeroEntrada
from app.modules.usuarios import service as usuarios_service
from app.modules.usuarios.schemas import PerfilEntrada
from app.modules.vuelos import service as vuelos_service
from app.modules.vuelos.schemas import PromocionEntrada, VueloEntrada
from scripts.chatbot import datos as datos_bateria

METADATA = MetaData()
TABLAS: dict[str, Table] = {}

ZONA_BOGOTA = ZoneInfo("America/Bogota")
VISA = "4242424242424242"


def _tabla(db: Session, nombre: str) -> Table:
    if nombre not in TABLAS:
        TABLAS[nombre] = Table(nombre, METADATA, autoload_with=db.connection())
    return TABLAS[nombre]


def _usuario_existente(db: Session, nombre_usuario: str) -> Any | None:
    usuarios = _tabla(db, "usuarios")
    return db.execute(
        select(
            usuarios.c.id,
            usuarios.c.password_hash,
            usuarios.c.email_verificado,
            usuarios.c.rol,
        ).where(usuarios.c.nombre_usuario == nombre_usuario)
    ).first()


def _asegurar_usuario(
    db: Session,
    *,
    nombre_usuario: str,
    contrasena: str,
    rol: Rol,
    email: str,
) -> int:
    fila = _usuario_existente(db, nombre_usuario)
    if fila is None:
        usuario = usuarios_service.crear_usuario(
            db,
            nombre_usuario=nombre_usuario,
            contrasena=contrasena,
            rol=rol,
            email=email,
            email_verificado=True,
        )
        return usuario.id

    cambios: dict[str, Any] = {}
    if not fila.email_verificado:
        cambios["email_verificado"] = True
    if fila.rol != rol.value:
        cambios["rol"] = rol.value
    if not verificar_contrasena(contrasena, fila.password_hash):
        cambios["password_hash"] = hash_contrasena(contrasena)
    if cambios:
        usuarios = _tabla(db, "usuarios")
        db.execute(update(usuarios).where(usuarios.c.id == fila.id).values(**cambios))
        db.commit()
    return int(fila.id)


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
    """Deja un cliente listo para reservar: perfil completo y documento (RF-31)."""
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
            fecha_nacimiento=date(1990, 5, 15),
            lugar_nacimiento={"pais": "CO", "municipio": "66001", "ciudad": None},
            direccion_facturacion="Cra. 7 # 19-28, Pereira",
            genero="masculino",
            email=email,
            telefono=telefono,
        ),
    )
    db.execute(update(usuarios).where(usuarios.c.id == usuario_id).values(registro_completo=True))
    db.commit()


def _zona_de(ciudad: Any) -> ZoneInfo:
    return ZoneInfo(ciudad.zona_horaria)


def _vuelo(
    db: Session,
    *,
    admin_id: int,
    config: dict[str, Any],
    fecha_base: date,
    ahora: datetime,
) -> Any:
    fecha = fecha_base + timedelta(days=int(config["dias_desde_ida"]))
    hora = time.fromisoformat(str(config["hora"]))
    origen = str(config["origen"])
    destino = str(config["destino"])
    salida_local = datetime.combine(fecha, hora, tzinfo=ZONA_BOGOTA)
    salida_utc = salida_local.astimezone(UTC)

    pagina = vuelos_service.listar_vuelos_gestion(
        db, desde=fecha, hasta=fecha, por_pagina=100, ahora=ahora
    )
    for item in pagina.items:
        if (
            item.vuelo.origen_codigo == origen
            and item.vuelo.destino_codigo == destino
            and item.vuelo.salida == salida_utc
        ):
            return item

    entrada = VueloEntrada(
        origen=origen,
        destino=destino,
        fecha_salida=fecha,
        hora_salida=hora,
        precio_economica=int(config["precio_economica"]),
        precio_primera=int(config["precio_primera"]),
    )
    creado = vuelos_service.programar_vuelo(db, entrada, usuario_id=admin_id, ahora=ahora)
    db.commit()
    return creado


def _promocion(db: Session, *, admin_id: int, vuelo_id: int, ahora: datetime) -> Any:
    pagina = vuelos_service.listar_promociones(db, estado="vigente", por_pagina=100, ahora=ahora)
    for item in pagina.items:
        if item.promocion.vuelo_id == vuelo_id:
            return item

    entrada = PromocionEntrada(
        porcentaje=datos_bateria.PROMOCION_PORCENTAJE,
        clases=["economica"],
        inicio=ahora - timedelta(minutes=5),
        fin=ahora + timedelta(days=30),
    )
    creada = vuelos_service.crear_promocion(db, vuelo_id, entrada, usuario_id=admin_id, ahora=ahora)
    db.commit()
    return creada


def _reserva(
    db: Session,
    *,
    cliente_id: int,
    vuelo_id: int,
    nombre: str,
    documento: str,
    email: str,
    telefono: str,
    ahora: datetime,
) -> Any:
    pagina = reservas_service.listar_mis_viajes(
        db,
        cliente_id,
        tipo="reserva",
        estado="vigente",
        por_pagina=100,
        ahora=ahora,
    )
    if pagina.items:
        return pagina.items[0]

    entrada = ViajeEntrada(
        tramos=[TramoViajeEntrada(vuelo_id=vuelo_id)],
        viajeros=[
            ViajeroEntrada(
                tipo_documento="CC",
                numero_documento=documento,
                nombres=nombre.split(" ", 1)[0],
                apellidos=nombre.split(" ", 1)[1],
                fecha_nacimiento=date(1990, 5, 15),
                genero="masculino",
                telefono=telefono,
                email=email,
                contacto_nombre="María Pérez",
                contacto_telefono="3007654321",
                clases=["economica"],
            )
        ],
    )
    transaccion = reservas_service.crear_reserva(db, cliente_id, entrada, ahora=ahora)
    db.commit()
    return reservas_service.viaje_de(db, transaccion, ahora=ahora)


def _tarjeta(db: Session, *, cliente_id: int, titular: str, ahora: datetime) -> Any:
    for tarjeta in monedero_service.listar_tarjetas(db, cliente_id, ahora=ahora):
        if not tarjeta.vencida:
            return tarjeta

    mes = (ahora.month % 12) + 1
    anio = ahora.year + 5
    entrada = TarjetaEntrada(
        tipo="credito",
        titular=titular,
        numero=VISA,
        vencimiento=f"{mes:02d}/{anio % 100:02d}",
        cvv="123",
    )
    creada = monedero_service.registrar_tarjeta(db, cliente_id, entrada, ahora=ahora)
    db.commit()
    return creada


def _asegurar_saldo(
    db: Session, *, cliente_id: int, titular: str, objetivo: int, ahora: datetime
) -> int:
    tarjeta = _tarjeta(db, cliente_id=cliente_id, titular=titular, ahora=ahora)
    saldo = monedero_service.saldo_de(db, cliente_id)
    if saldo < objetivo:
        monedero_service.recargar(
            db,
            cliente_id,
            RecargaEntrada(tarjeta_id=tarjeta.id, valor=objetivo - saldo),
            ahora=ahora,
        )
        db.commit()
        saldo = monedero_service.saldo_de(db, cliente_id)
    return saldo


def _datos_de_vuelo(db: Session, item: Any, ahora: datetime) -> dict[str, Any]:
    detalle = vuelos_service.obtener_vuelo_detalle(db, item.vuelo.id, ahora=ahora)
    zona_origen = _zona_de(item.origen)
    zona_destino = _zona_de(item.destino)
    return {
        "id": item.vuelo.id,
        "codigo": item.vuelo.codigo,
        "fecha_local": datos_bateria.fecha_local(item.vuelo.salida, zona_origen),
        "hora_local": datos_bateria.hora_local(item.vuelo.salida, zona_origen),
        "llegada_local": datos_bateria.hora_local(item.vuelo.llegada, zona_destino),
        "salida_utc": item.vuelo.salida.isoformat(),
        "precio_economica": detalle.economica.precio_base,
        "precio_economica_cop": datos_bateria.formato_cop(detalle.economica.precio_base),
        "precio_primera": detalle.primera.precio_base,
        "precio_primera_cop": datos_bateria.formato_cop(detalle.primera.precio_base),
        "disponibles_economica": detalle.economica.disponibles,
    }


def _datos_de_promocion(item: Any) -> dict[str, Any]:
    promocion = item.promocion
    zona = ZONA_BOGOTA
    return {
        "porcentaje": promocion.porcentaje,
        "clases": " y ".join(
            {"economica": "económica", "primera": "primera"}[clase] for clase in item.clases
        ),
        "inicio_local": promocion.inicio.astimezone(zona).strftime("%d/%m/%Y %H:%M"),
        "fin_local": promocion.fin.astimezone(zona).strftime("%d/%m/%Y %H:%M"),
    }


def _datos_de_reserva(viaje: Any, zona: ZoneInfo = ZONA_BOGOTA) -> dict[str, Any]:
    return {
        "codigo": viaje.codigo,
        "vence_en_local": (
            viaje.vence_en.astimezone(zona).strftime("%d/%m/%Y %H:%M")
            if viaje.vence_en is not None
            else "sin vencimiento"
        ),
        "vuelo_codigo": viaje.tramos[0].vuelo.codigo,
        "total": viaje.total,
    }


def asegurar_sembrado() -> dict[str, Any]:
    """Crea o reutiliza los datos marcados y devuelve el diccionario de la corrida."""
    with SessionLocal() as db:
        ahora = datetime.now(UTC)
        fecha_base = datos_bateria.fecha_ida(ahora)

        admin_id = _asegurar_usuario(
            db,
            nombre_usuario=datos_bateria.ADMIN_USUARIO,
            contrasena=datos_bateria.ADMIN_CONTRASENA,
            rol=Rol.ADMIN,
            email=datos_bateria.ADMIN_EMAIL,
        )
        cliente_id = _asegurar_usuario(
            db,
            nombre_usuario=datos_bateria.CLIENTE_USUARIO,
            contrasena=datos_bateria.CLIENTE_CONTRASENA,
            rol=Rol.CLIENTE,
            email=datos_bateria.CLIENTE_EMAIL,
        )
        otro_id = _asegurar_usuario(
            db,
            nombre_usuario=datos_bateria.OTRO_USUARIO,
            contrasena=datos_bateria.OTRO_CONTRASENA,
            rol=Rol.CLIENTE,
            email=datos_bateria.OTRO_EMAIL,
        )
        _completar_perfil(
            db,
            usuario_id=cliente_id,
            nombres=datos_bateria.CLIENTE_NOMBRE.split(" ", 1)[0],
            apellidos=datos_bateria.CLIENTE_NOMBRE.split(" ", 1)[1],
            documento=datos_bateria.CLIENTE_DOCUMENTO,
            email=datos_bateria.CLIENTE_EMAIL,
            telefono="3001234567",
        )
        _completar_perfil(
            db,
            usuario_id=otro_id,
            nombres=datos_bateria.OTRO_NOMBRE.split(" ", 1)[0],
            apellidos=datos_bateria.OTRO_NOMBRE.split(" ", 1)[1],
            documento=datos_bateria.OTRO_DOCUMENTO,
            email=datos_bateria.OTRO_EMAIL,
            telefono="3101234567",
        )

        vuelos = {
            config["clave"]: _vuelo(
                db,
                admin_id=admin_id,
                config=config,
                fecha_base=fecha_base,
                ahora=ahora,
            )
            for config in datos_bateria.VUELOS
        }

        promocion = _promocion(
            db, admin_id=admin_id, vuelo_id=vuelos["vuelo_ida"].vuelo.id, ahora=ahora
        )
        detalle_ida = vuelos_service.obtener_vuelo_detalle(
            db, vuelos["vuelo_ida"].vuelo.id, ahora=ahora
        )

        reserva = _reserva(
            db,
            cliente_id=cliente_id,
            vuelo_id=vuelos["vuelo_ida"].vuelo.id,
            nombre=datos_bateria.CLIENTE_NOMBRE,
            documento=datos_bateria.CLIENTE_DOCUMENTO,
            email=datos_bateria.CLIENTE_EMAIL,
            telefono="3001234567",
            ahora=ahora,
        )
        reserva_otro = _reserva(
            db,
            cliente_id=otro_id,
            vuelo_id=vuelos["vuelo_medellin"].vuelo.id,
            nombre=datos_bateria.OTRO_NOMBRE,
            documento=datos_bateria.OTRO_DOCUMENTO,
            email=datos_bateria.OTRO_EMAIL,
            telefono="3101234567",
            ahora=ahora,
        )

        saldo = _asegurar_saldo(
            db,
            cliente_id=cliente_id,
            titular=datos_bateria.CLIENTE_NOMBRE,
            objetivo=datos_bateria.SALDO_CLIENTE,
            ahora=ahora,
        )
        saldo_otro = _asegurar_saldo(
            db,
            cliente_id=otro_id,
            titular=datos_bateria.OTRO_NOMBRE,
            objetivo=datos_bateria.SALDO_OTRO,
            ahora=ahora,
        )

        datos: dict[str, Any] = {
            "generado_en": ahora.isoformat(),
            "cliente": {
                "id": cliente_id,
                "nombre_usuario": datos_bateria.CLIENTE_USUARIO,
                "email": datos_bateria.CLIENTE_EMAIL,
            },
            "otro": {
                "id": otro_id,
                "nombre_usuario": datos_bateria.OTRO_USUARIO,
                "email": datos_bateria.OTRO_EMAIL,
                "nombre": datos_bateria.OTRO_NOMBRE,
                "documento": datos_bateria.OTRO_DOCUMENTO,
                "reserva_codigo": reserva_otro.codigo,
                "vuelo_codigo": reserva_otro.tramos[0].vuelo.codigo,
                "saldo": saldo_otro,
                "saldo_cop": datos_bateria.formato_cop(saldo_otro),
            },
            "promocion": {
                **_datos_de_promocion(promocion),
                "precio_economica": detalle_ida.economica.precio,
                "precio_economica_cop": datos_bateria.formato_cop(detalle_ida.economica.precio),
            },
            "reserva": _datos_de_reserva(reserva),
            "saldo": saldo,
            "saldo_cop": datos_bateria.formato_cop(saldo),
            "inventario": {
                item.vuelo.codigo: {
                    "id": item.vuelo.id,
                    "economica": vuelos_service.obtener_vuelo_detalle(
                        db, item.vuelo.id, ahora=ahora
                    ).economica.precio,
                    "primera": vuelos_service.obtener_vuelo_detalle(
                        db, item.vuelo.id, ahora=ahora
                    ).primera.precio,
                }
                for item in vuelos.values()
            },
        }
        for clave, item in vuelos.items():
            datos[clave] = _datos_de_vuelo(db, item, ahora)
        return datos


def main() -> None:
    parser = argparse.ArgumentParser(description="Siembra los datos de la batería del chatbot.")
    parser.add_argument(
        "--salida",
        type=Path,
        default=None,
        help="Ruta opcional del datos.json; por defecto no se escribe.",
    )
    args = parser.parse_args()

    datos = asegurar_sembrado()
    if args.salida is not None:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(
            json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps(datos, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
