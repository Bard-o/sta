// Decisión tras una fuerza mayor y cancelaciones (HU-33 a HU-35). Solo cliente; no se exige el
// correo verificado porque no hay cobro. Valores que disparan cada estado:
// docs/api/iteracion-3.md, «Mocks para el frontend».
import type { Schemas } from "@/api/client";
import { SIN_HISTORIA_TIQUETE, vueloViaje } from "../datos-viajes";
import {
  aViaje,
  db,
  error,
  exigirRol,
  filasDe,
  nuevoId,
  ocupar,
  procesarReembolsosSinDecision,
  procesarVencimientos,
  recalcularEstado,
  registrarMovimiento,
  sesion,
  soltar,
  tieneCheckin,
  type FilaTiquete,
} from "../estado";
import type { ViajeGuardado } from "../datos-viajes";
import { http } from "../http";
import {
  aLaVenta,
  edadEn,
  fechaHoraLocal,
  fechaLocal,
  limiteDeVenta,
  MAX_ALTERNATIVAS,
  nombreDeSilla,
  primeraSilla,
} from "../reglas";
import { aIso } from "../tiempo";

type Clase = Schemas["TiqueteViaje"]["clase"];
type VueloViaje = Schemas["VueloViaje"];
type Alternativa = Schemas["AlternativaReubicacion"];

const usuarioId = () => sesion.get()!.id;
const invalido = (campos: Record<string, string>) =>
  error(422, "datos_invalidos", "Revisa los campos marcados.", campos);
const MENOR_SIN_ADULTO = "Un menor de edad debe viajar con al menos un adulto en el mismo vuelo.";

function delCliente(id: number, tipo: ViajeGuardado["tipo"]) {
  procesarVencimientos();
  return db.viajes.find((v) => v.id === id && v.tipo === tipo && v.usuario_id === usuarioId());
}

/** Una compra pagada del cliente: la que se decide, se cancela o se consulta. */
function compraPagada(id: number) {
  const compra = delCliente(id, "compra");
  return compra?.pagada_en ? compra : undefined;
}

const esMenor = (f: FilaTiquete) =>
  edadEn(f.viajero.fecha_nacimiento, fechaLocal(f.vuelo.salida, f.vuelo.origen.zona_horaria)) < 18;

/** La ida de un trayecto completo arrastra a su regreso (SUP-14): el regreso del mismo viajero.
 *  La ida es el tramo con `orden` 0, también el vuelo alternativo de una reubicación; el regreso,
 *  el de `orden` 1. El índice del tramo no sirve: la reubicación agrega tramos al final. */
function regresoDe(compra: ViajeGuardado, f: FilaTiquete) {
  if (compra.tramos[f.t.tramo].orden !== 0) return undefined;
  return filasDe(compra).find(
    (r) =>
      r.viajero.id === f.viajero.id &&
      compra.tramos[r.t.tramo].orden === 1 &&
      r.t.estado === "comprado",
  );
}

/** HU-33: el plazo venció si el tiquete sigue pendiente con la hora pasada, o si lo reembolsó la
 *  tarea (`cancelado_en` desde `decidir_hasta`). Un tiquete que el cliente ya decidió, aunque el
 *  plazo siga abierto o haya vencido después, es `decision_tomada`. */
const plazoVencido = (f: FilaTiquete, ahora: number) =>
  (f.t.estado === "pendiente_decision" && Date.parse(f.t.decidir_hasta!) <= ahora) ||
  (f.t.estado === "reembolsado" &&
    f.t.cancelado_en !== null &&
    Date.parse(f.t.cancelado_en) >= Date.parse(f.t.decidir_hasta!));

/** Vuelos alternativos de una reubicación: misma ruta, salida posterior, a la venta y con cupo en
 *  la clase, los `MAX_ALTERNATIVAS` de salida más próxima (RF-21). */
