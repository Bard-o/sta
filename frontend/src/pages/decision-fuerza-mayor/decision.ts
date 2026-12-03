// Reglas de la pantalla S21 (HU-33) que no dependen de React: qué eligió el cliente para cada
// tiquete, qué le falta, qué se envía y qué quedó después de decidir.
import { ApiError } from "@/api/client";
import { cop, fechaHora } from "@/lib/format";
import type {
  Alternativa,
  DecisionEntrada,
  DecisionSalida,
  FuerzaMayor,
  TiqueteDecision,
} from "./api";

export type Opcion = "reembolso" | "reubicacion";

export interface Eleccion {
  opcion: Opcion | null;
  vueloId: number | null;
  /** Solo en la ida de un trayecto completo (`regreso`). */
  conservarRegreso: boolean | null;
}

/** Errores de un tiquete, por campo: los del cliente y los `campos` del servidor. */
export interface ErroresTiquete {
  opcion?: string;
  vuelo?: string;
  regreso?: string;
}

export type ErroresPorTiquete = Record<number, ErroresTiquete>;

const MOTIVO: Record<FuerzaMayor["motivo"], string> = {
  desastre_natural: "desastre natural",
  protesta: "protesta",
  huelga: "huelga",
  obstruccion_pista: "obstrucción de la pista",
  otro: "otro",
};

/** «protesta. El aeropuerto El Dorado suspendió…» o, con `otro`, solo el detalle (RF-20). */
export function textoMotivo(f: FuerzaMayor): string {
  if (f.motivo === "otro") return f.detalle ?? MOTIVO.otro;
  return f.detalle ? `${MOTIVO[f.motivo]}. ${f.detalle}` : MOTIVO[f.motivo];
}

