// El acceso del check-in rápido (docs/api/iteracion-3.md, «Rutas del frontend»): S24 lo guarda al
// consultar, junto con los ids de los tiquetes de esa consulta, y S26 lo manda en
// `X-Acceso-Checkin` solo para esos tiquetes. El servidor da prioridad al encabezado y con otro
// tiquete responde 404, así que mandarlo para un tiquete ajeno a la consulta le quitaría la
// palabra a la sesión de un cliente (#220). Vive en sessionStorage: dura lo que la pestaña y el
// servidor lo vence a los 30 minutos. Un `403 acceso_vencido` lo borra y lleva a S24 sin tocar la
// sesión de un cliente.

const ACCESO_KEY = "sta-checkin-acceso";

/** Aviso que S26 deja a S24 en el estado de la navegación cuando el acceso venció. */
export interface AvisoCheckin {
  avisoCheckin?: string;
}

interface AccesoGuardado {
  acceso: string;
  tiquete_ids: number[];
}

function esAccesoGuardado(dato: unknown): dato is AccesoGuardado {
  if (typeof dato !== "object" || dato === null) return false;
  const { acceso, tiquete_ids: ids } = dato as Record<string, unknown>;
  return (
    typeof acceso === "string" &&
    Array.isArray(ids) &&
    ids.every((id) => typeof id === "number" && Number.isInteger(id))
  );
}

function leerGuardado(): AccesoGuardado | null {
  try {
    const crudo = sessionStorage.getItem(ACCESO_KEY);
    if (!crudo) return null;
    const dato: unknown = JSON.parse(crudo);
    return esAccesoGuardado(dato) ? dato : null;
  } catch {
    return null; // un valor viejo (el token suelto) o dañado se ignora
  }
}

export function leerAccesoCheckin(): string | null {
  return leerGuardado()?.acceso ?? null;
}

export function guardarAccesoCheckin(acceso: string, tiqueteIds: readonly number[]): void {
  sessionStorage.setItem(ACCESO_KEY, JSON.stringify({ acceso, tiquete_ids: [...tiqueteIds] }));
}

export function borrarAccesoCheckin(): void {
  sessionStorage.removeItem(ACCESO_KEY);
}

/** El encabezado para ese tiquete: el acceso solo si el tiquete salió en su consulta; si no, nada
 *  y manda la sesión (convención de acceso del contrato, HU-39). */
export function encabezadoCheckin(tiqueteId: number): { "X-Acceso-Checkin"?: string } {
  const guardado = leerGuardado();
  return guardado?.tiquete_ids.includes(tiqueteId) ? { "X-Acceso-Checkin": guardado.acceso } : {};
}
