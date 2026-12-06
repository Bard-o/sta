// Viajes de prueba de Mis viajes: solo los importan los tests. Traen todos los campos del
// contrato de la iteración 3 (`acciones`, reembolsos, check-in, `orden` de cada tramo).
import type { Schemas } from "@/api/client";
import type { Viaje, VistaCancelacion } from "./api";

type Vuelo = Viaje["tramos"][number]["vuelo"];
type Tiquete = Viaje["viajeros"][number]["tiquetes"][number];
type Acciones = Schemas["AccionesViaje"];

const BOGOTA = "America/Bogota";
export const ciudad = (codigo: string, nombre: string, zona_horaria = BOGOTA) => ({
  codigo,
  nombre,
  zona_horaria,
});

/** Pereira → Bogotá, 15/04/2027 06:00 hora local (11:00Z). */
export const VUELO_131: Vuelo = {
  id: 131,
  codigo: "STA-00131",
  tipo: "nacional",
  origen: ciudad("PEI", "Pereira"),
  destino: ciudad("BOG", "Bogotá"),
  salida: "2027-04-15T11:00:00Z",
  llegada: "2027-04-15T11:55:00Z",
  duracion_minutos: 55,
  estado: "programado",
};
export const VUELO_142: Vuelo = {
  ...VUELO_131,
  id: 142,
  codigo: "STA-00142",
  destino: ciudad("MDE", "Medellín"),
  salida: "2027-04-02T12:40:00Z",
  llegada: "2027-04-02T13:25:00Z",
  duracion_minutos: 45,
};
export const VUELO_101: Vuelo = {
  ...VUELO_131,
  id: 101,
  codigo: "STA-00101",
  tipo: "internacional",
  destino: ciudad("JFK", "Nueva York", "America/New_York"),
  salida: "2027-04-15T13:00:00Z",
  llegada: "2027-04-15T18:30:00Z",
  duracion_minutos: 330,
};
export const VUELO_132: Vuelo = {
  ...VUELO_131,
  id: 132,
  codigo: "STA-00132",
  tipo: "internacional",
  origen: ciudad("JFK", "Nueva York", "America/New_York"),
  destino: ciudad("CTG", "Cartagena"),
  salida: "2027-04-22T14:00:00Z",
  llegada: "2027-04-22T18:20:00Z",
  duracion_minutos: 320,
};
/** Bogotá → Madrid, sale el 23/04/2027 a las 22:00 de Bogotá (03:00Z del 24). */
export const VUELO_208: Vuelo = {
  ...VUELO_131,
  id: 208,
  codigo: "STA-00208",
  tipo: "internacional",
  origen: ciudad("BOG", "Bogotá"),
  destino: ciudad("MAD", "Madrid", "Europe/Madrid"),
  salida: "2027-04-24T03:00:00Z",
  llegada: "2027-04-24T13:00:00Z",
  duracion_minutos: 600,
};
/** Madrid → Cartagena, sale el 01/05/2027 a las 17:00 de Madrid (15:00Z). */
export const VUELO_209: Vuelo = {
  ...VUELO_131,
  id: 209,
  codigo: "STA-00209",
  tipo: "internacional",
  origen: ciudad("MAD", "Madrid", "Europe/Madrid"),
  destino: ciudad("CTG", "Cartagena"),
  salida: "2027-05-01T15:00:00Z",
  llegada: "2027-05-01T23:20:00Z",
  duracion_minutos: 500,
};
/** Pereira → Bogotá, 15/04/2027 06:00 (11:00Z), nacional. */
export const VUELO_210: Vuelo = { ...VUELO_131, id: 210, codigo: "STA-00210" };

type EstadoTiquete = Tiquete["estado"];
type TiqueteDeViajero = [number, string, number, EstadoTiquete, Partial<Tiquete>?];

