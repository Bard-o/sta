import type { Schemas } from "@/api/client";

/** Acción administrativa que registra la auditoría (contrato de HU-50). */
export type AccionAuditada = Schemas["RegistroAuditoriaSalida"]["accion"];

/** Nombre visible de cada acción. El `Record` obliga a cubrir una acción nueva. */
export const NOMBRE_ACCION: Record<AccionAuditada, string> = {
  "vuelo.crear": "Programar vuelo",
  "vuelo.editar": "Editar vuelo",
  "vuelo.cancelar": "Cancelar vuelo",
  "vuelo.cancelar_fuerza_mayor": "Cancelar por fuerza mayor",
  "promocion.crear": "Crear promoción",
  "administrador.crear": "Invitar administrador",
  "administrador.reenviar_invitacion": "Reenviar invitación",
  "administrador.desactivar": "Desactivar administrador",
  "administrador.reactivar": "Reactivar administrador",
  "muro.responder": "Respuesta en muro",
};

/** Orden del filtro «Acción»: el del catálogo del contrato. */
export const ACCIONES = [
  "vuelo.crear",
  "vuelo.editar",
  "vuelo.cancelar",
  "vuelo.cancelar_fuerza_mayor",
  "promocion.crear",
  "administrador.crear",
  "administrador.reenviar_invitacion",
  "administrador.desactivar",
  "administrador.reactivar",
  "muro.responder",
] as const satisfies readonly AccionAuditada[];

/** Una acción válida del contrato, para descartar valores raros que lleguen en la URL. */
export function esAccion(valor: string | null): valor is AccionAuditada {
  return valor !== null && (ACCIONES as readonly string[]).includes(valor);
}
