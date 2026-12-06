import { useQuery } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "@/api/client";

export type Recomendacion = Schemas["Recomendacion"];
export type RecomendacionesSalida = Schemas["RecomendacionesSalida"];

export const RECOMENDACIONES_KEY = ["recomendaciones"] as const;

/** Hasta 4 vuelos elegidos con el perfil del cliente, o el estado que explica por qué no hay
 *  (HU-44, RF-62, RF-64). Solo para el cliente. */
export function useRecomendaciones() {
  return useQuery({
    queryKey: RECOMENDACIONES_KEY,
    retry: false,
    queryFn: () => unwrap(api.GET("/api/v1/recomendaciones")),
  });
}
