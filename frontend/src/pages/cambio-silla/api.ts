import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "@/api/client";
import { encabezadoCheckin } from "@/auth/acceso-checkin";
import { MIS_VIAJES_KEY } from "../mis-viajes/api";

export type MapaSillas = Schemas["MapaSillas"];
export type CambioSillaSalida = Schemas["CambioSillaSalida"];

// Todo lo del check-in cuelga de `CHECKIN_KEY`: cambiar la silla refresca la consulta de S24 y
// el check-in de la compra (S25).
export const CHECKIN_KEY = ["checkin"] as const;
export const sillasKey = (tiqueteId: number) => [...CHECKIN_KEY, "sillas", tiqueteId] as const;

/** El mapa del vuelo del tiquete: su silla, las ocupadas de las dos clases y si le queda el cambio
 *  (HU-39). Con el acceso del check-in rápido si el tiquete es de esa consulta; si no, con la sesión
 *  del comprador. */
export function useMapaSillas(tiqueteId: number) {
  return useQuery({
    queryKey: sillasKey(tiqueteId),
    enabled: Number.isInteger(tiqueteId) && tiqueteId > 0,
    retry: false,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/checkin/tiquetes/{tiquete_id}/sillas", {
          params: { path: { tiquete_id: tiqueteId }, header: encabezadoCheckin(tiqueteId) },
        }),
      ),
  });
}

/** Cambia la silla, o la confirma si es la actual (`cambiada: false`, no gasta el cambio). Pase
 *  lo que pase se vuelve a leer el mapa: un `silla_ocupada` deja esa silla ocupada. */
export function useCambiarSilla(tiqueteId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (numeroSilla: number) =>
      unwrap(
        api.POST("/api/v1/checkin/tiquetes/{tiquete_id}/silla", {
          params: { path: { tiquete_id: tiqueteId }, header: encabezadoCheckin(tiqueteId) },
          body: { numero_silla: numeroSilla },
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: CHECKIN_KEY });
      void queryClient.invalidateQueries({ queryKey: MIS_VIAJES_KEY });
    },
  });
}
