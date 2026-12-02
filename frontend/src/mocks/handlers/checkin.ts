// Check-in (HU-37 a HU-40) y cambio de silla (HU-39). El check-in rápido es del visitante y del
// cliente (Apéndice B): la consulta entrega un acceso de 30 minutos que viaja en el encabezado
// `X-Acceso-Checkin`. Valores que disparan cada estado: docs/api/iteracion-3.md, «Mocks para el
// frontend».
import type { Schemas } from "@/api/client";
import { SILLAS_OCUPADAS, type AccesoGuardado } from "../datos-checkin";
import {
  buscarTiquete,
  comprasPagadas,
  db,
  error,
  exigirRol,
  filasDe,
  sesion,
  tiquetesActivosDe,
  tieneCheckin,
  type FilaTiquete,
} from "../estado";
import { http } from "../http";
import {
  contenidoQr,
  enmascararCorreo,
  enmascararDocumento,
  estadoVentana,
  fechaHoraLocal,
  MAX_CONSULTAS_FALLIDAS,
  NOMBRE_CLASE,
  nombreDeSilla,
  primeraSilla,
  QR_MOCK,
  VENTANA_CONSULTAS_MIN,
  ventanaDeCheckin,
  VIGENCIA_ACCESO_MIN,
} from "../reglas";
import { aIso } from "../tiempo";
import { totalDeSillas } from "@/lib/sillas";

type VueloViaje = Schemas["VueloViaje"];
type Ventana = Schemas["VentanaCheckin"];
type SillaCabina = Schemas["SillaCabina"];

const ENCABEZADO = "X-Acceso-Checkin";
const MENSAJE_VENCIDO =
  "Tu consulta de check-in venció. Vuelve a buscar con tu código de reserva o tu documento.";
const CODIGO_BLOQUEADO = "BLQ429";
const invalido = (campos: Record<string, string>) =>
  error(422, "datos_invalidos", "Revisa los campos marcados.", campos);
const noExiste = () => error(404, "no_encontrado", "El tiquete no existe.");

let siguienteAcceso = 0;

// ---------- Formas de la respuesta ----------

const aVueloCheckin = (v: VueloViaje): Schemas["VueloCheckin"] => ({
  id: v.id,
  codigo: v.codigo,
  tipo: v.tipo,
  origen: v.origen,
  destino: v.destino,
  salida: v.salida,
  llegada: v.llegada,
  duracion_minutos: v.duracion_minutos,
});

const aVentana = (v: VueloViaje, ahora = Date.now()): Ventana => ({
  ...ventanaDeCheckin(v.salida),
  estado: estadoVentana(v.salida, ahora),
});

/** RNF-11: la consulta por documento no devuelve el código de reserva (`conCodigo: false`). */
const aTiqueteCheckin = (f: FilaTiquete, conCodigo: boolean): Schemas["TiqueteCheckin"] => ({
  id: f.t.id,
  codigo_reserva: conCodigo ? f.compra.codigo : null,
  nombres: f.viajero.nombres,
  apellidos: f.viajero.apellidos,
  tipo_documento: f.viajero.tipo_documento,
  documento_enmascarado: enmascararDocumento(f.viajero.numero_documento),
  clase: f.t.clase,
  silla: f.t.silla,
  numero_silla: f.t.numero_silla,
  checkin: tieneCheckin(f.t.id),
  cambio_de_silla_usado: db.cambiosSilla.includes(f.t.id),
});

/** Agrupa los tiquetes por vuelo, del que sale primero al último, con la ventana de cada uno. */
function porVuelo(filas: FilaTiquete[], conCodigo: boolean): Schemas["VueloCheckinTiquetes"][] {
  const vuelos = new Map<number, FilaTiquete[]>();
  for (const f of filas) vuelos.set(f.vuelo.id, [...(vuelos.get(f.vuelo.id) ?? []), f]);
  return [...vuelos.values()]
    .sort((a, b) => Date.parse(a[0].vuelo.salida) - Date.parse(b[0].vuelo.salida))
    .map((grupo) => ({
      vuelo: aVueloCheckin(grupo[0].vuelo),
      ventana: aVentana(grupo[0].vuelo),
      tiquetes: grupo.sort((a, b) => a.t.id - b.t.id).map((f) => aTiqueteCheckin(f, conCodigo)),
    }));
}