export const viajero = (
  id: number,
  nombres: string,
  apellidos: string,
  tiquetes: TiqueteDeViajero[],
): Viaje["viajeros"][number] => ({
  id,
  tipo_documento: "CC",
  numero_documento: `10${id}`,
  nombres,
  apellidos,
  fecha_nacimiento: "1995-03-14",
  genero: "femenino",
  telefono: "310 555 0192",
  email: `${nombres.toLowerCase()}@correo.co`,
  contacto_nombre: "Jorge Gómez",
  contacto_telefono: "311 555 0101",
  tiquetes: tiquetes.map(([tramo, silla, precio, estado, extra], i) => ({
    id: id * 10 + i,
    tramo,
    clase: "economica",
    silla,
    numero_silla: 1,
    precio,
    estado,
    decidir_hasta: null,
    cancelado_en: null,
    valor_reembolsado: null,
    tiquete_original_id: null,
    checkin: false,
    ...extra,
  })),
});

export const enMinutos = (m: number) => new Date(Date.now() + m * 60_000 + 30_000).toISOString();

export const SIN_ACCIONES: Acciones = {
  pagar: false,
  cancelar: false,
  cancelar_hasta: null,
  decidir: false,
  decidir_hasta: null,
  checkin: false,
  checkin_abre_en: null,
  checkin_cierra_en: null,
  cambiar_silla: false,
};
export const acciones = (c: Partial<Acciones> = {}): Acciones => ({ ...SIN_ACCIONES, ...c });

/** H4N8WQ: tres viajeros reservados a $ 262.500 (precio congelado; hoy el vuelo tiene otro).
 *  Si no se pasan `acciones`, se derivan del estado como lo haría el servidor: una reserva vigente
 *  se paga (si queda algo pendiente) y se cancela. */
export const reserva = (cambios: Partial<Viaje> = {}): Viaje => {
  const base: Viaje = {
    id: 41,
    tipo: "reserva",
    codigo: "H4N8WQ",
    estado: "vigente",
    reserva_id: null,
    compra_id: null,
    creada_en: "2027-04-01T10:00:00Z",
    vence_en: enMinutos(5 * 60 + 12),
    pagada_en: null,
    total: 787_500,
    total_pendiente: 787_500,
    cancelada_en: null,
    total_reembolsado: 0,
    acciones: SIN_ACCIONES,
    tramos: [{ vuelo: VUELO_131, orden: 0, reemplaza_tramo: null }],
    viajeros: [
      viajero(4101, "Laura", "Gómez", [[0, "18C", 262_500, "reservado"]]),
      viajero(4102, "Marta", "Ríos", [[0, "18D", 262_500, "reservado"]]),
      viajero(4103, "Tomás", "Gómez", [[0, "18E", 262_500, "reservado"]]),
    ],
    ...cambios,
  };
  if (cambios.acciones) return base;
  return {
    ...base,
    acciones:
      base.estado === "vigente"
        ? acciones({
            pagar: base.total_pendiente > 0,
            cancelar: true,
            cancelar_hasta: base.vence_en,
          })
        : SIN_ACCIONES,
  };
};

export const VENCIDA = reserva({
  id: 42,
  codigo: "B3M9TA",
  estado: "vencida",
  vence_en: "2027-04-01T14:02:00Z",
  total: 185_000,
  total_pendiente: 0,
  tramos: [{ vuelo: VUELO_142, orden: 0, reemplaza_tramo: null }],
  viajeros: [viajero(4201, "Camilo", "Ríos", [[0, "9A", 185_000, "vencido"]])],
});

/** R5T2LM: dos viajeros con su tiquete comprado, sin ninguna acción disponible. */
export const compra = (cambios: Partial<Viaje> = {}): Viaje => ({
  ...reserva(),
  id: 71,
  tipo: "compra",
  codigo: "R5T2LM",
  estado: "activa",
  vence_en: null,
  pagada_en: "2027-04-01T15:30:00Z",
  total: 525_000,
  total_pendiente: 0,
  acciones: SIN_ACCIONES,
  viajeros: [
    viajero(7101, "Camilo", "Ríos", [[0, "12A", 262_500, "comprado"]]),
    viajero(7102, "Lucía", "Ríos", [[0, "12B", 262_500, "comprado"]]),
  ],
  ...cambios,
});

