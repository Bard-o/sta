// Datos de ejemplo de la API simulada (docs/api/iteracion-1.md e iteracion-2.md). Todos tipados con los schemas
// generados: si el contrato cambia, `npm run typecheck` señala qué ajustar aquí.
//
// Usuarios de prueba (contraseña de todos: CONTRASENA_MOCK):
//   lauragomez  cliente con el correo verificado y una compra activa (no puede desactivarse)
//   pedrorios   cliente con el correo sin verificar
//   sofiamarin  cliente verificado sin saldo, sin tarjetas, sin viajes y con el carrito vacío
//   cruiz       administrador          root      root
//   amejia      administrador inactivo («cuenta inactiva»)
//   jtorres     administrador invitado, sin contraseña hasta completar la invitación
//   bloqueado   cualquier contraseña responde 429 (HU-03, 5 intentos fallidos)
// Iteración 2: los datos de carrito, viajes y monedero están en datos-viajes.ts y
// datos-monedero.ts; los valores de prueba, en docs/api/iteracion-2.md («Mocks para el frontend»).
// Iteración 3: los vuelos 201 a 216 y los viajes de lauragomez están aquí y en datos-viajes-3.ts;
// el check-in, en datos-checkin.ts y el muro, en datos-muro.ts. Los valores de prueba, en
// docs/api/iteracion-3.md («Mocks para el frontend»). Los vuelos 210, 213 y 214 y varios viajes se
// miden desde que cargan los mocks (`desdeCarga`).
// Iteración 4: las recomendaciones están en datos-recomendaciones.ts y la auditoría, en
// datos-auditoria.ts; los valores de prueba, en docs/api/iteracion-4.md («Mocks para el frontend»).
import type { Schemas } from "@/api/client";
import { aIso, desdeCarga, sumarMinutos } from "./tiempo";

type Ciudad = Schemas["Ciudad"];
type CiudadResumen = Schemas["CiudadResumen"];
type VueloAdmin = Schemas["VueloAdmin"];
type Promocion = Schemas["Promocion"];
type Clase = Promocion["clases"][number];

export const CONTRASENA_MOCK = "Clave1234";

// ---------- Ciudades (subconjunto del catálogo de RF-12) ----------

const nacional = (codigo: string, nombre: string, internacional = false): Ciudad => ({
  codigo,
  nombre,
  pais: "Colombia",
  zona_horaria: "America/Bogota",
  tipo: "nacional",
  habilitada_internacional: internacional,
  imagen_url: `/imagenes/ciudades/${codigo}.jpg`,
});

const exterior = (codigo: string, nombre: string, pais: string, zona: string): Ciudad => ({
  codigo,
  nombre,
  pais,
  zona_horaria: zona,
  tipo: "internacional",
  habilitada_internacional: false,
  imagen_url: `/imagenes/ciudades/${codigo}.jpg`,
});

export const CIUDADES: Ciudad[] = [
  nacional("BOG", "Bogotá", true),
  nacional("MDE", "Medellín", true),
  nacional("CLO", "Cali", true),
  nacional("CTG", "Cartagena", true),
  nacional("PEI", "Pereira", true),
  nacional("BAQ", "Barranquilla"),
  nacional("BGA", "Bucaramanga"),
  nacional("MZL", "Manizales"),
  nacional("SMR", "Santa Marta"),
  nacional("LET", "Leticia"),
  exterior("MAD", "Madrid", "España", "Europe/Madrid"),
  exterior("LHR", "Londres", "Reino Unido", "Europe/London"),
  exterior("JFK", "Nueva York", "Estados Unidos", "America/New_York"),
  exterior("EZE", "Buenos Aires", "Argentina", "America/Argentina/Buenos_Aires"),
  exterior("MIA", "Miami", "Estados Unidos", "America/New_York"),
];

export function ciudad(codigo: string): Ciudad | undefined {
  return CIUDADES.find((c) => c.codigo === codigo);
}

export function resumenCiudad(c: Ciudad): CiudadResumen {
  return { codigo: c.codigo, nombre: c.nombre, zona_horaria: c.zona_horaria };
}

