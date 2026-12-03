import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "@/api/client";
import { MIS_VIAJES_KEY } from "../mis-viajes/api";

export type CheckinCompra = Schemas["CheckinCompra"];
export type VueloConTiquetes = Schemas["VueloCheckinTiquetes"];
export type Pasabordo = Schemas["Pasabordo"];

// Cuelga de ["checkin"]: el cambio de silla (S26) invalida esa raíz y esta tabla vuelve con la
// silla nueva.
export const checkinCompraKey = (compraId: number) => ["checkin", "compra", compraId] as const;

/** Los tiquetes pagados de la compra por vuelo, con la ventana y el estado de cada viajero
 *  (HU-38). Solo para el comprador con sesión. */
export function useCheckinCompra(compraId: number) {
  return useQuery({
    queryKey: checkinCompraKey(compraId),
    enabled: Number.isInteger(compraId) && compraId > 0,
    retry: false,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/checkin/compras/{compra_id}", {
          params: { path: { compra_id: compraId } },
        }),
      ),
  });
}

/** El check-in de los viajeros elegidos en una sola operación: todos o ninguno (RF-51, RNF-17).
 *  Cada uno recibe su pasabordo en su correo. */
export function useHacerCheckinCompra(compraId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (tiqueteIds: number[]) =>
      unwrap(
        api.POST("/api/v1/checkin/compras/{compra_id}", {
          params: { path: { compra_id: compraId } },
          body: { tiquete_ids: tiqueteIds },
        }),
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["checkin"] });
      void queryClient.invalidateQueries({ queryKey: MIS_VIAJES_KEY });
    },
  });
}

/** Reenvía el mismo pasabordo al correo del viajero (HU-40). */
export function useReenviarPasabordo() {
  return useMutation({
    mutationFn: (tiqueteId: number) =>
      unwrap(
        api.POST("/api/v1/checkin/tiquetes/{tiquete_id}/reenviar", {
          params: { path: { tiquete_id: tiqueteId } },
        }),
      ),
  });
}