const GOMEZ = "Gómez Ríos";
const PLAZO_IDA = "2027-04-24T00:00:00Z";
const PLAZO_REGRESO = "2027-05-01T12:00:00Z";

/** M2Z6RD: Laura, Marta y Tomás (menor) en BOG → MAD y MAD → CTG, todos cancelables. Cancelar
 *  la ida arrastra el regreso del mismo viajero (SUP-14). */
export const vistaM2Z6RD = (cambios: Partial<VistaCancelacion> = {}): VistaCancelacion => {
  const tiquete = (
    id: number,
    viajero_id: number,
    nombres: string,
    apellidos: string,
    menor: boolean,
    tramo: number,
    silla: string,
    arrastra: number[],
  ): VistaCancelacion["tiquetes"][number] => ({
    tiquete_id: id,
    viajero_id,
    nombres,
    apellidos,
    menor,
    tramo,
    clase: "economica",
    silla,
    valor: tramo === 0 ? 2_450_000 : 1_750_000,
    cancelar_hasta: tramo === 0 ? PLAZO_IDA : PLAZO_REGRESO,
    cancelable: true,
    motivo_no_cancelable: null,
    arrastra,
  });
  return {
    compra_id: 914,
    codigo: "M2Z6RD",
    tramos: [
      { vuelo: VUELO_208, orden: 0, reemplaza_tramo: null },
      { vuelo: VUELO_209, orden: 1, reemplaza_tramo: null },
    ],
    cancelar_hasta: PLAZO_IDA,
    tiquetes: [
      tiquete(91410, 9141, "Laura", GOMEZ, false, 0, "16A", [91411]),
      tiquete(91420, 9142, "Marta", "Ríos Salazar", false, 0, "16B", [91421]),
      tiquete(91430, 9143, "Tomás", GOMEZ, true, 0, "16C", [91431]),
      tiquete(91411, 9141, "Laura", GOMEZ, false, 1, "21A", []),
      tiquete(91421, 9142, "Marta", "Ríos Salazar", false, 1, "21B", []),
      tiquete(91431, 9143, "Tomás", GOMEZ, true, 1, "21C", []),
    ],
    ...cambios,
  };
};

/** La compra M2Z6RD del listado: tres viajeros con sus dos tiquetes comprados. */
export const compraM2Z6RD = (cambios: Partial<Viaje> = {}): Viaje =>
  compra({
    id: 914,
    codigo: "M2Z6RD",
    total: 12_600_000,
    tramos: [
      { vuelo: VUELO_208, orden: 0, reemplaza_tramo: null },
      { vuelo: VUELO_209, orden: 1, reemplaza_tramo: null },
    ],
    viajeros: [
      viajero(9141, "Laura", GOMEZ, [
        [0, "16A", 2_450_000, "comprado"],
        [1, "21A", 1_750_000, "comprado"],
      ]),
      viajero(9142, "Marta", "Ríos Salazar", [
        [0, "16B", 2_450_000, "comprado"],
        [1, "21B", 1_750_000, "comprado"],
      ]),
      viajero(9143, "Tomás", GOMEZ, [
        [0, "16C", 2_450_000, "comprado"],
        [1, "21C", 1_750_000, "comprado"],
      ]),
    ],
    acciones: acciones({
      cancelar: true,
      cancelar_hasta: PLAZO_IDA,
      checkin_abre_en: "2027-04-23T03:00:00Z",
      cambiar_silla: true,
    }),
    ...cambios,
  });

export const pagina = (items: Viaje[]) => ({
  items,
  total: items.length,
  pagina: 1,
  por_pagina: 20,
});
export const ok = (items: Viaje[]) => ({ status: 200, body: pagina(items) });
export const error = (
  status: number,
  codigo: string,
  mensaje: string,
  campos?: Record<string, string>,
) => ({
  status,
  body: { error: { codigo, mensaje, campos } },
});
