import type { Schemas } from "@/api/client";
import type { Tone } from "@/components/ui/badge";

export type EstadoMensaje = Schemas["MensajeMuro"]["estado"];

export const NOMBRE_ESTADO: Record<EstadoMensaje, string> = {
  sin_responder: "Sin responder",
  respondido: "Respondido",
};

/** El estado siempre va con palabra; el color solo acompaña (DESIGN.md › Badge). */
export const TONO_ESTADO: Record<EstadoMensaje, Tone> = {
  sin_responder: "info",
  respondido: "success",
};
