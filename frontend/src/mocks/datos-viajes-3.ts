// Viajes de lauragomez de la iteración 3 (docs/api/iteracion-3.md, «Mocks para el frontend»): uno
// por cada estado de las pantallas de decisión, cancelación, check-in e histórico. Lo que se mide
// «desde la carga» usa `desdeCarga` (tiempo.ts).
import type { Schemas } from "@/api/client";
import { VUELOS } from "./datos";
import {
  LAURA_ID,
  PERSONAS,
  SIN_HISTORIA_TIQUETE,
  SIN_HISTORIA_VIAJE,
  type ViajeGuardado,
  vueloViaje,
} from "./datos-viajes";
import { nombreDeSilla, type MotivoFuerzaMayor } from "./reglas";
import { desdeCarga } from "./tiempo";

type Clase = Schemas["TiqueteViaje"]["clase"];
type EstadoTiquete = Schemas["TiqueteViaje"]["estado"];
type Persona = Omit<Schemas["ViajeroViaje"], "id" | "tiquetes">;

export type FuerzaMayorGuardada = {
  motivo: MotivoFuerzaMayor;
  detalle: string | null;
  cancelado_en: string;
};

/** Por qué se cancelaron los vuelos 201, 206, 207 y 211 (RF-20): el motivo no sale en el vuelo. */
export const FUERZA_MAYOR: Record<number, FuerzaMayorGuardada> = {
  201: {
    motivo: "protesta",
    detalle: "El aeropuerto El Dorado suspendió operaciones internacionales esa noche.",
    cancelado_en: desdeCarga(-7 * 60),
  },
  206: {
    motivo: "desastre_natural",
    detalle: "Inundaciones en la pista del aeropuerto de Leticia.",
    cancelado_en: desdeCarga(-2 * 60),
  },
  207: { motivo: "huelga", detalle: null, cancelado_en: desdeCarga(-(48 * 60 + 30)) },
  211: { motivo: "obstruccion_pista", detalle: null, cancelado_en: "2026-11-24T09:00:00Z" },
};

type TiqueteMock = {
  tramo: number;
  /** Número interno de la silla; el nombre («16A») sale de la numeración del vuelo. */
  silla: number;
  clase?: Clase;
  estado?: EstadoTiquete;
  extra?: Partial<Schemas["TiqueteViaje"]>;
};
type ViajeroMock = { id: number; persona: Persona; tiquetes: TiqueteMock[] };

/** Arma un viaje de uno o dos tramos. El id del tiquete es `id_viajero × 10 + índice`. */
function armarViaje(d: {
  id: number;
  tipo: ViajeGuardado["tipo"];
  codigo: string;
  estado: ViajeGuardado["estado"];
  vuelos: number[];
  /** Precio congelado de cada tramo. */
  precios: number[];
  clase?: Clase;
  /** Índices de los tramos que reemplazan a otro (reubicación). */
  reemplazos?: Record<number, number>;
  creada_en: string;
  vence_en?: string | null;
  pagada_en?: string | null;
  cancelada_en?: string | null;
  reserva_id?: number | null;
  compra_id?: number | null;
  viajeros: ViajeroMock[];
}): ViajeGuardado {
  const vuelos = d.vuelos.map((id) => VUELOS.find((v) => v.id === id)!);
  const estadoPorDefecto: EstadoTiquete = d.tipo === "compra" ? "comprado" : "reservado";
  const viajeros = d.viajeros.map((v) => ({
    ...v.persona,
    id: v.id,
    tiquetes: v.tiquetes.map((t, indice) => {
      const clase = t.clase ?? d.clase ?? "economica";
      return {
        ...SIN_HISTORIA_TIQUETE,
        id: v.id * 10 + indice,
        tramo: t.tramo,
        clase,
        silla: nombreDeSilla(vuelos[t.tramo].tipo, clase, t.silla),
        numero_silla: t.silla,
        precio: d.precios[t.tramo],
        estado: t.estado ?? estadoPorDefecto,
        ...t.extra,
      };
    }),
  }));
  const tiquetes = viajeros.flatMap((v) => v.tiquetes);
  const pendientes = tiquetes.filter((t) => t.estado === "reservado" || t.estado === "bloqueado");
  return {
    id: d.id,
    usuario_id: LAURA_ID,
    tipo: d.tipo,
    codigo: d.codigo,
    estado: d.estado,
    reserva_id: d.reserva_id ?? null,
    compra_id: d.compra_id ?? null,
    creada_en: d.creada_en,
    vence_en: d.vence_en ?? null,
    pagada_en: d.pagada_en ?? null,
    // El valor de un tiquete reubicado pasa al tiquete nuevo: no se cuenta dos veces.
    total: tiquetes.filter((t) => t.estado !== "reubicado").reduce((s, t) => s + t.precio, 0),
    total_pendiente: pendientes.reduce((s, t) => s + t.precio, 0),
    ...structuredClone(SIN_HISTORIA_VIAJE),
    cancelada_en: d.cancelada_en ?? null,
    // El vuelo alternativo de una reubicación hereda el `orden` del tramo que reemplaza.
    tramos: vuelos.map((v, tramo) => ({
      vuelo: vueloViaje(v),
      orden: d.reemplazos?.[tramo] ?? tramo,
      reemplaza_tramo: d.reemplazos?.[tramo] ?? null,
    })),
    viajeros,
  };
}