// RF-13, SUP-31: coordenadas de los aeropuertos del subconjunto y la misma fórmula del backend.
const COORDENADAS: Record<string, [number, number]> = {
  BOG: [4.7016, -74.1469],
  MDE: [6.16454, -75.4231],
  CLO: [3.54272, -76.3819],
  CTG: [10.4424, -75.513],
  PEI: [4.8127, -75.7395],
  BAQ: [10.8896, -74.7808],
  BGA: [7.1265, -73.1848],
  MZL: [5.0296, -75.4647],
  SMR: [11.1196, -74.2306],
  LET: [-4.19115, -69.942],
  MAD: [40.4719, -3.5626],
  LHR: [51.47, -0.4543],
  JFK: [40.6413, -73.7781],
  EZE: [-34.8222, -58.5358],
  MIA: [25.7959, -80.287],
};

const RADIO_TIERRA_KM = 6371;
const VELOCIDAD_CRUCERO_KMH = 800;
const MINUTOS_RODAJE = 30;

function coordenadas(codigo: string): [number, number] {
  const punto = COORDENADAS[codigo];
  if (!punto) throw new Error(`Falta la coordenada de ${codigo} en los mocks.`);
  return punto;
}

/** La duración de la vista previa simulada, con la fórmula de RF-13 y SUP-31. */
export function duracionMinutos(origen: Ciudad, destino: Ciudad): number {
  const [latOrigen, lonOrigen] = coordenadas(origen.codigo);
  const [latDestino, lonDestino] = coordenadas(destino.codigo);
  const radianes = (grados: number) => (grados * Math.PI) / 180;
  const diferenciaLat = radianes(latDestino - latOrigen);
  const diferenciaLon = radianes(lonDestino - lonOrigen);
  const haversine =
    Math.sin(diferenciaLat / 2) ** 2 +
    Math.cos(radianes(latOrigen)) *
      Math.cos(radianes(latDestino)) *
      Math.sin(diferenciaLon / 2) ** 2;
  const distanciaKm = 2 * RADIO_TIERRA_KM * Math.asin(Math.sqrt(haversine));
  const minutos = (distanciaKm / VELOCIDAD_CRUCERO_KMH) * 60 + MINUTOS_RODAJE;
  return Math.ceil(minutos / 5) * 5;
}

// ---------- Vuelos ----------

export function capacidad(tipo: VueloAdmin["tipo"]): VueloAdmin["capacidad"] {
  return tipo === "nacional"
    ? { primera: 25, economica: 125, total: 150 }
    : { primera: 50, economica: 200, total: 250 };
}

export function tipoDeRuta(origen: Ciudad, destino: Ciudad): VueloAdmin["tipo"] {
  return origen.tipo === "internacional" || destino.tipo === "internacional"
    ? "internacional"
    : "nacional";
}

type Ventas = {
  vendidas?: [primera: number, economica: number];
  reservadas?: [primera: number, economica: number];
  reservas_activas?: number;
};

/** Arma un VueloAdmin coherente: tipo, capacidad, llegada, ocupación y bloqueos. */
export function armarVuelo(
  id: number,
  origen: string,
  destino: string,
  salida: string,
  duracion_minutos: number,
  precios: [economica: number, primera: number],
  estado: VueloAdmin["estado"] = "programado",
  ventas: Ventas = {},
): VueloAdmin {
  const o = ciudad(origen)!;
  const d = ciudad(destino)!;
  const tipo = tipoDeRuta(o, d);
  const cap = capacidad(tipo);
  const [vp, ve] = ventas.vendidas ?? [0, 0];
  const [rp, re] = ventas.reservadas ?? [0, 0];
  const reservas_activas = ventas.reservas_activas ?? 0;
  const tiquetes_vendidos = vp + ve;
  const programado = estado === "programado";
  const conVentas = tiquetes_vendidos > 0 || reservas_activas > 0;
  return {
    id,
    codigo: `STA-${String(id).padStart(5, "0")}`,
    tipo,
    origen: resumenCiudad(o),
    destino: resumenCiudad(d),
    salida,
    llegada: aIso(sumarMinutos(new Date(salida), duracion_minutos)),
    duracion_minutos,
    precio_economica: precios[0],
    precio_primera: precios[1],
    capacidad: cap,
    estado,
    ocupacion: {
      primera: {
        capacidad: cap.primera,
        vendidas: vp,
        reservadas: rp,
        disponibles: cap.primera - vp - rp,
      },
      economica: {
        capacidad: cap.economica,
        vendidas: ve,
        reservadas: re,
        disponibles: cap.economica - ve - re,
      },
    },
    reservas_activas,
    tiquetes_vendidos,
    editable: programado && !conVentas,
    motivo_no_editable: !programado
      ? "El vuelo ya se realizó o está cancelado."
      : conVentas
        ? "El vuelo tiene reservas activas o compras."
        : null,
    cancelable: programado && tiquetes_vendidos === 0,
    promociones: [],
  };
}

