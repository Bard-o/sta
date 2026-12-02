// Lógica pura del diálogo de cancelar una compra (HU-34, S20), sin React: qué tiquetes se
// cancelan de verdad, cuánto se reembolsa y si algún menor se quedaría sin un adulto. Todo sale
// de la vista previa del servidor (`menor`, `arrastra`, `cancelable`, `valor`).
import type { TiqueteCancelable, VistaCancelacion } from "./api";

export interface Seleccion {
  /** Ids que se enviarán: los elegidos que siguen cancelables y no entran por arrastre. */
  enviar: number[];
  /** Elegidos + regresos arrastrados (SUP-14): lo que de verdad se cancela. */
  aCancelar: Set<number>;
  /** Regresos que entran por arrastre de una ida elegida: no se pueden desmarcar solos. */
  arrastrados: Set<number>;
  /** Suma de `valor` de `aCancelar` (lo que se reembolsa, RF-43). */
  total: number;
  /** Algún elegido es una ida que arrastra su regreso. */
  cancelaIda: boolean;
  /** Mensaje si la selección deja menores sin adulto en un vuelo; null si no. */
  menoresSolos: string | null;
  /** Tiquetes cancelables que no se pueden elegir porque su regreso no se puede cancelar: el
   *  motivo escrito para mostrarlo junto a la casilla. */
  bloqueadosPorRegreso: Map<number, string>;
  /** Para cada menor que sigue viajando en un tramo tocado: los nombres de los adultos que quedan. */
  acompanantes: Map<number, string[]>;
}

type Tramo = VistaCancelacion["tramos"][number];

export interface GrupoDeTramo {
  /** Posición en `vista.tramos`: es lo que trae `TiqueteCancelable.tramo`. */
  indice: number;
  orden: number;
  vuelo: Tramo["vuelo"];
  tiquetes: TiqueteCancelable[];
}

const nombreCompleto = (t: TiqueteCancelable) => `${t.nombres} ${t.apellidos}`;

/** «A», «A y B», «A, B y C». */
const enLista = (items: string[]) =>
  items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} y ${items.at(-1)}`;

const MOTIVO_DEL_REGRESO = {
  checkin: "el regreso ya tiene check-in",
  fuera_de_plazo: "el plazo para cancelar el regreso ya cerró",
  pendiente_decision: "el regreso está pendiente de decisión",
} as const;

export function calcularSeleccion(
  vista: VistaCancelacion,
  elegidos: ReadonlySet<number>,
): Seleccion {
  // Cancelar una ida cancela también su regreso (SUP-14): si el regreso no se puede cancelar, el
  // servidor rechazaría la ida entera, así que esa ida no se puede elegir.
  const bloqueadosPorRegreso = new Map<number, string>();
  for (const t of vista.tiquetes) {
    if (!t.cancelable) continue;
    const atascado = t.arrastra
      .map((id) => vista.tiquetes.find((x) => x.tiquete_id === id))
      .find((x) => x && !x.cancelable);
    if (atascado) {
      const motivo = atascado.motivo_no_cancelable;
      bloqueadosPorRegreso.set(
        t.tiquete_id,
        `No se puede cancelar: ${motivo ? MOTIVO_DEL_REGRESO[motivo] : "el regreso no se puede cancelar"}.`,
      );
    }
  }
  // Si la vista se recargó y un tiquete dejó de ser cancelable, se cae solo de la selección.
  const validos = vista.tiquetes.filter(
    (t) => t.cancelable && !bloqueadosPorRegreso.has(t.tiquete_id) && elegidos.has(t.tiquete_id),
  );
  const arrastrados = new Set(validos.flatMap((t) => t.arrastra));
  const aCancelar = new Set([...validos.map((t) => t.tiquete_id), ...arrastrados]);
  const total = vista.tiquetes
    .filter((t) => aCancelar.has(t.tiquete_id))
    .reduce((suma, t) => suma + t.valor, 0);

  // Un menor sin adulto en un vuelo que se toca: lo que queda en cada tramo tocado (incluidos los
  // tiquetes que no se pueden cancelar: siguen vigentes) no puede ser solo menores.
  const tocados = new Set(
    vista.tiquetes.filter((t) => aCancelar.has(t.tiquete_id)).map((t) => t.tramo),
  );
  const bloqueados = new Map<number, TiqueteCancelable>();
  const vuelosBloqueados: string[] = [];
  const acompanantes = new Map<number, string[]>();
  for (const tramo of [...tocados].sort((a, b) => a - b)) {
    const quedan = vista.tiquetes.filter((t) => t.tramo === tramo && !aCancelar.has(t.tiquete_id));
    if (quedan.length === 0) continue;
    if (quedan.every((t) => t.menor)) {
      for (const menor of quedan) bloqueados.set(menor.viajero_id, menor);
      vuelosBloqueados.push(vista.tramos[tramo].vuelo.codigo);
      continue;
    }
    const adultos = [...new Set(quedan.filter((t) => !t.menor).map((t) => t.nombres))];
    for (const menor of quedan.filter((t) => t.menor)) acompanantes.set(menor.tiquete_id, adultos);
  }

  let menoresSolos: string | null = null;
  if (bloqueados.size > 0) {
    const menores = [...bloqueados.values()].map(nombreCompleto);
    const vuelos = [...new Set(vuelosBloqueados)];
    const quienes =
      menores.length === 1
        ? `${menores[0]} es menor de edad y se quedaría`
        : `${enLista(menores)} son menores de edad y se quedarían`;
    const donde = vuelos.length === 1 ? `el vuelo ${vuelos[0]}` : `los vuelos ${enLista(vuelos)}`;
    // La última frase es la de `campos.tiquete_ids` del servidor.
    menoresSolos = `${quienes} sin un adulto en ${donde}. Cancela también a los menores o deja a un adulto en el vuelo.`;
  }

  return {
    enviar: validos
      .map((t) => t.tiquete_id)
      .filter((id) => !arrastrados.has(id))
      .sort((a, b) => a - b),
    aCancelar,
    arrastrados,
    total,
    cancelaIda: validos.some((t) => t.arrastra.length > 0),
    menoresSolos,
    bloqueadosPorRegreso,
    acompanantes,
  };
}

/** Los tiquetes de la vista agrupados por vuelo, la ida antes que el regreso (por `orden`, no
 *  por posición: con una reubicación el vuelo nuevo va al final de `tramos`). Un tramo sin
 *  tiquetes en la vista no sale. */
export function tramosDeLaVista(vista: VistaCancelacion): GrupoDeTramo[] {
  return vista.tramos
    .map((tramo, indice) => ({
      indice,
      orden: tramo.orden,
      vuelo: tramo.vuelo,
      tiquetes: vista.tiquetes.filter((t) => t.tramo === indice),
    }))
    .filter((g) => g.tiquetes.length > 0)
    .sort((a, b) => a.orden - b.orden || a.indice - b.indice);
}

/** Los tramos que siguen vivos: los que ningún vuelo alternativo reemplazó (HU-33). */
export function tramosVigentes(tramos: Tramo[]): Tramo[] {
  const reemplazados = new Set(tramos.map((t) => t.reemplaza_tramo).filter((n) => n !== null));
  return tramos.filter((_, indice) => !reemplazados.has(indice)).sort((a, b) => a.orden - b.orden);
}

/** Ida y regreso: hay un tramo de `orden` 1 (RF-40). */
export const esTrayectoCompleto = (tramos: { orden: number }[]) =>
  tramos.some((t) => t.orden === 1);