/** «40 h 59 min», «3 h» o «25 min» hasta el fin del plazo; «menos de 1 min» al final. */
export function tiempoRestante(hasta: string, ahora: number = Date.now()): string {
  const minutos = Math.floor((Date.parse(hasta) - ahora) / 60_000);
  if (minutos < 1) return "menos de 1 min";
  const h = Math.floor(minutos / 60);
  const m = minutos % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

/** Sin vuelos alternativos solo se puede reembolsar, así que esa opción ya viene elegida. */
export function eleccionInicial(t: TiqueteDecision): Eleccion {
  return {
    opcion: t.alternativas.length === 0 ? "reembolso" : null,
    vueloId: null,
    conservarRegreso: null,
  };
}

/** La elección vigente: si el vuelo elegido ya no está entre las alternativas (se agotó o salió
 *  de la venta), se descarta y hay que elegir otro. */
export function eleccionDe(t: TiqueteDecision, guardada: Eleccion | undefined): Eleccion {
  const e = guardada ?? eleccionInicial(t);
  const opcion = e.opcion === "reubicacion" && t.alternativas.length === 0 ? null : e.opcion;
  const vueloId = t.alternativas.some((a) => a.vuelo.id === e.vueloId) ? e.vueloId : null;
  return { ...e, opcion, vueloId };
}

export const alternativaElegida = (t: TiqueteDecision, e: Eleccion): Alternativa | undefined =>
  t.alternativas.find((a) => a.vuelo.id === e.vueloId);

/** Lo que falta o no sirve en cada tiquete, con los mensajes del contrato. Vacío si se puede
 *  enviar. */
export function validar(
  tiquetes: TiqueteDecision[],
  elecciones: Record<number, Eleccion>,
): ErroresPorTiquete {
  const errores: ErroresPorTiquete = {};
  for (const t of tiquetes) {
    const e = eleccionDe(t, elecciones[t.tiquete_id]);
    const err: ErroresTiquete = {};
    if (e.opcion === null) err.opcion = "Elige reembolso o reubicación.";
    if (e.opcion === "reubicacion" && e.vueloId === null) {
      err.vuelo = "Elige el vuelo de la reubicación.";
    }
    if (t.regreso && e.conservarRegreso === null) err.regreso = "Indica si conservas el regreso.";
    if (
      e.opcion === "reubicacion" &&
      e.conservarRegreso === true &&
      alternativaElegida(t, e)?.compatible_con_regreso === false
    ) {
      err.vuelo = "Este vuelo llega después de la salida de tu regreso.";
    }
    if (Object.keys(err).length > 0) errores[t.tiquete_id] = err;
  }
  return errores;
}

/** La solicitud, una decisión por tiquete y en el orden de la pantalla. */
export function aEntrada(
  tiquetes: TiqueteDecision[],
  elecciones: Record<number, Eleccion>,
): DecisionEntrada {
  return {
    decisiones: tiquetes.map((t) => {
      const e = eleccionDe(t, elecciones[t.tiquete_id]);
      return {
        tiquete_id: t.tiquete_id,
        opcion: e.opcion!,
        vuelo_id: e.opcion === "reubicacion" ? e.vueloId : null,
        conservar_regreso: t.regreso ? e.conservarRegreso : null,
      };
    }),
  };
}

const CAMPO: Record<string, keyof ErroresTiquete> = {
  tiquete_id: "opcion",
  opcion: "opcion",
  vuelo_id: "vuelo",
  conservar_regreso: "regreso",
};

/** Reparte los `campos` del servidor («decisiones.0.vuelo_id») entre los tiquetes enviados. */
export function erroresDelServidor(
  error: unknown,
  enviados: DecisionEntrada | null,
): ErroresPorTiquete {
  if (!(error instanceof ApiError) || !enviados) return {};
  const errores: ErroresPorTiquete = {};
  for (const [llave, mensaje] of Object.entries(error.campos)) {
    const partes = /^decisiones\.(\d+)\.(\w+)$/.exec(llave);
    const decision = partes && enviados.decisiones[Number(partes[1])];
    const campo = partes && CAMPO[partes[2]];
    if (!decision || !campo) continue;
    errores[decision.tiquete_id] = { ...errores[decision.tiquete_id], [campo]: mensaje };
  }
  return errores;
}

export type Desenlace =
  | {
      tipo: "reembolso";
      tiquete: TiqueteDecision;
      valor: number;
      /** El regreso que se reembolsó con la ida, si el cliente no lo conservó. */
      regresoReembolsado: number | null;
    }
  | {
      tipo: "reubicacion";
      tiquete: TiqueteDecision;
      vuelo: DecisionSalida["compra"]["tramos"][number]["vuelo"];
      silla: string;
      regresoReembolsado: number | null;
    };

/** Qué quedó de cada tiquete decidido: el reembolso con su valor o el vuelo nuevo con la silla
 *  que asignó el servidor (el tiquete nuevo lleva `tiquete_original_id`). */
export function desenlaces(
  salida: DecisionSalida,
  tiquetes: TiqueteDecision[],
  enviados: DecisionEntrada,
): Desenlace[] {
  const nuevos = salida.compra.viajeros.flatMap((v) => v.tiquetes);
  return enviados.decisiones.flatMap((d): Desenlace[] => {
    const tiquete = tiquetes.find((t) => t.tiquete_id === d.tiquete_id);
    if (!tiquete) return [];
    const regresoReembolsado =
      tiquete.regreso && d.conservar_regreso === false ? tiquete.regreso.valor_pagado : null;
    if (d.opcion === "reembolso") {
      return [{ tipo: "reembolso", tiquete, valor: tiquete.valor_pagado, regresoReembolsado }];
    }
    const nuevo = nuevos.find((n) => n.tiquete_original_id === d.tiquete_id);
    if (!nuevo) return [];
    return [
      {
        tipo: "reubicacion",
        tiquete,
        vuelo: salida.compra.tramos[nuevo.tramo].vuelo,
        silla: nuevo.silla,
        regresoReembolsado,
      },
    ];
  });
}

/** Lo que se va a confirmar, una línea por tiquete, y lo que se reembolsa en total (la ida y los
 *  regresos que no se conservan). */
export function resumen(
  tiquetes: TiqueteDecision[],
  elecciones: Record<number, Eleccion>,
): { lineas: { id: number; texto: string }[]; reembolso: number } {
  let reembolso = 0;
  const lineas = tiquetes.map((t) => {
    const e = eleccionDe(t, elecciones[t.tiquete_id]);
    const partes: string[] = [];
    const a = alternativaElegida(t, e);
    if (e.opcion === "reubicacion" && a) {
      const salida = fechaHora(a.vuelo.salida, a.vuelo.origen.zona_horaria);
      partes.push(`reubicación en ${a.vuelo.codigo}, salida ${salida}`);
    } else {
      reembolso += t.valor_pagado;
      partes.push(`reembolso de ${cop(t.valor_pagado)} a tu monedero`);
    }
    if (t.regreso && e.conservarRegreso) {
      partes.push(`conservas el regreso ${t.regreso.vuelo.codigo}`);
    } else if (t.regreso) {
      reembolso += t.regreso.valor_pagado;
      partes.push(
        `reembolso del regreso ${t.regreso.vuelo.codigo}: ${cop(t.regreso.valor_pagado)}`,
      );
    }
    return { id: t.tiquete_id, texto: `${t.nombres} ${t.apellidos}: ${partes.join("; ")}.` };
  });
  return { lineas, reembolso };
}