const dur = (origen: string, destino: string) => duracionMinutos(ciudad(origen)!, ciudad(destino)!);

export const VUELOS: VueloAdmin[] = [
  // Programados (wireframes S08, S09, S11, S13)
  armarVuelo(31, "PEI", "BOG", "2026-12-10T11:00:00Z", 50, [280_000, 750_000]),
  armarVuelo(51, "PEI", "MDE", "2026-12-10T12:40:00Z", 45, [240_000, 690_000], "programado", {
    reservadas: [0, 3],
    reservas_activas: 2,
  }),
  armarVuelo(76, "BOG", "MIA", "2026-10-29T04:30:00Z", 225, [1_980_000, 4_500_000], "programado", {
    vendidas: [12, 64],
  }),
  armarVuelo(88, "BOG", "MAD", "2026-12-11T03:00:00Z", 600, [2_450_000, 6_900_000], "programado", {
    vendidas: [41, 58],
    reservadas: [2, 4],
    reservas_activas: 3,
  }),
  armarVuelo(90, "MDE", "EZE", "2026-11-02T12:00:00Z", 390, [2_100_000, 5_800_000]),
  armarVuelo(92, "PEI", "CTG", "2026-11-20T14:15:00Z", 75, [320_000, 890_000]),
  // Realizados (wireframe S12)
  armarVuelo(12, "PEI", "BOG", "2026-09-29T13:05:00Z", 50, [260_000, 720_000], "realizado", {
    vendidas: [25, 113],
  }),
  armarVuelo(9, "BOG", "MAD", "2026-09-28T03:00:00Z", 600, [2_390_000, 6_700_000], "realizado", {
    vendidas: [48, 183],
  }),
  armarVuelo(7, "CLO", "CTG", "2026-09-27T22:50:00Z", 80, [310_000, 860_000], "realizado", {
    vendidas: [9, 88],
  }),
  // Cancelado
  armarVuelo(44, "BAQ", "BGA", "2026-11-05T15:30:00Z", 70, [290_000, 780_000], "cancelado"),
  // Iteración 2 (búsqueda, carrito, reservas y compras), en abril de 2027 para que sigan a la
  // venta todo el semestre. Ver docs/api/iteracion-2.md, «Mocks para el frontend».
  armarVuelo(
    131,
    "PEI",
    "BOG",
    "2027-04-15T11:00:00Z",
    dur("PEI", "BOG"),
    [262_500, 690_000],
    "programado",
    {
      vendidas: [21, 110],
      reservadas: [0, 3], // reserva H4N8WQ
      reservas_activas: 1,
    },
  ),
  armarVuelo(
    135,
    "PEI",
    "CTG",
    "2027-04-18T15:00:00Z",
    dur("PEI", "CTG"),
    [300_000, 850_000],
    "programado",
    {
      vendidas: [2, 40], // incluye la compra P3X7KD
      reservadas: [0, 2], // reserva R5T2LM
      reservas_activas: 1,
    },
  ),
  armarVuelo(
    142,
    "PEI",
    "MDE",
    "2027-04-15T12:40:00Z",
    dur("PEI", "MDE"),
    [185_000, 520_000],
    "programado",
    {
      vendidas: [6, 38],
    },
  ),
  armarVuelo(
    157,
    "PEI",
    "CTG",
    "2027-04-15T14:15:00Z",
    dur("PEI", "CTG"),
    [320_000, 890_000],
    "programado",
    {
      vendidas: [10, 125], // económica agotada
    },
  ),
  armarVuelo(
    158,
    "PEI",
    "BOG",
    "2027-04-15T23:00:00Z",
    dur("PEI", "BOG"),
    [240_000, 690_000],
    "programado",
    {
      vendidas: [25, 41], // primera agotada; incluye a Laura de la reserva J6V3XB
      reservadas: [0, 1], // Marta, de la reserva J6V3XB
      reservas_activas: 1,
    },
  ),
  armarVuelo(
    159,
    "PEI",
    "MDE",
    "2027-04-15T17:00:00Z",
    dur("PEI", "MDE"),
    [230_000, 610_000],
    "programado",
    {
      vendidas: [3, 124], // una sola silla en económica
    },
  ),
  armarVuelo(
    160,
    "PEI",
    "CTG",
    "2027-04-20T14:15:00Z",
    dur("PEI", "CTG"),
    [400_000, 950_000],
    "programado",
    {
      vendidas: [5, 86],
      reservadas: [0, 2], // compra pendiente K7Q2PX
      reservas_activas: 1,
    },
  ),
  armarVuelo(
    101,
    "PEI",
    "JFK",
    "2027-04-15T13:00:00Z",
    dur("PEI", "JFK"),
    [1_650_000, 4_100_000],
    "programado",
    {
      vendidas: [12, 80],
    },
  ),
  armarVuelo(
    104,
    "PEI",
    "JFK",
    "2027-04-16T04:10:00Z",
    dur("PEI", "JFK"),
    [1_450_000, 3_650_000],
    "programado",
    {
      vendidas: [5, 60],
    },
  ),
  armarVuelo(
    129,
    "JFK",
    "CTG",
    "2027-04-15T10:30:00Z",
    dur("JFK", "CTG"),
    [1_620_000, 3_800_000],
    "programado",
    {
      vendidas: [0, 30],
    },
  ),
  armarVuelo(
    133,
    "JFK",
    "CTG",
    "2027-04-16T00:00:00Z",
    dur("JFK", "CTG"),
    [1_580_000, 3_700_000],
    "programado",
    {
      vendidas: [2, 15],
    },
  ),
  armarVuelo(
    132,
    "JFK",
    "CTG",
    "2027-04-22T14:00:00Z",
    dur("JFK", "CTG"),
    [1_750_000, 3_900_000],
    "programado",
    {
      vendidas: [8, 120],
    },
  ),

  // Iteración 3 (fuerza mayor, cancelaciones, check-in), en abril de 2027 salvo los relativos a la
  // carga de los mocks. Ver docs/api/iteracion-3.md, «Mocks para el frontend».
  armarVuelo(201, "BOG", "MAD", "2027-04-10T03:00:00Z", 600, [2_450_000, 6_900_000], "cancelado", {
    vendidas: [1, 0], // la ida de F7M4YR
  }),
  armarVuelo(202, "BOG", "MAD", "2027-04-11T03:00:00Z", 600, [2_450_000, 6_900_000], "programado", {
    vendidas: [44, 120], // 6 sillas libres en primera
  }),
  armarVuelo(203, "BOG", "MAD", "2027-04-13T03:00:00Z", 600, [2_450_000, 6_900_000], "programado", {
    vendidas: [29, 100], // incluye a Ana de la reserva N4D8HC
  }),
  armarVuelo(
    204,
    "MAD",
    "CTG",
    "2027-04-17T15:00:00Z",
    dur("MAD", "CTG"),
    [1_750_000, 3_900_000],
    "programado",
    {
      vendidas: [10, 90], // el regreso de F7M4YR
    },
  ),
  armarVuelo(205, "BOG", "MAD", "2027-04-18T03:00:00Z", 600, [2_450_000, 6_900_000], "programado", {
    vendidas: [10, 50], // llega después de la salida del regreso 204
  }),
  armarVuelo(
    206,
    "PEI",
    "LET",
    "2027-04-12T14:00:00Z",
    dur("PEI", "LET"),
    [480_000, 1_100_000],
    "cancelado",
    {
      vendidas: [0, 1], // sin vuelos alternativos
    },
  ),
  armarVuelo(
    207,
    "PEI",
    "SMR",
    "2027-04-14T13:00:00Z",
    dur("PEI", "SMR"),
    [350_000, 820_000],
    "cancelado",
  ),
  armarVuelo(208, "BOG", "MAD", "2027-04-24T03:00:00Z", 600, [2_450_000, 6_900_000], "programado", {
    vendidas: [20, 150], // la ida de M2Z6RD
  }),
  armarVuelo(
    209,
    "MAD",
    "CTG",
    "2027-05-01T15:00:00Z",
    dur("MAD", "CTG"),
    [1_750_000, 3_900_000],
    "programado",
    {
      vendidas: [5, 60], // el regreso de M2Z6RD
    },
  ),
  // Salen 40 minutos después de cargar los mocks: la venta y el check-in ya cerraron.
  armarVuelo(
    210,
    "PEI",
    "BOG",
    desdeCarga(40),
    dur("PEI", "BOG"),
    [280_000, 750_000],
    "programado",
    {
      vendidas: [3, 60],
    },
  ),
  armarVuelo(
    211,
    "PEI",
    "CTG",
    "2026-11-25T14:00:00Z",
    dur("PEI", "CTG"),
    [320_000, 890_000],
    "cancelado",
  ),
  armarVuelo(
    212,
    "PEI",
    "CTG",
    "2027-04-16T14:00:00Z",
    dur("PEI", "CTG"),
    [320_000, 890_000],
    "programado",
    {
      vendidas: [2, 40], // el vuelo nuevo de la reubicación de U2B6KM
    },
  ),
  // Salen 10 horas después de cargar los mocks: el check-in está abierto.
  armarVuelo(
    213,
    "PEI",
    "BOG",
    desdeCarga(10 * 60),
    dur("PEI", "BOG"),
    [280_000, 750_000],
    "programado",
    {
      vendidas: [6, 22],
    },
  ),
  // Salen 3 días después de cargar los mocks: el check-in todavía no abre.
  armarVuelo(
    214,
    "PEI",
    "MDE",
    desdeCarga(3 * 24 * 60),
    dur("PEI", "MDE"),
    [240_000, 690_000],
    "programado",
    {
      vendidas: [4, 30],
    },
  ),
  armarVuelo(
    216,
    "PEI",
    "MDE",
    "2026-10-02T12:40:00Z",
    dur("PEI", "MDE"),
    [185_000, 520_000],
    "realizado",
    {
      vendidas: [1, 12],
    },
  ),
];

