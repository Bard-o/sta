// Distribución de la cabina y numeración de sillas (SRS, Apéndice A; SUP-25, SUP-26).
// Es la misma regla que vuelos.service.nombre_de_silla en el backend.

export type TipoVuelo = "nacional" | "internacional";
export type ClaseSilla = "economica" | "primera";

/** Letras de cada grupo de sillas entre pasillos: «AB|CDE» → ["AB", "CDE"]. */
export interface Cabina {
  clase: ClaseSilla;
  /** Primera y última fila de la clase (incluidas). */
  desde: number;
  hasta: number;
  grupos: string[];
}

const NACIONAL: Cabina[] = [
  { clase: "primera", desde: 1, hasta: 5, grupos: ["AB", "CDE"] },
  { clase: "economica", desde: 6, hasta: 30, grupos: ["AB", "CDE"] },
];

const INTERNACIONAL: Cabina[] = [
  { clase: "primera", desde: 1, hasta: 10, grupos: ["AB", "C", "DE"] },
  // Se omite la I para no confundirla con el 1.
  { clase: "economica", desde: 11, hasta: 30, grupos: ["ABC", "DEFG", "HJK"] },
];

/** Las dos clases de la cabina con sus filas y sus grupos de letras. */
export function distribucion(tipo: TipoVuelo): Cabina[] {
  return tipo === "nacional" ? NACIONAL : INTERNACIONAL;
}

/** Sillas de la cabina: 150 en un vuelo nacional y 250 en uno internacional (RF-54). */
export function totalDeSillas(tipo: TipoVuelo): number {
  return distribucion(tipo).reduce(
    (total, c) => total + (c.hasta - c.desde + 1) * c.grupos.join("").length,
    0,
  );
}

/** Primer número interno de la clase. */
export function primeraSilla(tipo: TipoVuelo, clase: ClaseSilla): number {
  if (clase === "primera") return 1;
  return tipo === "nacional" ? 26 : 51;
}

/** Fila y letra de la silla con número interno `numero` («27» → «6B»). */
export function nombreDeSilla(tipo: TipoVuelo, clase: ClaseSilla, numero: number): string {
  if (tipo === "internacional" && clase === "economica") {
    const m = numero - 50;
    return `${10 + Math.ceil(m / 10)}${"ABCDEFGHJK"[(m - 1) % 10]}`;
  }
  return `${Math.ceil(numero / 5)}${"ABCDE"[(numero - 1) % 5]}`;
}

/** Número interno de una silla a partir de su nombre («6B» → 27), o `null` si no existe. */
export function numeroDeSilla(tipo: TipoVuelo, nombre: string): number | null {
  const partes = /^(\d{1,2})([A-Z])$/.exec(nombre);
  if (!partes) return null;
  const fila = Number(partes[1]);
  const letra = partes[2];
  const cabina = distribucion(tipo).find((c) => fila >= c.desde && fila <= c.hasta);
  if (!cabina) return null;
  const letras = cabina.grupos.join("");
  const indice = letras.indexOf(letra);
  if (indice < 0) return null;
  return primeraSilla(tipo, cabina.clase) + (fila - cabina.desde) * letras.length + indice;
}
