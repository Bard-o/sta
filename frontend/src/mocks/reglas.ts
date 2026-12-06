// Reglas de las iteraciones 2 a 4 que la API simulada aplica igual que el backend
// (docs/api/iteracion-2.md y iteracion-3.md). Funciones puras: no tocan el estado de los mocks.
import type { Schemas } from "@/api/client";
import { aIso } from "./tiempo";

type VueloAdmin = Schemas["VueloAdmin"];
export type Clase = "economica" | "primera";

// RNF-23: en el backend saldrán de la configuración.
export const MAX_TIQUETES = 5;
export const VIGENCIA_RESERVA_MIN = 24 * 60;
export const BLOQUEO_COMPRA_MIN = 15;
export const ZONA_COLOMBIA = "America/Bogota";
export const NOMBRE_CLASE: Record<Clase, string> = { economica: "económica", primera: "primera" };

/** SUP-07, RF-36: la venta cierra 1 h antes de la salida (3 h si es internacional). */
export function limiteDeVenta(v: Pick<VueloAdmin, "tipo" | "salida">): number {
  const horas = v.tipo === "nacional" ? 1 : 3;
  return Date.parse(v.salida) - horas * 3_600_000;
}

export function aLaVenta(v: VueloAdmin, ahora = Date.now()): boolean {
  return v.estado === "programado" && ahora < limiteDeVenta(v);
}

/** Vencimiento de una reserva (24 h) o de un bloqueo (15 min), o el límite de venta más próximo. */
export function venceEn(vuelos: VueloAdmin[], minutos: number, ahora = Date.now()): string {
  return aIso(new Date(Math.min(ahora + minutos * 60_000, ...vuelos.map(limiteDeVenta))));
}

/** Fecha aaaa-mm-dd de un instante en una zona. */
export function fechaLocal(iso: string, zona: string): string {
  return new Date(iso).toLocaleDateString("sv-SE", { timeZone: zona });
}