// ---------- Promociones ----------

function armarPromocion(
  id: number,
  vueloId: number,
  porcentaje: number,
  clases: Clase[],
  inicio: string,
  fin: string,
  estado: Promocion["estado"],
  creada_en: string,
): Promocion {
  const v = VUELOS.find((x) => x.id === vueloId)!;
  return {
    id,
    porcentaje,
    clases,
    inicio,
    fin,
    estado,
    vuelo_id: v.id,
    vuelo_codigo: v.codigo,
    origen: v.origen,
    destino: v.destino,
    salida: v.salida,
    creada_en,
  };
}

export const PROMOCIONES: Promocion[] = [
  armarPromocion(
    3,
    31,
    40,
    ["economica"],
    "2026-10-01T13:00:00Z",
    "2026-10-05T04:59:00Z",
    "vencida",
    "2026-09-30T20:10:00Z",
  ),
  armarPromocion(
    1,
    76,
    30,
    ["economica"],
    "2026-10-18T13:00:00Z",
    "2026-10-27T04:59:00Z",
    "vigente",
    "2026-10-18T14:12:00Z",
  ),
  armarPromocion(
    2,
    88,
    20,
    ["primera"],
    "2026-11-01T13:00:00Z",
    "2026-11-15T04:59:00Z",
    "programada",
    "2026-10-19T16:40:00Z",
  ),
  armarPromocion(
    4,
    131,
    20,
    ["economica"],
    "2026-11-10T13:00:00Z",
    "2027-04-10T04:59:00Z",
    "vigente",
    "2026-11-10T12:30:00Z",
  ),
];

