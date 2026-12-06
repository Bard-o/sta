// Recomendaciones de la API simulada (docs/api/iteracion-4.md, HU-44 y «Mocks para el
// frontend»). Son fijas: los mocks no puntúan perfiles. Los precios salen de los vuelos de los
// mocks, así que coinciden con su detalle.
import type { Schemas } from "@/api/client";

export type RecomendacionGuardada = {
  vuelo_id: number;
  clase: "economica" | "primera";
  dimension: Schemas["Recomendacion"]["dimension"];
  motivo: string;
};

/** Recomendaciones fijas por cliente; quien no aparece responde `sin_historial` (sofiamarin). */
export const RECOMENDACIONES: Record<string, RecomendacionGuardada[]> = {
  lauragomez: [
    {
      vuelo_id: 142,
      clase: "economica",
      dimension: "destino",
      motivo: "Porque sueles volar a Medellín.",
    },
  ],
  pedrorios: [
    {
      vuelo_id: 131,
      clase: "economica",
      dimension: "precio",
      motivo: "Porque buscas precios bajos y este vuelo está en promoción.",
    },
    {
      vuelo_id: 160,
      clase: "primera",
      dimension: "clase",
      motivo: "Porque sueles viajar en primera clase.",
    },
    {
      vuelo_id: 104,
      clase: "economica",
      dimension: "franja",
      motivo: "Porque sueles volar en la noche.",
    },
    {
      vuelo_id: 205,
      clase: "economica",
      dimension: "dia_semana",
      motivo: "Porque sueles volar los fines de semana.",
    },
  ],
};