function aPasabordo(f: FilaTiquete, en: string): Schemas["Pasabordo"] {
  return {
    tiquete_id: f.t.id,
    codigo_reserva: f.compra.codigo,
    nombres: f.viajero.nombres,
    apellidos: f.viajero.apellidos,
    tipo_documento: f.viajero.tipo_documento,
    numero_documento: f.viajero.numero_documento,
    vuelo: aVueloCheckin(f.vuelo),
    clase: f.t.clase,
    silla: f.t.silla,
    correo_enmascarado: enmascararCorreo(f.viajero.email),
    qr: contenidoQr(
      f.compra.codigo,
      f.viajero.tipo_documento,
      f.viajero.numero_documento,
      f.vuelo.codigo,
    ),
    qr_imagen: QR_MOCK,
    checkin_en: en,
  };
}

// ---------- Reglas ----------

/** Apéndice B: el check-in rápido es del visitante y del cliente; administrador y root, 403. */
function visitanteOCliente(): Response | undefined {
  const usuario = sesion.get();
  if (usuario && usuario.rol !== "cliente") {
    return error(403, "sin_permiso", "Tu rol no tiene permiso para esta acción.");
  }
  return undefined;
}

/** Un vuelo de la consulta: programado y que todavía no sale. */
function programado(f: FilaTiquete): boolean {
  const vuelo = db.vuelos.find((v) => v.id === f.vuelo.id);
  return vuelo?.estado === "programado" && Date.parse(f.vuelo.salida) > Date.now();
}

/** Los viajeros pagados de vuelos programados: lo único que se hace check-in. */
const pagados = () =>
  comprasPagadas()
    .flatMap(filasDe)
    .filter((f) => f.t.estado === "comprado" && programado(f));

/** RNF-13: con 10 consultas fallidas en 10 minutos se rechaza cualquier consulta. */
function bloqueoPorIntentos(codigo: string | undefined): Response | undefined {
  const ahora = Date.now();
  const recientes = db.consultasFallidas.filter((t) => t > ahora - VENTANA_CONSULTAS_MIN * 60_000);
  let espera = 0;
  if (codigo?.toUpperCase() === CODIGO_BLOQUEADO) espera = VENTANA_CONSULTAS_MIN * 60;
  else if (recientes.length >= MAX_CONSULTAS_FALLIDAS) {
    espera = Math.ceil((recientes[0] + VENTANA_CONSULTAS_MIN * 60_000 - ahora) / 1000);
  }
  if (espera === 0) return undefined;
  const minutos = Math.max(1, Math.ceil(espera / 60));
  return error(
    429,
    "demasiados_intentos",
    `Hiciste demasiadas consultas de check-in. Intenta de nuevo en ${minutos} ${minutos === 1 ? "minuto" : "minutos"}.`,
    undefined,
    { "Retry-After": String(espera) },
  );
}

/** El acceso que entregó la consulta: 403 `acceso_vencido` si no existe o ya venció. */
function validarAcceso(token: string) {
  const acceso = db.accesos.find((a) => a.token === token);
  if (!acceso || Date.parse(acceso.vence_en) <= Date.now()) {
    return error(403, "acceso_vencido", MENSAJE_VENCIDO);
  }
  return acceso;
}

/** Los mismos errores para cualquier forma de hacer el check-in: 422, 409 y 409. */
function hacerCheckin(permitidos: FilaTiquete[], ids: number[]): Response | Schemas["Pasabordo"][] {
  const elegidos = ids.map((id) =>
    permitidos.find((f) => f.t.id === id && f.t.estado === "comprado"),
  );
  if (elegidos.some((f) => !f) || new Set(ids).size !== ids.length) {
    return invalido({ tiquete_ids: "Elige viajeros de tu consulta con el check-in pendiente." });
  }
  const filas = elegidos as FilaTiquete[];
  if (filas.some((f) => tieneCheckin(f.t.id))) {
    return error(409, "tiquete_con_checkin", "Un viajero ya hizo el check-in.");
  }
  const cerrado = filas.find((f) => estadoVentana(f.vuelo.salida) !== "abierta");
  if (cerrado) {
    const { abre_en, cierra_en } = ventanaDeCheckin(cerrado.vuelo.salida);
    const zona = cerrado.vuelo.origen.zona_horaria;
    return error(
      409,
      "checkin_cerrado",
      estadoVentana(cerrado.vuelo.salida) === "por_abrir"
        ? `El check-in de ${cerrado.vuelo.codigo} abre el ${fechaHoraLocal(abre_en, zona)}.`
        : `El check-in de ${cerrado.vuelo.codigo} cerró el ${fechaHoraLocal(cierra_en, zona)}.`,
    );
  }
  // Todo o nada (RNF-17): desde aquí no hay más errores.
  const en = aIso(new Date());
  for (const f of filas) db.checkins.push({ tiquete_id: f.t.id, en });
  return filas.map((f) => aPasabordo(f, en));
}