/** Precio con descuento: entero, redondeado hacia abajo (docs/api/iteracion-1.md, HU-17). */
export function precioConDescuento(precio: number, porcentaje: number): number {
  return Math.floor((precio * (100 - porcentaje)) / 100);
}

// ---------- Pasajeros (HU-18) ----------

export const PASAJEROS: Record<number, Schemas["PasajeroVuelo"][]> = {
  12: [
    { nombres: "Ana", apellidos: "Pérez", clase: "economica", silla: "12C", numero_silla: 58 },
    { nombres: "Luis", apellidos: "Mora", clase: "primera", silla: "2A", numero_silla: 6 },
    { nombres: "Sofía", apellidos: "Rendón", clase: "economica", silla: "18D", numero_silla: 89 },
  ],
  9: [
    { nombres: "Julián", apellidos: "Ocampo", clase: "primera", silla: "3C", numero_silla: 13 },
    { nombres: "Marta", apellidos: "Salazar", clase: "economica", silla: "14E", numero_silla: 85 },
  ],
};

// ---------- Usuarios ----------

type Usuario = Schemas["UsuarioSalida"];
type Perfil = Schemas["PerfilSalida"];

export type CuentaMock = {
  usuario: Usuario;
  perfil?: Perfil;
  activo: boolean;
};

