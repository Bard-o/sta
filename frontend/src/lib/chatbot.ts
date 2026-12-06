// Reglas de la conversación del chatbot (docs/api/iteracion-4.md, HU-46): lo que se manda como
// historial, qué rutas se pueden pintar como enlace y cómo se guarda la conversación en la pestaña.
import type { Schemas } from "@/api/client";
import type { Usuario } from "@/auth/roles";

export type VueloChatbot = Schemas["VueloChatbot"];
export type EnlaceChatbot = Schemas["EnlaceChatbot"];
export type EntradaHistorial = Schemas["MensajeHistorial"];

/** Un mensaje de la conversación. Las tarjetas y los enlaces solo los trae el asistente. */
export interface MensajeChat {
  rol: "usuario" | "asistente";
  texto: string;
  vuelos: VueloChatbot[];
  enlaces: EnlaceChatbot[];
}

// Topes del contrato: el servidor responde 422 si se pasan.
export const MAX_MENSAJE = 500;
export const MAX_HISTORIAL = 20;
export const MAX_CARACTERES_HISTORIAL = 8000;
export const MAX_TEXTO_HISTORIAL = 2000;
export const MAX_VUELO_IDS = 5;

/** La lista de rutas permitidas (HU-46). La interfaz no pinta un enlace que no la cumpla, venga
 *  de donde venga. */
const RUTA_PERMITIDA =
  /^\/(buscar(\?(origen|destino|fecha_desde|fecha_hasta|clase)=[A-Za-z0-9-]+(&(origen|destino|fecha_desde|fecha_hasta|clase)=[A-Za-z0-9-]+)*)?|vuelos\/[1-9][0-9]*|check-in|noticias|mis-viajes|monedero|muro\?escribir=1|registro|login)$/;

export const esRutaPermitida = (ruta: string) => RUTA_PERMITIDA.test(ruta);

/** Lo que se manda como `historial`: las últimas 20 entradas que quepan en 8.000 caracteres, de la
 *  más antigua a la más reciente. En las del asistente van los ids de las tarjetas que mostró,
 *  para que «resérvame ese vuelo» tenga contexto. */
export function historialParaEnviar(mensajes: MensajeChat[]): EntradaHistorial[] {
  const elegidas: EntradaHistorial[] = [];
  let caracteres = 0;
  for (const m of [...mensajes].reverse()) {
    const texto = m.texto.slice(0, MAX_TEXTO_HISTORIAL);
    if (elegidas.length === MAX_HISTORIAL || caracteres + texto.length > MAX_CARACTERES_HISTORIAL) {
      break;
    }
    caracteres += texto.length;
    elegidas.unshift(
      m.rol === "asistente" && m.vuelos.length > 0
        ? { rol: m.rol, texto, vuelo_ids: m.vuelos.slice(0, MAX_VUELO_IDS).map((v) => v.id) }
        : { rol: m.rol, texto },
    );
  }
  return elegidas;
}

/** De quién es la conversación: el usuario, o «visitante» sin sesión (también con la sesión
 *  vencida). Cambia al iniciar o cerrar sesión, y con ella se descarta la conversación (RNF-15). */
export const identidadDe = (usuario: Usuario | null | undefined) =>
  usuario ? `usuario:${usuario.id}` : "visitante";

const CONVERSACION_KEY = "sta-chatbot";

/** La conversación guardada en esta pestaña, solo si es de esta identidad; si es de otra, o está
 *  dañada, se borra y se empieza de cero. */
export function leerConversacion(identidad: string): MensajeChat[] {
  try {
    const crudo = sessionStorage.getItem(CONVERSACION_KEY);
    if (!crudo) return [];
    const guardada: unknown = JSON.parse(crudo);
    const mensajes = (guardada as { identidad?: unknown; mensajes?: unknown } | null)?.mensajes;
    if ((guardada as { identidad?: unknown } | null)?.identidad === identidad) {
      if (Array.isArray(mensajes) && mensajes.every(esMensaje)) return mensajes;
    }
  } catch {
    // JSON dañado o sessionStorage no disponible: se descarta.
  }
  borrarConversacion();
  return [];
}

export function guardarConversacion(identidad: string, mensajes: MensajeChat[]): void {
  try {
    if (mensajes.length === 0) sessionStorage.removeItem(CONVERSACION_KEY);
    else sessionStorage.setItem(CONVERSACION_KEY, JSON.stringify({ identidad, mensajes }));
  } catch {
    // Sin almacenamiento la conversación dura lo que dure la ventana.
  }
}

export function borrarConversacion(): void {
  try {
    sessionStorage.removeItem(CONVERSACION_KEY);
  } catch {
    // Nada que borrar.
  }
}

function esMensaje(m: unknown): m is MensajeChat {
  if (typeof m !== "object" || m === null) return false;
  const x = m as Partial<MensajeChat>;
  return (
    (x.rol === "usuario" || x.rol === "asistente") &&
    typeof x.texto === "string" &&
    Array.isArray(x.vuelos) &&
    Array.isArray(x.enlaces)
  );
}