// ---------- Sillas ----------

const claseDe = (tipo: VueloViaje["tipo"], numero: number) =>
  numero < primeraSilla(tipo, "economica") ? ("primera" as const) : ("economica" as const);

const sillaDe = (tipo: VueloViaje["tipo"], numero: number): SillaCabina => ({
  silla: nombreDeSilla(tipo, claseDe(tipo, numero), numero),
  numero_silla: numero,
});

/** Números de las sillas ocupadas del vuelo: las fijas, las de los tiquetes activos de la cuenta y
 *  las disputadas que otro viajero ya tomó. */
function ocupadasDe(vuelo: VueloViaje): Set<number> {
  return new Set([
    ...(SILLAS_OCUPADAS[vuelo.id] ?? []),
    ...db.sillasTomadas.filter((s) => s.vuelo_id === vuelo.id).map((s) => s.numero_silla),
    ...tiquetesActivosDe(db.viajes, vuelo.id).map(({ t }) => t.numero_silla),
  ]);
}

/** Quién llama a una silla: el cliente con sesión o quien trae el acceso de su consulta. El
 *  encabezado manda sobre la sesión. Devuelve el tiquete, o el error. */
function identificar(encabezado: string | null): AccesoGuardado | "sesion" | Response {
  const usuario = sesion.get();
  if (usuario && usuario.rol !== "cliente") {
    return error(403, "sin_permiso", "Tu rol no tiene permiso para esta acción.");
  }
  if (!usuario && !encabezado) {
    return error(401, "no_autenticado", "Inicia sesión para continuar.");
  }
  return encabezado ? validarAcceso(encabezado) : "sesion";
}

/** El tiquete de la silla, o el 404: no existe, no está comprado, no está en el acceso o no es del
 *  cliente con sesión. */
function tiqueteDeSilla(id: number, quien: AccesoGuardado | "sesion"): FilaTiquete | Response {
  if (quien !== "sesion" && !quien.tiquete_ids.includes(id)) return noExiste();
  const fila = buscarTiquete(id);
  if (!fila || fila.t.estado !== "comprado") return noExiste();
  if (quien === "sesion" && fila.compra.usuario_id !== sesion.get()!.id) return noExiste();
  return fila;
}

/** Los errores del número de silla, como los de Pydantic (1 a 250). */
function errorDeNumero(numero: unknown): string | undefined {
  if (numero === undefined || numero === null) return "Este campo es obligatorio.";
  if (typeof numero !== "number" || !Number.isInteger(numero)) return "Debe ser un número entero.";
  if (numero < 1) return "Debe ser mayor o igual que 1.";
  return numero > 250 ? "Debe ser menor o igual que 250." : undefined;
}

