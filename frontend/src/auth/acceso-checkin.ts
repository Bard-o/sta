// El acceso del check-in rápido (docs/api/iteracion-3.md, «Rutas del frontend»): S24 lo guarda al
// consultar y S26 lo manda en `X-Acceso-Checkin`. Vive en sessionStorage: dura lo que la pestaña y
// el servidor lo vence a los 30 minutos. Un `403 acceso_vencido` lo borra y lleva a S24 sin tocar
// la sesión de un cliente.

const ACCESO_KEY = "sta-checkin-acceso";

/** Aviso que S26 deja a S24 en el estado de la navegación cuando el acceso venció. */
export interface AvisoCheckin {
  avisoCheckin?: string;
}

export function leerAccesoCheckin(): string | null {
  return sessionStorage.getItem(ACCESO_KEY);
}

export function guardarAccesoCheckin(acceso: string): void {
  sessionStorage.setItem(ACCESO_KEY, acceso);
}

export function borrarAccesoCheckin(): void {
  sessionStorage.removeItem(ACCESO_KEY);
}

/** El encabezado de las peticiones que acepta el acceso, o nada si no hay (manda la sesión). */
export function encabezadoCheckin(): { "X-Acceso-Checkin"?: string } {
  const acceso = leerAccesoCheckin();
  return acceso ? { "X-Acceso-Checkin": acceso } : {};
}
