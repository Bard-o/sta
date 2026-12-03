// Tipos y textos del muro del cliente (HU-41, docs/api/iteracion-3.md).
import type { Schemas } from "@/api/client";

export type TipoMensaje = Schemas["MensajeMuro"]["tipo"];

export const TIPOS: { value: TipoMensaje; label: string }[] = [
  { value: "peticion", label: "Petición" },
  { value: "queja", label: "Queja" },
  { value: "reclamo", label: "Reclamo" },
  { value: "felicitacion", label: "Felicitación" },
];

export const NOMBRE_TIPO: Record<TipoMensaje, string> = {
  peticion: "Petición",
  queja: "Queja",
  reclamo: "Reclamo",
  felicitacion: "Felicitación",
};

/** El contrato acepta hasta 2000 caracteres y rechaza el texto vacío o de solo espacios. */
export const MAX_TEXTO = 2000;
export const MENSAJE_OBLIGATORIO = "Este campo es obligatorio.";
export const MENSAJE_LARGO = "Es demasiado largo.";