const laura: Perfil = {
  id: 12,
  nombre_usuario: "lauragomez",
  rol: "cliente",
  tipo_documento: "CC",
  numero_documento: "1088345921",
  nombres: "Laura",
  apellidos: "Gómez Ríos",
  fecha_nacimiento: "1995-03-14",
  lugar_nacimiento: {
    pais: "CO",
    pais_nombre: "Colombia",
    departamento: "66",
    departamento_nombre: "Risaralda",
    municipio: "66001",
    municipio_nombre: "Pereira",
    ciudad: null,
  },
  lugar_nacimiento_texto: "Pereira, Risaralda, Colombia",
  direccion_facturacion: "Cra. 7 # 19-28, Pereira",
  genero: "femenino",
  email: "laura.gomez@correo.co",
  email_verificado: true,
  email_pendiente: null,
  telefono: "310 555 0192",
  imagen_url: null,
  suscrito_noticias: true,
  suscrito_recomendaciones: true,
};

const pedro: Perfil = {
  ...laura,
  id: 13,
  nombre_usuario: "pedrorios",
  numero_documento: "1004567890",
  nombres: "Pedro",
  apellidos: "Ríos Arango",
  fecha_nacimiento: "2001-08-02",
  genero: "masculino",
  email: "pedro.rios@correo.co",
  email_verificado: false,
  telefono: null,
  suscrito_noticias: false,
  suscrito_recomendaciones: true,
};

const sofia: Perfil = {
  ...laura,
  id: 14,
  nombre_usuario: "sofiamarin",
  numero_documento: "1088456789",
  nombres: "Sofía",
  apellidos: "Marín Restrepo",
  fecha_nacimiento: "2000-06-21",
  email: "sofia.marin@correo.co",
  telefono: "311 444 0123",
  suscrito_noticias: false,
  suscrito_recomendaciones: false,
};

