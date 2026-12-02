// La última consulta del check-in rápido, para volver a mostrar los viajeros al regresar de S26
// (cambio de silla) con sus sillas al día. Vive en sessionStorage, como el acceso: es de esta
// pestaña y nunca va en la URL (RNF-11).
import type { ConsultaEntrada } from "./api";

const CONSULTA_KEY = "sta-checkin-consulta";

export function leerConsulta(): ConsultaEntrada | null {
  try {
    const crudo = sessionStorage.getItem(CONSULTA_KEY);
    return crudo ? (JSON.parse(crudo) as ConsultaEntrada) : null;
  } catch {
    return null;
  }
}

export function guardarConsulta(entrada: ConsultaEntrada): void {
  sessionStorage.setItem(CONSULTA_KEY, JSON.stringify(entrada));
}

export function borrarConsulta(): void {
  sessionStorage.removeItem(CONSULTA_KEY);
}