export const checkinHandlers = [
  // HU-37: T3K9WE (abierta), M2Z6RD y V6N4JA (por abrir), Q4W8ZT (cerrada); ZZZZZZ no existe y
  // BLQ429 está bloqueado. Por documento, solo los tiquetes con la ventana abierta (RF-50).
  http.post("/api/v1/checkin/consultas", async ({ request, response }) => {
    const bloqueoRol = visitanteOCliente();
    if (bloqueoRol) return response.untyped(bloqueoRol);
    const datos = await request.json();
    if (datos.codigo && (datos.tipo_documento || datos.numero_documento)) {
      return response.untyped(
        invalido({ codigo: "Usa el código de reserva o el documento, no los dos." }),
      );
    }
    if (!datos.codigo && !datos.tipo_documento && !datos.numero_documento) {
      return response.untyped(invalido({ codigo: "Escribe tu código de reserva o tu documento." }));
    }
    if (!datos.codigo && !datos.tipo_documento) {
      return response.untyped(invalido({ tipo_documento: "Elige el tipo de documento." }));
    }
    if (!datos.codigo && !datos.numero_documento) {
      return response.untyped(invalido({ numero_documento: "Escribe el número de documento." }));
    }
    const bloqueo = bloqueoPorIntentos(datos.codigo ?? undefined);
    if (bloqueo) return response.untyped(bloqueo);

    const filas = pagados().filter((f) =>
      datos.codigo
        ? f.compra.codigo === datos.codigo.toUpperCase()
        : f.viajero.tipo_documento === datos.tipo_documento &&
          f.viajero.numero_documento.toUpperCase() === datos.numero_documento!.toUpperCase() &&
          estadoVentana(f.vuelo.salida) === "abierta",
    );
    if (filas.length === 0) {
      // Código inexistente, código sin tiquetes y documento sin tiquetes: la misma respuesta.
      db.consultasFallidas.push(Date.now());
      return response.untyped(
        error(
          404,
          "sin_tiquetes_para_checkin",
          "No encontramos tiquetes para hacer el check-in con esos datos. Revisa el código o el documento.",
        ),
      );
    }
    const acceso = {
      token: `acceso-${++siguienteAcceso}`,
      tiquete_ids: filas.map((f) => f.t.id),
      vence_en: aIso(new Date(Date.now() + VIGENCIA_ACCESO_MIN * 60_000)),
    };
    db.accesos.push(acceso);
    return response(200).json({
      acceso: acceso.token,
      acceso_vence_en: acceso.vence_en,
      vuelos: porVuelo(filas, Boolean(datos.codigo)),
    });
  }),

  // El acceso `vencido` responde 403 acceso_vencido.
  http.post("/api/v1/checkin/confirmaciones", async ({ request, response }) => {
    const bloqueoRol = visitanteOCliente();
    if (bloqueoRol) return response.untyped(bloqueoRol);
    const token = request.headers.get(ENCABEZADO);
    const datos = await request.json();
    if (!token) {
      return response.untyped(invalido({ [ENCABEZADO]: "Este campo es obligatorio." }));
    }
    const acceso = validarAcceso(token);
    if (acceso instanceof Response) return response.untyped(acceso);
    const permitidos = acceso.tiquete_ids.map(buscarTiquete).filter((f) => f !== undefined);
    const resultado = hacerCheckin(permitidos, datos.tiquete_ids);
    if (resultado instanceof Response) return response.untyped(resultado);
    return response(200).json({ pasabordos: resultado });
  }),

  // HU-38: 916 (abierta), 921 (por abrir).
  http.get("/api/v1/checkin/compras/{compra_id}", ({ params, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const compra = comprasPagadas().find(
      (c) => c.id === Number(params.compra_id) && c.usuario_id === sesion.get()!.id,
    );
    if (!compra) return response.untyped(error(404, "no_encontrado", "La compra no existe."));
    return response(200).json({
      compra_id: compra.id,
      codigo: compra.codigo,
      vuelos: porVuelo(
        filasDe(compra).filter((f) => f.t.estado === "comprado"),
        true,
      ),
    });
  }),

  http.post("/api/v1/checkin/compras/{compra_id}", async ({ params, request, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const datos = await request.json();
    const compra = comprasPagadas().find(
      (c) => c.id === Number(params.compra_id) && c.usuario_id === sesion.get()!.id,
    );
    if (!compra) return response.untyped(error(404, "no_encontrado", "La compra no existe."));
    const resultado = hacerCheckin(filasDe(compra), datos.tiquete_ids);
    if (resultado instanceof Response) return response.untyped(resultado);
    return response(200).json({ pasabordos: resultado });
  }),

  // HU-40: el pasabordo solo se reenvía si el viajero ya hizo el check-in.
  http.post("/api/v1/checkin/tiquetes/{tiquete_id}/reenviar", ({ params, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const fila = buscarTiquete(Number(params.tiquete_id));
    if (!fila || fila.compra.usuario_id !== sesion.get()!.id || fila.t.estado !== "comprado") {
      return response.untyped(noExiste());
    }
    if (!tieneCheckin(fila.t.id)) {
      return response.untyped(
        error(
          409,
          "sin_checkin",
          "Este tiquete todavía no tiene check-in: no hay pasabordo para reenviar.",
        ),
      );
    }
    return response(200).json({
      tiquete_id: fila.t.id,
      correo_enmascarado: enmascararCorreo(fila.viajero.email),
    });
  }),

  // HU-39: 91620 (Marta) puede cambiar; 91640 (Jorge) ya usó el cambio; 91610 ya hizo check-in.
  http.get("/api/v1/checkin/tiquetes/{tiquete_id}/sillas", ({ params, request, response }) => {
    const quien = identificar(request.headers.get(ENCABEZADO));
    if (quien instanceof Response) return response.untyped(quien);
    const fila = tiqueteDeSilla(Number(params.tiquete_id), quien);
    if (fila instanceof Response) return response.untyped(fila);
    const ocupadas = [...ocupadasDe(fila.vuelo)]
      .filter((n) => n !== fila.t.numero_silla)
      .sort((a, b) => a - b)
      .map((n) => sillaDe(fila.vuelo.tipo, n));
    return response(200).json({
      tiquete_id: fila.t.id,
      nombres: fila.viajero.nombres,
      apellidos: fila.viajero.apellidos,
      vuelo: aVueloCheckin(fila.vuelo),
      clase: fila.t.clase,
      silla_actual: { silla: fila.t.silla, numero_silla: fila.t.numero_silla },
      ocupadas,
      cambio_disponible: !db.cambiosSilla.includes(fila.t.id),
      checkin: tieneCheckin(fila.t.id),
      ventana: aVentana(fila.vuelo),
    });
  }),

  http.post(
    "/api/v1/checkin/tiquetes/{tiquete_id}/silla",
    async ({ params, request, response }) => {
      // Como `viajero_o_cliente`: el rol y el acceso se validan antes que el cuerpo (403 y 401
      // antes que el 422); el 404 del tiquete, después.
      const quien = identificar(request.headers.get(ENCABEZADO));
      if (quien instanceof Response) return response.untyped(quien);
      const { numero_silla: numero } = await request.json();
      const falla = errorDeNumero(numero);
      if (falla) return response.untyped(invalido({ numero_silla: falla }));
      // 404 → tiquete_con_checkin → checkin_cerrado → misma silla → cambio usado → otra clase → ocupada.
      const fila = tiqueteDeSilla(Number(params.tiquete_id), quien);
      if (fila instanceof Response) return response.untyped(fila);
      const { t, vuelo } = fila;
      if (tieneCheckin(t.id)) {
        return response.untyped(
          error(
            409,
            "tiquete_con_checkin",
            "Este viajero ya hizo el check-in: su silla ya no se cambia.",
          ),
        );
      }
      if (estadoVentana(vuelo.salida) === "cerrada") {
        return response.untyped(
          error(
            409,
            "checkin_cerrado",
            `El check-in de ${vuelo.codigo} cerró el ${fechaHoraLocal(ventanaDeCheckin(vuelo.salida).cierra_en, vuelo.origen.zona_horaria)}.`,
          ),
        );
      }
      const usado = db.cambiosSilla.includes(t.id);
      if (numero === t.numero_silla) {
        // Confirmar la silla actual: el servidor revalida, no guarda nada y no gasta el cambio.
        return response(200).json({
          tiquete_id: t.id,
          silla: { silla: t.silla, numero_silla: t.numero_silla },
          cambiada: false,
          cambio_disponible: !usado,
        });
      }
      if (usado) {
        return response.untyped(
          error(
            409,
            "cambio_de_silla_usado",
            "Ya usaste el cambio de silla de este vuelo. Puedes confirmar la silla que tienes.",
          ),
        );
      }
      if (numero > totalDeSillas(vuelo.tipo) || claseDe(vuelo.tipo, numero) !== t.clase) {
        return response.untyped(
          error(
            422,
            "silla_de_otra_clase",
            `Esa silla no es de ${NOMBRE_CLASE[t.clase]}: elige una de tu clase.`,
            { numero_silla: "Elige una silla de tu clase." },
          ),
        );
      }
      const disputada = db.sillasDisputadas.findIndex(
        (s) => s.vuelo_id === vuelo.id && s.numero_silla === numero,
      );
      const ocupada = ocupadasDe(vuelo).has(numero) || disputada >= 0;
      if (ocupada) {
        // Otro viajero la tomó mientras se elegía: desde ahora sale ocupada en el mapa.
        if (disputada >= 0) db.sillasTomadas.push(...db.sillasDisputadas.splice(disputada, 1));
        return response.untyped(
          error(
            409,
            "silla_ocupada",
            `La silla ${nombreDeSilla(vuelo.tipo, t.clase, numero)} acaba de ser ocupada por otro viajero. Elige otra.`,
          ),
        );
      }
      const silla = nombreDeSilla(vuelo.tipo, t.clase, numero);
      // El tiquete vive también en la copia de la reserva pagada en parte: se cambian los dos.
      for (const viaje of db.viajes) {
        for (const copia of viaje.viajeros.flatMap((v) => v.tiquetes)) {
          if (copia.id === t.id) Object.assign(copia, { silla, numero_silla: numero });
        }
      }
      db.cambiosSilla.push(t.id);
      return response(200).json({
        tiquete_id: t.id,
        silla: { silla, numero_silla: numero },
        cambiada: true,
        cambio_disponible: false,
      });
    },
  ),
];