const carlos: Perfil = {
  id: 3,
  nombre_usuario: "cruiz",
  rol: "admin",
  tipo_documento: "CC",
  numero_documento: "10234567",
  nombres: "Carlos",
  apellidos: "Ruiz",
  fecha_nacimiento: "1988-11-21",
  lugar_nacimiento: {
    pais: "CO",
    pais_nombre: "Colombia",
    departamento: "17",
    departamento_nombre: "Caldas",
    municipio: "17001",
    municipio_nombre: "Manizales",
    ciudad: null,
  },
  lugar_nacimiento_texto: "Manizales, Caldas, Colombia",
  direccion_facturacion: "Cl. 19 # 8-34, Pereira",
  genero: "masculino",
  email: "carlos.ruiz@avianco.test",
  email_verificado: true,
  email_pendiente: null,
  telefono: "315 222 0101",
  imagen_url: null,
  suscrito_noticias: false,
  suscrito_recomendaciones: false,
};

export function usuarioDe(perfil: Perfil): Usuario {
  return {
    id: perfil.id,
    nombre_usuario: perfil.nombre_usuario,
    email: perfil.email,
    rol: perfil.rol,
    email_verificado: perfil.email_verificado,
    registro_completo: true,
    nombres: perfil.nombres,
    apellidos: perfil.apellidos,
  };
}

const sinPerfil = (id: number, nombre_usuario: string, rol: Usuario["rol"]): Usuario => ({
  id,
  nombre_usuario,
  email: null,
  rol,
  email_verificado: false,
  registro_completo: rol !== "admin",
  nombres: null,
  apellidos: null,
});

export const CUENTAS: CuentaMock[] = [
  { usuario: usuarioDe(laura), perfil: laura, activo: true },
  { usuario: usuarioDe(pedro), perfil: pedro, activo: true },
  { usuario: usuarioDe(sofia), perfil: sofia, activo: true },
  { usuario: usuarioDe(carlos), perfil: carlos, activo: true },
  { usuario: sinPerfil(1, "root", "root"), activo: true },
  { usuario: { ...sinPerfil(2, "amejia", "admin"), registro_completo: true }, activo: false },
];

/** Token fijo del enlace de jtorres para probar la pantalla pública de HU-12. */
export const TOKEN_INVITACION_MOCK = "invitacion-jtorres-2026";

export const ADMINISTRADORES: Schemas["AdministradorSalida"][] = [
  {
    id: 3,
    nombre_usuario: "cruiz",
    email: "carlos.ruiz@avianco.test",
    nombres: "Carlos",
    apellidos: "Ruiz",
    estado: "activo",
    invitacion_expira_en: null,
    creado_en: "2026-09-02T15:20:00Z",
  },
  {
    id: 4,
    nombre_usuario: "mlopez",
    email: "maria.lopez@avianco.test",
    nombres: "María",
    apellidos: "López",
    estado: "activo",
    invitacion_expira_en: null,
    creado_en: "2026-09-05T13:05:00Z",
  },
  {
    id: 5,
    nombre_usuario: "jtorres",
    email: "jorge.torres@avianco.test",
    nombres: null,
    apellidos: null,
    estado: "invitacion_pendiente",
    invitacion_expira_en: "2099-12-31T23:59:00Z",
    creado_en: "2026-09-29T21:40:00Z",
  },
  {
    id: 6,
    nombre_usuario: "pgomez",
    email: "paula.gomez@avianco.test",
    nombres: null,
    apellidos: null,
    estado: "invitacion_vencida",
    invitacion_expira_en: "2026-10-01T14:00:00Z",
    creado_en: "2026-09-27T14:00:00Z",
  },
  {
    id: 2,
    nombre_usuario: "amejia",
    email: "andres.mejia@avianco.test",
    nombres: "Andrés",
    apellidos: "Mejía",
    estado: "inactivo",
    invitacion_expira_en: null,
    creado_en: "2026-08-12T14:00:00Z",
  },
];

/** HU-09: lo que impide desactivar la cuenta de lauragomez. */
export const BLOQUEOS_DESACTIVACION: Record<string, Schemas["BloqueoDesactivacion"][]> = {
  lauragomez: [
    {
      tipo: "compra",
      codigo_reserva: "K7Q2MX",
      vuelo_id: 88,
      vuelo_codigo: "STA-00088",
      origen: "Bogotá",
      destino: "Madrid",
      salida: "2026-12-11T03:00:00Z",
    },
  ],
};