/** Hora hh:mm de un instante en una zona. */
export function horaLocal(iso: string, zona: string): string {
  return new Date(iso).toLocaleTimeString("sv-SE", {
    timeZone: zona,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
}

/** «17/10/2026 a las 05:00» en la hora local de la zona: así van las horas en los mensajes de error
 *  (IU-05). */
export function fechaHoraLocal(iso: string, zona: string): string {
  const [a, m, d] = fechaLocal(iso, zona).split("-");
  return `${d}/${m}/${a} a las ${horaLocal(iso, zona)}`;
}

export const hoyEnColombia = () => fechaLocal(new Date().toISOString(), ZONA_COLOMBIA);

/** RF-35: años cumplidos el día `fecha`, como reservas.service.validar_menores. */
export function edadEn(nacimiento: string, fecha: string): number {
  const [an, mn, dn] = nacimiento.split("-").map(Number);
  const [a, m, d] = fecha.split("-").map(Number);
  return a - an - (m < mn || (m === mn && d < dn) ? 1 : 0);
}

/** RF-46: algoritmo de Luhn. */
export function pasaLuhn(numero: string): boolean {
  let suma = 0;
  [...numero].reverse().forEach((c, i) => {
    let n = Number(c);
    if (i % 2 === 1) {
      n *= 2;
      if (n > 9) n -= 9;
    }
    suma += n;
  });
  return suma % 10 === 0;
}

export function franquiciaDe(numero: string): Schemas["Tarjeta"]["franquicia"] {
  const cuatro = Number(numero.slice(0, 4));
  if (/^4/.test(numero)) return "visa";
  if (/^5[1-5]/.test(numero) || (cuatro >= 2221 && cuatro <= 2720)) return "mastercard";
  if (/^3[47]/.test(numero)) return "amex";
  if (/^3(0[0-5]|[68])/.test(numero)) return "diners";
  return "otra";
}

/** La tarjeta sirve hasta el último día de su mes de vencimiento (MM/AA), en hora de Colombia. */
export function tarjetaVencida(mmaa: string, ahora = new Date()): boolean {
  const [mes, anio] = mmaa.split("/").map(Number);
  const [a, m] = fechaLocal(ahora.toISOString(), ZONA_COLOMBIA).split("-").map(Number);
  return 2000 + anio < a || (2000 + anio === a && mes < m);
}

// La numeración de sillas (Apéndice A) vive en src/lib/sillas.ts; la API simulada usa la misma.
export { nombreDeSilla, primeraSilla } from "@/lib/sillas";

const LETRAS_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";

/** Código de reserva: 6 caracteres sin O, I, 0 ni 1. */
export function nuevoCodigo(): string {
  return Array.from(
    { length: 6 },
    () => LETRAS_CODIGO[Math.floor(Math.random() * LETRAS_CODIGO.length)],
  ).join("");
}

// ---------- Iteración 3 (docs/api/iteracion-3.md) ----------

// RNF-23: en el backend saldrán de la configuración.
export const PLAZO_DECISION_H = 48;
export const APERTURA_CHECKIN_H = 24;
export const CIERRE_CHECKIN_H = 1;
export const MAX_CONSULTAS_FALLIDAS = 10;
export const VENTANA_CONSULTAS_MIN = 10;
export const VIGENCIA_ACCESO_MIN = 30;
/** Alternativas que se ofrecen como máximo al reubicar un tiquete (HU-33). */
export const MAX_ALTERNATIVAS = 3;

export type MotivoFuerzaMayor = Schemas["FuerzaMayorEntrada"]["motivo"];

/** Textos del catálogo de motivos de la fuerza mayor (RF-20, wireframe S10). */
export const MOTIVOS_FUERZA_MAYOR: Record<MotivoFuerzaMayor, string> = {
  desastre_natural: "Desastre natural",
  protesta: "Protesta",
  huelga: "Huelga",
  obstruccion_pista: "Obstrucción de pista",
  otro: "Otro",
};

/** RF-49, RF-50: la ventana del check-in es [salida − 24 h, salida − 1 h). */
export function ventanaDeCheckin(salida: string): { abre_en: string; cierra_en: string } {
  const t = Date.parse(salida);
  return {
    abre_en: aIso(new Date(t - APERTURA_CHECKIN_H * 3_600_000)),
    cierra_en: aIso(new Date(t - CIERRE_CHECKIN_H * 3_600_000)),
  };
}

export type EstadoVentana = Schemas["VentanaCheckin"]["estado"];

/** Intervalo semiabierto: a la hora exacta de apertura ya está abierta y a la del cierre ya cerró. */
export function estadoVentana(salida: string, ahora = Date.now()): EstadoVentana {
  const { abre_en, cierra_en } = ventanaDeCheckin(salida);
  if (ahora < Date.parse(abre_en)) return "por_abrir";
  return ahora < Date.parse(cierra_en) ? "abierta" : "cerrada";
}

/** RNF-11: las consultas solo muestran los últimos 4 caracteres: `****5921`. */
export function enmascararDocumento(numero: string): string {
  return `****${numero.slice(-4)}`;
}

/** `laura.gomez@correo.co` → `l****@correo.co`. */
export function enmascararCorreo(correo: string): string {
  const [usuario, dominio] = correo.split("@");
  return `${usuario.slice(0, 1)}****@${dominio}`;
}

/** RF-52: `CODIGO|TIPO_DOCUMENTO|NUMERO_DOCUMENTO|CODIGO_VUELO`, en mayúsculas y sin espacios. */
export function contenidoQr(
  codigo: string,
  tipoDocumento: string,
  numeroDocumento: string,
  codigoVuelo: string,
): string {
  return [codigo, tipoDocumento, numeroDocumento, codigoVuelo]
    .join("|")
    .replace(/\s/g, "")
    .toUpperCase();
}

const SVG_QR =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8" shape-rendering="crispEdges">' +
  '<rect width="8" height="8" fill="white"/>' +
  '<path fill="black" d="M0 0h3v3H0zM5 0h3v3H5zM0 5h3v3H0zM4 4h1v1H4zM6 5h2v1H6zM5 7h1v1H5zM7 7h1v1H7z"/>' +
  '<path fill="white" d="M1 1h1v1H1zM6 1h1v1H6zM1 6h1v1H1z"/></svg>';

/** URI de datos con un QR de relleno, para `<img src>`: el backend real entrega el del pasabordo. */
export const QR_MOCK = `data:image/svg+xml,${encodeURIComponent(SVG_QR)}`;

// Iteración 4 (docs/api/iteracion-4.md). RNF-23: en el backend salen de la configuración (#230).
export const RECOMENDACIONES_MAX = 4;
export const CHATBOT_MENSAJES_MAX = 30;
export const CHATBOT_MENSAJES_VENTANA_MIN = 10;
export const MAX_MENSAJE_CHATBOT = 500;
export const MAX_HISTORIAL_CHATBOT = 20;
export const MAX_TEXTO_HISTORIAL_CHATBOT = 2000;
export const MAX_VUELO_IDS_CHATBOT = 5;
export const MAX_CARACTERES_HISTORIAL_CHATBOT = 8000;