function alternativasDe(
  cancelado: VueloViaje,
  clase: Clase,
  regreso: VueloViaje | null,
): Alternativa[] {
  return db.vuelos
    .filter(
      (v) =>
        v.id !== cancelado.id &&
        aLaVenta(v) &&
        v.origen.codigo === cancelado.origen.codigo &&
        v.destino.codigo === cancelado.destino.codigo &&
        Date.parse(v.salida) > Date.parse(cancelado.salida) &&
        v.ocupacion[clase].disponibles >= 1,
    )
    .sort((a, b) => Date.parse(a.salida) - Date.parse(b.salida))
    .slice(0, MAX_ALTERNATIVAS)
    .map((v) => ({
      vuelo: vueloViaje(v),
      disponibles: v.ocupacion[clase].disponibles,
      compatible_con_regreso: regreso ? Date.parse(v.llegada) < Date.parse(regreso.salida) : null,
    }));
}

/** Marca un tiquete como terminado y libera su silla. */
function cerrar(f: FilaTiquete, estado: "reembolsado" | "cancelado", ahora: string) {
  Object.assign(f.t, { estado, cancelado_en: ahora, valor_reembolsado: f.t.precio });
  ocupar(f.vuelo.id, f.t.clase, -1, "vendidas");
}

export const cancelacionesHandlers = [
  http.get("/api/v1/reservas/{reserva_id}", ({ params, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const reserva = delCliente(Number(params.reserva_id), "reserva");
    if (!reserva) return response.untyped(error(404, "no_encontrado", "La reserva no existe."));
    return response(200).json(aViaje(reserva));
  }),

  // HU-35: la 41 y la 44 están vigentes; la 42, la 45 y la 46 responden reserva_no_vigente.
  http.post("/api/v1/reservas/{reserva_id}/cancelar", ({ params, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const reserva = delCliente(Number(params.reserva_id), "reserva");
    if (!reserva) return response.untyped(error(404, "no_encontrado", "La reserva no existe."));
    if (reserva.estado !== "vigente") {
      return response.untyped(
        error(
          409,
          "reserva_no_vigente",
          "La reserva ya no está vigente: venció, se canceló o ya está pagada.",
        ),
      );
    }
    // Solo anula los viajeros que siguen reservados: su compra (con los pagados) no cambia.
    soltar(reserva, "reservado", "cancelado", "cancelada");
    reserva.cancelada_en = aIso(new Date());
    return response(200).json(aViaje(reserva));
  }),

  // HU-33: 911 tiene alternativas, 912 no, y 913 ya pasó el plazo.
  http.get("/api/v1/compras/{compra_id}/decision", ({ params, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    procesarReembolsosSinDecision();
    const compra = compraPagada(Number(params.compra_id));
    if (!compra) return response.untyped(error(404, "no_encontrado", "La compra no existe."));
    const ahora = Date.now();
    const tiquetes = filasDe(compra)
      .filter(
        (f) =>
          f.t.estado === "pendiente_decision" &&
          f.t.decidir_hasta &&
          ahora < Date.parse(f.t.decidir_hasta),
      )
      .map((f) => {
        const regreso = regresoDe(compra, f);
        const fuerza = db.fuerzaMayor[f.vuelo.id];
        return {
          tiquete_id: f.t.id,
          viajero_id: f.viajero.id,
          nombres: f.viajero.nombres,
          apellidos: f.viajero.apellidos,
          clase: f.t.clase,
          silla: f.t.silla,
          numero_silla: f.t.numero_silla,
          valor_pagado: f.t.precio,
          vuelo: f.vuelo,
          fuerza_mayor: fuerza,
          decidir_hasta: f.t.decidir_hasta!,
          regreso: regreso
            ? { tiquete_id: regreso.t.id, vuelo: regreso.vuelo, valor_pagado: regreso.t.precio }
            : null,
          alternativas: alternativasDe(f.vuelo, f.t.clase, regreso?.vuelo ?? null),
        };
      });
    return response(200).json({ compra_id: compra.id, codigo: compra.codigo, tiquetes });
  }),

  http.post("/api/v1/compras/{compra_id}/decision", async ({ params, request, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const datos = await request.json();
    procesarReembolsosSinDecision();
    const compra = compraPagada(Number(params.compra_id));
    if (!compra) return response.untyped(error(404, "no_encontrado", "La compra no existe."));
    const filas = filasDe(compra);
    const ahora = Date.now();

    // 2. Cada tiquete es de esta compra y lo afectó la cancelación.
    const elegidas: FilaTiquete[] = [];
    const camposTiquete: Record<string, string> = {};
    for (const [i, d] of datos.decisiones.entries()) {
      const fila = filas.find((f) => f.t.id === d.tiquete_id && f.t.decidir_hasta);
      if (!fila) {
        camposTiquete[`decisiones.${i}.tiquete_id`] =
          "Elige un tiquete de esta compra afectado por la cancelación.";
      } else if (elegidas.includes(fila)) {
        camposTiquete[`decisiones.${i}.tiquete_id`] = "Este tiquete ya está en la lista.";
      } else {
        elegidas.push(fila);
      }
    }
    if (Object.keys(camposTiquete).length > 0) return response.untyped(invalido(camposTiquete));
    // 3. El plazo de 48 horas, aunque la tarea ya haya reembolsado el tiquete.
    if (elegidas.some((f) => plazoVencido(f, ahora))) {
      return response.untyped(
        error(
          409,
          "plazo_vencido",
          "Pasó el plazo de 48 horas para decidir: reembolsamos el tiquete a tu monedero.",
        ),
      );
    }
    // 4. Una decisión se toma una sola vez.
    if (elegidas.some((f) => f.t.estado !== "pendiente_decision")) {
      return response.untyped(error(409, "decision_tomada", "Ya decidiste sobre este tiquete."));
    }
    // 5. Lo que falta según la opción.
    const camposOpcion: Record<string, string> = {};
    for (const [i, d] of datos.decisiones.entries()) {
      const regreso = regresoDe(compra, elegidas[i]);
      if (d.opcion === "reubicacion" && !d.vuelo_id) {
        camposOpcion[`decisiones.${i}.vuelo_id`] = "Elige el vuelo de la reubicación.";
      }
      if (regreso && (d.conservar_regreso === null || d.conservar_regreso === undefined)) {
        camposOpcion[`decisiones.${i}.conservar_regreso`] = "Indica si conservas el regreso.";
      }
    }
    if (Object.keys(camposOpcion).length > 0) return response.untyped(invalido(camposOpcion));
    // 6. El vuelo elegido es una alternativa y llega antes del regreso que se conserva.
    const camposVuelo: Record<string, string> = {};
    for (const [i, d] of datos.decisiones.entries()) {
      if (d.opcion !== "reubicacion") continue;
      const fila = elegidas[i];
      const regreso = regresoDe(compra, fila);
      const alternativa = alternativasDe(fila.vuelo, fila.t.clase, regreso?.vuelo ?? null).find(
        (a) => a.vuelo.id === d.vuelo_id,
      );
      if (!alternativa) {
        camposVuelo[`decisiones.${i}.vuelo_id`] =
          "Elige uno de los vuelos alternativos que te ofrecemos.";
      } else if (regreso && d.conservar_regreso && alternativa.compatible_con_regreso === false) {
        camposVuelo[`decisiones.${i}.vuelo_id`] =
          "Este vuelo llega después de la salida de tu regreso.";
      }
    }
    if (Object.keys(camposVuelo).length > 0) {
      return response.untyped(
        error(
          422,
          "alternativa_invalida",
          "El vuelo elegido no sirve para reubicar el tiquete.",
          camposVuelo,
        ),
      );
    }

    // Todo o nada (RNF-17): desde aquí no hay más errores.
    const hora = aIso(new Date(ahora));
    let reembolsado = 0;
    for (const [i, d] of datos.decisiones.entries()) {
      const fila = elegidas[i];
      const regreso = regresoDe(compra, fila);
      if (d.opcion === "reembolso") {
        cerrar(fila, "reembolsado", hora);
        reembolsado += fila.t.precio;
      } else {
        const alternativo = db.vuelos.find((v) => v.id === d.vuelo_id)!;
        const { vendidas, reservadas } = alternativo.ocupacion[fila.t.clase];
        const numero = primeraSilla(alternativo.tipo, fila.t.clase) + vendidas + reservadas;
        let tramo = compra.tramos.findIndex(
          (tr) => tr.reemplaza_tramo === fila.t.tramo && tr.vuelo.id === alternativo.id,
        );
        if (tramo < 0) {
          // El alternativo va al final de `tramos` y hereda el `orden` del tramo que reemplaza.
          compra.tramos.push({
            vuelo: vueloViaje(alternativo),
            orden: compra.tramos[fila.t.tramo].orden,
            reemplaza_tramo: fila.t.tramo,
          });
          tramo = compra.tramos.length - 1;
        }
        Object.assign(fila.t, { estado: "reubicado", cancelado_en: hora });
        ocupar(fila.vuelo.id, fila.t.clase, -1, "vendidas");
        // El tiquete nuevo conserva el precio congelado: una cancelación posterior devuelve
        // exactamente lo pagado (RF-24).
        fila.viajero.tiquetes.push({
          ...SIN_HISTORIA_TIQUETE,
          id: nuevoId(),
          tramo,
          clase: fila.t.clase,
          silla: nombreDeSilla(alternativo.tipo, fila.t.clase, numero),
          numero_silla: numero,
          precio: fila.t.precio,
          estado: "comprado",
          tiquete_original_id: fila.t.id,
        });
        ocupar(alternativo.id, fila.t.clase, 1, "vendidas");
      }
      if (regreso && !d.conservar_regreso) {
        // La causa es la fuerza mayor: se reembolsa al 100 %, aunque tuviera check-in (RF-20).
        cerrar(regreso, "reembolsado", hora);
        reembolsado += regreso.t.precio;
      }
    }
    compra.total = filasDe(compra)
      .filter((f) => f.t.estado !== "reubicado")
      .reduce((suma, f) => suma + f.t.precio, 0);
    if (reembolsado > 0) registrarMovimiento(usuarioId(), "reembolso", reembolsado, compra.codigo);
    recalcularEstado(compra, ahora);
    return response(200).json({ compra: aViaje(compra), reembolsado });
  }),

  // HU-34: 914 tiene un menor, 915 ya pasó el límite y 916 tiene un tiquete con check-in.
  http.get("/api/v1/compras/{compra_id}/cancelacion", ({ params, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    procesarReembolsosSinDecision();
    const compra = delCliente(Number(params.compra_id), "compra");
    if (!compra) return response.untyped(error(404, "no_encontrado", "La compra no existe."));
    if (!compra.pagada_en) {
      return response.untyped(error(409, "estado_invalido", "Solo se cancela una compra pagada."));
    }
    const ahora = Date.now();
    const tiquetes = filasDe(compra)
      .filter((f) => f.t.estado === "comprado" || f.t.estado === "pendiente_decision")
      .map((f) => {
        const limite = limiteDeVenta(f.vuelo);
        const motivo =
          f.t.estado === "pendiente_decision"
            ? ("pendiente_decision" as const)
            : tieneCheckin(f.t.id)
              ? ("checkin" as const)
              : ahora >= limite
                ? ("fuera_de_plazo" as const)
                : null;
        return {
          tiquete_id: f.t.id,
          viajero_id: f.viajero.id,
          nombres: f.viajero.nombres,
          apellidos: f.viajero.apellidos,
          menor: esMenor(f),
          tramo: f.t.tramo,
          clase: f.t.clase,
          silla: f.t.silla,
          valor: f.t.precio,
          cancelar_hasta: aIso(new Date(limite)),
          cancelable: motivo === null,
          motivo_no_cancelable: motivo,
          arrastra: regresoDe(compra, f) ? [regresoDe(compra, f)!.t.id] : [],
        };
      });
    const limites = tiquetes.filter((t) => t.cancelable).map((t) => Date.parse(t.cancelar_hasta));
    return response(200).json({
      compra_id: compra.id,
      codigo: compra.codigo,
      tramos: compra.tramos,
      cancelar_hasta: limites.length ? aIso(new Date(Math.min(...limites))) : null,
      tiquetes,
    });
  }),

  http.post("/api/v1/compras/{compra_id}/cancelar", async ({ params, request, response }) => {
    const bloqueo = exigirRol(["cliente"]);
    if (bloqueo) return response.untyped(bloqueo);
    const datos = await request.json();
    procesarReembolsosSinDecision();
    const compra = delCliente(Number(params.compra_id), "compra");
    if (!compra) return response.untyped(error(404, "no_encontrado", "La compra no existe."));
    if (!compra.pagada_en) {
      return response.untyped(error(409, "estado_invalido", "Solo se cancela una compra pagada."));
    }
    const filas = filasDe(compra);
    if (datos.tiquete_ids.length === 0) {
      return response.untyped(invalido({ tiquete_ids: "Debe tener al menos 1 elemento(s)." }));
    }
    // 3. Tiquetes vigentes de esta compra; un pendiente de decisión se decide con HU-33.
    const elegidos = [...new Set(datos.tiquete_ids)].map((id) => filas.find((f) => f.t.id === id));
    if (elegidos.some((f) => !f || f.t.estado !== "comprado")) {
      return response.untyped(invalido({ tiquete_ids: "Elige tiquetes vigentes de esta compra." }));
    }
    // Se agregan los regresos arrastrados antes de validar (SUP-14).
    const cancelar = new Set(elegidos as FilaTiquete[]);
    for (const f of [...cancelar]) {
      const regreso = regresoDe(compra, f);
      if (regreso) cancelar.add(regreso);
    }
    const lista = [...cancelar];
    // 4. Un viajero con check-in no cancela.
    if (lista.some((f) => tieneCheckin(f.t.id))) {
      return response.untyped(
        error(
          409,
          "tiquete_con_checkin",
          "Un viajero ya hizo el check-in: su tiquete no se puede cancelar.",
        ),
      );
    }
    // 5. El límite es el de la venta.
    const ahora = Date.now();
    const tarde = lista.find((f) => ahora >= limiteDeVenta(f.vuelo));
    if (tarde) {
      return response.untyped(
        error(
          409,
          "fuera_de_plazo",
          `La cancelación de ${tarde.vuelo.codigo} cerró el ${fechaHoraLocal(
            aIso(new Date(limiteDeVenta(tarde.vuelo))),
            tarde.vuelo.origen.zona_horaria,
          )}: se cancela hasta 1 hora antes de la salida (3 horas si es internacional).`,
        ),
      );
    }
    // 6. Ningún menor se queda sin un adulto en el vuelo.
    for (const tramo of new Set(lista.map((f) => f.t.tramo))) {
      const quedan = filas.filter(
        (f) =>
          f.t.tramo === tramo &&
          (f.t.estado === "comprado" || f.t.estado === "pendiente_decision") &&
          !cancelar.has(f),
      );
      if (quedan.length > 0 && quedan.every(esMenor)) {
        return response.untyped(
          error(422, "menor_sin_adulto", MENOR_SIN_ADULTO, {
            tiquete_ids: "Cancela también a los menores o deja a un adulto en el vuelo.",
          }),
        );
      }
    }

    const hora = aIso(new Date(ahora));
    let reembolsado = 0;
    for (const f of lista) {
      cerrar(f, "cancelado", hora);
      reembolsado += f.t.precio;
    }
    registrarMovimiento(usuarioId(), "reembolso", reembolsado, compra.codigo);
    recalcularEstado(compra, ahora);
    return response(200).json({
      compra: aViaje(compra),
      tiquetes_cancelados: lista.map((f) => f.t.id).sort((a, b) => a - b),
      reembolsado,
    });
  }),
];