const { laura, marta, tomas, jorge, ana, camilo, lucia } = PERSONAS;

export const VIAJES_3: ViajeGuardado[] = [
  // La ida cancelada por fuerza mayor de un trayecto completo: queda 41 horas para decidir.
  armarViaje({
    id: 911,
    tipo: "compra",
    codigo: "F7M4YR",
    estado: "activa",
    vuelos: [201, 204],
    precios: [6_900_000, 3_900_000],
    clase: "primera",
    creada_en: "2026-11-20T14:50:00Z",
    pagada_en: "2026-11-20T15:00:00Z",
    viajeros: [
      {
        id: 9111,
        persona: laura,
        tiquetes: [
          {
            tramo: 0,
            silla: 6,
            estado: "pendiente_decision",
            extra: { decidir_hasta: desdeCarga(41 * 60) },
          },
          { tramo: 1, silla: 7 },
        ],
      },
    ],
  }),
  // Pendiente de decisión y sin vuelos alternativos.
  armarViaje({
    id: 912,
    tipo: "compra",
    codigo: "G8T3VW",
    estado: "activa",
    vuelos: [206],
    precios: [480_000],
    creada_en: "2026-11-21T10:00:00Z",
    pagada_en: "2026-11-21T10:05:00Z",
    viajeros: [
      {
        id: 9121,
        persona: laura,
        tiquetes: [
          {
            tramo: 0,
            silla: 60,
            estado: "pendiente_decision",
            extra: { decidir_hasta: desdeCarga(46 * 60) },
          },
        ],
      },
    ],
  }),
  // El plazo de 48 horas venció y la tarea ya la reembolsó.
  armarViaje({
    id: 913,
    tipo: "compra",
    codigo: "H9K5PN",
    estado: "reembolsada",
    vuelos: [207],
    precios: [350_000],
    creada_en: "2026-11-22T10:00:00Z",
    pagada_en: "2026-11-22T10:05:00Z",
    cancelada_en: desdeCarga(-29),
    viajeros: [
      {
        id: 9131,
        persona: laura,
        tiquetes: [
          {
            tramo: 0,
            silla: 51,
            estado: "reembolsado",
            extra: {
              decidir_hasta: desdeCarga(-30),
              cancelado_en: desdeCarga(-29),
              valor_reembolsado: 350_000,
            },
          },
        ],
      },
    ],
  }),
  // Con un menor: cancelar a Laura y a Marta en la ida deja a Tomás solo.
  armarViaje({
    id: 914,
    tipo: "compra",
    codigo: "M2Z6RD",
    estado: "activa",
    vuelos: [208, 209],
    precios: [2_450_000, 1_750_000],
    creada_en: "2026-11-25T14:50:00Z",
    pagada_en: "2026-11-25T15:00:00Z",
    viajeros: [
      {
        id: 9141,
        persona: laura,
        tiquetes: [
          { tramo: 0, silla: 101 },
          { tramo: 1, silla: 151 },
        ],
      },
      {
        id: 9142,
        persona: marta,
        tiquetes: [
          { tramo: 0, silla: 102 },
          { tramo: 1, silla: 152 },
        ],
      },
      {
        id: 9143,
        persona: tomas,
        tiquetes: [
          { tramo: 0, silla: 103 },
          { tramo: 1, silla: 153 },
        ],
      },
    ],
  }),
  // El vuelo sale en 40 minutos: ya no se cancela y el check-in cerró.
  armarViaje({
    id: 915,
    tipo: "compra",
    codigo: "Q4W8ZT",
    estado: "activa",
    vuelos: [210],
    precios: [280_000],
    creada_en: "2026-11-26T14:50:00Z",
    pagada_en: "2026-11-26T15:00:00Z",
    viajeros: [
      { id: 9151, persona: laura, tiquetes: [{ tramo: 0, silla: 26 }] },
      { id: 9152, persona: jorge, tiquetes: [{ tramo: 0, silla: 27 }] },
    ],
  }),
  // Check-in abierto: Laura ya lo hizo y Jorge ya usó el cambio de silla (datos-checkin.ts).
  armarViaje({
    id: 916,
    tipo: "compra",
    codigo: "T3K9WE",
    estado: "activa",
    vuelos: [213],
    precios: [280_000],
    creada_en: "2026-11-27T14:50:00Z",
    pagada_en: "2026-11-27T15:00:00Z",
    viajeros: [
      { id: 9161, persona: laura, tiquetes: [{ tramo: 0, silla: 88 }] },
      { id: 9162, persona: marta, tiquetes: [{ tramo: 0, silla: 89 }] },
      { id: 9163, persona: tomas, tiquetes: [{ tramo: 0, silla: 90 }] },
      { id: 9164, persona: jorge, tiquetes: [{ tramo: 0, silla: 93 }] },
      { id: 9165, persona: lucia, tiquetes: [{ tramo: 0, silla: 94 }] },
    ],
  }),
  // Reserva pagada en parte: Laura en la compra 917 y Marta todavía reservada en la reserva 44.
  armarViaje({
    id: 44,
    tipo: "reserva",
    codigo: "J6V3XB",
    estado: "vigente",
    vuelos: [158],
    precios: [240_000],
    reserva_id: null,
    compra_id: 917,
    creada_en: desdeCarga(-4 * 60),
    vence_en: desdeCarga(20 * 60),
    viajeros: [
      { id: 4401, persona: laura, tiquetes: [{ tramo: 0, silla: 41, estado: "comprado" }] },
      { id: 4402, persona: marta, tiquetes: [{ tramo: 0, silla: 42 }] },
    ],
  }),
  armarViaje({
    id: 917,
    tipo: "compra",
    codigo: "J6V3XB",
    estado: "activa",
    vuelos: [158],
    precios: [240_000],
    reserva_id: 44,
    creada_en: desdeCarga(-3 * 60),
    pagada_en: desdeCarga(-3 * 60),
    viajeros: [{ id: 4401, persona: laura, tiquetes: [{ tramo: 0, silla: 41 }] }],
  }),
  // Cancelada por la cliente: coincide con los movimientos 32 y 33 del monedero.
  armarViaje({
    id: 918,
    tipo: "compra",
    codigo: "Q8W2RT",
    estado: "cancelada",
    vuelos: [216],
    precios: [185_000],
    creada_en: "2026-09-20T13:00:00Z",
    pagada_en: "2026-09-20T13:02:00Z",
    cancelada_en: "2026-09-21T23:30:00Z",
    viajeros: [
      {
        id: 9181,
        persona: laura,
        tiquetes: [
          {
            tramo: 0,
            silla: 61,
            estado: "cancelado",
            extra: { cancelado_en: "2026-09-21T23:30:00Z", valor_reembolsado: 185_000 },
          },
        ],
      },
    ],
  }),
  // Pagada, con el vuelo ya realizado: el estado efectivo es «realizada».
  armarViaje({
    id: 919,
    tipo: "compra",
    codigo: "R7L2DQ",
    estado: "activa",
    vuelos: [12],
    precios: [260_000],
    creada_en: "2026-09-18T14:00:00Z",
    pagada_en: "2026-09-18T14:05:00Z",
    viajeros: [{ id: 9191, persona: laura, tiquetes: [{ tramo: 0, silla: 72 }] }],
  }),
  // Reubicada: el tiquete original se reubicó y el nuevo está en el vuelo alternativo.
  armarViaje({
    id: 920,
    tipo: "compra",
    codigo: "U2B6KM",
    estado: "reubicada",
    vuelos: [211, 212],
    precios: [320_000, 320_000],
    reemplazos: { 1: 0 },
    creada_en: "2026-11-10T14:50:00Z",
    pagada_en: "2026-11-10T15:00:00Z",
    viajeros: [
      {
        id: 9201,
        persona: laura,
        tiquetes: [
          {
            tramo: 0,
            silla: 66,
            estado: "reubicado",
            extra: {
              decidir_hasta: "2026-11-26T09:00:00Z",
              cancelado_en: "2026-11-24T15:00:00Z",
            },
          },
          { tramo: 1, silla: 86, extra: { tiquete_original_id: 92010 } },
        ],
      },
    ],
  }),
  // El check-in todavía no abre (salida en 3 días).
  armarViaje({
    id: 921,
    tipo: "compra",
    codigo: "V6N4JA",
    estado: "activa",
    vuelos: [214],
    precios: [240_000],
    creada_en: "2026-11-28T14:50:00Z",
    pagada_en: "2026-11-28T15:00:00Z",
    viajeros: [
      { id: 9211, persona: laura, tiquetes: [{ tramo: 0, silla: 31 }] },
      { id: 9212, persona: ana, tiquetes: [{ tramo: 0, silla: 32 }] },
    ],
  }),
  // Reserva pagada por completo.
  armarViaje({
    id: 45,
    tipo: "reserva",
    codigo: "N4D8HC",
    estado: "pagada",
    vuelos: [203],
    precios: [2_450_000],
    compra_id: 922,
    creada_en: "2026-11-29T10:00:00Z",
    vence_en: "2026-11-30T10:00:00Z",
    viajeros: [
      { id: 4501, persona: ana, tiquetes: [{ tramo: 0, silla: 120, estado: "comprado" }] },
    ],
  }),
  armarViaje({
    id: 922,
    tipo: "compra",
    codigo: "N4D8HC",
    estado: "activa",
    vuelos: [203],
    precios: [2_450_000],
    reserva_id: 45,
    creada_en: "2026-11-29T12:00:00Z",
    pagada_en: "2026-11-29T12:00:00Z",
    viajeros: [{ id: 4501, persona: ana, tiquetes: [{ tramo: 0, silla: 120 }] }],
  }),
  // Reserva cancelada por la cliente.
  armarViaje({
    id: 46,
    tipo: "reserva",
    codigo: "X5C7RN",
    estado: "cancelada",
    vuelos: [202],
    precios: [2_450_000],
    creada_en: "2026-11-28T10:00:00Z",
    vence_en: "2026-11-29T10:00:00Z",
    cancelada_en: "2026-11-28T16:00:00Z",
    viajeros: [
      { id: 4601, persona: camilo, tiquetes: [{ tramo: 0, silla: 130, estado: "cancelado" }] },
    ],
  }),
];
